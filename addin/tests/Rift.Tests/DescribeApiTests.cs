// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

using Xunit;

using Rift.Scripting.Know;

namespace Rift.Tests;

/// <summary>
/// The Revit API reference assemblies the solution builds against (NuGet <c>Nice3point.Revit.Api.*</c>, version from
/// <c>Directory.Packages.props</c>), read as metadata only: the very path <c>describe_api</c> takes inside Revit on the
/// assemblies Revit loaded.
/// </summary>
internal static class RevitReference
{
    private static readonly Lazy<ApiCatalog?> s_catalog = new(Load);

    /// <summary>The Revit year whose reference assemblies these tests and the shipped lint index are made from.</summary>
    public const string Year = "2026";

    /// <summary>The catalog of RevitAPI and RevitAPIUI, or null when the NuGet cache does not hold them (restore first).</summary>
    public static ApiCatalog? Catalog => s_catalog.Value;

    /// <summary>The repository root (the folder holding <c>addin</c> and <c>server</c>).</summary>
    public static string? RepoRoot()
    {
        for (DirectoryInfo? d = new(AppContext.BaseDirectory); d is not null; d = d.Parent)
        {
            if (File.Exists(Path.Combine(d.FullName, "addin", "Directory.Packages.props")) && Directory.Exists(Path.Combine(d.FullName, "server")))
            {
                return d.FullName;
            }
        }
        return null;
    }

    public static string? AssemblyPath(string package, string assembly)
    {
        string? root = RepoRoot();
        if (root is null)
        {
            return null;
        }
        string props = File.ReadAllText(Path.Combine(root, "addin", "Directory.Packages.props"));
        Match m = Regex.Match(props, "Include=\"" + Regex.Escape(package) + "\" Version=\"([^\"]+)\"");
        if (!m.Success)
        {
            return null;
        }
        string version = m.Groups[1].Value;
        // Domain years: the version is one property per Revit year; these tests read the Revit 2026 reference.
        Match property = Regex.Match(version, @"^\$\((\w+)\)$");
        if (property.Success)
        {
            Match year = Regex.Match(props,
                "<" + property.Groups[1].Value + " Condition=\"'\\$\\(RevitVersion\\)' == '" + Year + "'\">([^<]+)</");
            if (!year.Success)
            {
                return null;
            }
            version = year.Groups[1].Value;
        }
        string cache = Environment.GetEnvironmentVariable("NUGET_PACKAGES")
            ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".nuget", "packages");
        string path = Path.Combine(cache, package.ToLowerInvariant(), version, "ref", "net8.0", assembly);
        return File.Exists(path) ? path : null;
    }

    private static ApiCatalog? Load()
    {
        string? api = AssemblyPath("Nice3point.Revit.Api.RevitAPI", "RevitAPI.dll");
        string? ui = AssemblyPath("Nice3point.Revit.Api.RevitAPIUI", "RevitAPIUI.dll");
        if (api is null || ui is null)
        {
            return null;
        }
        var docs = new Dictionary<string, ApiDocs>(StringComparer.OrdinalIgnoreCase);
        foreach ((string name, string path) in new[] { ("RevitAPI", api), ("RevitAPIUI", ui) })
        {
            if (ApiDocs.Beside(path) is { } d)
            {
                docs[name] = d;
            }
        }
        return ApiCatalog.ForRevit(new[] { ApiAssembly.Read(api), ApiAssembly.Read(ui) }, docs);
    }
}

/// <summary>The XML documentation beside the reference assemblies, joined to <c>describe_api</c>'s answers.</summary>
public sealed class ApiDocsTests
{
    private static ApiCatalog Catalog => RevitReference.Catalog
        ?? throw new InvalidOperationException("the Revit API reference assemblies are not in the NuGet cache: run dotnet restore addin/rift.sln");

    private static IEnumerable<JsonObject> Members(JsonObject answer) => answer["members"]!.AsArray().Select(n => n!.AsObject());

    [Fact]
    public void The_reference_package_ships_the_documentation_beside_the_assemblies()
    {
        Assert.True(Catalog.Docs.ContainsKey("RevitAPI"), "RevitAPI.xml is beside RevitAPI.dll in the reference package");
        Assert.True(Catalog.Docs["RevitAPI"].Count > 20000);
    }

