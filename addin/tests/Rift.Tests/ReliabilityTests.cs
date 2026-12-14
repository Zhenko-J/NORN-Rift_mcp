// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.Pipes;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json.Nodes;
using System.Threading;

using Xunit;

using Rift.Core.Jobs;
using Rift.Core.Json;
using Rift.Core.Logging;
using Rift.Core.Protocol;
using Rift.Core.Protocol.Ops;
using Rift.Core.Security;
using Rift.Core.Transport;
using Rift.Scripting;
using Rift.Scripting.CSharp;
using Rift.Scripting.Python;

namespace Rift.Tests;

/// <summary>
/// M8, domain reliability: jobs listed while they run, quiet polls, a stalled pipe client dropped, secret rotation bounded in
/// frequency, and regular expressions that cannot outlive the run's timeout (Python <c>re</c>, the façade <c>Regex</c>, C#).
/// </summary>
public sealed class ReliabilityTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "rift-tests", Guid.NewGuid().ToString("N"));
    private readonly IronPythonEngine _engine = new(Array.Empty<System.Reflection.Assembly>(), Path.Combine(AppContext.BaseDirectory, "lib"));

    public ReliabilityTests()
    {
        Directory.CreateDirectory(_dir);
    }

    public void Dispose()
    {
        _engine.Dispose();
        try
        {
            Directory.Delete(_dir, recursive: true);
        }
        catch (IOException)
        {
        }
    }

    // ── regular expressions ───────────────────────────────────────────────────────────────────

    private const string Catastrophic = "^(a+)+$";
    private const string Victim = "'a' * 40 + '!'";

    private RunResult RunPython(string code, double seconds, ScriptTrust trust = ScriptTrust.Agent) => RunPython(code, seconds, trust, CancellationToken.None);

    private RunResult RunPython(string code, double seconds, ScriptTrust trust, CancellationToken cancellation)
    {
        CompileResult c = _engine.Compile(code, "<test>", trust);
        Assert.True(c.Ok, c.Message);
        var context = new ScriptContext(new object(), new object(), null, null, new JsonObject(), (_, _) => { }, TextWriter.Null, TextWriter.Null)
        {
            Extras = new Dictionary<string, object?> { ["System"] = new ScriptNamespace("System") },
        };
        return _engine.Run(c.Script!, context, TimeSpan.FromSeconds(seconds), cancellation);
    }

    [Fact]
    public void The_regex_guard_can_arm_this_IronPython()
    {
        // If IronPython renames the fields of its Pattern, re patterns would match without a timeout: fail here first.
        Assert.True(RegexGuard.CanArm);
    }

    [Theory]
    [InlineData("import re\nresult = re.match(r'" + Catastrophic + "', " + Victim + ")\n")]
    [InlineData("import re\nresult = re.compile(r'" + Catastrophic + "').search(" + Victim + ")\n")]
    [InlineData("import re\nresult = re.fullmatch(r'(a+)+', " + Victim + ")\n")]
    [InlineData("import re\np = re.compile(r'(a+)+')\nresult = p.fullmatch(" + Victim + ")\n")]
    [InlineData("from re import sub\nresult = sub(r'(a+)+$', 'x', " + Victim + ")\n")]
    [InlineData("import json\nresult = json.decoder.re.match(r'" + Catastrophic + "', " + Victim + ")\n")]
    [InlineData("from System.Text.RegularExpressions import Regex\nresult = Regex.IsMatch(" + Victim + ", r'" + Catastrophic + "')\n")]
    [InlineData("from System.Text.RegularExpressions import Regex\nresult = Regex(r'" + Catastrophic + "').Match(" + Victim + ").Success\n")]
    [InlineData("from System.Text.RegularExpressions import Regex, RegexOptions\n"
        + "result = Regex(r'" + Catastrophic + "', RegexOptions.IgnoreCase, Regex.InfiniteMatchTimeout).IsMatch(" + Victim + ")\n")]
    [InlineData("result = System.Text.RegularExpressions.Regex.Replace(" + Victim + ", r'" + Catastrophic + "', 'x')\n")]
    public void A_catastrophic_pattern_ends_with_a_clear_error_within_the_run_timeout(string code)
    {
        var sw = Stopwatch.StartNew();
        RunResult r = RunPython(code, 2);
        sw.Stop();
        Assert.NotNull(r.Error);
        Assert.Equal("RegexMatchTimeout", r.Error!.Type);
        Assert.Contains("regular expression ran longer than 2 s", r.Error.Message, StringComparison.Ordinal);
        Assert.True(sw.Elapsed < TimeSpan.FromSeconds(8), sw.Elapsed.ToString());
    }

    [Fact]
    public void A_shipped_script_gets_timed_patterns_too()
    {
        RunResult r = RunPython("import re\nresult = re.match(r'" + Catastrophic + "', " + Victim + ")\n", 1, ScriptTrust.Shipped);
        Assert.Equal("RegexMatchTimeout", r.Error!.Type);
    }

    [Fact]
    public void The_match_timeout_is_capped_at_five_seconds_for_a_long_run()
    {
        var sw = Stopwatch.StartNew();
        RunResult r = RunPython("import re\nresult = re.match(r'" + Catastrophic + "', " + Victim + ")\n", 120);
        Assert.Equal("RegexMatchTimeout", r.Error!.Type);
        Assert.Contains("longer than 5 s", r.Error.Message, StringComparison.Ordinal);
        Assert.True(sw.Elapsed < TimeSpan.FromSeconds(15), sw.Elapsed.ToString());
    }

    [Fact]
    public void Ordinary_patterns_keep_working_in_both_paths()
    {
        RunResult r = RunPython("""
            import re
            from System.Text.RegularExpressions import Regex, RegexOptions
            p = re.compile(r'(\d+)-(\w+)')
            m = p.match('12-ab')
            result = {
                're': [m.group(1), m.group(2), re.sub('a+', 'b', 'caat'), re.split(r'\s+', 'a b  c'), re.findall(r'\d', 'a1b2'),
                       bool(re.fullmatch(r'a\d', 'a1')), [x.group(0) for x in re.finditer(r'\d', '1x2')], re.subn('a', 'b', 'aa')[1],
                       re.escape('a.b'), bool(re.search('B', 'abc', re.I))],
                'net': [Regex.IsMatch('abc', 'b'), Regex.Replace('caat', 'a+', 'b'), Regex('a+').Matches('aa a').Count,
                        Regex.Match('x42', r'\d+').Value, list(Regex.Split('a,b', ',')),
                        Regex.Replace('ab', '[ab]', lambda m: m.Value.upper()), Regex('a', RegexOptions.IgnoreCase).IsMatch('A')],
            }
            """, 30);
        Assert.Null(r.Error);
        Assert.Equal("""["12","ab","cbt",["a","b","c"],["1","2"],true,["1","2"],2,"a\\.b",true]""",
            r.Value!["re"]!.ToJsonString());
        Assert.Equal("""[true,"cbt",2,"42",["a","b"],"AB",true]""", r.Value["net"]!.ToJsonString());
    }

    [Fact]
    public void A_script_gets_one_timed_re_module_wherever_it_looks()
    {
        RunResult r = RunPython("import re, json, string\nresult = [json.decoder.re is re, string.re is re if hasattr(string, 're') else True]\n", 10);
        Assert.Null(r.Error);
        Assert.Equal("[true,true]", r.Value!.ToJsonString());
    }

    // ── Loki (ADR-052): the match timeout holds in an unrestricted script too ────────────────────

    /// <summary>The same victim: without the guard (Loki before ADR-052) such a run never ends, as in the T6 recette.</summary>
    private const string LokiVictim = Victim;

    [Theory]
    [InlineData("import re\nresult = re.match(r'" + Catastrophic + "', " + LokiVictim + ")\n")]
    [InlineData("import re\nresult = re.compile(r'" + Catastrophic + "').search(" + LokiVictim + ")\n")]
    [InlineData("from re import fullmatch\nresult = fullmatch(r'(a+)+', " + LokiVictim + ")\n")]
    [InlineData("from System.Text.RegularExpressions import Regex\nresult = Regex.IsMatch(" + LokiVictim + ", r'" + Catastrophic + "')\n")]
    [InlineData("from System.Text.RegularExpressions import Regex\nresult = Regex(r'" + Catastrophic + "').Match(" + LokiVictim + ").Success\n")]
    [InlineData("import System\nresult = System.Text.RegularExpressions.Regex.IsMatch(" + LokiVictim + ", r'" + Catastrophic + "')\n")]
    [InlineData("import System.Text.RegularExpressions as rx\nresult = rx.Regex.IsMatch(" + LokiVictim + ", r'" + Catastrophic + "')\n")]
    [InlineData("from System.Text import RegularExpressions\nresult = RegularExpressions.Regex.IsMatch(" + LokiVictim + ", r'" + Catastrophic + "')\n")]
    [InlineData("result = System.Text.RegularExpressions.Regex.Replace(" + LokiVictim + ", r'" + Catastrophic + "', 'x')\n")]
    public void A_catastrophic_pattern_in_Loki_ends_with_the_same_error(string code)
    {
        var sw = Stopwatch.StartNew();
        RunResult r = RunPython(code, 1, ScriptTrust.Unrestricted);
        sw.Stop();
        Assert.NotNull(r.Error);
        Assert.Equal("RegexMatchTimeout", r.Error!.Type);
        Assert.Contains("regular expression ran longer than 1 s", r.Error.Message, StringComparison.Ordinal);
        Assert.True(sw.Elapsed < TimeSpan.FromSeconds(8), sw.Elapsed.ToString());
    }

    [Fact]
    public void Loki_keeps_its_real_modules_and_its_System()
    {
        RunResult r = RunPython("""
            import clr
            import System
            from System.Diagnostics import Stopwatch
            from System.Text.RegularExpressions import *
            import re
            result = [
                System.IO.Path.GetFileName('a/b.txt'),
                Stopwatch.StartNew().IsRunning,
                Regex.IsMatch('abc', 'b'),
                RegexOptions.IgnoreCase == System.Text.RegularExpressions.RegexOptions.IgnoreCase,
                Regex.Match('x42', r'\d+').Value,
                re.sub('a+', 'b', 'caat'),
            ]
            """, 30, ScriptTrust.Unrestricted);
        Assert.Null(r.Error);
        Assert.Equal("""["b.txt",true,true,true,"42","cbt"]""", r.Value!.ToJsonString());
    }

    [Theory]
    [InlineData("return Regex.IsMatch(\"aaa\", \"a+\");")]
    [InlineData("return new Regex(\"a+\").IsMatch(\"aaa\");")]
    [InlineData("return new Regex(\"a+\", RegexOptions.None, Regex.InfiniteMatchTimeout).IsMatch(\"aaa\");")]
    public void A_csharp_regex_without_a_match_timeout_is_refused_in_Loki_too(string source)
    {
        CompileResult c = s_csharp.Value.Compile(Qualified(source), "<agent-script>", ScriptTrust.Unrestricted);
        Assert.False(c.Ok);
        Assert.Contains("needs a match timeout", c.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void A_csharp_regex_with_a_timeout_and_the_rest_of_Loki_still_compile()
    {
        CompileResult c = s_csharp.Value.Compile(Qualified("""
            var sw = System.Diagnostics.Stopwatch.StartNew();
            return new Regex("a+", RegexOptions.None, TimeSpan.FromSeconds(1)).IsMatch("aaa") && sw.IsRunning;
            """), "<agent-script>", ScriptTrust.Unrestricted);
        Assert.True(c.Ok, c.Message);
    }

    [Fact]
    public void Time_sleep_is_cut_by_the_cooperative_timeout()
    {
        var sw = Stopwatch.StartNew();
        RunResult r = RunPython("import time\ntime.sleep(60)\nresult = 1\n", 1);
        Assert.True(r.TimedOut);
        Assert.True(sw.Elapsed < TimeSpan.FromSeconds(6), sw.Elapsed.ToString());
        RunResult ok = RunPython("import time\nt = time.monotonic()\ntime.sleep(0.2)\nresult = time.monotonic() - t\n", 10);
        Assert.Null(ok.Error);
        Assert.True(ok.Value!.GetValue<double>() >= 0.19);
    }

    // ── Loki (ADR-053): time.sleep is sliced in an unrestricted script too ────────────────────────

    [Theory]
    [InlineData("import time\ntime.sleep(8)\nresult = 1\n")]
    [InlineData("from time import sleep\nsleep(8)\nresult = 1\n")]
    [InlineData("import time as t\nt.sleep(8)\nresult = 1\n")]
    public void Time_sleep_in_Loki_is_cut_by_the_run_timeout(string code)
    {
        // T6 recette T-4: in Loki the real time.sleep(600) held Revit's API thread past timeout_s 3.
        var sw = Stopwatch.StartNew();
        RunResult r = RunPython(code, 1, ScriptTrust.Unrestricted);
        Assert.True(r.TimedOut, r.Error?.Message);
        Assert.True(sw.Elapsed < TimeSpan.FromSeconds(6), sw.Elapsed.ToString());
    }

    [Fact]
    public void Time_sleep_in_Loki_is_cut_by_cancel_job()
    {
        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(1));
        var sw = Stopwatch.StartNew();
        RunResult r = RunPython("import time\ntime.sleep(8)\nresult = 1\n", 120, ScriptTrust.Unrestricted, cts.Token);
        Assert.True(r.TimedOut, r.Error?.Message);
        Assert.True(sw.Elapsed < TimeSpan.FromSeconds(6), sw.Elapsed.ToString());
    }

    [Fact]
    public void Time_in_Loki_keeps_its_other_functions_and_a_short_sleep_still_sleeps()
    {
        RunResult r = RunPython("""
            import time
            t = time.monotonic()
            time.sleep(0.2)
            result = [time.monotonic() - t >= 0.19, time.time() > 0, time.strftime('%Y') >= '2025', callable(time.perf_counter)]
            """, 10, ScriptTrust.Unrestricted);
        Assert.Null(r.Error);
        Assert.Equal("[true,true,true,true]", r.Value!.ToJsonString());
    }

    // ── C# scripts ──────────────────────────────────────────────────────────────────────────

    private static readonly Lazy<CSharpEngine> s_csharp = new(() => new CSharpEngine(CSharpHostShape.Plain));

    /// <summary>A C# script cannot add <c>using</c> lines: the tests write <c>Regex</c> and <c>RegexOptions</c> in full.</summary>
    private static string Qualified(string source) => source.Replace("Regex", "System.Text.RegularExpressions.Regex", StringComparison.Ordinal);

    [Theory]
    [InlineData("return Regex.IsMatch(\"aaa\", \"a+\");")]
    [InlineData("return new Regex(\"a+\").IsMatch(\"aaa\");")]
    [InlineData("return new Regex(\"a+\", RegexOptions.None).IsMatch(\"aaa\");")]
    [InlineData("return Regex.Replace(\"aaa\", \"a\", \"b\");")]
    [InlineData("return new Regex(\"a+\", RegexOptions.None, Regex.InfiniteMatchTimeout).IsMatch(\"aaa\");")]
    public void A_csharp_regex_without_a_match_timeout_is_refused(string source)
    {
        CompileResult c = s_csharp.Value.Compile(Qualified(source), "<agent-script>");
        Assert.False(c.Ok);
        Assert.Contains("needs a match timeout", c.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void A_csharp_regex_with_a_timeout_runs_and_a_catastrophic_one_stops()
    {
        CompileResult ok = s_csharp.Value.Compile(Qualified("""
            var re = new Regex("a+", RegexOptions.None, TimeSpan.FromSeconds(1));
            return new { n = re.Matches("aa a").Count, s = Regex.Replace("caat", "a+", "b", RegexOptions.None, TimeSpan.FromSeconds(1)), e = Regex.Escape("a.b") };
            """), "<agent-script>");
        Assert.True(ok.Ok, ok.Message);
        var context = new ScriptContext(new object(), new object(), null, new object(), new JsonObject(), (_, _) => { }, new StringWriter(), new StringWriter());
        RunResult r = s_csharp.Value.Run(ok.Script!, context, TimeSpan.FromSeconds(10), CancellationToken.None);
        Assert.Null(r.Error);
        Assert.Equal(2, r.Value!["n"]!.GetValue<long>());

        CompileResult slow = s_csharp.Value.Compile(Qualified(
            "return new Regex(\"" + Catastrophic + "\", RegexOptions.None, TimeSpan.FromSeconds(1)).IsMatch(new string('a', 40) + \"!\");"), "<agent-script>");
        Assert.True(slow.Ok, slow.Message);
        var sw = Stopwatch.StartNew();
        RunResult stopped = s_csharp.Value.Run(slow.Script!, context, TimeSpan.FromSeconds(10), CancellationToken.None);
        Assert.NotNull(stopped.Error);
        Assert.True(sw.Elapsed < TimeSpan.FromSeconds(6), sw.Elapsed.ToString());
    }

    // ── jobs ────────────────────────────────────────────────────────────────────────────────

    /// <summary>Starts every job and never finishes it, like a long script on Revit's API thread.</summary>
    private sealed class StartingRunner : IJobRunner
    {
        public Job? Last { get; private set; }

        public void Enqueue(Job job)
        {
            Last = job;
            JobTable.MarkStarted(job);
        }

        public string? BusyReason() => null;
    }

    private sealed class SlowHandler : IOperationHandler
    {
        public string Op => "run";

        public bool NeedsApiThread => true;

        public JsonNode? Execute(RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation) => null;
    }

    private static byte[] Body(string json) => Encoding.UTF8.GetBytes(json);

    [Fact]
    public void A_running_job_is_listed_with_its_tool_and_can_be_cancelled_by_its_id()
    {
        var jobs = new JobTable(TimeSpan.FromMinutes(1));
        var runner = new StartingRunner();
        var router = new RequestRouter(new IOperationHandler[] { new JobOp(jobs), new SlowHandler() }, jobs, runner,
            () => new TargetInfo(1, 1, null), FileLog.Null, TimeSpan.FromSeconds(1));
        var completed = new List<string>();
        router.Completed += (label, status, _, _) => completed.Add(label + ":" + status);

        ResponseEnvelope accepted = router.Handle(Body("{\"v\":\"2.0\",\"id\":\"a\",\"op\":\"run\",\"timeout_s\":1,\"client\":{\"tool\":\"create_wall\"}}"),
            CancellationToken.None);
        Assert.Equal(ResponseEnvelope.Accepted, accepted.Status);
        string id = accepted.Result!["job_id"]!.GetValue<string>();

        ResponseEnvelope listed = router.Handle(Body("{\"v\":\"2.0\",\"id\":\"l\",\"op\":\"job\",\"args\":{\"list\":true}}"), CancellationToken.None);
        JsonArray rows = listed.Result!["jobs"]!.AsArray();
        Assert.Single(rows);
        Assert.Equal(id, rows[0]!["job_id"]!.GetValue<string>());
        Assert.Equal("create_wall", rows[0]!["tool"]!.GetValue<string>());
        Assert.Equal("running", rows[0]!["state"]!.GetValue<string>());
        Assert.True(rows[0]!["age_s"]!.GetValue<double>() >= 0);

        // A poll that finds the job still running is quiet on the activity card.
        ResponseEnvelope poll = router.Handle(Body("{\"v\":\"2.0\",\"id\":\"p\",\"op\":\"job\",\"args\":{\"job_id\":\"" + id + "\"}}"), CancellationToken.None);
        Assert.Equal("running", poll.Result!["state"]!.GetValue<string>());

        ResponseEnvelope cancel = router.Handle(Body("{\"v\":\"2.0\",\"id\":\"c\",\"op\":\"job\",\"args\":{\"job_id\":\"" + id + "\",\"cancel\":true}}"),
            CancellationToken.None);
        Assert.Equal("requested", cancel.Result!["cancel"]!.GetValue<string>());
        Assert.True(runner.Last!.Token.IsCancellationRequested);
        Assert.Equal(new[] { "create_wall:accepted", "job:ok" }, completed.ToArray());

        JobTable.MarkDone(runner.Last, null, new ErrorInfo(ErrorCodes.Cancelled, null, "cancelled"));
        Assert.Empty(router.Handle(Body("{\"v\":\"2.0\",\"id\":\"l2\",\"op\":\"job\",\"args\":{\"list\":true}}"), CancellationToken.None)
            .Result!["jobs"]!.AsArray());
        Assert.Single(jobs.List(includeFinished: true));
    }

    // ── secret rotation ─────────────────────────────────────────────────────────────────────

    [Fact]
    public void Failures_rotate_the_secret_at_most_once_per_interval()
    {
        DateTimeOffset now = new(2026, 11, 12, 9, 0, 0, TimeSpan.Zero);
        var secrets = new SecretStore(Path.Combine(_dir, "revit-1.key"), FileLog.Null);
        var auth = new RequestAuthenticator(secrets, new NonceCache(TimeSpan.FromMinutes(5), () => now), () => now, 10, TimeSpan.FromMinutes(5));
        AuthResult Garbage()
        {
            byte[] body = Encoding.UTF8.GetBytes("{}");
            string nonce = HmacSigner.NewNonceHex();
            long ts = now.ToUnixTimeSeconds();
            return auth.Verify(FrameHeader.Request(ts, nonce, HmacSigner.ComputeMac(new byte[32], ts, nonce, HmacSigner.Sha256Hex(body)), body.Length), body);
        }

        for (int i = 0; i < 10; i++)
        {
            Assert.Equal(AuthResult.BadMac, Garbage());
        }
        Assert.Equal(2, secrets.Generation);

        // A flood right after: refused every time, but no second rotation inside the interval.
        for (int i = 0; i < 100; i++)
        {
            Assert.Equal(AuthResult.BadMac, Garbage());
        }
        Assert.Equal(2, secrets.Generation);
        Assert.True(auth.RotationsHeldBack >= 1);

        // The real client still gets through with the current secret.
        byte[] good = Encoding.UTF8.GetBytes("{}");
        string n = HmacSigner.NewNonceHex();
        long t = now.ToUnixTimeSeconds();
        Assert.Equal(AuthResult.Ok, auth.Verify(FrameHeader.Request(t, n, HmacSigner.ComputeMac(secrets.Current, t, n, HmacSigner.Sha256Hex(good)), good.Length), good));

        // Past the interval, the next run of failures rotates again.
        now = now.AddMinutes(6);
        for (int i = 0; i < 10; i++)
        {
            Garbage();
        }
        Assert.Equal(3, secrets.Generation);
        Assert.Equal(2, auth.Rotations);
    }

    // ── a stalled pipe client ───────────────────────────────────────────────────────────────

    private sealed class SizedHandler : IRequestHandler
    {
        public int Bytes { get; set; } = 16;

        public ResponseEnvelope Handle(ReadOnlySpan<byte> body, CancellationToken cancellation)
        {
            JsonNode? node = JsonCodec.TryParseNode(body);
            return new ResponseEnvelope(ProtocolVersion.Current, node?["id"]?.GetValue<string>(), ResponseEnvelope.Ok, null,
                new JsonObject { ["pad"] = new string('x', Bytes) }, null, 1);
        }
    }

    private static byte[] Signed(byte[] secret, string id)
    {
        byte[] body = Encoding.UTF8.GetBytes("{\"v\":\"2.0\",\"id\":\"" + id + "\",\"op\":\"context\"}");
        long ts = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        string nonce = HmacSigner.NewNonceHex();
        string mac = HmacSigner.ComputeMac(secret, ts, nonce, HmacSigner.Sha256Hex(body));
        byte[] head = Encoding.ASCII.GetBytes(FrameHeader.Request(ts, nonce, mac, body.Length).Serialize());
        var frame = new byte[head.Length + body.Length];
        Buffer.BlockCopy(head, 0, frame, 0, head.Length);
        Buffer.BlockCopy(body, 0, frame, head.Length, body.Length);
        return frame;
    }

    private static string Exchange(string name, byte[] frame)
    {
        using var client = new NamedPipeClientStream(".", name, PipeDirection.InOut);
        client.Connect(15000);
        client.Write(frame, 0, frame.Length);
        client.Flush();
        var line = new StringBuilder();
        int b;
        while ((b = client.ReadByte()) >= 0 && b != '\n')
        {
            line.Append((char)b);
        }
        string header = line.ToString();
        int len = int.Parse(header[(header.LastIndexOf("len=", StringComparison.Ordinal) + 4)..], CultureInfo.InvariantCulture);
        var body = new byte[len];
        int off = 0;
        while (off < len)
        {
            int r = client.Read(body, off, len - off);
            Assert.True(r > 0, "short read");
            off += r;
        }
        return Encoding.UTF8.GetString(body);
    }

    private (PipeListener Listener, SecretStore Secrets, SizedHandler Handler) Listener()
    {
        var secrets = new SecretStore(Path.Combine(_dir, "pipe.key"), FileLog.Null);
        var auth = new RequestAuthenticator(secrets, new NonceCache(TimeSpan.FromMinutes(5)));
        var handler = new SizedHandler();
        string name = "rift-test-" + Convert.ToHexString(RandomNumberGenerator.GetBytes(4)).ToLowerInvariant();
        var listener = new PipeListener(name, auth, handler, FileLog.Null, TimeSpan.FromMilliseconds(300), TimeSpan.FromMilliseconds(500));
        listener.Start();
        return (listener, secrets, handler);
    }

    [Fact]
    public void A_client_that_connects_and_sends_nothing_is_dropped_and_the_next_one_is_served()
    {
        (PipeListener listener, SecretStore secrets, _) = Listener();
        using (listener)
        {
            using var stalled = new NamedPipeClientStream(".", listener.PipeName, PipeDirection.InOut);
            stalled.Connect(2000);
            stalled.Write(Encoding.ASCII.GetBytes("RIFT/1 ts="), 0, 10);   // half a header, then nothing
            var sw = Stopwatch.StartNew();
            string answer = Exchange(listener.PipeName, Signed(secrets.Current, "next"));
            Assert.Contains("\"status\":\"ok\"", answer, StringComparison.Ordinal);
            // Far under the 30 s a listener waits by default: the bound proves the drop, not a speed.
            Assert.True(sw.Elapsed < TimeSpan.FromSeconds(15), sw.Elapsed.ToString());
            Assert.Equal(1, listener.Stalled);
        }
    }

    [Fact]
    public void A_client_that_never_reads_its_response_is_dropped_and_the_next_one_is_served()
    {
        (PipeListener listener, SecretStore secrets, SizedHandler handler) = Listener();
        using (listener)
        {
            handler.Bytes = 400_000;   // far more than the pipe's 64 KiB buffer: the write blocks
            using var stalled = new NamedPipeClientStream(".", listener.PipeName, PipeDirection.InOut);
            stalled.Connect(2000);
            byte[] frame = Signed(secrets.Current, "deaf");
            stalled.Write(frame, 0, frame.Length);
            stalled.Flush();
            Thread.Sleep(100);
            handler.Bytes = 16;
            var sw = Stopwatch.StartNew();
            string answer = Exchange(listener.PipeName, Signed(secrets.Current, "next"));
            Assert.Contains("\"status\":\"ok\"", answer, StringComparison.Ordinal);
            Assert.True(sw.Elapsed < TimeSpan.FromSeconds(15), sw.Elapsed.ToString());
            Assert.True(listener.Stalled >= 1);
        }
    }
}
