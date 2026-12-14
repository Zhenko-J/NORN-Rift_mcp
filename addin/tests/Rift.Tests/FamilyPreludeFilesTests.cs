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

/// <summary>
/// rift_family's saving and loading out of Revit (ADR-050): the Revit objects are Python stand-ins set on the module, the
/// run's staging is a recording <see cref="IRunFiles"/>.
/// </summary>
public sealed class FamilyPreludeFilesTests : IClassFixture<PythonEngineFixture>
{
    private static readonly string Lib = string.Join("\\", "C:", "lib");
    private static readonly string Stage = string.Join("\\", "C:", "stage");

    private readonly IronPythonEngine _engine;

    public FamilyPreludeFilesTests(PythonEngineFixture fixture) => _engine = fixture.Engine;

    /// <summary>What the module asked the run for.</summary>
    public sealed class RecordingFiles : IRunFiles
    {
        public List<string> Calls { get; } = new();

        public bool Exists { get; set; }

        public string Stage(string target, bool overwrite)
        {
            Calls.Add("stage " + target + " " + overwrite);
            return FamilyPreludeFilesTests.Stage + "\\1\\" + System.IO.Path.GetFileName(target);
        }

        public string Scratch(string fileName)
        {
            Calls.Add("scratch " + fileName);
            return FamilyPreludeFilesTests.Stage + "\\2\\" + fileName;
        }

        public bool Record(string path)
        {
            Calls.Add("record " + path);
            return Exists;
        }
    }

    /// <summary>Stand-ins for the Revit API members save_as and load use, and a family document that records SaveAs.</summary>
    private const string Fakes = @"
import rift_family as F
log = []
written = []
class Opts(object):
    OverwriteExistingFile = None
    Compact = None
class Id(object):
    def __init__(self, v):
        self.Value = v
class Fam(object):
    def __init__(self, i, n):
        self.Id = Id(i)
        self.Name = n
        self.IsValidObject = True
fams = []
class Collector(object):
    def __init__(self, doc):
        pass
    def OfClass(self, c):
        return list(fams)
class FDoc(object):
    IsFamilyDocument = True
    load_returns = 'revit'
    def __init__(self, title):
        self.Title = title
        self.PathName = ''
    def SaveAs(self, path, opts):
        # Like Revit: an existing file is replaced only with OverwriteExistingFile; a SaveAs to the document's own
        # path is a Save to Revit (the guard blocks it: 'Saving failed.', recette T6 2026-12-14).
        if path.lower() == self.PathName.lower():
            raise Exception('Saving failed.')
        if path in written and not opts.OverwriteExistingFile:
            raise Exception('The file already exists: ' + path)
        self.PathName = path
        written.append(path)
        log.append('SaveAs ' + path + ' overwrite=' + str(opts.OverwriteExistingFile))
        self.Title = path.split('\\')[-1]
    def LoadFamily(self, project, opts):
        # Revit loads under the document's title and reloads over a family of that name.
        name = self.Title[:-4] if self.Title.lower().endswith('.rfa') else self.Title
        log.append('LoadFamily ' + name)
        if self.load_returns != 'revit':
            return self.load_returns
        for f in fams:
            if f.Name == name:
                return f
        f = Fam(100 + len(fams), name)
        fams.append(f)
        return f
F.SaveAsOptions = Opts
F.FilteredElementCollector = Collector
F.Family = Fam
F._LoadOptions = lambda a, b: None
";

    private (RunResult Run, RecordingFiles Files) Run(string code, bool dryRun, bool exists = false)
    {
        var files = new RecordingFiles { Exists = exists };
        _engine.SetModuleVariable(FamilyPrelude.ModuleName, "_ctx",
            new FamilyRunContext(dryRun, WritePermits.Of(Lib + "\\Table.rfa"), _ => exists, _ => Array.Empty<string>(), files));
        CompileResult c = _engine.Compile(Fakes + code, "<test>", ScriptTrust.Shipped, RunPurpose.Modify);
        Assert.True(c.Ok, c.Message);
        var context = new ScriptContext(new object(), new object(), null, null, new JsonObject(), (_, _) => { }, TextWriter.Null, TextWriter.Null);
        return (_engine.Run(c.Script!, context, TimeSpan.FromSeconds(30), CancellationToken.None), files);
    }

    // ── R2: the .rfa is never written before the run is kept ───────────────────────────────────

    [Fact]
    public void Save_as_saves_to_the_runs_staging_path_never_to_the_target()
    {
        (RunResult r, RecordingFiles files) = Run("d = FDoc('Family1')\nout = F.save_as(d, r'" + Lib + "\\Table.rfa', overwrite=True)\nresult = [log, out['written'], out.get('staged')]\n", dryRun: false, exists: true);
        Assert.Null(r.Error);
        Assert.Equal(new[] { "stage " + Lib + "\\Table.rfa True" }, files.Calls);
        JsonArray value = r.Value!.AsArray();
        // The staging file lives in the run's own folder: replacing it is always safe (the target is decided by the guard).
        Assert.Equal("SaveAs " + Stage + "\\1\\Table.rfa overwrite=True", value[0]![0]!.GetValue<string>());
        Assert.False(value[1]!.GetValue<bool>());
        Assert.True(value[2]!.GetValue<bool>());
    }

