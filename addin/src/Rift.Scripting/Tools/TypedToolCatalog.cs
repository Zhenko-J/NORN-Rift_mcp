// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;

namespace Rift.Scripting.Tools;

/// <summary>One typed tool (M3, ADR-032): its name, whether it writes, and its embedded Python source (prelude included).</summary>
/// <param name="Deletes">A write that deletes (<c># rift-tool: write deletes</c>): in Heimdall the server asks the user's
/// agreement in the chat before keeping it (ADR-037); the add-in runs it like any other write.</param>
/// <param name="RunsAsAgent">ADR-041: a tool that executes a <c>body</c> written by the assistant (<c># rift-tool: write agent</c>) runs with
/// the assistant's trust, so that the body is checked and restricted like any assistant script in Heimdall.</param>
public sealed record TypedTool(string Name, bool Writes, string Source, bool Deletes = false, bool RunsAsAgent = false);

/// <summary>
/// The typed tools shipped with the add-in, embedded as <c>Rift.Scripting.Tools.&lt;name&gt;.py</c> resources. The first line
/// of each script declares <c># rift-tool: read</c>, <c># rift-tool: write</c> or <c># rift-tool: write deletes</c> (a write that
/// deletes, agreed in the chat in Heimdall); <c>_common.py</c> is prepended to every
/// source (helpers: ids, names, categories, parameters in millimetres, <c>tx()</c>). Built once, read-only.
/// </summary>
public sealed class TypedToolCatalog
{
    public const string ResourcePrefix = "Rift.Scripting.Tools.";

    /// <summary>ADR-038: AutoCAD's typed tools (<c>Tools/AutoCad/*.py</c>, all named <c>acad_*</c>), under their own prefix.</summary>
    public const string AcadResourcePrefix = "Rift.Scripting.AcadTools.";
    public const string CommonName = "_common";

    private readonly Dictionary<string, TypedTool> _byName;

    public TypedToolCatalog(IEnumerable<TypedTool> tools, int preludeLines = 0)
    {
        ArgumentNullException.ThrowIfNull(tools);
        _byName = tools.ToDictionary(t => t.Name, StringComparer.Ordinal);
        Prelude = preludeLines;
    }

    /// <summary>Number of lines of this catalogue's own prelude (each host has one).</summary>
    public int Prelude { get; }

    public static TypedToolCatalog Default { get; } = Load(typeof(TypedToolCatalog).Assembly);

    public IReadOnlyCollection<TypedTool> All => _byName.Values;

    public IEnumerable<string> Names => _byName.Keys.OrderBy(n => n, StringComparer.Ordinal);

    public TypedTool? Find(string name) => _byName.TryGetValue(name, out TypedTool? t) ? t : null;

    /// <summary>Number of prelude lines, so that a line reported by the engine can be mapped back to the tool's own file.</summary>
    public static int PreludeLines { get; private set; }

    public static TypedToolCatalog Load(Assembly assembly)
    {
        TypedToolCatalog revit = Load(assembly, HostProfile.Revit);
        PreludeLines = revit.Prelude;
        return revit;
    }

    /// <summary>The typed tools of host <paramref name="profile"/> (ADR-038): Revit's, or AutoCAD's <c>acad_*</c> tools.</summary>
    public static TypedToolCatalog Load(Assembly assembly, HostProfile profile)
    {
        ArgumentNullException.ThrowIfNull(assembly);
        ArgumentNullException.ThrowIfNull(profile);
        string prefix = profile.Name == HostProfile.Revit.Name ? ResourcePrefix : AcadResourcePrefix;
        string common = Read(assembly, prefix + CommonName + ".py")
            ?? throw new InvalidOperationException("typed tool prelude missing: " + prefix + CommonName + ".py");
        int preludeLines = common.Split('\n').Length;
        var tools = new List<TypedTool>();
        foreach (string resource in assembly.GetManifestResourceNames().Where(r => r.StartsWith(prefix, StringComparison.Ordinal) && r.EndsWith(".py", StringComparison.Ordinal)))
        {
            string name = resource[prefix.Length..^3];
            if (name == CommonName || name.StartsWith('_'))
            {
                continue;   // preludes (_common, _family) are not tools
            }
            string body = Read(assembly, resource)!;
            string head = body.Split('\n', 2)[0].Trim();
            (bool writes, bool deletes, bool agent) = head switch
            {
                "# rift-tool: write deletes" => (true, true, false),
                "# rift-tool: write agent" => (true, false, true),
                "# rift-tool: write" => (true, false, false),
                "# rift-tool: read" => (false, false, false),
                _ => throw new InvalidOperationException("typed tool " + name + " must start with '# rift-tool: read', '# rift-tool: write', '# rift-tool: write deletes' or '# rift-tool: write agent'"),
            };
            tools.Add(new TypedTool(name, writes, common + "\n" + body, deletes, agent));
        }
        return new TypedToolCatalog(tools, preludeLines);
    }

    private static string? Read(Assembly assembly, string resource)
    {
        using Stream? stream = assembly.GetManifestResourceStream(resource);
        if (stream is null)
        {
            return null;
        }
        using var reader = new StreamReader(stream, Encoding.UTF8);
        return reader.ReadToEnd();
    }
}
