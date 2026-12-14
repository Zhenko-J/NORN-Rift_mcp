// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Buffers;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

using Rift.Scripting.CSharp;

namespace Rift.Scripting.Know;

/// <summary>The arguments of <c>describe_api</c>, already bounded.</summary>
/// <param name="Name">A type (full or short name, any case), a namespace, or part of a type name.</param>
/// <param name="MemberLike">Only the members whose name contains this text (any case; <c>*</c> and <c>?</c> are wildcards).</param>
/// <param name="MemberKind">Only this kind: constructor, method, property, field, event or value.</param>
/// <param name="Inherited">Include the members inherited from API base types.</param>
/// <param name="Limit">Members (or types) per page, 1–500.</param>
/// <param name="Offset">First member (or type) of the page.</param>
/// <param name="Docs">The documentation shown: <c>none</c>, <c>summary</c> (default for a type) or <c>full</c> (default for <c>Type.Member</c>).</param>
public sealed record ApiQuery(string Name, string? MemberLike = null, string? MemberKind = null, bool Inherited = true, int Limit = 100, int Offset = 0, string? Docs = null)
{
    public const int MaxLimit = 500;

    /// <summary>The query in a request's <c>inputs</c> (<c>name</c>, <c>member_like</c>, <c>member_kind</c>, <c>inherited</c>, <c>limit</c>, <c>offset</c>, <c>docs</c>).</summary>
    public static ApiQuery FromInputs(JsonObject? inputs)
    {
        string name = Text(inputs, "name") ?? throw new ArgumentException("name is required: a type, a namespace, or part of a type name");
        bool inherited = inputs?["inherited"] is not JsonValue i || !i.TryGetValue(out bool b) || b;
        return new ApiQuery(name, Text(inputs, "member_like"), Text(inputs, "member_kind"), inherited,
            Math.Clamp(Number(inputs, "limit") ?? 100, 1, MaxLimit), Math.Max(0, Number(inputs, "offset") ?? 0), Text(inputs, "docs"));
    }

    private static string? Text(JsonObject? inputs, string key) =>
        inputs?[key] is JsonValue v && v.TryGetValue(out string? s) && !string.IsNullOrWhiteSpace(s) ? s.Trim() : null;

    private static int? Number(JsonObject? inputs, string key) =>
        inputs?[key] is JsonValue v ? (v.TryGetValue(out int n) ? n : v.TryGetValue(out long l) ? (int)Math.Clamp(l, int.MinValue, int.MaxValue) : null) : null;
}

/// <summary>
/// ADR-043, domain <c>know</c>: what <c>describe_api</c> answers, from the public metadata of the API assemblies only
/// (<see cref="ApiAssembly"/>): a type's kind, base type, constructors, every overload of its methods with parameters and
/// return type, properties with get/set, fields, events, enumeration values with their integers, and, per member, whether
/// the script policy refuses it to assistant scripts in Heimdall (<see cref="HostProfile"/>, the add-in's own tables) or
/// whether the guard blocks it during a run. Anything outside these assemblies is not described: this is not a general
/// reflection oracle. Pure: no Revit, testable on the reference assembly.
/// </summary>
public sealed class ApiCatalog
{
    /// <summary>The types whose events the add-in refuses by name in scripts (the same list as the Revit host's).</summary>
    public static readonly IReadOnlyList<string> EventSources = new[]
    {
        "Autodesk.Revit.UI.UIApplication", "Autodesk.Revit.UI.UIControlledApplication",
        "Autodesk.Revit.ApplicationServices.Application", "Autodesk.Revit.ApplicationServices.ControlledApplication",
        "Autodesk.Revit.DB.Document", "Autodesk.Revit.UI.UIDocument",
    };

    /// <summary>Assembly names <c>describe_api</c> may describe: Revit's API assemblies (RevitAPI, RevitAPIUI, RevitAPIIFC…).</summary>
    public static bool IsApiAssembly(string? simpleName) =>
        simpleName is not null && simpleName.StartsWith("RevitAPI", StringComparison.OrdinalIgnoreCase);

