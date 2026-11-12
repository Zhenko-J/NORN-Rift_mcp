// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Xunit;

using Rift.Core.Protocol;
using Rift.Scripting.Runs;

namespace Rift.Tests;

/// <summary>Services a discovered handler of this test assembly receives.</summary>
public sealed record SampleServices(string Name);

/// <summary>A marked handler of the test assembly, found by <see cref="ToolHandlerDiscovery"/> like an M8 operation of a host.</summary>
[DiscoveredToolHandler]
internal sealed class SampleSnapshotOp : IToolHandler
{
    private readonly SampleServices _services;

    public SampleSnapshotOp(SampleServices services) => _services = services;

    public string Prefix => "sample.";

    public IEnumerable<string> Names => new[] { "sample.take" };

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation) =>
        new JsonObject { ["by"] = _services.Name, ["name"] = name };
}

/// <summary>ADR-043: an add-in operation of M8 is one new file; the host finds it, in a fixed order, and refuses a clash.</summary>
public sealed class ToolHandlerDiscoveryTests
{
    private sealed class NoServicesOp : IToolHandler
    {
        public string Prefix => "nothing.";

        public IEnumerable<string> Names => Array.Empty<string>();

        public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation) => null;
    }

    private sealed class EmptyPrefixOp : IToolHandler
    {
        public EmptyPrefixOp(SampleServices services) => _ = services;

        public string Prefix => string.Empty;

        public IEnumerable<string> Names => Array.Empty<string>();

        public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation) => null;
    }

    private sealed class ExportLikeOp : IToolHandler
    {
        public ExportLikeOp(SampleServices services) => _ = services;

        public string Prefix => "export.views3d.";

        public IEnumerable<string> Names => Array.Empty<string>();

        public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation) => null;
    }

    private sealed class NotAHandler
    {
        public NotAHandler(SampleServices services) => _ = services;
    }

    private static readonly SampleServices s_services = new("test");

    [Fact]
    public void A_marked_handler_of_the_assembly_is_built_with_the_services_and_routed()
    {
        Assert.Contains(typeof(SampleSnapshotOp), ToolHandlerDiscovery.Marked(typeof(SampleSnapshotOp).Assembly));
        IReadOnlyList<IToolHandler> found = ToolHandlerDiscovery.Create(typeof(SampleSnapshotOp).Assembly, s_services, new[] { "audit.", "export." });
        IToolHandler sample = Assert.Single(found, h => h is SampleSnapshotOp);
        Assert.True(sample.Serves("sample.take"));
        var op = new ToolOp(found);
        Assert.Contains("sample.take", op.Names);
    }

    [Fact]
    public void Marked_types_come_in_full_name_order()
    {
        IReadOnlyList<Type> marked = ToolHandlerDiscovery.Marked(typeof(SampleSnapshotOp).Assembly);
        Assert.Equal(marked.OrderBy(t => t.FullName, StringComparer.Ordinal), marked);
    }

    [Theory]
    [InlineData(typeof(NoServicesOp), "needs a constructor taking SampleServices")]
    [InlineData(typeof(EmptyPrefixOp), "prefix is 'name.'")]
    [InlineData(typeof(ExportLikeOp), "overlaps 'export.'")]
    [InlineData(typeof(NotAHandler), "not a concrete IToolHandler")]
    public void A_handler_that_cannot_be_served_safely_is_refused_before_anything_runs(Type type, string message)
    {
        var ex = Assert.Throws<InvalidOperationException>(() => ToolHandlerDiscovery.Create(new[] { type }, s_services, new[] { "audit.", "export." }));
        Assert.Contains(message, ex.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void Two_discovered_handlers_cannot_share_a_prefix()
    {
        var ex = Assert.Throws<InvalidOperationException>(
            () => ToolHandlerDiscovery.Create(new[] { typeof(SampleSnapshotOp), typeof(SampleSnapshotOp) }, s_services, Array.Empty<string>()));
        Assert.Contains("overlaps 'sample.'", ex.Message, StringComparison.Ordinal);
    }
}
