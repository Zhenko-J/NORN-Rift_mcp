// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json.Nodes;
using System.Threading;

using Xunit;

using Rift.Scripting;
using Rift.Scripting.Python;
using Rift.Scripting.Runs;
using Rift.Scripting.Tools;

namespace Rift.Tests;

/// <summary>ADR-036: the script policy of assistant scripts (F-R2: façade System, no open, module copies; F-R1: deferred code).</summary>
public sealed class ScriptPolicyTests : IDisposable
{
    private readonly IronPythonEngine _engine = new(Array.Empty<System.Reflection.Assembly>(), Path.Combine(AppContext.BaseDirectory, "lib"));

    public void Dispose() => _engine.Dispose();

    private ScriptContext Context(IReadOnlyDictionary<string, object?>? extras = null) =>
        new(new FakeApp(), new object(), null, null, new JsonObject(), (_, _) => { }, TextWriter.Null, TextWriter.Null)
        {
            Extras = extras ?? new Dictionary<string, object?> { ["System"] = new ScriptNamespace("System") },
        };

    private RunResult Run(string code, ScriptTrust trust = ScriptTrust.Agent, IReadOnlyDictionary<string, object?>? extras = null)
    {
        CompileResult c = _engine.Compile(code, "<test>", trust);
        Assert.True(c.Ok, c.Message);
        return _engine.Run(c.Script!, Context(extras), TimeSpan.FromSeconds(30), CancellationToken.None);
    }

    private CompileResult Refused(string code)
    {
        CompileResult c = _engine.Compile(code, "<test>");
        Assert.False(c.Ok);
        Assert.Equal("PolicyError", c.ErrorType);
        Assert.Null(c.Script);
        return c;
    }

    // ── F-R1: deferred code ─────────────────────────────────────────────────────────────────

    [Theory]
    [InlineData("def f(s, e):\n    pass\nuiapp.Idling += f\n", "Idling")]
    [InlineData("h = uiapp.DocumentChanged\n", "DocumentChanged")]
    [InlineData("uiapp.PostCommand(None)\n", "PostCommand")]
    [InlineData("app.OpenDocumentFile('C:/x.rvt')\n", "OpenDocumentFile")]
    [InlineData("from Autodesk.Revit.UI import ExternalEvent\n", "ExternalEvent")]
    [InlineData("from Autodesk.Revit.DB import UpdaterRegistry\n", "UpdaterRegistry")]
    [InlineData("x = getattr(uiapp, 'Idling')\n", "Idling")]
    public void Deferred_code_is_refused_before_compilation(string code, string what)
    {
        CompileResult c = Refused(code);
        Assert.Contains(what, c.Message, StringComparison.Ordinal);
        Assert.Contains("RIFT Python scripts", c.Message, StringComparison.Ordinal);
    }

    // ── ADR-041 §5: document authoring in a modify run ────────────────────────────────────────

    [Theory]
    [InlineData("fdoc = app.NewFamilyDocument('C:/t.rft')\n")]
    [InlineData("fdoc = doc.EditFamily(fam)\n")]
    [InlineData("other = app.OpenDocumentFile('C:/x.rvt')\n")]
    public void Creating_or_opening_a_document_is_refused_in_a_query_and_allowed_in_a_modify_run(string code)
    {
        CompileResult query = _engine.Compile(code, "<test>", ScriptTrust.Agent, RunPurpose.Query);
        Assert.False(query.Ok);
        Assert.Equal("PolicyError", query.ErrorType);
        Assert.Contains("run_modify", query.Message, StringComparison.Ordinal);
        CompileResult modify = _engine.Compile(code, "<test>", ScriptTrust.Agent, RunPurpose.Modify);
        Assert.True(modify.Ok, modify.Message);
        Assert.Equal(RunPurpose.Modify, modify.Script!.Purpose);
    }

    [Theory]
    [InlineData("uiapp.OpenAndActivateDocument('C:/x.rvt')\n", "OpenAndActivateDocument")]
    [InlineData("uiapp.PostCommand(None)\n", "PostCommand")]
    [InlineData("def f(s, e):\n    pass\nuiapp.Idling += f\n", "Idling")]
    public void A_modify_run_still_refuses_activation_posted_commands_and_events(string code, string what)
    {
        CompileResult c = _engine.Compile(code, "<test>", ScriptTrust.Agent, RunPurpose.Modify);
        Assert.False(c.Ok);
        Assert.Contains(what, c.Message, StringComparison.Ordinal);
    }