    private static readonly SearchValues<char> s_wildcards = SearchValues.Create("*?");
    private static readonly SearchValues<char> s_generic = SearchValues.Create("<`");

    private readonly IReadOnlyList<ApiAssembly> _assemblies;
    private readonly Dictionary<string, ApiType> _byFull;
    private readonly Dictionary<string, List<ApiType>> _byShort;
    private readonly Dictionary<string, List<ApiType>> _byNamespace;
    private readonly HostProfile _profile;
    private readonly IReadOnlyDictionary<string, ApiDocs> _docs;

    /// <param name="assemblies">The API assemblies described.</param>
    /// <param name="profile">The host's script policy.</param>
    /// <param name="docs">The XML documentation read beside each assembly, by assembly name (<see cref="ApiDocs.Beside"/>); an assembly without one is described without text.</param>
    public ApiCatalog(IEnumerable<ApiAssembly> assemblies, HostProfile profile, IReadOnlyDictionary<string, ApiDocs>? docs = null)
    {
        ArgumentNullException.ThrowIfNull(assemblies);
        ArgumentNullException.ThrowIfNull(profile);
        _docs = docs ?? new Dictionary<string, ApiDocs>();
        _assemblies = assemblies.ToArray();
        _byFull = new Dictionary<string, ApiType>(StringComparer.OrdinalIgnoreCase);
        _byShort = new Dictionary<string, List<ApiType>>(StringComparer.OrdinalIgnoreCase);
        _byNamespace = new Dictionary<string, List<ApiType>>(StringComparer.OrdinalIgnoreCase);
        foreach (ApiType t in _assemblies.SelectMany(a => a.Types))
        {
            _byFull.TryAdd(t.FullName, t);
            _byFull.TryAdd(Bare(t.FullName), t);
            Add(_byShort, Bare(t.Name), t);
            if (t.Name.Contains('.', StringComparison.Ordinal))
            {
                Add(_byShort, Bare(t.Name.Split('.')[^1]), t);
            }
            Add(_byNamespace, t.Namespace, t);
        }
        _profile = profile.WithEvents(EventSources
            .Select(Find)
            .Where(t => t is not null)
            .SelectMany(t => t!.Members.Where(m => m.Kind == ApiMemberKind.Event).Select(m => m.Name)));
    }

    /// <summary>A catalog with the Revit host's policy (<see cref="HostProfile.Revit"/>).</summary>
    public static ApiCatalog ForRevit(IEnumerable<ApiAssembly> assemblies, IReadOnlyDictionary<string, ApiDocs>? docs = null) =>
        new(assemblies, HostProfile.Revit, docs);

    public IReadOnlyList<ApiAssembly> Assemblies => _assemblies;

    /// <summary>The assemblies whose XML documentation was found, by name.</summary>
    public IReadOnlyDictionary<string, ApiDocs> Docs => _docs;

    /// <summary>The names the script policy refuses (Heimdall), events of the loaded API included.</summary>
    public IReadOnlySet<string> Refused => _profile.Refused;

    /// <summary>A type by full name (dots or <c>+</c> for nested types, generic arity optional), any case; null when unknown.</summary>
    public ApiType? Find(string fullName)
    {
        ArgumentNullException.ThrowIfNull(fullName);
        string key = Bare(fullName.Trim().Replace('+', '.'));
        return _byFull.TryGetValue(key, out ApiType? t) ? t : null;
    }

    /// <summary>The members of <paramref name="type"/>, its API base types' after its own (a redeclared member hides the base one).</summary>
    public IReadOnlyList<(ApiMember Member, ApiType DeclaredIn)> MembersOf(ApiType type, bool inherited)
    {
        ArgumentNullException.ThrowIfNull(type);
        var list = new List<(ApiMember, ApiType)>();
        var seen = new HashSet<string>(StringComparer.Ordinal);
        var visited = new HashSet<ApiType>();
        for (ApiType? t = type; t is not null && visited.Add(t); t = inherited && t.BaseFullName is not null ? Find(t.BaseFullName) : null)
        {
            foreach (ApiMember m in t.Members)
            {
                if (t != type && m.Kind == ApiMemberKind.Constructor)
                {
                    continue;
                }
                string key = m.Kind + ":" + m.Name + "(" + string.Join(",", m.Parameters.Select(p => p.Type)) + ")";
                if (seen.Add(key))
                {
                    list.Add((m, t));
                }
            }
            if (!inherited)
            {
                break;
            }
        }
        return list;
    }