    [Fact]
    public void Each_overload_of_wall_create_gets_its_own_text_with_parameters_and_exceptions()
    {
        JsonObject a = Catalog.Describe(new ApiQuery("Wall.Create"));
        Assert.Equal("full", (string?)a["docs"]);
        List<JsonObject> create = Members(a).ToList();
        Assert.True(create.Count >= 3);
        Assert.All(create, m => Assert.False(string.IsNullOrWhiteSpace((string?)m["summary"]), "every overload is documented"));
        JsonObject rectangular = create.Single(m => m["parameters"]!.AsArray().Count == 4
            && (string?)m["parameters"]![1]!["type"] == "Curve" && (string?)m["parameters"]![3]!["type"] == "bool");
        Assert.Contains("rectangular", (string?)rectangular["summary"], StringComparison.OrdinalIgnoreCase);
        JsonObject doc = rectangular["doc"]!.AsObject();
        Assert.Contains("level", (string?)doc["parameters"]!["levelId"], StringComparison.OrdinalIgnoreCase);
        Assert.Contains(doc["exceptions"]!.AsArray(), e => (string?)e!["type"] == "ModificationOutsideTransactionException");
        Assert.False(string.IsNullOrWhiteSpace((string?)doc["returns"]));
    }

    [Fact]
    public void A_type_answer_carries_summaries_only_unless_full_is_asked()
    {
        JsonObject a = Catalog.Describe(new ApiQuery("Wall", MemberLike: "Flipped"));
        Assert.Equal("summary", (string?)a["docs"]);
        Assert.False(string.IsNullOrWhiteSpace((string?)a["type"]!["summary"]));
        JsonObject flipped = Members(a).Single();
        Assert.False(string.IsNullOrWhiteSpace((string?)flipped["summary"]));
        Assert.Null(flipped["doc"]);
        JsonObject none = Catalog.Describe(new ApiQuery("Wall", MemberLike: "Flipped", Docs: "none"));
        Assert.Equal("none", (string?)none["docs"]);
        Assert.Null(Members(none).Single()["summary"]);
        Assert.Throws<ArgumentException>(() => Catalog.Describe(new ApiQuery("Wall", Docs: "everything")));
    }

    [Fact]
    public void Generic_ref_and_inherited_members_find_their_text()
    {
        // Entity.Set<FieldType>(string, FieldType): a generic parameter in the documentation id.
        Assert.Contains(Members(Catalog.Describe(new ApiQuery("Autodesk.Revit.DB.ExtensibleStorage.Entity", MemberLike: "Set<*"))),
            m => !string.IsNullOrWhiteSpace((string?)m["summary"]));
        // Element.Name, inherited by Wall: the text of the declaring type.
        JsonObject name = Members(Catalog.Describe(new ApiQuery("Wall", MemberLike: "^Name$"))).Single(m => (string?)m["kind"] == "property");
        Assert.False(string.IsNullOrWhiteSpace((string?)name["summary"]));
    }

    [Fact]
    public void Most_members_of_the_core_types_are_matched()
    {
        foreach (string name in new[] { "Document", "Element", "FamilyInstance", "View", "FilteredElementCollector", "Transaction" })
        {
            string type = "Autodesk.Revit.DB." + name;
            List<JsonObject> members = Members(Catalog.Describe(new ApiQuery(type, Inherited: false, Limit: 500))).ToList();
            int documented = members.Count(m => m["summary"] is not null);
            Assert.True(documented >= members.Count * 9 / 10, type + ": " + documented + " of " + members.Count + " members documented");
        }
    }

    [Fact]
    public void Documentation_text_is_flattened_and_a_dtd_is_refused()
    {
        const string xml = "<?xml version=\"1.0\"?><doc><members>"
            + "<member name=\"T:N.Box\"><summary>A <see cref=\"T:N.Box\"/> holds\n   <paramref name=\"x\"/> <see langword=\"null\"/>.</summary></member>"
            + "</members></doc>";
        using var ok = new MemoryStream(System.Text.Encoding.UTF8.GetBytes(xml));
        Assert.Equal(1, ApiDocs.Read(ok).Count);
        const string dtd = "<?xml version=\"1.0\"?><!DOCTYPE doc [<!ENTITY e \"x\">]><doc><members/></doc>";
        using var bad = new MemoryStream(System.Text.Encoding.UTF8.GetBytes(dtd));
        Assert.Throws<System.Xml.XmlException>(() => ApiDocs.Read(bad));
    }