    [Fact]
    public void A_second_save_to_the_same_target_replaces_the_staged_file()
    {
        string target = Lib + "\\Table.rfa";
        (RunResult r, RecordingFiles files) = Run(
            "d = FDoc('Family1')\nF.save_as(d, r'" + target + "')\nF.save_as(d, r'" + target + "', overwrite=True)\nresult = log\n", dryRun: false);
        Assert.Null(r.Error);
        // The second save would be a SaveAs to the document's own path (a Save to Revit, blocked): it leaves through a
        // temporary file of the run first (T-16).
        Assert.Equal(new[] { "stage " + target + " False", "stage " + target + " True", "scratch Table.rfa" }, files.Calls);
        Assert.Equal(3, r.Value!.AsArray().Count);
        Assert.EndsWith("\\1\\Table.rfa overwrite=True", r.Value!.AsArray()[2]!.GetValue<string>(), StringComparison.Ordinal);
    }

    // ── R19: a dry run announces the file to the receipt ───────────────────────────────────────

    [Fact]
    public void A_dry_run_save_as_records_the_file_so_the_receipt_announces_the_overwrite()
    {
        (RunResult r, RecordingFiles files) = Run("d = FDoc('Family1')\nout = F.save_as(d, r'" + Lib + "\\Table.rfa', overwrite=True)\nresult = [log, out['existed'], out['dry_run']]\n", dryRun: true, exists: true);
        Assert.Null(r.Error);
        Assert.Equal(new[] { "record " + Lib + "\\Table.rfa" }, files.Calls);
        Assert.Equal("[[],true,true]", r.Value!.ToJsonString());
    }

    // ── R3: a family loads under the name asked for, never over another ───────────────────────

    [Fact]
    public void A_new_family_titled_family1_loads_under_its_name_and_leaves_the_users_family1_alone()
    {
        (RunResult r, RecordingFiles files) = Run(
            "fams.append(Fam(1, 'Family1'))\nd = FDoc('Family1')\nfam = F.load(d, None, overwrite=True, name='Desk')\nresult = [fam.Name, fam.Id.Value, log, [f.Name for f in fams]]\n",
            dryRun: true);
        Assert.Null(r.Error);
        Assert.Equal(new[] { "scratch Desk.rfa" }, files.Calls);
        Assert.Equal("[\"Desk\",101,[\"SaveAs " + Stage.Replace("\\", "\\\\", StringComparison.Ordinal) + "\\\\2\\\\Desk.rfa overwrite=False\",\"LoadFamily Desk\"],[\"Family1\",\"Desk\"]]",
            r.Value!.ToJsonString());
    }

    [Fact]
    public void A_document_already_titled_with_the_name_is_not_saved_again()
    {
        (RunResult r, RecordingFiles files) = Run("d = FDoc('Desk.rfa')\nfam = F.load(d, None, name='Desk')\nresult = [fam.Name, log]\n", dryRun: false);
        Assert.Null(r.Error);
        Assert.Empty(files.Calls);
        Assert.Equal("[\"Desk\",[\"LoadFamily Desk\"]]", r.Value!.ToJsonString());
    }

    [Fact]
    public void A_reload_that_returns_nothing_is_an_error_not_the_old_family()
    {
        (RunResult r, _) = Run("fams.append(Fam(1, 'Desk'))\nd = FDoc('Desk')\nd.load_returns = None\nresult = F.load(d, None, overwrite=True, name='Desk').Name\n", dryRun: false);
        Assert.NotNull(r.Error);
        Assert.Contains("did not reload 'Desk'", r.Error!.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void A_family_loaded_over_one_of_another_name_is_refused()
    {
        (RunResult r, _) = Run("fams.append(Fam(1, 'Chair'))\nd = FDoc('Desk')\nd.load_returns = fams[0]\nresult = F.load(d, None, overwrite=True, name='Desk').Name\n", dryRun: false);
        Assert.NotNull(r.Error);
        Assert.Contains("over the family 'Chair'", r.Error!.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void A_name_already_in_the_project_still_needs_overwrite()
    {
        (RunResult r, _) = Run("fams.append(Fam(1, 'Desk'))\nd = FDoc('Desk')\nresult = F.load(d, None, name='Desk').Name\n", dryRun: false);
        Assert.NotNull(r.Error);
        Assert.Contains("already in the project", r.Error!.Message, StringComparison.Ordinal);
    }
}