    /// <summary>The answer of <c>describe_api</c> for <paramref name="query"/>.</summary>
    public JsonObject Describe(ApiQuery query)
    {
        ArgumentNullException.ThrowIfNull(query);
        string name = (query.Name ?? string.Empty).Trim();
        if (name.Length == 0)
        {
            throw new ArgumentException("name is required: a type, a namespace, or part of a type name");
        }
        int limit = Math.Clamp(query.Limit, 1, ApiQuery.MaxLimit);
        int offset = Math.Max(0, query.Offset);
        ApiMemberKind? kind = ParseKind(query.MemberKind);
        _ = ParseDocs(query.Docs);

        ApiType? exact = Find(name);
        if (exact is not null)
        {
            return DescribeType(exact, query with { Limit = limit, Offset = offset }, kind);
        }
        if (_byShort.TryGetValue(Bare(name), out List<ApiType>? shorts))
        {
            if (shorts.Count == 1)
            {
                return DescribeType(shorts[0], query with { Limit = limit, Offset = offset }, kind);
            }
            return TypeList("ambiguous", name, shorts, limit, offset,
                "several API types have this name: call again with the full name");
        }
        int dot = name.LastIndexOf('.');
        if (dot > 0 && dot < name.Length - 1 && string.IsNullOrWhiteSpace(query.MemberLike) && !_byNamespace.ContainsKey(name))
        {
            // "Type.Member": that member of the type (every overload).
            string owner = name[..dot];
            string member = name[(dot + 1)..];
            ApiType? t = Find(owner);
            List<ApiType> owners = t is not null ? new List<ApiType> { t }
                : _byShort.TryGetValue(Bare(owner), out List<ApiType>? o) ? o : new List<ApiType>();
            if (owners.Count > 1)
            {
                // A short name shared by several types (Document, Application): the ones that have the member.
                List<ApiType> having = owners.Where(c => MembersOf(c, query.Inherited).Any(x => string.Equals(x.Member.Name.Split('<')[0], member, StringComparison.OrdinalIgnoreCase))).ToList();
                owners = having.Count > 0 ? having : owners;
            }
            if (owners.Count > 1)
            {
                return TypeList("ambiguous", name, owners, limit, offset, "several API types of this name have " + member + ": call again with the full name");
            }
            if (owners.Count == 1)
            {
                JsonObject one = DescribeType(owners[0], query with { MemberLike = "^" + member + "$", Limit = limit, Offset = offset, Docs = query.Docs ?? "full" }, kind);
                one["member_like"] = member;
                one["match"] = "member";
                if ((int?)one["total"] == 0)
                {
                    // No such member: the closest names the type does have (UnitTypeId.Millimeter → Millimeters).
                    var ranked = MembersOf(owners[0], query.Inherited)
                        .Select(x => x.Member.Name.Split('<')[0])
                        .Distinct(StringComparer.Ordinal)
                        .Select(n => (Name: n, Distance: n.Contains(member, StringComparison.OrdinalIgnoreCase) ? 0 : Distance(member, n)))
                        .OrderBy(x => x.Distance).ThenBy(x => x.Name, StringComparer.Ordinal)
                        .ToList();
                    var close = ranked.Where(x => x.Distance <= Math.Max(2, member.Length / 3)).Take(8).ToList();
                    if (close.Count == 0)
                    {
                        // Nothing within the edit-distance budget (DimensionStyleType.Aligned among Linear, Angular…):
                        // the type's own closest names are still the best help, at most three.
                        var own = MembersOf(owners[0], query.Inherited)
                            .Where(x => ReferenceEquals(x.DeclaredIn, owners[0]))
                            .Select(x => x.Member.Name.Split('<')[0])
                            .ToHashSet(StringComparer.Ordinal);
                        close = ranked.Where(x => own.Count == 0 || own.Contains(x.Name)).Take(3).ToList();
                    }
                    one["suggestions"] = new JsonArray(close.Select(x => (JsonNode?)x.Name).ToArray());
                }
                return one;
            }
        }
        if (_byNamespace.TryGetValue(name.TrimEnd('.', '*'), out List<ApiType>? inNamespace))
        {
            return TypeList("namespace", name, inNamespace, limit, offset, null);
        }
        Regex like = Like(name);
        List<ApiType> found = _byFull.Values.Distinct().Where(t => like.IsMatch(t.Name)).ToList();
        if (found.Count > 0)
        {
            return TypeList("search", name, found, limit, offset, null);
        }
        var miss = new JsonObject
        {
            ["found"] = false,
            ["name"] = name,
            ["suggestions"] = new JsonArray(Suggest(name).Select(s => (JsonNode?)s).ToArray()),
            ["assemblies"] = AssemblyList(),
        };
        miss["note"] = name.StartsWith("System.", StringComparison.OrdinalIgnoreCase) || name.StartsWith("Microsoft.", StringComparison.OrdinalIgnoreCase)
            ? "only the Revit API assemblies are described, not .NET or other libraries"
            : "no type, namespace or type name part of the loaded Revit API matches: see the suggestions";
        return miss;
    }