    [Fact]
    public void A_truncated_member_id_is_skipped_and_the_others_are_kept()
    {
        // Revit 2026 installs a RevitAPIIFC.xml with two ids cut inside their parameter list:
        // played in Revit, describe_api failed on every call until such an entry was skipped.
        const string xml = "<?xml version=\"1.0\"?><doc><members>"
            + "<member name=\"M:N.Box.Align(N.Point,N.Vector,N.Vec\"><summary>cut</summary></member>"
            + "<member name=\"M:N.Box.Open(System.Int32)\"><summary>Opens.</summary></member>"
            + "<member name=\"M:(\"><summary>odd</summary></member>"
            + "</members></doc>";
        using var stream = new MemoryStream(System.Text.Encoding.UTF8.GetBytes(xml));
        Assert.Equal(1, ApiDocs.Read(stream).Count);
    }
}

/// <summary>ADR-043, domain know: <c>describe_api</c>'s answers, checked on the Revit 2026 reference assemblies.</summary>
public sealed class DescribeApiTests
{
    private static ApiCatalog Catalog => RevitReference.Catalog
        ?? throw new InvalidOperationException("the Revit API reference assemblies are not in the NuGet cache: run dotnet restore addin/rift.sln");

    private static JsonObject Describe(string name, string? like = null, string? kind = null, bool inherited = true, int limit = 500, int offset = 0) =>
        Catalog.Describe(new ApiQuery(name, like, kind, inherited, limit, offset));

    private static IEnumerable<JsonObject> Members(JsonObject answer) => answer["members"]!.AsArray().Select(n => n!.AsObject());

    [Fact]
    public void Only_revit_api_assemblies_are_described()
    {
        Assert.True(ApiCatalog.IsApiAssembly("RevitAPI"));
        Assert.True(ApiCatalog.IsApiAssembly("RevitAPIUI"));
        Assert.True(ApiCatalog.IsApiAssembly("RevitAPIIFC"));
        Assert.False(ApiCatalog.IsApiAssembly("System.Private.CoreLib"));
        Assert.False(ApiCatalog.IsApiAssembly("Rift.Scripting"));
        Assert.False(ApiCatalog.IsApiAssembly(null));
        Assert.Equal(new[] { "RevitAPI", "RevitAPIUI" }, Catalog.Assemblies.Select(a => a.Name).ToArray());
        Assert.StartsWith("26.", Catalog.Assemblies[0].Version, StringComparison.Ordinal);
    }

    [Fact]
    public void An_enum_lists_its_values_with_their_integers_and_aligned_does_not_exist()
    {
        JsonObject a = Describe("DimensionStyleType");
        Assert.True((bool)a["found"]!);
        Assert.Equal("enum", (string?)a["type"]!["kind"]);
        Assert.Equal("Autodesk.Revit.DB.DimensionStyleType", (string?)a["type"]!["full_name"]);
        var values = Members(a).ToDictionary(m => (string)m["name"]!, m => (long)m["value"]!);
        Assert.Contains("Linear", values.Keys);
        Assert.Contains("Angular", values.Keys);
        Assert.DoesNotContain("Aligned", values.Keys);
        Assert.All(Members(a), m => Assert.Equal("value", (string?)m["kind"]));
        Assert.Equal(values.Count, (int)a["total"]!);
    }

    [Fact]
    public void A_short_name_in_any_case_finds_the_type_with_base_overloads_and_properties()
    {
        JsonObject a = Describe("wall");
        Assert.Equal("Autodesk.Revit.DB.Wall", (string?)a["type"]!["full_name"]);
        Assert.Equal("class", (string?)a["type"]!["kind"]);
        Assert.Equal("Autodesk.Revit.DB.HostObject", (string?)a["type"]!["base"]);
        Assert.Contains("Autodesk.Revit.DB.Element", a["type"]!["api_bases"]!.AsArray().Select(n => (string?)n));
        List<JsonObject> create = Members(a).Where(m => (string?)m["name"] == "Create" && (string?)m["kind"] == "method").ToList();
        Assert.True(create.Count >= 3, "every overload of Wall.Create is listed");
        Assert.All(create, m =>
        {
            Assert.True((bool)m["static"]!);
            Assert.Equal("Wall", (string?)m["returns"]);
            Assert.Equal("Document", (string?)m["parameters"]![0]!["type"]);
            Assert.Equal("document", (string?)m["parameters"]![0]!["name"]);
        });
        JsonObject flipped = Members(a).Single(m => (string?)m["name"] == "Flipped");
        Assert.Equal("property", (string?)flipped["kind"]);
        Assert.True((bool)flipped["get"]!);
        Assert.False((bool)flipped["set"]!);
        JsonObject name = Members(a).Single(m => (string?)m["name"] == "Name" && (string?)m["kind"] == "property");
        Assert.Equal("Element", (string?)name["declared_in"]);
        Assert.True((bool)name["set"]!);
        Assert.Equal("string", (string?)name["type"]);
    }

