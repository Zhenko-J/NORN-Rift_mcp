// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using System.Text.Json.Nodes;
using System.Threading;
using System.Threading.Tasks;

using Autodesk.AutoCAD.DatabaseServices;

using Rift.AutoCAD.Dispatch;
using Rift.AutoCAD.Ops;
using Rift.Core;
using Rift.Core.Config;
using Rift.Core.Discovery;
using Rift.Core.Jobs;
using Rift.Core.Journal;
using Rift.Core.Lease;
using Rift.Core.Logging;
using Rift.Core.Protocol;
using Rift.Core.Protocol.Ops;
using Rift.Core.Security;
using Rift.Core.Transport;
using Rift.Scripting;
using Rift.Scripting.Python;
using Rift.Scripting.Runs;

using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Rift.AutoCAD;

/// <summary>
/// Entry point of the isolated side in AutoCAD (ADR-021, ADR-038), instantiated by Rift.AutoCAD.Bootstrap through reflection.
/// The same assembly as Rift.Revit's host — configuration, secret, discovery file under the <c>acad-</c> prefix, dispatcher,
/// script engine with its timeout self-check, run journal, router, listener on <c>rift-acad-&lt;pid&gt;</c> — without ribbon,
/// activity card or dialog: nothing is asked in AutoCAD, <c>RIFTSTATUS</c> prints <see cref="StatusText"/>.
/// </summary>
public sealed class AcadHost : IDisposable
{
    private static readonly string[] s_capabilities = { "context", "lease", "job", "tool" };
    private static readonly string s_root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), Brand.Id);

    private FileLog _log = FileLog.Null;
    private SecretStore? _secrets;
    private DiscoveryFile? _discovery;
    private PipeListener? _listener;
    private AcadDispatcher? _dispatcher;
    private LeaseManager? _lease;
    private RiftConfig _config = RiftConfig.Default;
    private Lazy<IronPythonEngine>? _engine;
    private RunJournal? _journal;
    private InstanceInfo? _info;
    private string _version = "?";
    private string? _mode;

    /// <param name="bootstrapPath">Path of <c>Rift.AutoCAD.Bootstrap.dll</c>, which holds the RIFTSTATUS command.</param>
    public void Start(string bootstrapPath)
    {
        int pid = Environment.ProcessId;
        _log = new FileLog(Path.Combine(s_root, "logs", "addin-acad-" + pid.ToString(CultureInfo.InvariantCulture) + ".log"));
        _version = typeof(AcadHost).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion ?? "0.1.0";
        string acadVersion = AcApp.Version.ToString();
        _log.Write("start autocad=" + acadVersion + " addin=" + _version + " bootstrap=" + bootstrapPath
            + " alc=" + (System.Runtime.Loader.AssemblyLoadContext.GetLoadContext(typeof(AcadHost).Assembly)?.Name ?? "?")
            + " acdbmgd_alc=" + (System.Runtime.Loader.AssemblyLoadContext.GetLoadContext(typeof(Database).Assembly)?.Name ?? "?"));

        _config = RiftConfig.Load(Path.Combine(s_root, "config.json"), _log);
        _dispatcher = new AcadDispatcher(_log);
        _dispatcher.Start();

        StartEngine();
        _journal = new RunJournal(Path.Combine(s_root, "runs"), RedactionContext.Current, TimeSpan.FromDays(14), _log);

        _discovery = new DiscoveryFile(Path.Combine(s_root, "instances"), _log, DiscoveryFile.AcadPrefix);
        int purged = _discovery.PurgeDeadPids(IsAlive);
        _secrets = new SecretStore(_discovery.KeyPathFor(pid), _log);

        _lease = new LeaseManager(TimeSpan.FromSeconds(60), processAlive: IsAlive);
        _lease.Granted += holder => _log.Write("lease granted to " + holder.Name + " " + holder.Version);
        _lease.Ended += (holder, reason) => _log.Write("lease of " + holder.Name + " " + holder.Version + " ended: " + reason);

        var jobs = new JobTable(TimeSpan.FromMinutes(10));
        var router = new RequestRouter(
            new IOperationHandler[]
            {
                new LeaseOp(_lease),
                new JobOp(jobs),
                new AcadContextOp(_version, () => _config, EngineState),
                new ToolOp(new IToolHandler[] { new AcadProbeOp(() => _config) }),
            },
            jobs, _dispatcher, () => new TargetInfo(pid, _secrets.Generation, null), _log,
            startTimeout: TimeSpan.FromSeconds(_config.StartTimeoutS), lease: _lease,
            busyCode: ErrorCodes.AcadBusy, hostName: "AutoCAD");
        router.ModeDeclared += (client, mode) =>
        {
            _mode = mode;
            _log.Write("mode " + Rift.Core.Control.WorkMode.Label(mode) + " declared by " + client);
        };

        var auth = new RequestAuthenticator(_secrets, new NonceCache(ProtocolVersion.NonceLifetime));
        _listener = new PipeListener(PipeListener.DefaultName(pid, DiscoveryFile.AcadPrefix), auth, router, _log);
        _listener.Start();

        DateTimeOffset started;
        using (Process me = Process.GetCurrentProcess())
        {
            started = new DateTimeOffset(me.StartTime.ToUniversalTime());
        }
        _info = new InstanceInfo(pid, started, "pipe", _listener.PipeName, string.Empty, acadVersion, "ironpython-3.4", _version,
            _secrets.Generation, ProtocolVersion.Current, s_capabilities, DateTimeOffset.UtcNow)
        {
            Host = InstanceInfo.AcadHost,
            HostVersion = "2026",
        };
        string path = _discovery.Write(_info);
        _secrets.Rotated += OnRotated;
        _log.Write("listening on \\\\.\\pipe\\" + _listener.PipeName + " discovery=" + path + " purged=" + purged.ToString(CultureInfo.InvariantCulture));
    }

    public void Stop()
    {
        if (_secrets is not null)
        {
            _secrets.Rotated -= OnRotated;
        }
        _listener?.Dispose();
        _listener = null;
        _dispatcher?.Stop();
        _discovery?.Delete(Environment.ProcessId);
        _secrets?.Delete();
        if (_engine is { IsValueCreated: true } created)
        {
            try
            {
                created.Value.Dispose();
            }
            catch (Exception ex)
            {
                _log.Write("engine dispose failed: " + ex.Message);
            }
        }
        _log.Write("stop");
    }

    public void Dispose() => Stop();

    /// <summary>RIFTSTATUS: version, protocol, pipe, the client holding the lease and since when, the declared mode, the engine.</summary>
    public string StatusText()
    {
        var sb = new StringBuilder();
        sb.Append(Brand.Product).Append(' ').Append(_version).Append(" for AutoCAD - protocol ").Append(ProtocolVersion.Current).Append('\n');
        sb.Append("  pipe: ").Append(_listener?.PipeName ?? "not listening").Append(", requests served: ")
          .Append((_listener?.Served ?? 0).ToString(CultureInfo.InvariantCulture)).Append('\n');
        LeaseHolder? holder = _lease?.Holder;
        sb.Append("  assistant: ").Append(holder is null
            ? "none connected"
            : holder.Name + " " + holder.Version + " since " + holder.Since.ToLocalTime().ToString("HH:mm:ss", CultureInfo.InvariantCulture)).Append('\n');
        sb.Append("  mode: ").Append(_mode is null ? "not chosen yet (chosen in the chat)" : Rift.Core.Control.WorkMode.Label(_mode)).Append('\n');
        sb.Append("  engine: ").Append(EngineLine()).Append('\n');
        sb.Append("  log: ").Append(_log.Path);
        return sb.ToString();
    }

    /// <summary>Same as Revit (ADR-016): the engine is created off the main thread and counts its own trace events.</summary>
    private void StartEngine()
    {
        string baseDir = Path.GetDirectoryName(typeof(AcadHost).Assembly.Location) ?? string.Empty;
        string lib = Path.Combine(baseDir, "lib");
        FileLog log = _log;
        // Tranche 1: the engine only proves it loads and that the timeout works in AutoCAD; scripts arrive in tranche 2
        // with the AutoCAD host profile (ADR-038 §2).
        _engine = new Lazy<IronPythonEngine>(() =>
        {
            var e = new IronPythonEngine(new[] { typeof(Database).Assembly, typeof(AcApp).Assembly }, Directory.Exists(lib) ? lib : null,
                ScriptPolicy.Default);
            log.Write("engine " + e.EngineVersion + " trace events before=" + e.TraceEventsCompiledBefore.ToString(CultureInfo.InvariantCulture)
                + " after=" + e.TraceEventsCompiledAfter.ToString(CultureInfo.InvariantCulture)
                + " timeout_available=" + e.TimeoutAvailable + " late_compile=" + e.LateCompile + " stdlib=" + Directory.Exists(lib));
            return e;
        }, LazyThreadSafetyMode.ExecutionAndPublication);
        Lazy<IronPythonEngine> lazy = _engine;
        _ = Task.Run(() =>
        {
            try
            {
                _ = lazy.Value;
            }
            catch (Exception ex)
            {
                log.Write("engine creation failed: " + ex);
            }
        });
    }

    private JsonNode? EngineState()
    {
        if (_engine is not { IsValueCreated: true } lazy)
        {
            return new JsonObject { ["name"] = "ironpython-3.4", ["state"] = "starting" };
        }
        IronPythonEngine e = lazy.Value;
        return new JsonObject
        {
            ["name"] = "ironpython-3.4",
            ["state"] = "ready",
            ["timeout_available"] = e.TimeoutAvailable,
            ["late_compile"] = e.LateCompile,
        };
    }

    private string EngineLine()
    {
        if (_engine is not { IsValueCreated: true } lazy)
        {
            return "starting";
        }
        IronPythonEngine e = lazy.Value;
        return "IronPython " + e.EngineVersion + (e.TimeoutAvailable ? ", timeout available" : ", TIMEOUT UNAVAILABLE (runs refused)");
    }

    private void OnRotated(int generation)
    {
        InstanceInfo? info = _info;
        if (info is null || _discovery is null)
        {
            return;
        }
        try
        {
            _info = info with { Generation = generation, WrittenUtc = DateTimeOffset.UtcNow };
            _discovery.Write(_info);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            _log.Write("discovery rewrite after rotation failed: " + ex.Message);
        }
    }

    private static bool IsAlive(int pid)
    {
        try
        {
            using Process p = Process.GetProcessById(pid);
            return !p.HasExited;
        }
        catch (ArgumentException)
        {
            return false;
        }
        catch (InvalidOperationException)
        {
            return false;
        }
    }
}