    /// <summary>Up to eight type names close to <paramref name="name"/> (edit distance on the short name, then names containing it).</summary>
    public IReadOnlyList<string> Suggest(string name)
    {
        ArgumentNullException.ThrowIfNull(name);
        string wanted = Bare(name.Trim().Split('.', '+')[^1]);
        int budget = Math.Max(2, wanted.Length / 4);
        return _byFull.Values.Distinct()
            .Select(t => (Type: t, Distance: Distance(wanted, Bare(t.Name.Split('.')[^1]))))
            .Where(x => x.Distance <= budget
                || x.Type.Name.Contains(wanted, StringComparison.OrdinalIgnoreCase)
                || (wanted.Length >= 4 && wanted.Contains(Bare(x.Type.Name), StringComparison.OrdinalIgnoreCase) && x.Type.Name.Length >= 4))
            .OrderBy(x => x.Distance)
            .ThenBy(x => x.Type.FullName, StringComparer.Ordinal)
            .Select(x => x.Type.FullName)
            .Distinct(StringComparer.Ordinal)
            .Take(8)
            .ToArray();
    }

    private JsonObject DescribeType(ApiType type, ApiQuery query, ApiMemberKind? kind)
    {
        IReadOnlyList<(ApiMember Member, ApiType DeclaredIn)> all = MembersOf(type, query.Inherited);
        Regex? like = string.IsNullOrWhiteSpace(query.MemberLike) ? null : Like(query.MemberLike);
        var selected = all
            .Where(x => kind is null || x.Member.Kind == kind)
            .Where(x => like is null || like.IsMatch(x.Member.Name))
            .ToList();
        var counts = new JsonObject();
        foreach (IGrouping<ApiMemberKind, (ApiMember Member, ApiType DeclaredIn)> g in all.GroupBy(x => x.Member.Kind).OrderBy(g => g.Key))
        {
            counts[KindName(g.Key)] = g.Count();
        }
        DocLevel level = ParseDocs(query.Docs);
        var members = new JsonArray();
        foreach ((ApiMember m, ApiType declaredIn) in selected.Skip(query.Offset).Take(query.Limit))
        {
            JsonObject mj = MemberJson(type, m, declaredIn);
            AddMemberDoc(mj, m, declaredIn, level);
            members.Add(mj);
        }
        int next = query.Offset + members.Count;
        var info = new JsonObject
        {
            ["name"] = type.Name,
            ["full_name"] = type.FullName,
            ["namespace"] = type.Namespace,
            ["assembly"] = type.Assembly,
            ["kind"] = KindName(type.Kind),
        };
        if (type.BaseFullName is not null && type.Kind is ApiTypeKind.Class)
        {
            info["base"] = type.BaseFullName;
            var chain = new JsonArray();
            var visited = new HashSet<ApiType> { type };
            for (ApiType? b = Find(type.BaseFullName); b is not null && visited.Add(b); b = b.BaseFullName is null ? null : Find(b.BaseFullName))
            {
                chain.Add(b.FullName);
            }
            if (chain.Count > 0)
            {
                info["api_bases"] = chain;
            }
        }
        if (type.Interfaces.Count > 0)
        {
            info["interfaces"] = new JsonArray(type.Interfaces.Select(i => (JsonNode?)i).ToArray());
        }
        if (type.DeclaringType is not null)
        {
            info["declaring_type"] = type.DeclaringType;
        }
        if (type.IsStatic)
        {
            info["static"] = true;
        }
        else if (type.IsAbstract)
        {
            info["abstract"] = true;
        }
        else if (type.IsSealed)
        {
            info["sealed"] = true;
        }
        if (type.Obsolete is not null)
        {
            info["obsolete"] = type.Obsolete.Length == 0 ? "obsolete" : type.Obsolete;
        }
        JsonObject? policy = TypePolicy(type);
        if (policy is not null)
        {
            info["heimdall"] = policy;
        }
        if (level != DocLevel.None && DocsOf(type) is { } typeDocs && typeDocs.ForType(type) is { } td)
        {
            AddText(info, "summary", td.Summary);
            if (level == DocLevel.Full)
            {
                AddText(info, "remarks", td.Remarks);
                AddText(info, "since", td.Since);
            }
        }
        return new JsonObject
        {
            ["found"] = true,
            ["match"] = "type",
            ["type"] = info,
            ["counts"] = counts,
            ["members"] = members,
            ["total"] = selected.Count,
            ["offset"] = query.Offset,
            ["limit"] = query.Limit,
            ["returned"] = members.Count,
            ["truncated"] = next < selected.Count,
            ["next_offset"] = next < selected.Count ? next : null,
            ["member_like"] = query.MemberLike,
            ["member_kind"] = kind is null ? null : KindName(kind.Value),
            ["inherited"] = query.Inherited,
            ["api_version"] = _assemblies.FirstOrDefault(a => a.Name == type.Assembly)?.Version,
            ["docs"] = level == DocLevel.None ? "none"
                : DocsOf(type) is null ? "unavailable: no XML documentation beside " + type.Assembly + ".dll"
                : level == DocLevel.Full ? "full" : "summary",
        };
    }

