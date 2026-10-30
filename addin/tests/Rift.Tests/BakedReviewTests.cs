// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Xunit;

using Rift.Core.Baked;
using Rift.Core.Protocol;
using Rift.Scripting.Baked;

namespace Rift.Tests;

/// <summary>ADR-034 revised by ADR-037: a proposal is accepted or rejected in the chat (baked.accept, baked.reject), never in Revit.</summary>
public sealed class BakedReviewTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "rift-baked-review-" + Guid.NewGuid().ToString("N"));

    private readonly BakedStore _store;

    private readonly BakedOp _op;

    public BakedReviewTests()
    {
        _store = new BakedStore(_dir);
        // Review never compiles nor runs a script: the runner and the engine are not needed.
        _op = new BakedOp(_store, null!, null!);
    }

    public void Dispose()
    {
        try
        {
            Directory.Delete(_dir, recursive: true);
        }
        catch (IOException)
        {
        }
    }

    private static RequestEnvelope Request(string name, JsonObject inputs, string? mode = "heimdall") =>
        new("2.0", "b", "tool", 30, mode is null ? null : new JsonObject { ["mode"] = mode }, null,
            new JsonObject { ["name"] = name, ["inputs"] = inputs });

    private JsonNode? Execute(string name, JsonObject inputs, string? mode = "heimdall") =>
        _op.Execute(name, Request(name, inputs, mode), new Progress<(int, string)>(), CancellationToken.None);

    [Fact]
    public void Accepting_with_the_sha256_the_user_was_shown_freezes_the_command()
    {
        BakedProposal p = _store.Propose("count_walls", "how many walls", "query", "result = 1");
        JsonNode? r = Execute(BakedOp.Accept, new JsonObject { ["id"] = p.Id, ["sha256"] = p.Sha256 });
        Assert.Equal("count_walls", r!["accepted"]!.GetValue<string>());
        Assert.Single(_store.Commands());
        Assert.Empty(_store.Proposals());
    }

    [Fact]
    public void A_wrong_or_missing_sha256_accepts_nothing()
    {
        BakedProposal p = _store.Propose("count_walls", "how many walls", "query", "result = 1");
        var wrong = Assert.Throws<OperationException>(() => Execute(BakedOp.Accept, new JsonObject { ["id"] = p.Id, ["sha256"] = "00" }));
        Assert.Equal(ErrorCodes.HashMismatch, wrong.Code);
        Assert.Throws<OperationException>(() => Execute(BakedOp.Accept, new JsonObject { ["id"] = p.Id }));
        Assert.Empty(_store.Commands());
        Assert.Single(_store.Proposals());
    }

    [Fact]
    public void Without_a_working_mode_nothing_is_accepted_or_rejected()
    {
        BakedProposal p = _store.Propose("count_walls", "how many walls", "query", "result = 1");
        foreach (string op in new[] { BakedOp.Accept, BakedOp.Reject })
        {
            var refused = Assert.Throws<OperationException>(() => Execute(op, new JsonObject { ["id"] = p.Id, ["sha256"] = p.Sha256 }, mode: null));
            Assert.Equal(ErrorCodes.ModeRequired, refused.Code);
        }
        Assert.Single(_store.Proposals());
    }

    [Fact]
    public void Rejecting_drops_the_proposal_and_the_listing_shows_what_to_review()
    {
        BakedProposal p = _store.Propose("tag_rooms", "tag rooms", "modify", "result = 2");
        JsonNode? listed = Execute(BakedOp.List, new JsonObject());
        JsonNode pending = listed!["pending"]!.AsArray().Single()!;
        Assert.Equal(p.Id, pending["id"]!.GetValue<string>());
        Assert.Equal("result = 2", pending["script"]!.GetValue<string>());
        Assert.Equal(p.Sha256, pending["sha256"]!.GetValue<string>());

        JsonNode? r = Execute(BakedOp.Reject, new JsonObject { ["id"] = p.Id });
        Assert.Equal("tag_rooms", r!["rejected"]!.GetValue<string>());
        Assert.Empty(_store.Proposals());
        Assert.Empty(_store.Commands());
    }
}
