// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;

using Xunit;

using Rift.Scripting.Beyond;

namespace Rift.Tests;

/// <summary>ADR-043, domain beyond: RIFT closes only the documents it opened in the background, never one shown or with
/// unsaved changes unless discarded; paths are checked before anything opens.</summary>
public sealed class BackgroundDocumentsTests
{
    private sealed class Doc
    {
    }

    [Theory]
    [InlineData(@"C:\work\a.rvt")]
    [InlineData(@"C:\work\template.rte")]
    [InlineData(@"\\server\share\family.RFA")]
    public void A_plain_absolute_project_template_or_family_path_opens(string path) =>
        Assert.Null(BackgroundDocumentRules.PathRefusal(path));

    [Theory]
    [InlineData(null, "required")]
    [InlineData("a.rvt", "absolute")]
    [InlineData(@"C:\work\..\a.rvt", "absolute")]
    [InlineData(@"\\?\C:\work\a.rvt", "plain")]
    [InlineData("file://server/a.rvt", "plain")]
    [InlineData(@"C:\work\family template.rft", ".rft")]
    [InlineData(@"C:\work\drawing.dwg", ".rvt")]
    public void Other_paths_are_refused_with_the_reason(string? path, string reason) =>
        Assert.Contains(reason, BackgroundDocumentRules.PathRefusal(path), StringComparison.Ordinal);

    [Fact]
    public void Same_file_ignores_case_and_relative_segments_resolved_by_the_full_path()
    {
        Assert.True(BackgroundDocumentRules.SameFile(@"C:\Work\A.rvt", @"c:\work\a.RVT"));
        Assert.False(BackgroundDocumentRules.SameFile(@"C:\work\a.rvt", @"C:\work\b.rvt"));
        Assert.False(BackgroundDocumentRules.SameFile(null, @"C:\work\b.rvt"));
        Assert.False(BackgroundDocumentRules.SameFile(string.Empty, string.Empty));
    }

    [Fact]
    public void An_owned_document_is_found_by_its_handle_until_released()
    {
        int n = 0;
        var table = new BackgroundDocuments<Doc>(() => "h" + n++);
        var doc = new Doc();
        string handle = table.Own(doc, @"C:\work\a.rvt");
        Assert.Equal("h0", handle);
        Assert.True(table.Owns(doc));
        Assert.False(table.Owns(new Doc()));
        Assert.Same(doc, table.Find(handle)!.Value.Document);
        Assert.Null(table.Find("other"));
        Assert.Null(table.Find(null));
        Assert.True(table.Release(handle));
        Assert.False(table.Release(handle));
        Assert.Null(table.Find(handle));
        Assert.Equal(0, table.Count);
    }

    [Fact]
    public void No_more_than_the_cap_is_held_open()
    {
        var table = new BackgroundDocuments<Doc>();
        for (int i = 0; i < BackgroundDocuments<Doc>.MaxOwned; i++)
        {
            table.Own(new Doc(), @"C:\work\" + i + ".rvt");
        }
        Assert.Throws<InvalidOperationException>(() => table.Own(new Doc(), @"C:\work\x.rvt"));
    }

    [Theory]
    [InlineData(true, false, false, false, "shown")]
    [InlineData(false, true, false, true, "shown")]
    [InlineData(false, false, true, false, "not saved")]
    public void A_document_shown_or_holding_unsaved_changes_is_not_closed(bool active, bool shown, bool modified, bool discard, string reason) =>
        Assert.Contains(reason, BackgroundDocumentRules.CloseRefusal(active, shown, modified, discard), StringComparison.Ordinal);

    [Theory]
    [InlineData(false, false, false, false)]
    [InlineData(false, false, true, true)]
    public void A_hidden_document_closes_when_clean_or_discarded(bool active, bool shown, bool modified, bool discard) =>
        Assert.Null(BackgroundDocumentRules.CloseRefusal(active, shown, modified, discard));
}