    /// <summary>How much of the XML documentation an answer carries.</summary>
    private enum DocLevel
    {
        None,
        Summary,
        Full,
    }

    private static DocLevel ParseDocs(string? docs) => (docs ?? "summary").Trim().ToLowerInvariant() switch
    {
        "none" or "no" or "false" => DocLevel.None,
        "summary" or "" => DocLevel.Summary,
        "full" or "all" => DocLevel.Full,
        _ => throw new ArgumentException("docs is none, summary or full"),
    };

    private ApiDocs? DocsOf(ApiType type) => _docs.TryGetValue(type.Assembly, out ApiDocs? d) ? d : null;

    /// <summary>The member's text from the XML documentation: its summary, and with <c>full</c> the rest under <c>doc</c>.</summary>
    private void AddMemberDoc(JsonObject o, ApiMember m, ApiType declaredIn, DocLevel level)
    {
        if (level == DocLevel.None || DocsOf(declaredIn)?.ForMember(declaredIn, m) is not { } doc)
        {
            return;
        }
        AddText(o, "summary", doc.Summary);
        if (level != DocLevel.Full)
        {
            return;
        }
        var full = new JsonObject();
        if (doc.Parameters.Count > 0)
        {
            var ps = new JsonObject();
            foreach (ApiParameter p in m.Parameters)
            {
                if (doc.Parameters.TryGetValue(p.Name, out string? text))
                {
                    ps[p.Name] = text;
                }
            }
            if (ps.Count > 0)
            {
                full["parameters"] = ps;
            }
        }
        AddText(full, "returns", doc.Returns);
        if (doc.Exceptions.Count > 0)
        {
            full["exceptions"] = new JsonArray(doc.Exceptions
                .Select(e => (JsonNode?)new JsonObject { ["type"] = e.Type, ["when"] = e.When })
                .ToArray());
        }
        AddText(full, "remarks", doc.Remarks);
        AddText(full, "since", doc.Since);
        if (full.Count > 0)
        {
            o["doc"] = full;
        }
    }