    [Fact]
    public void Generic_and_out_parameters_are_written_as_csharp_does()
    {
        JsonObject a = Describe("FilteredElementCollector", like: "ToElementIds", inherited: false);
        JsonObject m = Members(a).Single();
        Assert.Equal("ICollection<ElementId>", (string?)m["returns"]);
        JsonObject ctor = Members(Describe("FilteredElementCollector", kind: "constructor")).First();
        Assert.Equal("constructor", (string?)ctor["kind"]);
        Assert.Equal("FilteredElementCollector", (string?)ctor["name"]);
        // Document.GetWarnings: a plain list return; Parameter.AsDouble: no parameters.
        JsonObject asDouble = Members(Describe("Parameter.AsDouble")).Single();
        Assert.Empty(asDouble["parameters"]!.AsArray());
        Assert.Equal("double", (string?)asDouble["returns"]);
    }

    [Fact]
    public void Type_dot_member_answers_that_member_only()
    {
        JsonObject a = Describe("Document.Save");
        Assert.Equal("member", (string?)a["match"]);
        Assert.All(Members(a), m => Assert.Equal("Save", (string?)m["name"]));
        Assert.True((int)a["total"]! >= 2, "Save() and Save(SaveOptions)");
    }

    [Fact]
    public void Members_say_when_heimdall_refuses_them_or_the_guard_blocks_them()
    {
        JsonObject save = Members(Describe("Document.Save")).First();
        Assert.Contains("save", (string?)save["blocked_in_run"], StringComparison.Ordinal);
        Assert.Null(save["heimdall"]);
        JsonObject post = Members(Describe("UIApplication.PostCommand")).Single();
        Assert.Contains("refused", (string?)post["heimdall"], StringComparison.Ordinal);
        JsonObject changed = Members(Describe("Application.DocumentChanged")).Single();
        Assert.Equal("event", (string?)changed["kind"]);
        Assert.Contains("events", (string?)changed["heimdall"], StringComparison.Ordinal);
        JsonObject publish = Members(Describe("Document.PublishCoordinates")).Single();
        Assert.Contains("undo", (string?)publish["heimdall"], StringComparison.Ordinal);
        JsonObject updater = Describe("Autodesk.Revit.DB.IUpdater");
        Assert.NotNull(updater["type"]!["heimdall"]!["python"]);
        Assert.NotNull(updater["type"]!["heimdall"]!["csharp"]);
        Assert.Null(Describe("XYZ")["type"]!["heimdall"]);
    }

    [Fact]
    public void Paging_member_filters_and_kinds_are_bounded()
    {
        JsonObject all = Describe("BuiltInCategory", limit: 50);
        Assert.Equal(50, (int)all["returned"]!);
        Assert.True((bool)all["truncated"]!);
        Assert.Equal(50, (int)all["next_offset"]!);
        JsonObject next = Describe("BuiltInCategory", limit: 50, offset: 50);
        Assert.NotEqual((string?)Members(all).First()["name"], (string?)Members(next).First()["name"]);
        JsonObject capped = Catalog.Describe(new ApiQuery("BuiltInCategory", Limit: 100000));
        Assert.Equal(ApiQuery.MaxLimit, (int)capped["limit"]!);
        JsonObject walls = Describe("BuiltInCategory", like: "OST_Walls");
        Assert.Contains(Members(walls), m => (string?)m["name"] == "OST_Walls");
        JsonObject wild = Describe("BuiltInCategory", like: "ost_wall*");
        Assert.All(Members(wild), m => Assert.StartsWith("OST_Wall", (string?)m["name"], StringComparison.OrdinalIgnoreCase));
        JsonObject props = Describe("Wall", kind: "property", inherited: false);
        Assert.All(Members(props), m => Assert.Equal("property", (string?)m["kind"]));
        Assert.All(Members(props), m => Assert.Null(m["declared_in"]));
        Assert.Throws<ArgumentException>(() => Describe("Wall", kind: "operator"));
        Assert.Throws<ArgumentException>(() => Describe("  "));
    }

