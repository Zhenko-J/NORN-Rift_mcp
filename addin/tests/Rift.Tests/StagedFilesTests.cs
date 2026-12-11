// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

using Xunit;

using Rift.Scripting.Runs;

namespace Rift.Tests;

/// <summary>
/// ADR-050 (revises ADR-041 §1): an owned document is saved to a staging path of the run; the guard moves the staged file
/// to its declared target only when the run is kept, and deletes the staging folder whatever happened.
/// </summary>
public sealed class StagedFilesTests
{
    private static readonly string Lib = string.Join("\\", "C:", "lib");
    private static readonly string Table = Lib + "\\Table.rfa";
    private static readonly string Root = string.Join("\\", "C:", "tmp", "stage", "r1");

    /// <summary>A disk in memory: files with their content, folders created and deleted.</summary>
    private sealed class FakeDisk : IStagingDisk
    {
        public Dictionary<string, string> Files { get; } = new(StringComparer.OrdinalIgnoreCase);

        public List<string> Deleted { get; } = new();

        public bool FailMoves { get; set; }

        /// <summary>Thrown by Move or DeleteDirectory, whatever its type (a disk can throw more than IOException).</summary>
        public Exception? MoveThrows { get; set; }

        public Exception? DeleteThrows { get; set; }

        public bool Exists(string path) => Files.ContainsKey(path);

        public void CreateDirectory(string path)
        {
        }

        public void Move(string source, string destination, bool overwrite)
        {
            if (MoveThrows is not null)
            {
                throw MoveThrows;
            }
            if (FailMoves || (!overwrite && Files.ContainsKey(destination)))
            {
                throw new IOException("move refused");
            }
            Files[destination] = Files[source];
            Files.Remove(source);
        }

        public void DeleteDirectory(string path)
        {
            if (DeleteThrows is not null)
            {
                throw DeleteThrows;
            }
            Deleted.Add(path);
            foreach (string f in Files.Keys.Where(k => k.StartsWith(path + "\\", StringComparison.OrdinalIgnoreCase)).ToList())
            {
                Files.Remove(f);
            }
        }
    }

    private static (OwnedDocuments Owned, FakeDisk Disk) Make(bool dryRun = false, params string[] writes)
    {
        var disk = new FakeDisk();
        var owned = new OwnedDocuments(WritePermits.Of(writes.Length == 0 ? new[] { Table } : writes), dryRun, disk, Root);
        owned.Note("fam", "Family1", OwnedHow.Created);
        return (owned, disk);
    }

    /// <summary>What Revit does when the guard lets a save-as through: the pre-event, then the file on disk.</summary>
    private static void RevitSavesAs(OwnedDocuments owned, FakeDisk disk, string path, string content = "new")
    {
        Assert.Equal(SaveAsDecision.Allowed, owned.DecideSaveAs("fam", path));
        owned.Saved("fam", path);
        disk.Files[path] = content;
    }

    [Fact]
    public void A_staged_family_reaches_its_target_only_when_the_run_is_kept()
    {
        (OwnedDocuments owned, FakeDisk disk) = Make();
        string staged = owned.Stage(Table, overwrite: false);
        Assert.StartsWith(Root + "\\", staged, StringComparison.OrdinalIgnoreCase);
        Assert.EndsWith("\\Table.rfa", staged, StringComparison.OrdinalIgnoreCase);
        RevitSavesAs(owned, disk, staged);
        Assert.False(disk.Exists(Table));
        Assert.Equal(new FileWrite(Table, false, false), Assert.Single(owned.Files));

        Assert.Empty(owned.Settle(kept: true));
        Assert.Equal("new", disk.Files[Table]);
        Assert.Equal(new FileWrite(Table, false, true), Assert.Single(owned.Files));
        Assert.Equal(Table, owned.Report.Single().SavedTo);
        Assert.Contains(Root, disk.Deleted);
    }

