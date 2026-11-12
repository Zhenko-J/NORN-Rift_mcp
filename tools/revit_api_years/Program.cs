// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
// Revit API differences between the supported years (M8, domain years).
//
//   dotnet run --project tools/revit_api_years -- --write   regenerate addin/tests/Rift.Tests/ApiYears/revit-api-years.json
//   dotnet run --project tools/revit_api_years -- --check   exit 1 when the file is out of date
//
// For every supported year the file lists what the other supported years have and this year has not:
//   names   - a simple type or member name that exists in another year and nowhere in this one;
//   members - "Type.Member" (simple type name) that exists in another year, where the member name still exists on some
//             other type of this year (so a name-level scan would miss it).
// Public and protected types and members of RevitAPI.dll and RevitAPIUI.dll, read with System.Reflection.Metadata (no
// loading: the 2027 assemblies target .NET 10 and are read from .NET 8).
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.PortableExecutable;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

internal static class Program
{
    private const string Output = "addin/tests/Rift.Tests/ApiYears/revit-api-years.json";
    private const string PackagesProps = "addin/Directory.Packages.props";
    private static readonly string[] s_assemblies = { "RevitAPI", "RevitAPIUI" };

    private static int Main(string[] args)
    {
        bool write = args.Contains("--write");
        bool check = args.Contains("--check");
        if (write == check)
        {
            Console.Error.WriteLine("usage: dotnet run --project tools/revit_api_years -- --write | --check");
            return 2;
        }
        string root = FindRoot();
        SortedDictionary<int, string> versions = ReadVersions(Path.Combine(root, PackagesProps));
        string packages = Environment.GetEnvironmentVariable("NUGET_PACKAGES")
            ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".nuget", "packages");

        var surfaces = new SortedDictionary<int, HashSet<(string Type, string? Member)>>();
        foreach ((int year, string version) in versions)
        {
            var surface = new HashSet<(string, string?)>();
            foreach (string assembly in s_assemblies)
            {
                string folder = Path.Combine(packages, "nice3point.revit.api." + assembly.ToLowerInvariant(), version, "ref");
                string? dll = Directory.Exists(folder) ? Directory.GetFiles(folder, assembly + ".dll", SearchOption.AllDirectories).FirstOrDefault() : null;
                if (dll is null)
                {
                    Console.Error.WriteLine($"{assembly} {version} not found under {folder}: add [{version}] to the PackageDownload items of tools/revit_api_years/RevitApiYears.csproj, then run again.");
                    return 2;
                }
                Read(dll, surface);
            }
            surfaces[year] = surface;
        }