    // ── ADR-042 §7: members whose effect Revit's undo does not restore ────────────────────────────

    [Theory]
    [InlineData("doc.PublishCoordinates(x)\n", "PublishCoordinates")]
    [InlineData("link_type.Reload()\n", "Reload")]
    [InlineData("link_type.Unload(None)\n", "Unload")]
    [InlineData("WorksharingUtils.RelinquishOwnership(doc, a, b)\n", "RelinquishOwnership")]
    public void Members_outside_undo_are_refused_to_assistant_scripts_even_in_a_modify_run(string code, string what)
    {
        CompileResult c = _engine.Compile(code, "<test>", ScriptTrust.Agent, RunPurpose.Modify);
        Assert.False(c.Ok);
        Assert.Equal("PolicyError", c.ErrorType);
        Assert.Contains(what, c.Message, StringComparison.Ordinal);
        Assert.Contains("ADR-042", ScriptPolicy.Reason(what, ScriptPolicy.Default), StringComparison.Ordinal);
    }

    [Fact]
    public void A_document_member_built_at_run_time_follows_the_purpose()
    {
        CompileResult modify = _engine.Compile("name = 'NewFamily' + 'Document'\nresult = hasattr(app, name)\n", "<test>", ScriptTrust.Agent, RunPurpose.Modify);
        Assert.True(modify.Ok, modify.Message);
        RunResult r = _engine.Run(modify.Script!, Context(), TimeSpan.FromSeconds(30), CancellationToken.None);
        Assert.Null(r.Error);
        RunResult q = Run("name = 'NewFamily' + 'Document'\nresult = getattr(app, name)\n");
        Assert.NotNull(q.Error);
    }

    [Fact]
    public void Rift_family_is_importable_by_assistant_scripts_and_knows_the_run()
    {
        string lib = string.Join("\\", "C:", "lib");
        _engine.SetModuleVariable("rift_family", "_ctx", new FamilyRunContext(true, WritePermits.Of(lib + "\\Table.rfa"), _ => true, _ => Array.Empty<string>()));
        RunResult r = Run("import rift_family as F\nresult = [F.may_write(r'" + lib + "\\table.RFA'), F.may_write(r'" + lib + "\\Other.rfa'), F.file_exists('x'), round(F.mm(1), 1)]\n");
        Assert.Null(r.Error);
        Assert.Equal("[[true,true],[false,true],true,304.8]", r.Value!.ToJsonString());
    }

