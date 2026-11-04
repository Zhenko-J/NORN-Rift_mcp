// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;

namespace Rift.Scripting.Runs;

/// <summary>
/// ADR-041 §2: the files a modify run may write by saving-as a document it owns. Tranche 1 of family authoring ships only
/// <see cref="None"/>; the paths come from <c>args.writes</c> in a later tranche.
/// </summary>
public sealed class WritePermits
{
    private readonly string[] _paths;

    private WritePermits(IEnumerable<string> paths)
    {
        _paths = paths.ToArray();
    }

    /// <summary>Nothing may be written.</summary>
    public static WritePermits None { get; } = new(Array.Empty<string>());

    public IReadOnlyList<string> Paths => _paths;

    public bool Allows(string path) => _paths.Any(p => string.Equals(p, path, StringComparison.OrdinalIgnoreCase));
}
