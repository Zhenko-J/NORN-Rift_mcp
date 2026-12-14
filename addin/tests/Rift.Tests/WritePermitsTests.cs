// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System.Text.Json.Nodes;

using Xunit;

using Rift.Core.Protocol;
using Rift.Scripting.Runs;

namespace Rift.Tests;

/// <summary>ADR-041 §2: the files a run may write, from <c>args.writes</c>, and <c>OwnedDocuments.DecideSaveAs</c> with them.</summary>
public sealed class WritePermitsTests
{
    private static readonly string Lib = string.Join("\\", "C:", "lib");

    [Fact]
    public void Nothing_or_null_allows_nothing()
    {
        Assert.Empty(WritePermits.Parse(null).Paths);
        Assert.False(WritePermits.None.Allows(Lib + "\\Table.rfa"));
    }

    [Fact]
    public void Declared_paths_are_normalised_and_compared_without_case()
    {
        WritePermits p = WritePermits.Parse(new JsonArray(Lib + "\\sub\\..\\Table.rfa"));
        Assert.Equal(new[] { Lib + "\\Table.rfa" }, p.Paths);
        Assert.True(p.Allows(Lib.ToLowerInvariant() + "\\TABLE.RFA"));
        Assert.False(p.Allows(Lib + "\\Chair.rfa"));
    }

    [Theory]
    [InlineData("relative\\Table.rfa", "not an absolute path")]
    [InlineData("C:\\lib\\notes.txt", "must end with")]
    public void A_relative_path_or_another_extension_is_refused(string path, string reason)
    {
        OperationException ex = Assert.Throws<OperationException>(() => WritePermits.Parse(new JsonArray(path)));
        Assert.Equal(ErrorCodes.BadRequest, ex.Code);
        Assert.Contains(reason, ex.Message, System.StringComparison.Ordinal);
    }

    [Fact]
    public void Too_many_paths_or_not_a_list_is_refused()
    {
        var many = new JsonArray();
        for (int i = 0; i <= WritePermits.MaxPaths; i++)
        {
            many.Add(Lib + "\\f" + i + ".rfa");
        }
        Assert.Throws<OperationException>(() => WritePermits.Parse(many));
        Assert.Throws<OperationException>(() => WritePermits.Parse(JsonValue.Create("C:\\x.rfa")));
    }

    [Fact]
    public void Save_as_is_allowed_only_for_an_owned_document_to_the_staging_of_a_declared_path_outside_a_dry_run()
    {
        // ADR-050 (revises ADR-041 §1): the declared path itself is written only when the run is kept (StagedFilesTests).
        string path = Lib + "\\Table.rfa";
        var owned = new OwnedDocuments(WritePermits.Of(path), dryRun: false, _ => true);
        owned.Note("fam", "Family1", OwnedHow.Created);
        Assert.Equal(SaveAsDecision.StagingRequired, owned.DecideSaveAs("fam", path));
        Assert.Equal(SaveAsDecision.NotPermitted, owned.DecideSaveAs("fam", Lib + "\\Other.rfa"));
        Assert.Equal(SaveAsDecision.NotOwned, owned.DecideSaveAs("project", path));
        string staged = owned.Stage(path, overwrite: true);
        Assert.Equal(SaveAsDecision.Allowed, owned.DecideSaveAs("fam", staged));
        owned.Saved("fam", staged);
        FileWrite file = Assert.Single(owned.Files);
        Assert.Equal(new FileWrite(path, true, false), file);
        Assert.Null(Assert.Single(owned.Report).SavedTo);
        owned.Settle(kept: false);
    }

    [Fact]
    public void During_a_dry_run_save_as_writes_nothing_and_reports_whether_the_file_exists()
    {
        string path = Lib + "\\Table.rfa";
        var owned = new OwnedDocuments(WritePermits.Of(path), dryRun: true, p => p.EndsWith("Table.rfa", System.StringComparison.Ordinal));
        owned.Note("fam", "Family1", OwnedHow.Created);
        Assert.Equal(SaveAsDecision.DryRun, owned.DecideSaveAs("fam", path));
        FileWrite file = Assert.Single(owned.Files);
        Assert.Equal(new FileWrite(path, true, false), file);
    }
}