    [Fact]
    public void A_miss_suggests_close_names_and_refuses_other_libraries()
    {
        JsonObject a = Describe("DimensionStyleTyp");
        Assert.True((bool?)a["found"] != false || a["suggestions"] is not null);
        JsonObject typo = Describe("DimensoinStyleType");
        Assert.False((bool)typo["found"]!);
        Assert.Contains("Autodesk.Revit.DB.DimensionStyleType", typo["suggestions"]!.AsArray().Select(n => (string?)n));
        JsonObject outside = Describe("System.IO.File");
        Assert.False((bool)outside["found"]!);
        Assert.Contains("only the Revit API", (string?)outside["note"], StringComparison.Ordinal);
        Assert.Null(Catalog.Find("System.Object"));
        Assert.Null(Catalog.Find("Rift.Scripting.Know.ApiCatalog"));
    }

    [Fact]
    public void A_namespace_or_a_part_of_a_name_lists_types()
    {
        JsonObject ns = Describe("Autodesk.Revit.DB.Architecture", limit: 10);
        Assert.Equal("namespace", (string?)ns["match"]);
        Assert.Equal(10, (int)ns["returned"]!);
        Assert.Contains(ns["types"]!.AsArray(), t => ((string?)t!["full_name"])!.StartsWith("Autodesk.Revit.DB.Architecture.", StringComparison.Ordinal));
        JsonObject search = Describe("TypeId");
        Assert.Equal("search", (string?)search["match"]);
        string[] names = search["types"]!.AsArray().Select(t => (string)t!["full_name"]!).ToArray();
        Assert.Contains("Autodesk.Revit.DB.UnitTypeId", names);
        Assert.Contains("Autodesk.Revit.DB.SpecTypeId", names);
    }

    [Fact]
    public void Unit_type_ids_are_static_properties_of_forge_type_id()
    {
        JsonObject mm = Members(Describe("UnitTypeId.Millimeters")).Single();
        Assert.Equal("property", (string?)mm["kind"]);
        Assert.True((bool)mm["static"]!);
        Assert.Equal("ForgeTypeId", (string?)mm["type"]);
        JsonObject miss = Describe("UnitTypeId.Millimeter");
        Assert.Empty(Members(miss));
        Assert.Contains("Millimeters", miss["suggestions"]!.AsArray().Select(n => (string?)n));
        JsonObject aligned = Describe("DimensionStyleType.Aligned");
        Assert.Equal(0, (int)aligned["total"]!);
        Assert.NotNull(aligned["suggestions"]);
        Assert.Equal("member", (string?)aligned["match"]);
    }

    [Fact]
    public void A_missing_member_of_a_short_enum_still_suggests_the_closest_values()
    {
        // "Aligned" is farther than the edit-distance budget from every value of DimensionStyleType:
        // the type is short, so its closest names are offered anyway (at most three).
        JsonObject aligned = Describe("DimensionStyleType.Aligned");
        string?[] suggestions = aligned["suggestions"]!.AsArray().Select(n => (string?)n).ToArray();
        Assert.NotEmpty(suggestions);
        Assert.True(suggestions.Length <= 3);
        Assert.All(suggestions, s => Assert.Contains(s, Members(Describe("DimensionStyleType")).Select(m => (string?)m["name"])));
        // Where suggestions already exist the answer is unchanged.
        Assert.Contains("Millimeters", Describe("UnitTypeId.Millimeter")["suggestions"]!.AsArray().Select(n => (string?)n));
    }

