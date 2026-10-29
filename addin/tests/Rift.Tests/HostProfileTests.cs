// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using System.Linq;

using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;

using Xunit;

using Rift.Core.Protocol;
using Rift.Scripting;
using Rift.Scripting.CSharp;
using Rift.Scripting.Python;
using Rift.Scripting.Runs;

namespace Rift.Tests;

/// <summary>M6 tests 1 to 5 (ADR-038 §2, ADR-039 §4): what differs between Revit and AutoCAD for assistant scripts.</summary>
public sealed class HostProfileTests : IDisposable
{
    private readonly IronPythonEngine _acad =
        new(Array.Empty<System.Reflection.Assembly>(), Path.Combine(AppContext.BaseDirectory, "lib"), HostProfile.AutoCad);

    public void Dispose() => _acad.Dispose();

    // ── Test 1: the Revit profile is exactly the policy RIFT had before AutoCAD ─────────────────

    [Fact]
    public void Revit_profile_is_the_current_policy()
    {
        HostProfile revit = HostProfile.Revit;
        Assert.True(revit.Refused.SetEquals(ScriptPolicy.Default));
        Assert.True(revit.CSharpNamespaces.SetEquals(CSharpPolicy.AllowedNamespaces));
        Assert.True(revit.CSharpDeniedTypes.SetEquals(CSharpPolicy.DeniedTypes));
        Assert.Equal(ErrorCodes.RevitBusy, revit.BusyCode);
        foreach (string name in ScriptPolicy.Default)
        {
            Assert.Equal(ScriptPolicy.Reason(name, ScriptPolicy.Default), revit.Reason(name));
        }
        foreach (string trace in new[]
        {
            "at Autodesk.Revit.DB.Document.SaveAs(String path)", "at Autodesk.Revit.DB.Document.Save()",
            "at Autodesk.Revit.DB.Document.Close(Boolean save)", "at Autodesk.Revit.DB.Document.SynchronizeWithCentral(x)",
            "at Autodesk.Revit.DB.Document.Export(String folder)", "at Autodesk.Revit.DB.Document.SaveCloudModel(x)",
            "at Autodesk.Revit.DB.Wall.Create(x)",
        })
        {
            Assert.Equal(BlockedCalls.ClassifyText(trace), revit.ClassifyBlocked(trace));
        }
        HostProfile withEvents = revit.WithEvents(new[] { "SomethingNew" });
        Assert.True(withEvents.Refused.SetEquals(ScriptPolicy.WithEvents(new[] { "SomethingNew" })));
        Assert.Equal(ScriptPolicy.Reason("SomethingNew", ScriptPolicy.WithEvents(new[] { "SomethingNew" })), withEvents.Reason("SomethingNew"));
    }

    // ── Test 2: AutoCAD refuses deferred code and document operations, in its own words ─────────

    [Theory]
    [InlineData("SendStringToExecute", "sending commands")]
    [InlineData("ExecuteInCommandContextAsync", "sending commands")]
    [InlineData("ReadDwgFile", "open, save, close or export drawings")]
    [InlineData("SaveAs", "open, save, close or export drawings")]
    [InlineData("CloseAndSave", "open, save, close or export drawings")]
    [InlineData("DocumentManager", "open, save, close or export drawings")]
    [InlineData("PlotFactory", "plotting")]
    [InlineData("SetSystemVariable", "system variables")]
    [InlineData("ShowAlertDialog", "nothing is asked in AutoCAD")]
    [InlineData("Idle", "AutoCAD events")]
    [InlineData("ObjectModified", "AutoCAD events")]
    public void AutoCad_refuses_deferred_and_document_calls(string name, string reason)
    {
        Assert.Contains(reason, HostProfile.AutoCad.Reason(name), StringComparison.Ordinal);
        Assert.Equal(ErrorCodes.AcadBusy, HostProfile.AutoCad.BusyCode);
        Assert.Null(HostProfile.AutoCad.Reason("PostCommandToo"));
    }

    // ── Test 3: the Python policy of AutoCAD, before anything runs ───────────────────────────────

    [Theory]
    [InlineData("doc.SendStringToExecute('_.LINE ', True, False, False)\n", "SendStringToExecute")]
    [InlineData("db.SaveAs('C:/x.dwg', None)\n", "SaveAs")]
    [InlineData("x = Acad.Application.DocumentManager\n", "DocumentManager")]
    [InlineData("def f(s, e):\n    pass\ndb.ObjectModified += f\n", "ObjectModified")]
    [InlineData("x = getattr(doc, 'CommandWillStart')\n", "CommandWillStart")]
    public void Python_script_naming_an_AutoCad_deferred_member_is_refused(string code, string what)
    {
        CompileResult c = _acad.Compile(code, "<test>");
        Assert.False(c.Ok);
        Assert.Equal("PolicyError", c.ErrorType);
        Assert.Contains(what, c.Message, StringComparison.Ordinal);
        Assert.DoesNotContain("Revit events", c.Message, StringComparison.Ordinal);
    }