        string json = Render(versions, surfaces);
        string path = Path.Combine(root, Output);
        if (write)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            File.WriteAllText(path, json, new UTF8Encoding(false));
            Console.WriteLine("written: " + Output);
            return 0;
        }
        string current = File.Exists(path) ? File.ReadAllText(path).Replace("\r\n", "\n", StringComparison.Ordinal) : string.Empty;
        if (current == json)
        {
            Console.WriteLine(Output + " is up to date");
            return 0;
        }
        Console.Error.WriteLine(Output + " is out of date: dotnet run --project tools/revit_api_years -- --write");
        return 1;
    }

    private static string FindRoot()
    {
        for (var dir = new DirectoryInfo(Environment.CurrentDirectory); dir is not null; dir = dir.Parent)
        {
            if (File.Exists(Path.Combine(dir.FullName, "addin", "rift.sln")))
            {
                return dir.FullName;
            }
        }
        throw new InvalidOperationException("run from inside the repository (addin/rift.sln not found above the current folder)");
    }

    /// <summary>Year → package version, from the RiftRevitApiVersion lines of Directory.Packages.props.</summary>
    private static SortedDictionary<int, string> ReadVersions(string props)
    {
        var found = new SortedDictionary<int, string>();
        var line = new Regex(@"<RiftRevitApiVersion Condition=""'\$\(RevitVersion\)' == '(\d{4})'"">([^<]+)</RiftRevitApiVersion>");
        foreach (Match m in line.Matches(File.ReadAllText(props)))
        {
            found[int.Parse(m.Groups[1].Value, System.Globalization.CultureInfo.InvariantCulture)] = m.Groups[2].Value.Trim();
        }
        if (found.Count < 2)
        {
            throw new InvalidOperationException("fewer than two RiftRevitApiVersion lines in " + props);
        }
        return found;
    }

    private static void Read(string dll, HashSet<(string, string?)> surface)
    {
        using FileStream stream = File.OpenRead(dll);
        using var pe = new PEReader(stream);
        MetadataReader md = pe.GetMetadataReader();
        foreach (TypeDefinitionHandle th in md.TypeDefinitions)
        {
            TypeDefinition t = md.GetTypeDefinition(th);
            TypeAttributes visibility = t.Attributes & TypeAttributes.VisibilityMask;
            if (visibility != TypeAttributes.Public && visibility != TypeAttributes.NestedPublic)
            {
                continue;
            }
            string type = md.GetString(t.Name);
            int tick = type.IndexOf('`', StringComparison.Ordinal);
            if (tick > 0)
            {
                type = type[..tick];
            }
            surface.Add((type, null));
            foreach (MethodDefinitionHandle h in t.GetMethods())
            {
                MethodDefinition m = md.GetMethodDefinition(h);
                if (Visible(m.Attributes))
                {
                    string name = md.GetString(m.Name);
                    if (name.StartsWith('.') || name.Contains('.', StringComparison.Ordinal))
                    {
                        continue; // constructors and explicit interface implementations
                    }
                    if (name.StartsWith("get_", StringComparison.Ordinal) || name.StartsWith("set_", StringComparison.Ordinal)
                        || name.StartsWith("add_", StringComparison.Ordinal) || name.StartsWith("remove_", StringComparison.Ordinal))
                    {
                        continue; // accessors: their property or event is listed below
                    }
                    surface.Add((type, name));
                }
            }
            foreach (PropertyDefinitionHandle h in t.GetProperties())
            {
                PropertyDefinition p = md.GetPropertyDefinition(h);
                PropertyAccessors a = p.GetAccessors();
                MethodDefinitionHandle accessor = a.Getter.IsNil ? a.Setter : a.Getter;
                if (!accessor.IsNil && Visible(md.GetMethodDefinition(accessor).Attributes))
                {
                    surface.Add((type, md.GetString(p.Name)));
                }
            }
            foreach (FieldDefinitionHandle h in t.GetFields())
            {
                FieldDefinition f = md.GetFieldDefinition(h);
                FieldAttributes access = f.Attributes & FieldAttributes.FieldAccessMask;
                string name = md.GetString(f.Name);
                if ((access == FieldAttributes.Public || access == FieldAttributes.Family) && name != "value__")
                {
                    surface.Add((type, name));
                }
            }
            foreach (EventDefinitionHandle h in t.GetEvents())
            {
                surface.Add((type, md.GetString(md.GetEventDefinition(h).Name)));
            }
        }
    }

    private static bool Visible(MethodAttributes attributes)
    {
        MethodAttributes access = attributes & MethodAttributes.MemberAccessMask;
        return access == MethodAttributes.Public || access == MethodAttributes.Family || access == MethodAttributes.FamORAssem;
    }

    private static string Render(SortedDictionary<int, string> versions, SortedDictionary<int, HashSet<(string Type, string? Member)>> surfaces)
    {
        var names = surfaces.ToDictionary(kv => kv.Key, kv => kv.Value.Select(e => e.Member ?? e.Type).ToHashSet(StringComparer.Ordinal));
        using var buffer = new MemoryStream();
        using (var w = new Utf8JsonWriter(buffer, new JsonWriterOptions { Indented = true }))
        {
            w.WriteStartObject();
            w.WriteString("generated_by", "dotnet run --project tools/revit_api_years -- --write");
            w.WriteStartObject("packages");
            foreach ((int year, string version) in versions)
            {
                w.WriteString(year.ToString(System.Globalization.CultureInfo.InvariantCulture), version);
            }
            w.WriteEndObject();
            w.WriteStartObject("absent");
            foreach (int year in surfaces.Keys)
            {
                var otherNames = new HashSet<string>(StringComparer.Ordinal);
                var otherMembers = new HashSet<(string Type, string? Member)>();
                foreach (int other in surfaces.Keys.Where(y => y != year))
                {
                    otherNames.UnionWith(names[other]);
                    otherMembers.UnionWith(surfaces[other].Where(e => e.Member is not null));
                }
                w.WriteStartObject(year.ToString(System.Globalization.CultureInfo.InvariantCulture));
                w.WriteStartArray("names");
                foreach (string n in otherNames.Where(n => !names[year].Contains(n)).OrderBy(n => n, StringComparer.Ordinal))
                {
                    w.WriteStringValue(n);
                }
                w.WriteEndArray();
                w.WriteStartArray("members");
                foreach (string m in otherMembers
                    .Where(e => !surfaces[year].Contains(e) && names[year].Contains(e.Member!) && surfaces[year].Contains((e.Type, null)))
                    .Select(e => e.Type + "." + e.Member).Distinct().OrderBy(s => s, StringComparer.Ordinal))
                {
                    w.WriteStringValue(m);
                }
                w.WriteEndArray();
                w.WriteEndObject();
            }
            w.WriteEndObject();
            w.WriteEndObject();
        }
        return Encoding.UTF8.GetString(buffer.ToArray()).Replace("\r\n", "\n", StringComparison.Ordinal) + "\n";
    }
}