    [Fact]
    public void An_event_name_built_at_run_time_is_refused_by_getattr()
    {
        RunResult r = Run("name = 'Idl' + 'ing'\nresult = getattr(uiapp, name)\n");
        Assert.NotNull(r.Error);
        Assert.Equal("AttributeError", r.Error!.Type);
        Assert.Contains("Revit events", r.Error.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void Event_names_found_by_reflection_are_refused_too()
    {
        using var engine = new IronPythonEngine(Array.Empty<System.Reflection.Assembly>(), Path.Combine(AppContext.BaseDirectory, "lib"),
            ScriptPolicy.WithEvents(new[] { "SomethingNew" }));
        CompileResult c = engine.Compile("x = uiapp.SomethingNew\n", "<test>");
        Assert.False(c.Ok);
        Assert.Contains("SomethingNew", c.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void A_callback_left_behind_is_stopped_after_the_run_and_does_nothing()
    {
        var sink = new List<int>();
        Func<int>? held = null;
        var extras = new Dictionary<string, object?>
        {
            ["System"] = new ScriptNamespace("System"),
            ["sink"] = sink,
            ["keep"] = new Action<Func<int>>(f => held = f),
        };
        RunResult r = Run("def later():\n    sink.Add(1)\n    return 1\nkeep(later)\nresult = 'kept'\n", extras: extras);
        Assert.Null(r.Error);
        Assert.NotNull(held);

        Exception ex = Assert.ThrowsAny<Exception>(() => held!());
        Assert.Contains("after its run had ended", ex.Message, StringComparison.Ordinal);
        Assert.Empty(sink);
        Assert.Equal(1, _engine.DeferredCodeStops);

        // The next run is not affected by the sentinel.
        RunResult next = Run("result = 1 + 1\n");
        Assert.Null(next.Error);
        Assert.Equal(2, next.Value!.GetValue<long>());
    }

    [Fact]
    public void The_sentinel_reports_where_the_deferred_code_was()
    {
        var seen = new List<string>();
        _engine.DeferredCodeStopped += seen.Add;
        Func<int>? held = null;
        var extras = new Dictionary<string, object?> { ["keep"] = new Action<Func<int>>(f => held = f) };
        Run("keep(lambda: 1)\n", extras: extras);
        Assert.ThrowsAny<Exception>(() => held!());
        Assert.Single(seen);
        Assert.Contains("<agent-script>", seen[0], StringComparison.Ordinal);
    }

    // ── F-R2: files, System, builtins, modules ──────────────────────────────────────────────

    [Fact]
    public void Open_is_not_available()
    {
        RunResult r = Run("result = open\n");
        Assert.NotNull(r.Error);
        Assert.Equal("NameError", r.Error!.Type);
    }

    [Theory]
    [InlineData("import System.IO\n")]
    [InlineData("from System.IO import File\n")]
    [InlineData("from System import Environment\n")]
    [InlineData("from System import Type\n")]
    [InlineData("from System import Activator\n")]
    [InlineData("import System.Diagnostics\n")]
    public void System_imports_outside_the_facade_are_refused(string code)
    {
        RunResult r = Run(code);
        Assert.NotNull(r.Error);
        Assert.Equal("ImportError", r.Error!.Type);
        Assert.NotEmpty(r.RefusedImports);
    }

    [Theory]
    [InlineData("result = System.IO\n")]
    [InlineData("result = System.Environment\n")]
    [InlineData("result = System.AppDomain\n")]
    [InlineData("result = System.Threading\n")]
    public void The_system_variable_is_the_facade(string code)
    {
        RunResult r = Run(code);
        Assert.NotNull(r.Error);
        Assert.Equal("AttributeError", r.Error!.Type);
    }

    [Fact]
    public void The_facade_keeps_what_scripts_need()
    {
        RunResult r = Run("""
from System.Collections.Generic import List, HashSet, Dictionary
from System.Text.RegularExpressions import Regex
import System.Linq
l = List[int]()
l.Add(3)
l.Add(4)
h = HashSet[str]()
h.Add('a')
d = Dictionary[str, int]()
d['k'] = 5
result = {
    'max': System.Math.Max(2, 7),
    'list': l.Count,
    'set': h.Count,
    'dict': d['k'],
    'regex': Regex.IsMatch('A-12', r'^A-\d+$'),
    'guid': len(System.Guid.NewGuid().ToString()),
    'year': System.DateTime(2026, 10, 19).Year,
    'sum': System.Linq.Enumerable.Contains[int](l, 4),
}
""");
        Assert.True(r.Error is null, r.Error?.Message);
        JsonObject v = r.Value!.AsObject();
        Assert.Equal(7, v["max"]!.GetValue<long>());
        Assert.Equal(2, v["list"]!.GetValue<long>());
        Assert.Equal(1, v["set"]!.GetValue<long>());
        Assert.Equal(5, v["dict"]!.GetValue<long>());
        Assert.True(v["regex"]!.GetValue<bool>());
        Assert.Equal(36, v["guid"]!.GetValue<long>());
        Assert.Equal(2026, v["year"]!.GetValue<long>());
        Assert.True(v["sum"]!.GetValue<bool>());
    }

    [Fact]
    public void A_script_cannot_change_the_facade_of_the_next_run()
    {
        Assert.Null(Run("System.Math = None\n").Error);
        RunResult r = Run("result = System.Math.Max(1, 2)\n");
        Assert.Null(r.Error);
        Assert.Equal(2, r.Value!.GetValue<long>());
    }

    [Theory]
    [InlineData("result = (1).GetType().Assembly\n", "reflection")]
    [InlineData("result = uiapp.GetType().GetMethods()\n", "reflection")]
    [InlineData("result = (1).__class__.__mro__\n", "interpreter internals")]
    [InlineData("import json\nresult = json.dumps.__globals__\n", "interpreter internals")]
    [InlineData("result = __builtins__\n", "interpreter internals")]
    [InlineData("result = getattr(1, '__subclasses__')\n", "interpreter internals")]
    public void Reflection_and_interpreter_internals_are_refused(string code, string reason)
    {
        CompileResult c = Refused(code);
        Assert.Contains(reason, c.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void A_dunder_name_built_at_run_time_is_refused_by_getattr()
    {
        // R4: a literal '__' is refused before compilation; the run-time guard is reached with a string built without one.
        Refused("name = '__' + 'dict' + '__'\nresult = getattr(1, name)\n");
        RunResult r = Run("name = '_' * 2 + 'dict' + '_' * 2\nresult = getattr(1, name)\n");
        Assert.NotNull(r.Error);
        Assert.Equal("AttributeError", r.Error!.Type);
    }

    [Fact]
    public void Modules_are_copies_of_their_public_names()
    {
        RunResult r = Run("""
import json, codecs, operator
names = vars(json)
result = {
    'dumps': json.dumps({'a': 1}),
    'private': len([k for k in names if k.startswith('_' * 2) and k not in ('__name__', '__doc__', '__all__')]),
    'codecs_open': hasattr(codecs, 'open'),
    'attrgetter': hasattr(operator, 'attrgetter'),
}
""");
        Assert.True(r.Error is null, r.Error?.Message);
        JsonObject v = r.Value!.AsObject();
        Assert.Equal("{\"a\": 1}", v["dumps"]!.GetValue<string>());
        Assert.Equal(0, v["private"]!.GetValue<long>());
        Assert.False(v["codecs_open"]!.GetValue<bool>());
        Assert.False(v["attrgetter"]!.GetValue<bool>());
    }

    [Fact]
    public void Code_built_from_strings_is_checked_by_the_policy()
    {
        // R4: the literal string is refused before compilation; built at run time, exec checks it with the policy.
        Refused("exec('x = (1).__class__.__mro__')\n");
        RunResult r = Run("u = '_' * 2\nexec('x = (1).' + u + 'class' + u + '.' + u + 'mro' + u)\n");
        Assert.NotNull(r.Error);
        Assert.Contains("RIFT Python scripts", r.Error!.Message, StringComparison.Ordinal);
    }

    // ── R4 (field-delivery audit): module copies whose functions keep the real globals ─────────────

    /// <summary>The script never gets what it asked for: refused before compilation, or stopped by an error at run time.</summary>
    private void Blocked(string code)
    {
        CompileResult c = _engine.Compile(code, "<test>");
        if (!c.Ok)
        {
            Assert.Equal("PolicyError", c.ErrorType);
            return;
        }
        RunResult r = _engine.Run(c.Script!, Context(), TimeSpan.FromSeconds(30), CancellationToken.None);
        // A timeout is an error too, but it proves nothing about the policy: say so instead of passing or blaming the policy.
        Assert.False(r.TimedOut, "the run timed out before the policy could be judged (slow machine?): " + r.Error?.Message);
        Assert.True(r.Error is not null, "the script ran and returned " + r.Value?.ToJsonString());
        Assert.Null(r.Value);
    }

    [Fact]
    public void R4_string_formatter_cannot_reach_postcommand()
    {
        Blocked("import string\nf = string.Formatter().get_field('0.PostCommand', [uiapp], {})[0]\nresult = str(f)\n");
    }

    [Fact]
    public void R4_string_formatter_cannot_reach_the_real_builtins()
    {
        Blocked("import string, json\nb = string.Formatter().get_field('0.__globals__[__builtins__]', [json.dumps], {})[0]\nresult = 'open' in b\n");
    }

    [Fact]
    public void R4_typing_get_type_hints_cannot_evaluate_a_string_annotation()
    {
        // The review's scenario evaluates __import__('clr') (then fails the type check); type(...) makes it return.
        Blocked("import typing\ndef f(a: \"type(__import__('clr'))\"):\n    pass\nresult = str(typing.get_type_hints(f, {}))\n");
    }

    [Theory]
    // Without any constant that holds a double underscore: the functions themselves are gone.
    [InlineData("import string\nresult = str(string.Formatter)\n")]
    [InlineData("import typing\nresult = str(typing.get_type_hints)\n")]
    [InlineData("from string import Formatter\nresult = 1\n")]
    // A forward reference built at run time and evaluated with typing's own eval (real builtins).
    [InlineData("import typing\nq = chr(39)\ns = 'type(' + '_' + '_import' + '_' + '_(' + q + 'clr' + q + '))'\nt = typing.List[s]\nresult = str(t._eval_type({}, {}))\n")]
    [InlineData("import typing\nq = chr(39)\ns = 'type(' + '_' + '_import' + '_' + '_(' + q + 'clr' + q + '))'\nt = typing.List[s]\nresult = str(getattr(t, '_eval' + '_type')({}, {}))\n")]
    // functools.update_wrapper reads any attribute named by a string with the real getattr.
    [InlineData("import functools\nbox = []\nclass Sink:\n    def __setattr__(self, k, v):\n        box.append(v)\nfunctools.update_wrapper(Sink(), uiapp, assigned=('Post' + 'Command',), updated=())\nresult = str(box[0])\n")]
    [InlineData("import functools\nbox = []\nclass Sink:\n    def __setattr__(self, k, v):\n        box.append(v)\nfunctools.wraps(uiapp, assigned=('Post' + 'Command',), updated=())(Sink())\nresult = str(box[0])\n")]
    public void R4_bridges_of_the_module_copies_are_closed(string code)
    {
        Blocked(code);
    }

    [Fact]
    public void R4_copy_cannot_write_through_the_real_setattr()
    {
        // copy._reconstruct sets the slot state of __reduce_ex__ with the real setattr (review of lot F1). Dunders built at
        // run time through type(), so that only the copy module is in the way.
        Blocked("""
import copy
u = '_' * 2
seen = []
Sink = type('Sink', (), {u + 'setattr' + u: lambda self, k, v: seen.append(k)})
Evil = type('Evil', (), {u + 'reduce_ex' + u: lambda self, p: (Sink, (), (None, {'Post' + 'Command': 1}))})
copy.copy(Evil())
result = seen
""");
        Blocked("import copy\nresult = str(copy.deepcopy)\n");
    }

    [Theory]
    [InlineData("class A:\n    def __setattr__(self, k, v):\n        pass\n", "__setattr__")]
    [InlineData("class A:\n    def __reduce_ex__(self, p):\n        return None\n", "__reduce_ex__")]
    [InlineData("class A:\n    def __getattribute__(self, k):\n        return 1\n", "__getattribute__")]
    [InlineData("def __import__(name):\n    return name\n", "__import__")]
    public void R4_a_special_method_outside_the_allowed_dunders_cannot_be_defined(string code, string what)
    {
        CompileResult c = Refused(code);
        Assert.Contains("def " + what, c.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void R4_allowed_special_methods_and_private_names_can_be_defined()
    {
        RunResult r = Run("""
class Tx:
    def __init__(self, n):
        self.n = n
        self.__hidden = 1
    def __enter__(self):
        return self
    def __exit__(self, kind, value, tb):
        return False
    def __private(self):
        return self.__hidden
    def __len__(self):
        return self.n
with Tx(3) as t:
    pass
result = [len(t), (lambda: 2)()]
""");
        Assert.True(r.Error is null, r.Error?.Message);
        Assert.Equal("[3,2]", r.Value!.ToJsonString());
    }

    [Theory]
    [InlineData("x = '0.__class__'\n")]
    [InlineData("x = 'a__b'\n")]
    [InlineData("x = f\"{1}__globals__\"\n")]
    public void R4_a_string_holding_a_double_underscore_is_refused(string code)
    {
        CompileResult c = Refused(code);
        Assert.Contains("interpreter internals", c.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void R4_allowed_dunder_strings_and_common_modules_still_work()
    {
        RunResult r = Run("""
import string, typing, functools
t = string.Template('$a-$b').substitute(a=1, b=2)
def f(x: int) -> typing.List[int]:
    return [x]
@functools.lru_cache(maxsize=None)
def g(n):
    return n * 2
result = [t, f(3), g(4), string.capwords('a b'), len('__main__'), '_x_']
""");
        Assert.True(r.Error is null, r.Error?.Message);
        Assert.Equal("[\"1-2\",[3],8,\"A B\",8,\"_x_\"]", r.Value!.ToJsonString());
    }

    [Fact]
    public void R4_loki_keeps_the_whole_modules()
    {
        RunResult r = Run("import string, typing, functools\nresult = [string.Formatter().get_field('0.Name', [uiapp], {})[0], hasattr(typing, 'get_type_hints'), hasattr(functools, 'wraps')]\n",
            ScriptTrust.Unrestricted);
        Assert.True(r.Error is null, r.Error?.Message);
        Assert.Equal("[\"fake\",true,true]", r.Value!.ToJsonString());
    }

    // ── Fail-open (field-delivery audit): a script the policy cannot analyse is refused ─────────────

    [Fact]
    public void Failopen_a_script_the_policy_cannot_parse_is_reported()
    {
        IReadOnlyList<PythonViolation> v = PythonPolicy.Check(IronPython.Hosting.Python.CreateEngine(), "x = (\n", ScriptPolicy.Default);
        Assert.Single(v);
        Assert.Equal(PythonPolicy.Unanalysable, v[0].Reason);
    }

    [Fact]
    public void Failopen_a_script_that_compiles_but_the_policy_cannot_analyse_is_refused()
    {
        using var engine = new IronPythonEngine(Array.Empty<System.Reflection.Assembly>(), Path.Combine(AppContext.BaseDirectory, "lib"))
        {
            PolicyParser = (_, _) => null,
        };
        CompileResult c = engine.Compile("result = 1\n", "<test>");
        Assert.False(c.Ok);
        Assert.Equal("PolicyError", c.ErrorType);
        Assert.Contains(PythonPolicy.Unanalysable, c.Message, StringComparison.Ordinal);
        // A shipped script is not checked by the policy.
        Assert.True(engine.Compile("result = 1\n", "<test>", ScriptTrust.Shipped).Ok);
    }

    [Fact]
    public void Failopen_a_syntax_error_is_still_reported_as_such()
    {
        CompileResult c = _engine.Compile("x = (\n", "<test>");
        Assert.False(c.Ok);
        Assert.NotEqual("PolicyError", c.ErrorType);
    }

    [Fact]
    public void Failopen_code_built_from_strings_that_does_not_parse_is_refused()
    {
        RunResult r = Run("exec('x = (')\n");
        Assert.NotNull(r.Error);
    }

    [Fact]
    public void Final_review_I1_a_syntax_error_in_exec_code_is_reported_with_its_line_not_as_policy()
    {
        // A family body runs through exec(str(body)): a typo must come back as a syntax error with its line,
        // not as "the policy could not analyse this script".
        RunResult r = Run("exec('a = 1\\nb = 2\\nx = (\\n')\n");
        Assert.NotNull(r.Error);
        Assert.DoesNotContain(PythonPolicy.Unanalysable, r.Error!.Message, StringComparison.Ordinal);
        Assert.Contains("SyntaxError", r.Error.Type + " " + r.Error.Message, StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public void Final_review_I1_exec_code_that_compiles_but_cannot_be_analysed_is_still_refused()
    {
        // Fail closed stays: code built from a string that compiles but that the policy cannot analyse is refused.
        using var engine = new IronPythonEngine(Array.Empty<System.Reflection.Assembly>(), Path.Combine(AppContext.BaseDirectory, "lib"))
        {
            PolicyParser = (e, src) => src.StartsWith("y = 2", StringComparison.Ordinal) ? null : ExceptNarrower.Parse(e, src),
        };
        CompileResult c = engine.Compile("exec('y = 2')\nresult = 1\n", "<test>");
        Assert.True(c.Ok, c.Message);
        RunResult r = engine.Run(c.Script!, Context(), TimeSpan.FromSeconds(30), CancellationToken.None);
        Assert.NotNull(r.Error);
        Assert.Contains(PythonPolicy.Unanalysable, r.Error!.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void Shipped_scripts_keep_the_real_system()
    {
        RunResult r = Run("import System.IO as IO\nresult = IO.Path.GetFileName('C:/a/b.txt')\n", ScriptTrust.Shipped);
        Assert.True(r.Error is null, r.Error?.Message);
        Assert.Equal("b.txt", r.Value!.GetValue<string>());
    }

    [Fact]
    public void Unrestricted_scripts_may_start_programs_and_import_clr()
    {
        // ADR-037 §4 (revision 2026-11-03): in Loki nothing is refused at import, so a script can hand a file to another program.
        RunResult r = Run("""
import clr
import subprocess
clr.AddReference('System.Diagnostics.Process')
clr.AddReference('System.ComponentModel.Primitives')
from System.Diagnostics import Process, ProcessStartInfo
info = ProcessStartInfo('cmd.exe', '/c exit 7')
info.UseShellExecute = False
info.CreateNoWindow = True
p = Process.Start(info)
p.WaitForExit()
result = p.ExitCode
""", ScriptTrust.Unrestricted);
        Assert.True(r.Error is null, r.Error?.Message);
        Assert.Equal(7, r.Value!.GetValue<long>());
        Assert.Empty(r.RefusedImports);
    }

    [Fact]
    public void Shipped_scripts_still_have_clr_and_subprocess_refused()
    {
        RunResult r = Run("import subprocess\n", ScriptTrust.Shipped);
        Assert.NotNull(r.Error);
        Assert.Contains("subprocess", r.RefusedImports);
    }

    [Fact]
    public void Ordinary_scripts_still_run()
    {
        RunResult r = Run("""
class Box:
    def __init__(self, n):
        self.n = n
    def __repr__(self):
        return 'Box(%d)' % self.n
import re, math, collections
c = collections.Counter('abca')
result = [repr(Box(2)), math.floor(2.5), c['a'], bool(re.match(r'\d', '7')), __name__ is not None]
""");
        Assert.True(r.Error is null, r.Error?.Message);
        Assert.Equal("[\"Box(2)\",2,2,true,true]", r.Value!.ToJsonString());
    }

    [Fact]
    public void Common_python_constructs_pass_the_policy()
    {
        // Found by the acceptance in Revit (2026-10-19): a generator expression was refused because IronPython names its
        // parameter `__gen_$_parm__`.
        RunResult r = Run("""
import collections, functools
class Base:
    def __init__(self, n):
        self.n = n
class Child(Base):
    def __init__(self, n):
        super().__init__(n * 2)
words = ['b', 'a', 'b']
counts = collections.Counter(w for w in words)
total = sum(len(w) for w in words if w)
squares = {k: k * k for k in range(3)}
unique = {w for w in words}
nested = [(i, j) for i in range(2) for j in range(2)]
key = sorted(words, key=lambda w: (w, len(w)))
def gen():
    for i in (i for i in range(2)):
        yield i
class Ctx:
    def __enter__(self):
        return 5
    def __exit__(self, *a):
        return False
with Ctx() as five:
    pass
try:
    raise ValueError('x')
except ValueError as e:
    caught = str(e)
label = f"{Child(2).n}-{counts['b']}"
result = [label, total, squares[2], len(unique), len(nested), key[0], list(gen()), five, caught, functools.reduce(lambda a, b: a + b, [1, 2])]
""");
        Assert.True(r.Error is null, r.Error?.Message);
        Assert.Equal("[\"4-2\",3,4,2,4,\"a\",[0,1],5,\"x\",3]", r.Value!.ToJsonString());
    }

    [Theory]
    [InlineData("PostCommand", "deferred code")]
    [InlineData("OpenDocumentFile", "create or open documents")]
    [InlineData("CopyModel", "open, create or copy documents")]
    [InlineData("Idling", "Revit events")]
    [InlineData("Name", null)]
    public void Shared_reasons_are_the_same_in_both_languages(string name, string? reason)
    {
        string? found = ScriptPolicy.Reason(name, ScriptPolicy.Default);
        if (reason is null)
        {
            Assert.Null(found);
        }
        else
        {
            Assert.Contains(reason, found, StringComparison.Ordinal);
        }
    }

    /// <summary>Stands in for UIApplication: an object with an event, a method and a property.</summary>
    public sealed class FakeApp
    {
        public event EventHandler? Idling;

        public string Name => "fake";

        public void PostCommand(object? id) => Idling?.Invoke(this, EventArgs.Empty);
    }
}