    private static void AddText(JsonObject o, string key, string? text)
    {
        if (!string.IsNullOrWhiteSpace(text))
        {
            o[key] = text;
        }
    }

    private JsonObject MemberJson(ApiType type, ApiMember m, ApiType declaredIn)
    {
        var o = new JsonObject { ["kind"] = KindName(m.Kind), ["name"] = m.Name };
        if (m.IsStatic && m.Kind != ApiMemberKind.Value)
        {
            o["static"] = true;
        }
        if (m.Kind is ApiMemberKind.Constructor or ApiMemberKind.Method || m.Parameters.Count > 0)
        {
            var ps = new JsonArray();
            foreach (ApiParameter p in m.Parameters)
            {
                var po = new JsonObject { ["name"] = p.Name, ["type"] = p.Type };
                if (p.Modifier is not null)
                {
                    po["modifier"] = p.Modifier;
                }
                if (p.Optional)
                {
                    po["optional"] = true;
                }
                ps.Add(po);
            }
            o["parameters"] = ps;
        }
        if (m.Kind == ApiMemberKind.Method)
        {
            o["returns"] = m.Type;
        }
        else if (m.Type is not null && m.Kind != ApiMemberKind.Constructor)
        {
            o["type"] = m.Type;
        }
        if (m.Kind == ApiMemberKind.Property)
        {
            o["get"] = m.CanRead;
            o["set"] = m.CanWrite;
        }
        if (m.Kind == ApiMemberKind.Field && !m.CanWrite)
        {
            o["read_only"] = true;
        }
        if (m.Value is not null)
        {
            o["value"] = m.Value.Value;
        }
        if (declaredIn != type)
        {
            o["declared_in"] = declaredIn.Name;
        }
        if (m.Obsolete is not null)
        {
            o["obsolete"] = m.Obsolete.Length == 0 ? "obsolete" : m.Obsolete;
        }
        string bare = m.Name.Split('<')[0];
        string? refused = _profile.Reason(bare);
        if (refused is not null)
        {
            o["heimdall"] = "refused to assistant scripts: " + refused;
        }
        string? blocked = _profile.ClassifyBlocked(declaredIn.FullName + "." + bare + "(");
        if (blocked is not null)
        {
            o["blocked_in_run"] = blocked + ": the run's guard cancels it on the user's documents (use the " + blocked + " tool)";
        }
        return o;
    }

    private JsonObject? TypePolicy(ApiType type)
    {
        string? python = _profile.Reason(Bare(type.Name.Split('.')[^1]));
        string? csharp = _profile.CSharpDeniedTypes.Contains(type.FullName)
            ? type.FullName + " is not allowed in C# scripts"
            : _profile.CSharpNamespaces.Contains(type.Namespace) ? null : "namespace " + type.Namespace + " is not allowed in C# scripts";
        if (python is null && csharp is null)
        {
            return null;
        }
        return new JsonObject { ["python"] = python, ["csharp"] = csharp };
    }

    private static JsonObject TypeList(string match, string name, IEnumerable<ApiType> types, int limit, int offset, string? note)
    {
        List<ApiType> ordered = types.Distinct().OrderBy(t => t.FullName, StringComparer.Ordinal).ToList();
        var items = new JsonArray();
        foreach (ApiType t in ordered.Skip(offset).Take(limit))
        {
            var o = new JsonObject { ["full_name"] = t.FullName, ["kind"] = KindName(t.Kind) };
            if (t.Obsolete is not null)
            {
                o["obsolete"] = true;
            }
            items.Add(o);
        }
        int next = offset + items.Count;
        var result = new JsonObject
        {
            ["found"] = true,
            ["match"] = match,
            ["name"] = name,
            ["types"] = items,
            ["total"] = ordered.Count,
            ["offset"] = offset,
            ["limit"] = limit,
            ["returned"] = items.Count,
            ["truncated"] = next < ordered.Count,
            ["next_offset"] = next < ordered.Count ? next : null,
        };
        if (note is not null)
        {
            result["note"] = note;
        }
        return result;
    }