    /// <summary>Discarded, failed script, Revit failure, dry run: the guard settles with kept = false in each case.</summary>
    [Fact]
    public void A_run_not_kept_leaves_the_existing_library_file_untouched()
    {
        (OwnedDocuments owned, FakeDisk disk) = Make();
        disk.Files[Table] = "original";
        string staged = owned.Stage(Table, overwrite: true);
        RevitSavesAs(owned, disk, staged);

        Assert.Empty(owned.Settle(kept: false));
        Assert.Equal("original", disk.Files[Table]);
        Assert.False(disk.Exists(staged));
        Assert.Equal(new FileWrite(Table, true, false), Assert.Single(owned.Files));
        Assert.Null(owned.Report.Single().SavedTo);
        Assert.Contains(Root, disk.Deleted);
    }

    [Fact]
    public void A_kept_overwrite_replaces_the_existing_file()
    {
        (OwnedDocuments owned, FakeDisk disk) = Make();
        disk.Files[Table] = "original";
        RevitSavesAs(owned, disk, owned.Stage(Table, overwrite: true));
        Assert.Empty(owned.Settle(kept: true));
        Assert.Equal("new", disk.Files[Table]);
        Assert.Equal(new FileWrite(Table, true, true), Assert.Single(owned.Files));
    }

    [Fact]
    public void Saving_straight_to_a_declared_path_outside_a_dry_run_is_blocked()
    {
        (OwnedDocuments owned, _) = Make();
        Assert.Equal(SaveAsDecision.StagingRequired, owned.DecideSaveAs("fam", Table));
        Assert.Empty(owned.Files);
    }

    [Fact]
    public void A_staged_path_of_a_user_document_is_still_not_owned()
    {
        (OwnedDocuments owned, _) = Make();
        string staged = owned.Stage(Table, overwrite: false);
        Assert.Equal(SaveAsDecision.NotOwned, owned.DecideSaveAs("project", staged));
    }

    [Fact]
    public void A_save_revit_did_not_write_is_reported_and_nothing_moves()
    {
        (OwnedDocuments owned, FakeDisk disk) = Make();
        string staged = owned.Stage(Table, overwrite: false);
        owned.DecideSaveAs("fam", staged);
        owned.Saved("fam", staged);   // the pre-event passed, the save itself failed: no file
        Assert.Equal(new[] { "file_not_saved" }, owned.Settle(kept: true));
        Assert.False(disk.Exists(Table));
        Assert.False(Assert.Single(owned.Files).Written);
    }

    [Fact]
    public void A_target_that_appeared_during_the_run_is_never_replaced()
    {
        (OwnedDocuments owned, FakeDisk disk) = Make();
        RevitSavesAs(owned, disk, owned.Stage(Table, overwrite: false));
        disk.Files[Table] = "someone else's";
        Assert.Equal(new[] { "file_appeared" }, owned.Settle(kept: true));
        Assert.Equal("someone else's", disk.Files[Table]);
        Assert.False(Assert.Single(owned.Files).Written);
    }

    [Fact]
    public void A_move_that_fails_is_reported_not_written()
    {
        (OwnedDocuments owned, FakeDisk disk) = Make();
        RevitSavesAs(owned, disk, owned.Stage(Table, overwrite: false));
        disk.FailMoves = true;
        Assert.Equal(new[] { "file_move_failed" }, owned.Settle(kept: true));
        Assert.False(Assert.Single(owned.Files).Written);
    }

    [Fact]
    public void A_security_error_while_moving_is_a_note_and_the_staging_folder_still_goes()
    {
        (OwnedDocuments owned, FakeDisk disk) = Make();
        RevitSavesAs(owned, disk, owned.Stage(Table, overwrite: false));
        disk.MoveThrows = new System.Security.SecurityException("denied");
        Assert.Equal(new[] { "file_move_failed" }, owned.Settle(kept: true));
        Assert.False(Assert.Single(owned.Files).Written);
        Assert.Contains(Root, disk.Deleted);
    }

    [Fact]
    public void A_staging_folder_that_cannot_be_deleted_for_any_reason_is_a_guard_note()
    {
        (OwnedDocuments owned, FakeDisk disk) = Make();
        owned.Stage(Table, overwrite: false);
        disk.DeleteThrows = new System.Security.SecurityException("denied");
        Assert.Equal(new[] { "staging_cleanup_failed" }, owned.Settle(kept: false));
    }

