// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using System.Text.Json.Nodes;

using Xunit;

using Rift.Core.Protocol;
using Rift.Scripting.Documents;

namespace Rift.Tests;

/// <summary>ADR-043, domain settings_schedules_worksharing_documents: the paths and inputs of the document and worksharing operations.</summary>
public sealed class DocumentFilesTests : IDisposable
{
    private static readonly string[] s_rvt = { ".rvt", ".rte" };
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "rift-docfiles-" + Guid.NewGuid().ToString("N"));

    public DocumentFilesTests() => Directory.CreateDirectory(_dir);

    public void Dispose() => Directory.Delete(_dir, recursive: true);

    private static string Code(Action a) => Assert.Throws<OperationException>(a).Code;

    [Fact]
    public void A_path_to_write_is_absolute_plain_with_the_right_extension_and_never_in_rifts_folders()
    {
        string rift = Path.Combine(_dir, "rift");
        Directory.CreateDirectory(rift);
        string target = Path.Combine(_dir, "new.rvt");
        Assert.Equal(target, DocumentFiles.Check(target, s_rvt, "save_to", mustExist: false, overwrite: false, new[] { rift }));
        foreach (string? bad in new[] { null, "", "new.rvt", @"..\new.rvt", @"\\?\C:\x\new.rvt", @"\\.\pipe\x.rvt", "file:///C:/x.rvt",
            "https://host/x.rvt", Path.Combine(_dir, "new.rfa"), Path.Combine(rift, "x.rvt"), Path.Combine(_dir, "missing", "x.rvt"),
            _dir + @"\sub\..\x.rvt" })
        {
            Assert.Equal(ErrorCodes.BadRequest, Code(() => DocumentFiles.Check(bad, s_rvt, "save_to", mustExist: false, overwrite: false, new[] { rift })));
        }
    }

    [Fact]
    public void An_existing_file_is_replaced_only_with_overwrite_and_a_file_read_must_exist()
    {
        string existing = Path.Combine(_dir, "a.rvt");
        File.WriteAllText(existing, "x");
        Assert.Equal(ErrorCodes.FileExists, Code(() => DocumentFiles.Check(existing, s_rvt, "path", mustExist: false, overwrite: false, Array.Empty<string>())));
        Assert.Equal(existing, DocumentFiles.Check(existing, s_rvt, "path", mustExist: false, overwrite: true, Array.Empty<string>()));
        Assert.Equal(existing, DocumentFiles.Check(existing, s_rvt, "path", mustExist: true, overwrite: false, Array.Empty<string>()));
        Assert.Equal(ErrorCodes.BadRequest, Code(() => DocumentFiles.Check(Path.Combine(_dir, "b.rvt"), s_rvt, "path", mustExist: true, overwrite: false, Array.Empty<string>())));
    }

    [Fact]
    public void Inputs_are_read_with_their_bounds()
    {
        var inputs = (JsonObject)JsonNode.Parse("""{"a": true, "n": 5, "big": 5000, "c": "rename", "l": ["1", " x ", ""], "s": "  "}""")!;
        Assert.True(DocumentFiles.Flag(inputs, "a", false));
        Assert.False(DocumentFiles.Flag(inputs, "missing", false));
        Assert.Equal(ErrorCodes.BadRequest, Code(() => DocumentFiles.Flag(inputs, "n", false)));
        Assert.Equal(5, DocumentFiles.Number(inputs, "n", 1, 1, 10));
        Assert.Equal(ErrorCodes.BadRequest, Code(() => DocumentFiles.Number(inputs, "big", 1, 1, 999)));
        Assert.Equal("rename", DocumentFiles.Choice(inputs, "c", "skip", "skip", "rename"));
        Assert.Equal(ErrorCodes.BadRequest, Code(() => DocumentFiles.Choice(inputs, "c", "skip", "skip")));
        Assert.Equal(new[] { "1", "x" }, DocumentFiles.Texts(inputs, "l"));
        Assert.Null(DocumentFiles.Text(inputs, "s"));
    }

    [Fact]
    public void A_central_request_is_checked_before_revit_is_touched()
    {
        CentralRequest sync = CentralRequest.Parse((JsonObject)JsonNode.Parse("""{"operation": "sync", "comment": "c", "compact": true, "relinquish": {"view_worksets": false}}""")!);
        Assert.Equal(CentralRequest.Sync, sync.Operation);
        Assert.True(sync.Compact && sync.SaveLocal);
        Assert.Equal(new RelinquishFlags(true, true, false, true, true), sync.Relinquish);
        Assert.Equal(RelinquishFlags.Nothing, CentralRequest.Parse((JsonObject)JsonNode.Parse("""{"operation": "sync", "relinquish": false}""")!).Relinquish);
        Assert.Equal(RelinquishFlags.All, CentralRequest.Parse((JsonObject)JsonNode.Parse("""{"operation": "reload_latest"}""")!).Relinquish);
        Assert.Equal(new[] { "12" }, CentralRequest.Parse((JsonObject)JsonNode.Parse("""{"operation": "borrow", "elements": ["12"]}""")!).Elements);
        foreach (string bad in new[]
        {
            """{}""",
            """{"operation": "delete"}""",
            """{"operation": "borrow"}""",
            """{"operation": "sync", "elements": ["1"]}""",
            """{"operation": "borrow", "worksets": ["A"], "comment": "x"}""",
            """{"operation": "reload_latest", "compact": true}""",
            """{"operation": "relinquish", "relinquish": false}""",
            """{"operation": "sync", "relinquish": {"everything": true}}""",
        })
        {
            Assert.Equal(ErrorCodes.BadRequest, Code(() => CentralRequest.Parse((JsonObject)JsonNode.Parse(bad)!)));
        }
    }
}
