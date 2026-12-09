// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Text.Json.Nodes;
using System.Threading;

using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

using Rift.Core.Protocol;
using Rift.Scripting.Know;
using Rift.Scripting.Runs;

namespace Rift.Revit.Ops;

/// <summary>
/// ADR-043, domain <c>know</c>: <c>api.describe</c>, the add-in side of <c>describe_api</c>. It reads the metadata of the
/// Revit API assemblies this Revit has loaded (RevitAPI, RevitAPIUI and any other <c>RevitAPI*</c> assembly), so the
/// answer is always this Revit year's API; nothing is loaded for execution, nothing is invoked, no document is needed and
/// nothing is changed. Types of any other assembly are not described (<see cref="ApiCatalog"/>). The text of each type and
/// member (summary, parameters, exceptions, remarks, since) comes from the XML documentation Revit installs beside the
/// assembly (<see cref="ApiDocs"/>), read on this machine only.
/// </summary>
[DiscoveredToolHandler]
internal sealed class DescribeApiOp : IToolHandler
{
    public const string Describe = "api.describe";

    private static readonly string[] s_names = { Describe };
    private static readonly object s_gate = new();
    private static (string Key, ApiCatalog Catalog)? s_cache;

    private readonly RevitToolServices _services;

    public DescribeApiOp(RevitToolServices services) => _services = services;

    public string Prefix => "api.";

    public IEnumerable<string> Names => s_names;

    public bool MayWrite(string name, RequestEnvelope request) => false;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        if (name != Describe)
        {
            throw new OperationException(ErrorCodes.BadRequest, "tool " + name + " is not available (available: " + Describe + ")", refused: true);
        }
        ApiQuery query;
        try
        {
            query = ApiQuery.FromInputs(request.Args?["inputs"] as JsonObject);
            return Catalog().Describe(query);
        }
        catch (ArgumentException ex)
        {
            throw new OperationException(ErrorCodes.BadRequest, ex.Message, refused: true);
        }
    }

    /// <summary>The catalog of the API assemblies loaded now; rebuilt only when that set changes (an API assembly loaded later).</summary>
    private ApiCatalog Catalog()
    {
        string[] paths = LoadedApiAssemblies();
        string key = string.Join("|", paths);
        lock (s_gate)
        {
            if (s_cache is { } cached && cached.Key == key)
            {
                return cached.Catalog;
            }
            var assemblies = new List<ApiAssembly>();
            var docs = new Dictionary<string, ApiDocs>(StringComparer.OrdinalIgnoreCase);
            foreach (string path in paths)
            {
                try
                {
                    ApiAssembly assembly = ApiAssembly.Read(path);
                    assemblies.Add(assembly);
                    // The XML documentation Revit installs beside its API assemblies: read here, never shipped with RIFT.
                    if (ApiDocs.Beside(path) is { } doc)
                    {
                        docs[assembly.Name] = doc;
                    }
                }
                catch (Exception ex) when (ex is System.IO.IOException or UnauthorizedAccessException or BadImageFormatException)
                {
                    _services.Log.Write("describe_api: cannot read the metadata of " + System.IO.Path.GetFileName(path) + ": " + ex.Message);
                }
            }
            var catalog = ApiCatalog.ForRevit(assemblies, docs);
            s_cache = (key, catalog);
            return catalog;
        }
    }

    /// <summary>RevitAPI and RevitAPIUI first, then the other loaded <c>RevitAPI*</c> assemblies, by name.</summary>
    private static string[] LoadedApiAssemblies()
    {
        Assembly[] first = { typeof(Document).Assembly, typeof(UIApplication).Assembly };
        IEnumerable<Assembly> others = AppDomain.CurrentDomain.GetAssemblies()
            .Where(a => !a.IsDynamic && ApiCatalog.IsApiAssembly(a.GetName().Name) && !first.Contains(a))
            .OrderBy(a => a.GetName().Name, StringComparer.OrdinalIgnoreCase);
        return first.Concat(others)
            .Select(a => a.Location)
            .Where(p => !string.IsNullOrEmpty(p))
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToArray();
    }
}
