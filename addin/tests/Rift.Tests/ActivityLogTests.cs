// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;

using Xunit;

using Rift.Core.Config;
using Rift.Scripting.Beyond;

namespace Rift.Tests;

/// <summary>M8 integration: the bounded log behind <c>get_activity</c> (ids, categories and counts, no content).</summary>
public sealed class ActivityLogTests
{
    private static readonly DateTimeOffset T0 = new(2026, 11, 13, 9, 0, 0, TimeSpan.Zero);

    private static JsonArray Entries(JsonObject answer) => (JsonArray)answer["entries"]!;

    [Fact]
    public void A_reader_gets_what_happened_after_its_cursor_then_nothing_twice()
    {
        var log = new ActivityLog();
        log.Record(T0, "change", "Tower", new[] { "Wall" }, added: 1, byCategory: new Dictionary<string, int> { ["Walls"] = 1 }, ids: new long[] { 42 });
        log.Record(T0, "view_activated", "Tower", ids: new long[] { 7 }, viewKind: "FloorPlan");
        JsonObject first = log.Since(0, 100);
        Assert.Equal(2, Entries(first).Count);
        Assert.Equal("change", Entries(first)[0]!["kind"]!.GetValue<string>());
        Assert.Equal(42, Entries(first)[0]!["ids"]![0]!.GetValue<long>());
        Assert.Equal("FloorPlan", Entries(first)[1]!["view_kind"]!.GetValue<string>());
        long cursor = first["cursor"]!.GetValue<long>();
        Assert.Equal(2, cursor);
        JsonObject second = log.Since(cursor, 100);
        Assert.Empty(Entries(second));
        Assert.Equal(cursor, second["cursor"]!.GetValue<long>());
        Assert.False(second["lost"]!.GetValue<bool>());
    }

    [Fact]
    public void Each_entry_is_bounded_whatever_the_host_passes()
    {
        var log = new ActivityLog();
        var cats = Enumerable.Range(0, 100).ToDictionary(i => "Category " + i, i => i + 1);
        log.Record(T0, "change", "Tower", new[] { "a", "b", "c", "d", new string('x', 500) }, modified: 10_000,
            byCategory: cats, ids: Enumerable.Range(0, 10_000).Select(i => (long)i));
        JsonObject e = (JsonObject)Entries(log.Since(0, 10))[0]!;
        Assert.Equal(ActivityLog.IdsPerEntry, e["ids"]!.AsArray().Count);
        Assert.Equal(ActivityLog.CategoriesPerEntry, e["by_category"]!.AsObject().Count);
        Assert.Equal(ActivityLog.MaxUndoNames, e["undo_names"]!.AsArray().Count);
        Assert.Equal(10_000, e["modified"]!.GetValue<int>());
        Assert.Equal(100, e["by_category"]!["Category 99"]!.GetValue<int>()); // the largest categories are kept
    }

    [Fact]
    public void The_log_keeps_at_most_its_capacity_and_says_when_a_reader_lost_entries()
    {
        var log = new ActivityLog();
        for (int i = 0; i < ActivityLog.Capacity + 25; i++)
        {
            log.Record(T0.AddSeconds(i), "change", "Tower", added: 1);
        }
        JsonObject answer = log.Since(0, ActivityLog.Capacity);
        Assert.True(answer["lost"]!.GetValue<bool>());
        Assert.Equal(ActivityLog.Capacity, Entries(answer).Count);
        Assert.Equal(26, Entries(answer)[0]!["seq"]!.GetValue<long>());
        Assert.False(answer["more"]!.GetValue<bool>());
        JsonObject paged = log.Since(0, 10);
        Assert.True(paged["more"]!.GetValue<bool>());
    }

    [Fact]
    public void A_run_of_selections_in_one_document_keeps_only_the_last()
    {
        var log = new ActivityLog();
        log.Record(T0, "selection", "Tower", ids: new long[] { 1 }, count: 1);
        log.Record(T0, "selection", "Tower", ids: new long[] { 1, 2 }, count: 2);
        log.Record(T0, "selection", "Annex", ids: new long[] { 9 }, count: 1);
        JsonArray entries = Entries(log.Since(0, 10));
        Assert.Equal(2, entries.Count);
        Assert.Equal(2, entries[0]!["count"]!.GetValue<int>());
        Assert.Equal("Annex", entries[1]!["document"]!.GetValue<string>());
    }

    [Fact]
    public void Switched_off_it_records_nothing_and_forgets_what_it_had()
    {
        var log = new ActivityLog();
        log.Record(T0, "change", "Tower", added: 1);
        log.Enabled = false;
        Assert.Equal(0, log.Record(T0, "change", "Tower", added: 1));
        JsonObject answer = log.Since(0, 10);
        Assert.False(answer["enabled"]!.GetValue<bool>());
        Assert.Empty(Entries(answer));
        log.Enabled = true;
        Assert.True(log.Record(T0, "change", "Tower", added: 1) > 0);
    }

    [Fact]
    public void No_entry_carries_a_parameter_value_or_a_name_of_the_model()
    {
        var log = new ActivityLog();
        log.Record(T0, "change", "Tower", new[] { "Modify element attributes" }, modified: 1, ids: new long[] { 5 });
        JsonObject e = (JsonObject)Entries(log.Since(0, 10))[0]!;
        Assert.Equal(
            new[] { "seq", "utc", "kind", "document", "undo_names", "added", "modified", "deleted", "ids" }.OrderBy(k => k),
            e.Select(kv => kv.Key).OrderBy(k => k));
    }

    [Fact]
    public void The_setting_is_on_by_default_and_read_from_config_json()
    {
        Assert.True(RiftConfig.Default.WatchActivity);
        string path = System.IO.Path.Combine(System.IO.Path.GetTempPath(), "rift-activity-" + Guid.NewGuid().ToString("N") + ".json");
        try
        {
            System.IO.File.WriteAllText(path, "{\"watch_activity\": false}");
            Assert.False(RiftConfig.Load(path).WatchActivity);
        }
        finally
        {
            System.IO.File.Delete(path);
        }
    }
}