    private JsonArray AssemblyList() =>
        new(_assemblies.Select(a => (JsonNode?)new JsonObject { ["name"] = a.Name, ["version"] = a.Version, ["types"] = a.Types.Count }).ToArray());

    private static ApiMemberKind? ParseKind(string? kind)
    {
        if (string.IsNullOrWhiteSpace(kind))
        {
            return null;
        }
        return kind.Trim().ToLowerInvariant() switch
        {
            "constructor" or "constructors" or "ctor" => ApiMemberKind.Constructor,
            "method" or "methods" => ApiMemberKind.Method,
            "property" or "properties" => ApiMemberKind.Property,
            "field" or "fields" => ApiMemberKind.Field,
            "event" or "events" => ApiMemberKind.Event,
            "value" or "values" => ApiMemberKind.Value,
            _ => throw new ArgumentException("member_kind is constructor, method, property, field, event or value"),
        };
    }

    public static string KindName(ApiMemberKind kind) => kind.ToString().ToLowerInvariant();

    public static string KindName(ApiTypeKind kind) => kind.ToString().ToLowerInvariant();

    /// <summary>A case-insensitive "contains" test; <c>*</c> and <c>?</c> are wildcards (then the whole name must match).</summary>
    private static Regex Like(string pattern)
    {
        string p = pattern.Trim();
        if (p.Length > 2 && p[0] == '^' && p[^1] == '$')
        {
            // Internal: exactly this name (the "Type.Member" form).
            return new Regex("^" + Regex.Escape(p[1..^1]) + "$", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, TimeSpan.FromSeconds(1));
        }
        if (p.AsSpan().IndexOfAny(s_wildcards) < 0)
        {
            return new Regex(Regex.Escape(p), RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, TimeSpan.FromSeconds(1));
        }
        string body = Regex.Escape(p).Replace(@"\*", ".*", StringComparison.Ordinal).Replace(@"\?", ".", StringComparison.Ordinal);
        return new Regex("^" + body + "$", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, TimeSpan.FromSeconds(1));
    }

    /// <summary>A name without generic arguments (<c>IList&lt;T&gt;</c> → <c>IList</c>) nor arity (<c>IList`1</c>).</summary>
    private static string Bare(string name)
    {
        int cut = name.AsSpan().IndexOfAny(s_generic);
        return cut < 0 ? name : name[..cut];
    }

    private static void Add(Dictionary<string, List<ApiType>> map, string key, ApiType t)
    {
        if (!map.TryGetValue(key, out List<ApiType>? list))
        {
            map[key] = list = new List<ApiType>();
        }
        if (!list.Contains(t))
        {
            list.Add(t);
        }
    }

    private static int Distance(string a, string b)
    {
        a = a.ToLower(CultureInfo.InvariantCulture);
        b = b.ToLower(CultureInfo.InvariantCulture);
        if (Math.Abs(a.Length - b.Length) > 3)
        {
            return int.MaxValue;
        }
        var prev = new int[b.Length + 1];
        var cur = new int[b.Length + 1];
        for (int j = 0; j <= b.Length; j++)
        {
            prev[j] = j;
        }
        for (int i = 1; i <= a.Length; i++)
        {
            cur[0] = i;
            for (int j = 1; j <= b.Length; j++)
            {
                cur[j] = Math.Min(Math.Min(cur[j - 1] + 1, prev[j] + 1), prev[j - 1] + (a[i - 1] == b[j - 1] ? 0 : 1));
            }
            (prev, cur) = (cur, prev);
        }
        return prev[b.Length];
    }
}