    [Fact]
    public void Staging_refuses_an_undeclared_path_a_dry_run_and_an_existing_file_without_overwrite()
    {
        (OwnedDocuments owned, FakeDisk disk) = Make();
        Assert.Throws<InvalidOperationException>(() => owned.Stage(Lib + "\\Other.rfa", overwrite: true));
        disk.Files[Table] = "original";
        Assert.Throws<InvalidOperationException>(() => owned.Stage(Table, overwrite: false));
        (OwnedDocuments dry, _) = Make(dryRun: true);
        Assert.Throws<InvalidOperationException>(() => dry.Stage(Table, overwrite: true));
    }

    [Fact]
    public void A_temporary_file_is_allowed_in_a_dry_run_never_reported_and_deleted()
    {
        (OwnedDocuments owned, FakeDisk disk) = Make(dryRun: true);
        string scratch = owned.Scratch("Desk.rfa");
        Assert.StartsWith(Root + "\\", scratch, StringComparison.OrdinalIgnoreCase);
        RevitSavesAs(owned, disk, scratch);
        Assert.Empty(owned.Settle(kept: false));
        Assert.Empty(owned.Files);
        Assert.False(disk.Exists(scratch));
        Assert.Throws<InvalidOperationException>(() => owned.Scratch("..\\Desk.rfa"));
        Assert.Throws<InvalidOperationException>(() => owned.Scratch("Desk.txt"));
    }

    [Fact]
    public void A_dry_run_record_announces_an_existing_file_for_the_overwrite_agreement()
    {
        (OwnedDocuments owned, FakeDisk disk) = Make(dryRun: true);
        disk.Files[Table] = "original";
        Assert.True(owned.Record(Table));
        Assert.Equal(new FileWrite(Table, true, false), Assert.Single(owned.Files));
        Assert.Throws<InvalidOperationException>(() => owned.Record(Lib + "\\Other.rfa"));
    }

    [Fact]
    public void Settling_twice_moves_nothing_more_and_nothing_is_staged_after()
    {
        (OwnedDocuments owned, FakeDisk disk) = Make();
        RevitSavesAs(owned, disk, owned.Stage(Table, overwrite: false));
        owned.Settle(kept: false);
        Assert.Empty(owned.Settle(kept: true));
        Assert.False(disk.Exists(Table));
        Assert.Throws<InvalidOperationException>(() => owned.Stage(Table, overwrite: false));
    }

    [Fact]
    public void The_real_disk_moves_next_to_the_target_then_replaces_it()
    {
        string dir = Path.Combine(Path.GetTempPath(), "rift-test-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(dir);
        try
        {
            string from = Path.Combine(dir, "staged.rfa");
            string to = Path.Combine(dir, "Table.rfa");
            File.WriteAllText(from, "new");
            File.WriteAllText(to, "original");
            var disk = new StagingDisk();
            Assert.Throws<IOException>(() => disk.Move(from, to, overwrite: false));
            Assert.Equal("original", File.ReadAllText(to));
            disk.Move(from, to, overwrite: true);
            Assert.Equal("new", File.ReadAllText(to));
            Assert.Equal(new[] { "Table.rfa", "staged.rfa" }, Directory.GetFiles(dir).Select(Path.GetFileName).OrderBy(n => n, StringComparer.Ordinal));
        }
        finally
        {
            Directory.Delete(dir, recursive: true);
        }
    }

    [Fact]
    public void A_copy_that_fails_leaves_no_temporary_file_beside_the_target()
    {
        // A partial copy cannot be provoked here; a copy that fails (unreadable source) goes through the same cleanup.
        string dir = Path.Combine(Path.GetTempPath(), "rift-test-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(dir);
        try
        {
            string from = Path.Combine(dir, "staged.rfa");
            string to = Path.Combine(dir, "Table.rfa");
            File.WriteAllText(from, "new");
            File.WriteAllText(to, "original");
            using (new FileStream(from, FileMode.Open, FileAccess.Read, FileShare.None))
            {
                Assert.ThrowsAny<IOException>(() => new StagingDisk().Move(from, to, overwrite: true));
            }
            Assert.Equal("original", File.ReadAllText(to));
            Assert.Equal(new[] { "Table.rfa", "staged.rfa" }, Directory.GetFiles(dir).Select(Path.GetFileName).OrderBy(n => n, StringComparer.Ordinal));
        }
        finally
        {
            Directory.Delete(dir, recursive: true);
        }
    }
}
