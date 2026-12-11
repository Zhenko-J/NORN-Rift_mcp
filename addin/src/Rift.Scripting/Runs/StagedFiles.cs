// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;

namespace Rift.Scripting.Runs;

/// <summary>
/// ADR-050: what <c>rift_family</c> asks the run for the files it writes. A document owned by the run is saved-as only to a
/// staging path the run hands out; the guard moves a staged file to its declared target only once the run is kept, and
/// deletes the staging folder whatever happened.
/// </summary>
public interface IRunFiles
{
    /// <summary>
    /// The staging path for a declared <paramref name="target"/> (<c>args.writes</c>). Throws when the path was not
    /// declared, during a dry run, or when the target exists and <paramref name="overwrite"/> is false.
    /// </summary>
    string Stage(string target, bool overwrite);

    /// <summary>A staging path for a temporary file named <paramref name="fileName"/> (a family renamed before loading), deleted at the end; allowed in a dry run.</summary>
    string Scratch(string fileName);

    /// <summary>Dry run: notes the declared file the run would write and returns whether it exists (so the receipt announces an overwrite).</summary>
    bool Record(string path);
}

/// <summary>The disk operations behind staging, replaced in tests.</summary>
public interface IStagingDisk
{
    bool Exists(string path);

    void CreateDirectory(string path);

    /// <summary>Puts <paramref name="source"/> at <paramref name="destination"/>; replaces an existing file only when <paramref name="overwrite"/>.</summary>
    void Move(string source, string destination, bool overwrite);

    void DeleteDirectory(string path);
}

/// <summary>The real disk. A move copies next to the target first, then renames on the target's volume, so the target is never half-written.</summary>
public sealed class StagingDisk : IStagingDisk
{
    private readonly Func<string, bool> _exists;

    public StagingDisk(Func<string, bool>? exists = null)
    {
        _exists = exists ?? File.Exists;
    }

    public bool Exists(string path) => _exists(path);

    public void CreateDirectory(string path) => Directory.CreateDirectory(path);

    public void Move(string source, string destination, bool overwrite)
    {
        if (!overwrite && File.Exists(destination))
        {
            throw new IOException("the target exists");
        }
        string sibling = destination + ".rift-" + Guid.NewGuid().ToString("N")[..8] + ".tmp";
        try
        {
            // A copy that fails half-way may leave a partial sibling: it is cleaned like a failed rename.
            File.Copy(source, sibling, overwrite: false);
            File.Move(sibling, destination, overwrite);
        }
        catch
        {
            TryDelete(sibling);
            throw;
        }
    }

    public void DeleteDirectory(string path)
    {
        if (Directory.Exists(path))
        {
            Directory.Delete(path, recursive: true);
        }
    }

    private static void TryDelete(string path)
    {
        try
        {
            File.Delete(path);
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            // Best effort, never masking the failure of the move itself: the staged copy stays beside the target with a .tmp name; the target itself is untouched.
        }
    }
}
