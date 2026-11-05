// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Linq;

using Xunit;

using Rift.Scripting.Runs;

namespace Rift.Tests;

/// <summary>ADR-041: documents born during a modify run are owned by it; the guard closes them, never the user's.</summary>
public sealed class OwnedDocumentsTests
{
    private static OwnedDocuments Owned(bool dryRun = false) => new(WritePermits.None, dryRun, _ => false);

    [Fact]
    public void A_noted_document_is_owned_once_and_reported_open_until_closed()
    {
        OwnedDocuments owned = Owned();
        owned.Note("fam", "Family1", OwnedHow.Created);
        owned.Note("fam", "Family1", OwnedHow.Created);
        Assert.True(owned.IsOwned("fam"));
        Assert.False(owned.IsOwned("project"));
        Assert.Equal(new object[] { "fam" }, owned.StillOpen);

        owned.Closed("fam");
        Assert.Empty(owned.StillOpen);
        OwnedDocument report = Assert.Single(owned.Report);
        Assert.Equal(new OwnedDocument("Family1", OwnedHow.Created, null, true), report);
    }

    /// <summary>A Revit document throws from Equals once it is closed (seen in Revit 2026 on 2026-11-05).</summary>
    private sealed class ClosableKey
    {
        public bool Valid { get; set; } = true;

        public override bool Equals(object? obj) => Valid ? ReferenceEquals(this, obj) : throw new InvalidOperationException("The referenced object is not valid");

        public override int GetHashCode() => 1;
    }

    [Fact]
    public void A_key_that_can_no_longer_be_compared_is_not_an_error()
    {
        var fam = new ClosableKey();
        var other = new ClosableKey();
        OwnedDocuments owned = Owned();
        owned.Note(fam, "Family1", OwnedHow.Created);
        owned.Closed(fam);
        fam.Valid = false;
        Assert.False(owned.IsOwned(other));
        Assert.Empty(owned.StillOpen);
        owned.NoteFromDiff(new (object, string)[] { (fam, "Family1") }, new (object, string)[] { (other, "Other") });
        Assert.True(owned.IsOwned(other));
        Assert.True(owned.Report[0].Closed);
        Assert.False(OwnedDocuments.Same(fam, other));
        Assert.True(OwnedDocuments.Same(other, other));
    }

    [Fact]
    public void A_close_that_did_not_happen_is_taken_back()
    {
        OwnedDocuments owned = Owned();
        owned.Note("fam", "Family1", OwnedHow.Created);
        owned.Closed("fam");
        owned.Reopened("fam");
        Assert.Equal(new object[] { "fam" }, owned.StillOpen);
    }

    [Fact]
    public void A_document_owned_may_be_closed_one_of_the_user_may_not()
    {
        OwnedDocuments owned = Owned();
        owned.Note("fam", "Family1", OwnedHow.Opened);
        Assert.True(owned.MayClose("fam"));
        Assert.False(owned.MayClose("project"));
    }

    [Fact]
    public void Without_declared_paths_save_as_is_never_permitted_and_never_for_a_user_document()
    {
        OwnedDocuments owned = Owned();
        owned.Note("fam", "Family1", OwnedHow.Created);
        Assert.Equal(SaveAsDecision.NotPermitted, owned.DecideSaveAs("fam", @"C:\lib\Table.rfa"));
        Assert.Equal(SaveAsDecision.NotOwned, owned.DecideSaveAs("project", @"C:\lib\Table.rfa"));
    }

    [Fact]
    public void The_diff_of_open_documents_catches_a_document_no_event_announced()
    {
        OwnedDocuments owned = Owned();
        owned.NoteFromDiff(new (object, string)[] { ("project", "P") }, new (object, string)[] { ("project", "P"), ("fam", "Family2") });
        Assert.True(owned.IsOwned("fam"));
        Assert.False(owned.IsOwned("project"));
        Assert.Equal(OwnedHow.Opened, owned.Report.Single().How);
    }

    [Fact]
    public void A_document_closed_during_the_run_is_not_reported_as_still_open()
    {
        OwnedDocuments owned = Owned();
        owned.Note("fam", "Family1", OwnedHow.Created);
        owned.Closed("fam");
        owned.NoteFromDiff(new (object, string)[] { ("project", "P") }, new (object, string)[] { ("project", "P") });
        Assert.Empty(owned.StillOpen);
        Assert.True(owned.Report.Single().Closed);
    }
}
