// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using System.Text.Json.Nodes;
using System.Threading;

using Xunit;

using Rift.Scripting;
using Rift.Scripting.Python;
using Rift.Scripting.Runs;
using Rift.Scripting.Tools;

namespace Rift.Tests;

/// <summary>
/// The transaction helpers of the shipped scripts out of Revit (R12, R18, R20): <c>tx</c> and <c>commit_scope</c> of
/// <c>_common.py</c>, <c>family_tx</c>, <c>flex</c> and <c>visibility</c> of <c>rift_family</c>. The Revit objects are
/// Python stand-ins; a transaction answers the status Revit would (a rollback at commit is a status, not an exception).
/// </summary>
public sealed class ScriptTransactionTests : IClassFixture<PythonEngineFixture>
{
    private readonly IronPythonEngine _engine;

    public ScriptTransactionTests(PythonEngineFixture fixture) => _engine = fixture.Engine;

    /// <summary>Stand-ins for Transaction, TransactionGroup, the failure API and the statuses Revit answers.</summary>
    private const string Fakes = @"
log = []
class TransactionStatus(object):
    Uninitialized = 'Uninitialized'
    Started = 'Started'
    Committed = 'Committed'
    RolledBack = 'RolledBack'
    Error = 'Error'
class FailureSeverity(object):
    Warning = 'Warning'
    Error = 'Error'
class FailureProcessingResult(object):
    Continue = 'Continue'
    ProceedWithRollBack = 'ProceedWithRollBack'
class Options(object):
    def __init__(self):
        self.pre = None
        self.clear = False
    def SetFailuresPreprocessor(self, p):
        self.pre = p
        return self
    def SetClearAfterRollback(self, v):
        self.clear = v
        return self
class Message(object):
    def __init__(self, severity, text):
        self.severity = severity
        self.text = text
    def GetSeverity(self):
        return self.severity
    def GetDescriptionText(self):
        return self.text
class Accessor(object):
    def __init__(self, messages):
        self.messages = list(messages)
        self.options = Options()
    def GetFailureMessages(self):
        return list(self.messages)
    def DeleteWarning(self, m):
        self.messages.remove(m)
    def GetFailureHandlingOptions(self):
        return self.options
    def SetFailureHandlingOptions(self, o):
        self.options = o
failures_at_commit = []
class Transaction(object):
    start_status = 'Started'
    commit_status = 'Committed'
    def __init__(self, d, name):
        self.name = name
        self.started = False
        self.ended = False
        self.options = Options()
    def GetFailureHandlingOptions(self):
        return self.options
    def SetFailureHandlingOptions(self, o):
        self.options = o
    def Start(self):
        log.append('start ' + self.name)
        self.started = Transaction.start_status == 'Started'
        return Transaction.start_status
    def Commit(self):
        self.ended = True
        status = Transaction.commit_status
        if self.options.pre is not None and failures_at_commit:
            a = Accessor(failures_at_commit())
            if self.options.pre.PreprocessFailures(a) == 'ProceedWithRollBack':
                log.append('cleared ' + str(a.options.clear))
                status = 'RolledBack'
            else:
                # What reaches the write guard's FailuresProcessing after the preprocessor.
                log.append('to guard ' + str([m.GetDescriptionText() for m in a.messages]))
        log.append('commit ' + self.name + ' ' + status)
        return status
    def RollBack(self):
        self.ended = True
        log.append('rollback ' + self.name)
        return 'RolledBack'
    def HasStarted(self):
        return self.started
    def HasEnded(self):
        return self.ended
class TransactionGroup(Transaction):
    pass
class IFailuresPreprocessor(object):
    pass
doc = object()
";

    private static string CommonPart(string from, string to)
    {
        using Stream s = typeof(TypedToolCatalog).Assembly.GetManifestResourceStream(TypedToolCatalog.ResourcePrefix + TypedToolCatalog.CommonName + ".py")!;
        string common = new StreamReader(s).ReadToEnd().Replace("\r\n", "\n", StringComparison.Ordinal);
        int a = common.IndexOf(from, StringComparison.Ordinal);
        int b = common.IndexOf(to, a, StringComparison.Ordinal);
        Assert.True(a >= 0 && b > a, "part of _common.py not found: " + from);
        return common[a..b];
    }

