// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Concurrent;
using System.Globalization;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using System.Windows.Threading;

using Autodesk.AutoCAD.ApplicationServices;

using Rift.Core.Jobs;
using Rift.Core.Logging;
using Rift.Core.Protocol;

using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Rift.AutoCAD.Dispatch;

/// <summary>
/// Carries jobs from the pipe thread to AutoCAD's main thread (ADR-039 §1). The main-thread <see cref="Dispatcher"/> captured
/// at start-up runs <see cref="Pump"/> in the application context; when AutoCAD is quiescent (no command in progress, no
/// modal dialog) a job that may write (<see cref="Job.MayWrite"/>) runs inside
/// <see cref="DocumentCollection.ExecuteInCommandContextAsync"/>, so that what it commits is one command and therefore one
/// undo entry; a read runs in the application context, where it leaves no undo entry and nothing on the command line.
/// Otherwise the pump retries every 250 ms and <see cref="BusyReason"/> names what holds AutoCAD.
/// Never lets an exception escape towards AutoCAD.
/// </summary>
internal sealed class AcadDispatcher : IJobRunner
{
    private readonly ConcurrentQueue<Job> _jobs = new();
    private readonly FileLog _log;
    private readonly string _alc;
    private Dispatcher? _main;
    private DispatcherTimer? _retry;
    private volatile string? _busy;
    private bool _running;

    public AcadDispatcher(FileLog log)
    {
        _log = log;
        _alc = System.Runtime.Loader.AssemblyLoadContext.GetLoadContext(typeof(AcadDispatcher).Assembly)?.Name ?? "?";
    }

    /// <summary>The document of the job being executed; valid on the main thread, inside a job only.</summary>
    [ThreadStatic]
    private static Document? s_current;

    /// <summary>Whether the job being executed runs in a command context (false without an open drawing).</summary>
    [ThreadStatic]
    private static bool s_inCommand;

    public static Document? Current => s_current;

    public static bool InCommandContext => s_inCommand;

    /// <summary>Called on AutoCAD's main thread (Initialize).</summary>
    public void Start()
    {
        _main = Dispatcher.CurrentDispatcher;
        _retry = new DispatcherTimer(TimeSpan.FromMilliseconds(250), DispatcherPriority.ApplicationIdle, (_, _) => Pump(), _main);
        _retry.Stop();
    }

    public void Stop()
    {
        _retry?.Stop();
        _main = null;
    }

    public void Enqueue(Job job)
    {
        Dispatcher main = _main ?? throw new OperationException(ErrorCodes.ListenerDead, "dispatcher not started");
        _jobs.Enqueue(job);
        main.BeginInvoke(DispatcherPriority.ApplicationIdle, new Action(Pump));
    }

    public string? BusyReason() => _busy;

    private void Pump()
    {
        if (_running)
        {
            return;   // a nested message loop inside a job (a modal dialog of AutoCAD): never start a second job
        }
        try
        {
            if (_jobs.IsEmpty)
            {
                _retry?.Stop();
                _busy = null;
                return;
            }
            string? busy = Busy();
            if (busy is not null)
            {
                _busy = busy;
                _retry?.Start();
                return;
            }
            _busy = null;
            _retry?.Stop();
            if (!_jobs.TryDequeue(out Job? job))
            {
                return;
            }
            DocumentCollection docs = AcApp.DocumentManager;
            Document? active = docs.MdiActiveDocument;
            if (active is null || !job.MayWrite)
            {
                // ADR-039: a job in the command context is an EXECUTEFUNCTION command with its own undo entry; reads stay out.
                RunGuarded(job, active, inCommand: false);
            }
            else
            {
                _running = true;
                _ = RunInCommandContext(docs, job);
                return;
            }
            if (!_jobs.IsEmpty)
            {
                _main?.BeginInvoke(DispatcherPriority.ApplicationIdle, new Action(Pump));
            }
        }
        catch (Exception ex)
        {
            _running = false;
            _log.Write("dispatcher: unexpected: " + ex);
        }
    }

    /// <summary>
    /// Runs <paramref name="job"/> as a command (ADR-039 §1). The awaited result completes on the main thread once the command
    /// context has ended; a refusal by AutoCAD fails the job instead of leaving the client waiting.
    /// </summary>
    private async Task RunInCommandContext(DocumentCollection docs, Job job)
    {
        try
        {
            await docs.ExecuteInCommandContextAsync(_ =>
            {
                RunGuarded(job, docs.MdiActiveDocument, inCommand: true);
                return Task.CompletedTask;
            }, null);
        }
        catch (Exception ex)
        {
            _log.Write("command context failed: " + ex);
            var error = new ErrorInfo(ErrorCodes.Internal, ex.GetType().Name, "AutoCAD refused the command context: " + ex.Message);
            if (job.State == JobState.Queued)
            {
                JobTable.TryCancelBeforeStart(job, error);
            }
            else if (job.State == JobState.Running)
            {
                JobTable.MarkDone(job, null, error);
            }
        }
        finally
        {
            _running = false;
            _main?.BeginInvoke(DispatcherPriority.ApplicationIdle, new Action(Pump));
        }
    }

    /// <summary>What prevents a job from starting now, or null when AutoCAD is quiescent.</summary>
    private static string? Busy()
    {
        if (AcApp.IsQuiescent)
        {
            return null;
        }
        string? command = AcApp.DocumentManager.MdiActiveDocument?.CommandInProgress;
        return string.IsNullOrEmpty(command)
            ? "AutoCAD is not idle (a dialog box or an operation is in progress)"
            : "command " + command + " in progress in AutoCAD";
    }

    private void RunGuarded(Job job, Document? doc, bool inCommand)
    {
        if (!JobTable.MarkStarted(job))
        {
            _log.Write("skip op=" + job.Op + " job=" + job.Id + " (cancelled before it started: " + (job.Error?.Code ?? "?") + ")");
            return;
        }
        _log.Write("execute op=" + job.Op + " job=" + job.Id + " alc=" + _alc + " command_context=" + inCommand
            + " thread=" + Environment.CurrentManagedThreadId.ToString(CultureInfo.InvariantCulture));
        try
        {
            s_current = doc;
            s_inCommand = inCommand;
            var progress = new Progress<(int Percent, string Message)>(job.Report);
            JsonNode? result = job.Work(progress, job.Token);
            JobTable.MarkDone(job, result, null);
        }
        catch (OperationException ex)
        {
            JobTable.MarkDone(job, null, new ErrorInfo(ex.Code, null, ex.Message), ex.Refused, ex.Details);
        }
        catch (Exception ex)
        {
            _log.Write("job " + job.Id + " (" + job.Op + ") failed: " + ex);
            JobTable.MarkDone(job, null, new ErrorInfo(ErrorCodes.Internal, ex.GetType().Name, ex.Message, ex.ToString()));
        }
        finally
        {
            s_current = null;
            s_inCommand = false;
        }
    }
}
