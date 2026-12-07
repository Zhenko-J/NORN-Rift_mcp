// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using Xunit;

using Rift.Core.Activity;

namespace Rift.Tests;

/// <summary>RIFT-JOR-05: the revision of a document changes with a change kept, never with a read, a query or a dry run.</summary>
public sealed class DocumentRevisionsTests
{
    [Fact]
    public void Nothing_changed_means_the_same_revision()
    {
        var r = new DocumentRevisions();
        Assert.Equal(0, r.Of("a"));
        r.EndOfJob();
        Assert.Equal(0, r.Of("a"));
    }

    [Fact]
    public void A_change_of_the_user_counts_at_once()
    {
        var r = new DocumentRevisions();
        r.Changed("a", insideJob: false);
        r.Changed("a", insideJob: false);
        Assert.Equal(2, r.Of("a"));
        Assert.Equal(0, r.Of("b"));
    }

    [Fact]
    public void A_job_that_keeps_its_changes_counts_once_at_its_end()
    {
        var r = new DocumentRevisions();
        r.Changed("a", insideJob: true);
        r.Changed("a", insideJob: true);
        Assert.Equal(0, r.Of("a"));
        r.EndOfJob();
        Assert.Equal(1, r.Of("a"));
    }

    [Fact]
    public void A_group_rolled_back_in_a_job_counts_nothing()
    {
        var r = new DocumentRevisions();
        r.Changed("a", insideJob: true);
        r.Changed("b", insideJob: true);
        r.RolledBack("a");
        r.EndOfJob();
        Assert.Equal(0, r.Of("a"));
        Assert.Equal(1, r.Of("b"));
    }

    [Fact]
    public void A_closed_document_is_forgotten()
    {
        var r = new DocumentRevisions();
        r.Changed("a", insideJob: false);
        r.Forget("a");
        Assert.Equal(0, r.Of("a"));
    }
}