    private RunResult Run(string code)
    {
        _engine.SetModuleVariable(FamilyPrelude.ModuleName, "_ctx",
            new FamilyRunContext(false, WritePermits.None, _ => false, _ => Array.Empty<string>()));
        CompileResult c = _engine.Compile(code, "<test>", ScriptTrust.Shipped, RunPurpose.Modify);
        Assert.True(c.Ok, c.Message);
        var context = new ScriptContext(new object(), new object(), null, null, new JsonObject(), (_, _) => { }, TextWriter.Null, TextWriter.Null);
        return _engine.Run(c.Script!, context, TimeSpan.FromSeconds(30), CancellationToken.None);
    }

    /// <summary>tx and its status checks, as _common.py ships them, under the stand-ins.</summary>
    private RunResult RunTx(string code) =>
        Run(Fakes + CommonPart("def tx_started(", "\n\n# ---- M7 helpers") + "\n"
            + CommonPart("class WarningsRemover(", "\n\ndef safe(") + "\n" + code);

    /// <summary>rift_family under the stand-ins (the module has no Revit API in the tests: names are set on it).</summary>
    private RunResult RunFamily(string code) =>
        Run(Fakes + @"
import rift_family as F
for n in ('TransactionStatus', 'FailureSeverity', 'FailureProcessingResult', 'Transaction', 'TransactionGroup', 'IFailuresPreprocessor'):
    setattr(F, n, globals()[n])
" + code);

    // ── R12: a transaction Revit rolls back at commit stops the script ─────────────────────────

    [Fact]
    public void A_transaction_rolled_back_at_commit_raises_and_the_script_stops()
    {
        RunResult r = RunTx("Transaction.commit_status = 'RolledBack'\nwith tx('create_wall'):\n    log.append('body')\nlog.append('after')\nresult = log\n");
        Assert.NotNull(r.Error);
        Assert.Contains("Revit rolled back the transaction 'rift: create_wall' (status RolledBack)", r.Error!.Message, StringComparison.Ordinal);
        Assert.Contains("failure_messages", r.Error.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void A_transaction_revit_does_not_start_raises_before_the_body()
    {
        RunResult r = RunTx("Transaction.start_status = 'Failed'\nran = []\ntry:\n    with tx('create_wall'):\n        ran.append(1)\nexcept ValueError as e:\n    result = [str(e), ran]\n");
        Assert.Null(r.Error);
        Assert.Contains("did not start the transaction 'rift: create_wall' (status Failed)", r.Value![0]!.GetValue<string>(), StringComparison.Ordinal);
        Assert.Empty(r.Value![1]!.AsArray());
    }

    [Fact]
    public void A_committed_transaction_goes_on_and_an_error_in_the_body_still_rolls_back()
    {
        RunResult r = RunTx("with tx('a'):\n    pass\ntry:\n    with tx('b'):\n        raise ValueError('bad')\nexcept ValueError:\n    pass\nresult = log\n");
        Assert.Null(r.Error);
        Assert.Equal("[\"start rift: a\",\"commit rift: a Committed\",\"start rift: b\",\"rollback rift: b\"]", r.Value!.ToJsonString());
    }

    [Fact]
    public void An_edit_scope_rolled_back_at_commit_raises_with_the_errors_revit_reported()
    {
        RunResult r = RunTx(@"
class Scope(object):
    def Commit(self, pre):
        pre.PreprocessFailures(Accessor([Message('Warning', 'w'), Message('Error', 'The stairs run is too short')]))
        return 'RolledBack'
pre = WarningsRemover()
try:
    commit_scope(Scope(), pre, 'create_stairs')
except ValueError as e:
    result = [str(e), pre.removed]
");
        Assert.Null(r.Error);
        Assert.Contains("Revit rolled back the transaction 'create_stairs' (status RolledBack)", r.Value![0]!.GetValue<string>(), StringComparison.Ordinal);
        Assert.Contains("The stairs run is too short", r.Value![0]!.GetValue<string>(), StringComparison.Ordinal);
        Assert.Equal("[\"w\"]", r.Value![1]!.ToJsonString());
    }

    [Fact]
    public void An_edit_scope_committed_goes_on()
    {
        RunResult r = RunTx("class Scope(object):\n    def Commit(self, pre):\n        return 'Committed'\ncommit_scope(Scope(), WarningsRemover(), 'x')\nresult = 1\n");
        Assert.Null(r.Error);
    }

    // T-6: in Revit 2026 EditScope.Commit(IFailuresPreprocessor) returns void (IronPython sees None), not a TransactionStatus.
    [Fact]
    public void An_edit_scope_whose_commit_returns_nothing_goes_on_when_revit_reported_no_error()
    {
        RunResult r = RunTx(@"
class Scope(object):
    def Commit(self, pre):
        pre.PreprocessFailures(Accessor([Message('Warning', 'w')]))
        return None
pre = WarningsRemover()
commit_scope(Scope(), pre, 'create_stairs')
result = pre.removed
");
        Assert.Null(r.Error);
        Assert.Equal("[\"w\"]", r.Value!.ToJsonString());
    }

    [Fact]
    public void An_edit_scope_whose_commit_returns_nothing_still_raises_when_revit_reported_an_error()
    {
        RunResult r = RunTx(@"
class Scope(object):
    def Commit(self, pre):
        pre.PreprocessFailures(Accessor([Message('Error', 'The stairs run is too short')]))
        return None
try:
    commit_scope(Scope(), WarningsRemover(), 'create_stairs')
    result = 'no error'
except ValueError as e:
    result = str(e)
");
        Assert.Null(r.Error);
        Assert.Contains("Revit rolled back the transaction 'create_stairs'", r.Value!.GetValue<string>(), StringComparison.Ordinal);
        Assert.Contains("The stairs run is too short", r.Value!.GetValue<string>(), StringComparison.Ordinal);
    }

    [Fact]
    public void An_edit_scope_whose_commit_throws_says_what_revit_reported_instead_of_the_bare_exception()
    {
        // T-12: an invalid sketch makes SketchEditScope.Commit throw « Failed to commit the edit scope. » with no Revit text.
        RunResult r = RunTx(@"
class Scope(object):
    def Commit(self, pre):
        pre.PreprocessFailures(Accessor([Message('Error', 'Lines in the sketch overlap')]))
        raise Exception('Failed to commit the edit scope.')
try:
    commit_scope(Scope(), WarningsRemover(), 'edit_wall_profile')
    result = 'no error'
except ValueError as e:
    result = str(e)
");
        Assert.Null(r.Error);
        string text = r.Value!.GetValue<string>();
        Assert.Contains("Revit rolled back the transaction 'edit_wall_profile'", text, StringComparison.Ordinal);
        Assert.Contains("Lines in the sketch overlap", text, StringComparison.Ordinal);
        Assert.Contains("Failed to commit the edit scope.", text, StringComparison.Ordinal);
    }

    [Fact]
    public void An_edit_scope_whose_commit_throws_with_no_error_noted_keeps_the_original_exception()
    {
        RunResult r = RunTx(@"
class Scope(object):
    def Commit(self, pre):
        raise Exception('boom')
try:
    commit_scope(Scope(), WarningsRemover(), 'create_stairs')
    result = 'no error'
except Exception as e:
    result = str(e)
");
        Assert.Null(r.Error);
        Assert.Equal("boom", r.Value!.GetValue<string>());
    }

    [Fact]
    public void A_family_transaction_rolled_back_at_commit_raises_so_no_empty_family_is_saved()
    {
        RunResult r = RunFamily("Transaction.commit_status = 'RolledBack'\nwith F.family_tx(object(), 'create_family: build'):\n    pass\nlog.append('saved')\nresult = log\n");
        Assert.NotNull(r.Error);
        Assert.Contains("Revit rolled back the transaction 'rift: create_family: build' in the family", r.Error!.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void A_family_transaction_revit_does_not_start_raises()
    {
        RunResult r = RunFamily("Transaction.start_status = 'Failed'\nwith F.family_tx(object(), 'x'):\n    log.append('body')\nresult = log\n");
        Assert.NotNull(r.Error);
        Assert.Contains("did not start the transaction 'rift: x' in the family", r.Error!.Message, StringComparison.Ordinal);
    }

    // ── T-14, T-15: values Revit showed in the recette (2026.3) ────────────────────────────────

    [Fact]
    public void A_reference_plane_role_none_strong_weak_has_the_values_revit_shows()
    {
        // Read back in Revit 2026.3 (property « Is Reference »): 12 = Not a Reference, 13 = Strong Reference, 14 = Weak Reference.
        RunResult r = RunFamily("result = [F.REFERENCE['none'], F.REFERENCE['strong'], F.REFERENCE['weak'], F.REFERENCE['left'], F.REFERENCE['top']]\n");
        Assert.Null(r.Error);
        Assert.Equal("[12,13,14,0,8]", r.Value!.ToJsonString());
    }

    [Fact]
    public void A_blend_top_profile_sits_at_the_blend_height_above_its_sketch_plane()
    {
        // NewBlend answers « Unexpected internal error: code 1 » when both profiles lie on the sketch plane (Revit 2026.3).
        RunResult r = RunFamily(@"
class V(object):
    def __init__(self, x, y, z): self.x = x; self.y = y; self.z = z
    def __add__(self, o): return V(self.x + o.x, self.y + o.y, self.z + o.z)
    def __mul__(self, k): return V(self.x * k, self.y * k, self.z * k)
class PL(object):
    Origin = V(0, 0, 0); XVec = V(1, 0, 0); YVec = V(0, 1, 0); Normal = V(0, 0, 1)
class SP(object):
    def GetPlane(self): return PL()
seen = {}
class FC(object):
    def NewBlend(self, solid, top, base, sp):
        seen['top'] = top; seen['base'] = base
        class B(object):
            def get_Parameter(self, p): return None
        return B()
class FD(object):
    FamilyCreate = FC()
F.sketch_plane = lambda fdoc, on: SP()
F._loop = lambda pts, plane_xyz=None: [plane_xyz(p) for p in pts]
F._finish = lambda fdoc, el, *a: el
F.ft = lambda v: float(v) / 304.8
F.BuiltInParameter = type('BIP', (), {'BLEND_END_PARAM': 1})
F.blend(FD(), [(0, 0), (500, 0)], [(100, 100), (400, 100)], 600)
result = [round(p.z * 304.8, 1) for p in seen['base']] + [round(p.z * 304.8, 1) for p in seen['top']]
");
        Assert.Null(r.Error);
        Assert.Equal("[0,0,600,600]", r.Value!.ToJsonString());
    }

    // ── R18: flex sees the errors Revit reports at commit, and keeps nothing ───────────────────

    private const string FlexFamily = @"
class Type(object):
    def __init__(self, name):
        self.Name = name
class Manager(object):
    def __init__(self, names):
        self.Types = [Type(n) for n in names]
        self.CurrentType = self.Types[0]
class FDoc(object):
    IsModifiable = False
    def __init__(self, names):
        self.FamilyManager = Manager(names)
    def Regenerate(self):
        log.append('regenerate ' + self.FamilyManager.CurrentType.Name)
fdoc = FDoc(['600', '1200', 'Broken'])
# Like Revit: an unsatisfied constraint is posted at regeneration and reported when the transaction commits.
failures_at_commit = lambda: [Message('Warning', 'slightly off axis'), Message('Error', 'Constraints are not satisfied')] if fdoc.FamilyManager.CurrentType.Name == 'Broken' else []
";

    [Fact]
    public void Flex_reports_the_errors_revit_reports_when_a_type_commits()
    {
        RunResult r = RunFamily(FlexFamily + "result = [F.flex(fdoc), log]\n");
        Assert.Null(r.Error);
        JsonNode flex = r.Value![0]!;
        Assert.Equal("ok", flex["600"]!.GetValue<string>());
        Assert.Equal("ok", flex["1200"]!.GetValue<string>());
        Assert.Equal("[\"Constraints are not satisfied\"]", flex["Broken"]!.ToJsonString());
        string log = r.Value![1]!.ToJsonString();
        // One transaction per type under the preprocessor, rolled back silently on error, the whole group rolled back.
        Assert.Contains("\"start rift: flex\"", log, StringComparison.Ordinal);
        Assert.Contains("\"commit rift: flex 600 Committed\"", log, StringComparison.Ordinal);
        Assert.Contains("\"cleared True\",\"commit rift: flex Broken RolledBack\"", log, StringComparison.Ordinal);
        Assert.EndsWith("\"rollback rift: flex\"]", log, StringComparison.Ordinal);
    }

    [Fact]
    public void Flex_deletes_the_warnings_of_a_type_so_they_never_reach_the_guard()
    {
        RunResult r = RunFamily(FlexFamily + @"
fdoc = FDoc(['600', 'Warned'])
failures_at_commit = lambda: [Message('Warning', 'slightly off axis')] if fdoc.FamilyManager.CurrentType.Name == 'Warned' else []
result = [F.flex(fdoc), log]
");
        Assert.Null(r.Error);
        Assert.Equal("ok", r.Value![0]!["Warned"]!.GetValue<string>());
        string log = r.Value![1]!.ToJsonString();
        Assert.Contains("\"to guard []\",\"commit rift: flex Warned Committed\"", log, StringComparison.Ordinal);
        Assert.DoesNotContain("slightly off axis", log, StringComparison.Ordinal);
    }

    [Fact]
    public void Flex_inside_an_open_transaction_is_refused_rather_than_answering_ok()
    {
        RunResult r = RunFamily(FlexFamily + "fdoc.IsModifiable = True\nresult = F.flex(fdoc)\n");
        Assert.NotNull(r.Error);
        Assert.Contains("call it outside a transaction", r.Error!.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void Flex_rolls_its_group_back_even_when_a_type_raises()
    {
        RunResult r = RunFamily(FlexFamily + @"
def boom():
    raise Exception('Regeneration failed\nmore')
fdoc.Regenerate = boom
result = [F.flex(fdoc), log]
");
        Assert.Null(r.Error);
        Assert.Equal("[\"Regeneration failed\"]", r.Value![0]!["600"]!.ToJsonString());
        Assert.EndsWith("\"rollback rift: flex\"]", r.Value![1]!.ToJsonString(), StringComparison.Ordinal);
    }

    // ── R20: visibility uses the API that exists ──────────────────────────────────────────────

    private const string Visibility = @"
class FamilyElementVisibilityType(object):
    Model = 'Model'
    ViewSpecific = 'ViewSpecific'
class FamilyElementVisibility(object):
    # The members of Autodesk.Revit.DB.FamilyElementVisibility (2025-2027): any other name is an error, as in .NET.
    names = ('IsShownInCoarse', 'IsShownInMedium', 'IsShownInFine', 'IsShownInFrontBack', 'IsShownInLeftRight',
             'IsShownInTopBottom', 'IsShownInPlanRCPCut', 'IsShownOnlyWhenCut', 'VisibilityType', 'values')
    def __init__(self, kind):
        self.values = {}
        self.VisibilityType = kind
    def __setattr__(self, n, v):
        if n not in FamilyElementVisibility.names:
            raise AttributeError(""'FamilyElementVisibility' object has no attribute '%s'"" % n)
        object.__setattr__(self, n, v)
        if n != 'values':
            self.values[n] = v
class SymbolicCurve(object):
    ViewSpecific = False
    def SetVisibility(self, s):
        self.set = s
class Form(object):
    ViewSpecific = False
    def SetVisibility(self, s):
        self.set = s
F.FamilyElementVisibility = FamilyElementVisibility
F.FamilyElementVisibilityType = FamilyElementVisibilityType
F.SymbolicCurve = SymbolicCurve
";

    [Fact]
    public void Visibility_of_a_solid_sets_the_model_settings_and_when_cut_is_shown_when_cut_in_plan()
    {
        RunResult r = RunFamily(Visibility + "e = Form()\nout = F.visibility(None, e, plan=False, coarse=False, when_cut=False)\nresult = [e.set.values['VisibilityType'], sorted(e.set.values.items()), out['type']]\n");
        Assert.Null(r.Error);
        Assert.Equal("Model", r.Value![0]!.GetValue<string>());
        Assert.Equal(
            "[[\"IsShownInCoarse\",false],[\"IsShownInFine\",true],[\"IsShownInFrontBack\",true],[\"IsShownInLeftRight\",true],"
            + "[\"IsShownInMedium\",true],[\"IsShownInPlanRCPCut\",false],[\"IsShownInTopBottom\",false],[\"VisibilityType\",\"Model\"]]",
            r.Value![1]!.ToJsonString());
        Assert.Equal("model", r.Value![2]!.GetValue<string>());
    }

    [Fact]
    public void Visibility_of_a_symbolic_line_is_view_specific_and_shown_even_when_not_cut_by_default()
    {
        RunResult r = RunFamily(Visibility + "e = SymbolicCurve()\nF.visibility(None, e, fine=False)\nresult = sorted(e.set.values.items())\n");
        Assert.Null(r.Error);
        Assert.Equal(
            "[[\"IsShownInCoarse\",true],[\"IsShownInFine\",false],[\"IsShownInMedium\",true],[\"IsShownOnlyWhenCut\",false],[\"VisibilityType\",\"ViewSpecific\"]]",
            r.Value!.ToJsonString());
    }

    [Fact]
    public void Visibility_of_an_element_without_settings_is_a_clear_refusal()
    {
        RunResult r = RunFamily(Visibility + "result = F.visibility(None, object())\n");
        Assert.NotNull(r.Error);
        Assert.Contains("has no visibility settings", r.Error!.Message, StringComparison.Ordinal);
    }
}

/// <summary>One IronPython engine shared by the tests of a class (an engine serves many runs, as in the add-in):
/// building one per test made these classes slow. Each test sets the module variables and stand-ins it needs.</summary>
public sealed class PythonEngineFixture : IDisposable
{
    public IronPythonEngine Engine { get; } = new(Array.Empty<System.Reflection.Assembly>(), Path.Combine(AppContext.BaseDirectory, "lib"));

    public void Dispose() => Engine.Dispose();
}