    /// <summary>Decision 4 of gate 3: the common names of ordinary scripts are not caught by the AutoCAD list.</summary>
    [Theory]
    [InlineData("ids = []\nids.append(1)\nresult = {'Modified': 1, 'Erased': 0, 'Add': len(ids)}\n")]
    [InlineData("class L(object):\n    def Add(self, x):\n        return x\nresult = L().Add(2)\n")]
    [InlineData("result = [n for n in ['Model', 'Layout1'] if n != 'Copied']\n")]
    public void Ordinary_scripts_compile_in_AutoCad(string code)
    {
        CompileResult c = _acad.Compile(code, "<test>");
        Assert.True(c.Ok, c.Message);
    }

    // ── Test 4: the C# policy of AutoCAD, on bound symbols of stand-in types ─────────────────────

    private static readonly string s_standIns = """
        namespace Autodesk.Revit.DB { public class Wall { } }
        namespace Autodesk.AutoCAD.DatabaseServices { public class LayerTableRecord { public string Name => ""; }
            public class Database { public void SaveAs(string p) { } public void Purge() { } } }
        namespace Autodesk.AutoCAD.ApplicationServices { public class Document { public void SendStringToExecute(string s) { } } }
        """;

    private static Compilation StandIns() => CSharpCompilation.Create("stand-in", new[] { CSharpSyntaxTree.ParseText(s_standIns) },
        new[] { MetadataReference.CreateFromFile(typeof(object).Assembly.Location) });

    [Fact]
    public void AutoCad_shape_refuses_the_Revit_namespace()
    {
        Compilation c = StandIns();
        Assert.Contains("namespace Autodesk.Revit.DB is not allowed", CSharpPolicy.Refusal(c.GetTypeByMetadataName("Autodesk.Revit.DB.Wall")!, HostProfile.AutoCad));
        Assert.Null(CSharpPolicy.Refusal(c.GetTypeByMetadataName("Autodesk.AutoCAD.DatabaseServices.LayerTableRecord")!, HostProfile.AutoCad));
        Assert.Contains("namespace Autodesk.AutoCAD.DatabaseServices is not allowed",
            CSharpPolicy.Refusal(c.GetTypeByMetadataName("Autodesk.AutoCAD.DatabaseServices.LayerTableRecord")!));
        Assert.Equal(HostProfile.AutoCad, CSharpHostShape.AutoCad(Array.Empty<string>()).Profile);
        Assert.Equal(HostProfile.Revit, CSharpHostShape.Revit(Array.Empty<string>()).Profile);
    }

    [Theory]
    [InlineData("Autodesk.AutoCAD.DatabaseServices.Database", "SaveAs", "open, save, close or export drawings")]
    [InlineData("Autodesk.AutoCAD.ApplicationServices.Document", "SendStringToExecute", "sending commands")]
    [InlineData("Autodesk.AutoCAD.DatabaseServices.Database", "Purge", null)]
    public void AutoCad_members_that_defer_code_or_save_are_refused_in_CSharp(string type, string member, string? reason)
    {
        ISymbol method = StandIns().GetTypeByMetadataName(type)!.GetMembers(member)[0];
        string? found = CSharpPolicy.Refusal(method, HostProfile.AutoCad);
        if (reason is null)
        {
            Assert.Null(found);
        }
        else
        {
            Assert.Contains(reason, found, StringComparison.Ordinal);
        }
    }

    // ── Test 5: blocked AutoCAD calls named from a stack trace ───────────────────────────────────

    [Theory]
    [InlineData("at Autodesk.AutoCAD.DatabaseServices.Database.SaveAs(String fileName, DwgVersion version)", "save_as")]
    [InlineData("at Autodesk.AutoCAD.DatabaseServices.Database.Wblock(Database db)", "export")]
    [InlineData("at Autodesk.AutoCAD.ApplicationServices.DocumentExtension.CloseAndDiscard(Document doc)", "close")]
    [InlineData("at Autodesk.AutoCAD.DatabaseServices.Database.Purge(ObjectIdCollection ids)", null)]
    public void AutoCad_trace_names_the_blocked_call(string trace, string? expected)
    {
        Assert.Equal(expected, HostProfile.AutoCad.ClassifyBlocked(trace));
        Assert.Null(HostProfile.Revit.ClassifyBlocked(trace));
    }
}