    [Fact]
    public void The_api_names_find_elements_by_key_uses_exist_in_revit_2026()
    {
        IEnumerable<JsonObject> getElement = Members(Describe("Document.GetElement"));
        Assert.Contains(getElement, m => (string?)m["parameters"]![0]!["type"] == "string");
        Assert.Contains(getElement, m => (string?)m["parameters"]![0]!["type"] == "ElementId");
        Assert.Single(Members(Describe("FilteredElementCollector.OfCategoryId")));
        Assert.Contains(Members(Describe("Parameter.AsValueString")), m => m["parameters"]!.AsArray().Count == 0);
        Assert.Contains(Members(Describe("Element.GetTypeId")), m => (string?)m["returns"] == "ElementId");
        Assert.Contains(Members(Describe("ElementId.Value")), m => (string?)m["type"] == "long");
    }

    [Fact]
    public void Inputs_of_the_request_become_a_bounded_query()
    {
        ApiQuery q = ApiQuery.FromInputs(new JsonObject
        {
            ["name"] = " Wall ", ["member_like"] = "Cr*", ["member_kind"] = "method", ["inherited"] = false, ["limit"] = 9999, ["offset"] = -3,
        });
        Assert.Equal(new ApiQuery("Wall", "Cr*", "method", false, ApiQuery.MaxLimit, 0), q);
        Assert.Equal(new ApiQuery("XYZ"), ApiQuery.FromInputs(new JsonObject { ["name"] = "XYZ" }));
        Assert.Throws<ArgumentException>(() => ApiQuery.FromInputs(new JsonObject()));
        Assert.Throws<ArgumentException>(() => ApiQuery.FromInputs(null));
    }

    [Fact]
    public void The_answer_is_json_the_pipe_can_carry()
    {
        string json = Describe("Element", limit: 500).ToJsonString();
        Assert.True(json.Length < 400_000, "one page stays well under the frame limit");
        using JsonDocument doc = JsonDocument.Parse(json);
        Assert.Equal(JsonValueKind.Array, doc.RootElement.GetProperty("members").ValueKind);
    }
}

/// <summary>
/// The lint index the server ships (<c>server/src/rift_mcp/domains/_know_api_index.json.gz</c>) is what <see cref="ApiIndex"/> builds
/// from the reference assemblies. To regenerate it: set <c>RIFT_WRITE_API_INDEX=1</c> and run this test.
/// </summary>
public sealed class ApiIndexTests
{
    [Fact]
    public void Shipped_index_matches_the_reference_assemblies()
    {
        ApiCatalog catalog = RevitReference.Catalog
            ?? throw new InvalidOperationException("the Revit API reference assemblies are not in the NuGet cache: run dotnet restore addin/rift.sln");
        string root = RevitReference.RepoRoot() ?? throw new InvalidOperationException("repository root not found");
        string path = Path.Combine(root, "server", "src", "rift_mcp", "domains", "_know_api_index.json.gz");
        string text = ApiIndex.Build(catalog).ToJsonString(new JsonSerializerOptions { WriteIndented = true }).Replace("\r\n", "\n", StringComparison.Ordinal) + "\n";
        if (Environment.GetEnvironmentVariable("RIFT_WRITE_API_INDEX") == "1")
        {
            File.WriteAllBytes(path, ApiIndex.Compress(text));
        }
        Assert.True(File.Exists(path), "generate the index: RIFT_WRITE_API_INDEX=1 dotnet test --filter ApiIndexTests");
        Assert.Equal(text, ApiIndex.Decompress(File.ReadAllBytes(path)));
    }

    [Fact]
    public void The_index_holds_enums_and_static_classes_but_not_element_types()
    {
        ApiCatalog catalog = RevitReference.Catalog!;
        JsonObject types = ApiIndex.Build(catalog)["types"]!.AsObject();
        string[] dim = ((string)types["DimensionStyleType"]!).Split(' ');
        Assert.Contains("Linear", dim);
        Assert.DoesNotContain("Aligned", dim);
        Assert.Contains("Millimeters", ((string)types["UnitTypeId"]!).Split(' '));
        Assert.Contains("InvalidElementId", ((string)types["ElementId"]!).Split(' '));
        Assert.False(types.ContainsKey("Wall"), "Wall inherits from Element: its member list is not complete alone");
        Assert.False(types.ContainsKey("FamilyInstance"), "FamilyInstance inherits from Element");
        Assert.False(types.ContainsKey("SubTransaction") && !((string)types["SubTransaction"]!).Contains("Start", StringComparison.Ordinal));
    }
}
