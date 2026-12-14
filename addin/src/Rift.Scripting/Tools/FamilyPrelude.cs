// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using System.Reflection;
using System.Text;

using Rift.Scripting.Runs;

namespace Rift.Scripting.Tools;

/// <summary>
/// ADR-041: RIFT's family-authoring helpers (<c>Tools/_family.py</c>), installed once in the IronPython engine as the
/// module <c>rift_family</c>. Shipped code: the family tools and assistant scripts call it, it never runs code of theirs.
/// Before each run the engine gives it the run's <see cref="FamilyRunContext"/> as <c>rift_family._ctx</c>.
/// </summary>
public static class FamilyPrelude
{
    public const string ModuleName = "rift_family";
    public const string ResourceName = TypedToolCatalog.ResourcePrefix + "_family.py";

    public static string Source { get; } = Read();

    private static string Read()
    {
        using Stream? stream = typeof(FamilyPrelude).Assembly.GetManifestResourceStream(ResourceName);
        if (stream is null)
        {
            throw new InvalidOperationException("family prelude missing: " + ResourceName);
        }
        using var reader = new StreamReader(stream, Encoding.UTF8);
        return reader.ReadToEnd();
    }

    /// <summary>The <c>.rft</c> files under Revit's family template folder, every language subfolder included.</summary>
    public static string[] Templates(string root)
    {
        try
        {
            return string.IsNullOrEmpty(root) || !Directory.Exists(root)
                ? Array.Empty<string>()
                : Directory.GetFiles(root, "*.rft", SearchOption.AllDirectories);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            return Array.Empty<string>();
        }
    }

    public static FamilyRunContext Context(WritePermits permits, bool dryRun, IRunFiles? files = null) => new(dryRun, permits, File.Exists, Templates, files);
}

/// <summary>
/// What <c>rift_family</c> knows of the current run: a dry run writes no file; only declared paths may be written.
/// <paramref name="Files"/> (ADR-050) hands out the staging paths a save goes to and notes what a dry run would write;
/// null outside a modify run (then nothing can be saved).
/// </summary>
public sealed record FamilyRunContext(bool DryRun, WritePermits Writes, Func<string, bool> FileExists, Func<string, string[]> Templates,
    IRunFiles? Files = null);
