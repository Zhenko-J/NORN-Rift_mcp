// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using Xunit;

using Rift.Core.Protocol;
using Rift.Scripting.Runs;

namespace Rift.Tests;

/// <summary>ADR-041 §6: a run may aim at any open document named by <c>expected_document</c>, shown or not.</summary>
public sealed class TargetResolverTests
{
    private static readonly OpenDocumentInfo[] Open =
    {
        new("p", "PLAN", string.Join("\\", "C:", "w", "PLAN.rvt"), false, true),
        new("f", "Table", string.Join("\\", "C:", "lib", "Table.rfa"), true, false),
        new("u", "Project1", null, false, false),
    };

    [Fact]
    public void Nothing_expected_means_the_document_shown()
    {
        Assert.Equal("p", TargetResolver.Pick(Open, null, null)!.Key);
        Assert.Equal("p", TargetResolver.Pick(Open, "", " ")!.Key);
    }

    [Fact]
    public void A_title_or_a_path_picks_an_open_document_shown_or_not()
    {
        Assert.Equal("f", TargetResolver.Pick(Open, "Table", null)!.Key);
        Assert.Equal("f", TargetResolver.Pick(Open, null, string.Join("\\", "c:", "LIB", "table.RFA"))!.Key);
        Assert.Equal("u", TargetResolver.Pick(Open, "Project1", null)!.Key);
    }

    [Fact]
    public void An_unknown_document_is_a_mismatch_that_names_the_open_ones()
    {
        OperationException ex = Assert.Throws<OperationException>(() => TargetResolver.Pick(Open, "Chair", null));
        Assert.Equal(ErrorCodes.DocumentMismatch, ex.Code);
        Assert.Contains("PLAN, Table, Project1", ex.Message, System.StringComparison.Ordinal);
    }

    [Fact]
    public void Two_documents_with_the_same_title_need_the_path()
    {
        var twins = new[] { Open[0], new OpenDocumentInfo("p2", "PLAN", string.Join("\\", "D:", "PLAN.rvt"), false, false) };
        OperationException ex = Assert.Throws<OperationException>(() => TargetResolver.Pick(twins, "PLAN", null));
        Assert.Equal(ErrorCodes.BadRequest, ex.Code);
        Assert.Equal("p2", TargetResolver.Pick(twins, "PLAN", string.Join("\\", "D:", "PLAN.rvt"))!.Key);
    }
}
