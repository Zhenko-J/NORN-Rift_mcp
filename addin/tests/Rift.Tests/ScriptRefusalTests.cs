// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Xunit;

using Rift.Scripting;
using Rift.Scripting.Python;
using Rift.Scripting.Runs;
using Rift.Scripting.Tools;

namespace Rift.Tests;

/// <summary>
/// The typed refusals of the shipped scripts out of Revit: <c>refusal()</c> and the one resolver of names of
/// <c>_common.py</c> (exact, miss with close names, tie with the tied ids), what the engine reads of them
/// (<see cref="ScriptError.Refusal"/>), and the two tools that refuse an API limit before looking at the model. The Revit
/// objects are Python stand-ins: nothing here proves what Revit answers.
/// </summary>
public sealed class ScriptRefusalTests : IClassFixture<PythonEngineFixture>
{
    private readonly IronPythonEngine _engine;

    public ScriptRefusalTests(PythonEngineFixture fixture) => _engine = fixture.Engine;

    /// <summary>Elements with an id and a name; a view has a type, a type has a family.</summary>
    private const string Fakes = @"
import re
class El(object):
    IsTemplate = False
    def __init__(self, i, name, view_type=None, family=None, template=False):
        self.Id = i
        self.Name = name
        self.IsTemplate = template
        if view_type is not None:
            self.ViewType = view_type
        if family is not None:
            self.Family = family
class View(El):
    pass
class ElementType(El):
    pass
def iid(i):
    return i
def name_of(e):
    return e.Name
def to_id(v):
    return int(v)
all_views = []
all_types = []
def collect(cls):
    return list(all_views)
class FilteredElementCollector(object):
    def __init__(self, d):
        pass
    def WhereElementIsElementType(self):
        return list(all_types)
class Settings(object):
    Categories = [El(-2000011, 'Walls'), El(-2000032, 'Floors'), El(-2000023, 'Doors'), El(-2000014, 'Windows'),
                  El(-2000035, 'Roofs'), El(-2000100, 'Columns'), El(-2001330, 'Structural Columns')]
class Doc(object):
    Settings = Settings()
    ActiveView = None
    def GetElement(self, i):
        return None
doc = Doc()
";

    private const string Views = @"
all_views = [View(1, 'Level 1 - Plan', 'FloorPlan'), View(2, 'Level 2 - Plan', 'FloorPlan'), View(3, 'Level 1 - Ceiling', 'CeilingPlan'),
             View(4, 'Section A', 'Section'), View(5, 'Roof', 'FloorPlan'), View(6, 'Site', 'FloorPlan'), View(7, '{3D}', 'ThreeD'),
             View(8, 'Level 10 - Plan', 'FloorPlan'), View(20, 'Plans 1:100', 'FloorPlan', template=True),
             View(21, 'Sections 1:50', 'Section', template=True)]
";

    private static string Resource(string file)
    {
        using Stream s = typeof(TypedToolCatalog).Assembly.GetManifestResourceStream(TypedToolCatalog.ResourcePrefix + file)!;
        return new StreamReader(s).ReadToEnd().Replace("\r\n", "\n", StringComparison.Ordinal);
    }

    private static string CommonPart(string from, string to)
    {
        string common = Resource("_common.py");
        int a = common.IndexOf(from, StringComparison.Ordinal);
        int b = common.IndexOf(to, a, StringComparison.Ordinal);
        Assert.True(a >= 0 && b > a, "part of _common.py not found: " + from);
        return common[a..b];
    }

    /// <summary>The refusal helpers, <c>arg</c>, <c>find_one</c>, the view, category and type resolvers and <c>safe</c>,
    /// as <c>_common.py</c> ships them, over the stand-ins.</summary>
    private static string Prelude =>
        Fakes
        + CommonPart("# ---- refusals:", "\n\ndef collect(") + "\n"
        + CommonPart("def is_id(", "\n\ndef element(") + "\n"
        + CommonPart("def category(", "\n\ndef category_label(") + "\n"
        + CommonPart("def views(", "\n\ndef governing_template(") + "\n"
        + CommonPart("def category_id(", "\n\ndef default_type(") + "\n"
        + CommonPart("def safe(", "\n\ndef elements_of(") + "\n";

    private RunResult Run(string code, JsonObject? inputs = null)
    {
        CompileResult c = _engine.Compile(code, "<test>", ScriptTrust.Shipped, RunPurpose.Modify);
        Assert.True(c.Ok, c.Message);
        var context = new ScriptContext(new object(), new object(), null, null, JsonNode.Parse((inputs ?? new JsonObject()).ToJsonString())!,
            (_, _) => { }, TextWriter.Null, TextWriter.Null);
        return _engine.Run(c.Script!, context, TimeSpan.FromSeconds(30), CancellationToken.None);
    }

    private static long[] Ids(JsonNode refusal) => refusal["candidates"]!.AsArray().Select(c => c!["id"]!.GetValue<long>()).ToArray();

    private static string[] Names(JsonNode refusal) => refusal["candidates"]!.AsArray().Select(c => c!["name"]!.GetValue<string>()).ToArray();

    /// <summary>The tool's own sentence: the engine's message without the exception type in front.</summary>
    private static string Sentence(RunResult r)
    {
        Assert.NotNull(r.Error);
        Assert.StartsWith("ValueError: ", r.Error!.Message, StringComparison.Ordinal);
        return r.Error.Message["ValueError: ".Length..];
    }

    // ── the mechanism: a ValueError that says its kind ─────────────────────────────────────────

    [Fact]
    public void A_refusal_stays_a_ValueError_with_its_sentence_and_carries_its_kind_to_the_engine()
    {
        RunResult r = Run(Prelude + "raise bad_argument('scale must be positive', 'scale')\n");
        Assert.NotNull(r.Error);
        Assert.Equal("ValueError", r.Error!.Type);
        Assert.Equal("scale must be positive", Sentence(r));
        Assert.Equal("{\"kind\":\"bad_argument\",\"argument\":\"scale\"}", r.Error!.Refusal!.ToJsonString());
    }

    [Fact]
    public void A_real_failure_carries_no_kind()
    {
        RunResult r = Run(Prelude + "raise ValueError('Failed to commit the edit scope')\n");
        Assert.NotNull(r.Error);
        Assert.Null(r.Error!.Refusal);
        RunResult other = Run(Prelude + "x = 1 / 0\n");
        Assert.Null(other.Error!.Refusal);
    }

    [Fact]
    public void A_missing_required_argument_names_the_argument()
    {
        RunResult r = Run(Prelude + "result = arg('template', required=True)\n");
        Assert.Equal("argument 'template' is required", Sentence(r));
        Assert.Equal(ToolRefusal.BadArgument, r.Error!.Refusal!["kind"]!.GetValue<string>());
        Assert.Equal("template", r.Error!.Refusal!["argument"]!.GetValue<string>());

        RunResult given = Run(Prelude + "result = arg('template', required=True)\n", new JsonObject { ["template"] = "T" });
        Assert.Null(given.Error);
    }

    [Fact]
    public void A_refusal_said_again_by_a_tool_keeps_its_kind_and_a_caught_one_can_be_read()
    {
        RunResult r = Run(Prelude + Views + @"
try:
    find_one(all_views, 'Level 3', 'view')
except ValueError as e:
    kind = refusal_kind(e)
    raise reworded(e, '%s (views of this sheet only)' % e)
");
        Assert.EndsWith("(views of this sheet only)", Sentence(r), StringComparison.Ordinal);
        Assert.Equal(ToolRefusal.NotFound, r.Error!.Refusal!["kind"]!.GetValue<string>());
        Assert.NotEmpty(r.Error!.Refusal!["candidates"]!.AsArray());
    }

    [Fact]
    public void An_api_limit_says_what_to_do_instead_in_the_sentence_and_in_the_details()
    {
        RunResult r = Run(Prelude + "raise api_limit(\"Revit's API cannot create a ramp\", 'model it with a sloped floor (create_floor)')\n");
        Assert.Equal("Revit's API cannot create a ramp: model it with a sloped floor (create_floor)", Sentence(r));
        Assert.Equal(ToolRefusal.ApiLimit, r.Error!.Refusal!["kind"]!.GetValue<string>());
        Assert.Equal("model it with a sloped floor (create_floor)", r.Error!.Refusal!["alternative"]!.GetValue<string>());
    }

    // ── one resolver: exact, miss, tie ─────────────────────────────────────────────────────────

    [Fact]
    public void An_exact_name_an_id_and_a_name_in_another_case_resolve()
    {
        RunResult r = Run(Prelude + Views + @"
result = [find_one(all_views, 'Roof', 'view').Id, find_one(all_views, 4, 'view').Id, find_one(all_views, '4', 'view').Id,
          find_one(all_views, 'section a', 'view').Id, view('Site').Id, template('Plans 1:100').Id, view_or_template('Sections 1:50').Id]
");
        Assert.Null(r.Error);
        Assert.Equal("[5,4,4,4,6,20,21]", r.Value!.ToJsonString());
    }

    [Fact]
    public void A_miss_lists_up_to_five_close_names_with_their_ids_the_closest_first()
    {
        RunResult r = Run(Prelude + Views + "result = view('Level 1')\n");
        Assert.NotNull(r.Error);
        JsonObject refusal = r.Error!.Refusal!;
        Assert.Equal(ToolRefusal.NotFound, refusal["kind"]!.GetValue<string>());
        // The names that hold 'Level 1' whole come first (by name), then the one that only looks like it.
        Assert.Equal(new long[] { 3, 1, 8, 2 }, Ids(refusal));
        Assert.Equal(new[] { "Level 1 - Ceiling", "Level 1 - Plan", "Level 10 - Plan", "Level 2 - Plan" }, Names(refusal));
        Assert.Equal("CeilingPlan", refusal["candidates"]![0]!["type"]!.GetValue<string>());
        Assert.StartsWith("view 'Level 1' not found; close names: 'Level 1 - Ceiling' (id 3, CeilingPlan), 'Level 1 - Plan' (id 1, FloorPlan)", Sentence(r), StringComparison.Ordinal);
        Assert.DoesNotContain("Site", Sentence(r), StringComparison.Ordinal);
        Assert.DoesNotContain("Plans 1:100", Sentence(r), StringComparison.Ordinal);   // a template is not a view
    }

    [Fact]
    public void A_miss_among_many_names_keeps_five_candidates_and_a_miss_with_nothing_close_keeps_none()
    {
        RunResult many = Run(Prelude + "items = [El(i, 'Detail %d' % i) for i in range(1, 40)]\nresult = find_one(items, 'Detail', 'view')\n");
        Assert.Equal(ToolRefusal.MaxCandidates, many.Error!.Refusal!["candidates"]!.AsArray().Count);

        RunResult none = Run(Prelude + Views + "result = view('Basement kitchen')\n");
        Assert.Equal("view 'Basement kitchen' not found", Sentence(none));
        Assert.Equal(ToolRefusal.NotFound, none.Error!.Refusal!["kind"]!.GetValue<string>());
        Assert.Empty(none.Error!.Refusal!["candidates"]!.AsArray());
    }

    [Fact]
    public void A_short_list_is_given_whole_even_when_nothing_is_close()
    {
        RunResult r = Run(Prelude + "levels = [El(11, 'Ground'), El(12, 'First'), El(13, 'Roof')]\nresult = find_one(levels, 'RDC', 'level')\n");
        Assert.Equal(new long[] { 12, 11, 13 }, Ids(r.Error!.Refusal!));
        Assert.Contains("level 'RDC' not found; close names: 'First' (id 12), 'Ground' (id 11), 'Roof' (id 13)", Sentence(r), StringComparison.Ordinal);
    }

    [Fact]
    public void A_tie_lists_the_tied_ids_with_what_tells_them_apart()
    {
        RunResult r = Run(Prelude + @"
all_views = [View(101, 'Level 1', 'FloorPlan'), View(102, 'Level 1', 'CeilingPlan'), View(103, 'Level 1', 'EngineeringPlan'), View(104, 'Level 2', 'FloorPlan')]
result = view('Level 1')
");
        JsonObject refusal = r.Error!.Refusal!;
        Assert.Equal(ToolRefusal.Ambiguous, refusal["kind"]!.GetValue<string>());
        Assert.Equal(new long[] { 101, 102, 103 }, Ids(refusal));
        Assert.Equal("view 'Level 1' is ambiguous (3 elements share the name; pass the id: 101 FloorPlan, 102 CeilingPlan, 103 EngineeringPlan)", Sentence(r));
    }

    [Fact]
    public void A_tie_of_more_than_five_says_how_many_and_lists_five()
    {
        RunResult r = Run(Prelude + "items = [El(i, 'Copy') for i in range(1, 8)]\nresult = find_one(items, 'Copy', 'type')\n");
        Assert.Equal(new long[] { 1, 2, 3, 4, 5 }, Ids(r.Error!.Refusal!));
        Assert.Contains("(7 elements share the name; pass the id: 1, 2, 3, 4, 5)", Sentence(r), StringComparison.Ordinal);
    }

    [Fact]
    public void A_view_or_template_miss_names_the_close_ones_of_both_and_a_tie_is_not_hidden_by_the_template_lookup()
    {
        RunResult miss = Run(Prelude + Views + "result = view_or_template('Sections')\n");
        Assert.Equal(ToolRefusal.NotFound, miss.Error!.Refusal!["kind"]!.GetValue<string>());
        Assert.StartsWith("view or view template 'Sections' not found; close names: ", Sentence(miss), StringComparison.Ordinal);
        Assert.Contains(21L, Ids(miss.Error!.Refusal!));   // the template 'Sections 1:50'
        Assert.Contains(4L, Ids(miss.Error!.Refusal!));    // the view 'Section A'

        RunResult tie = Run(Prelude + @"
all_views = [View(101, 'Level 1', 'FloorPlan'), View(102, 'Level 1', 'CeilingPlan'), View(20, 'Plans', 'FloorPlan', template=True)]
result = view_or_template('Level 1')
");
        Assert.Equal(ToolRefusal.Ambiguous, tie.Error!.Refusal!["kind"]!.GetValue<string>());
        Assert.Equal(new long[] { 101, 102 }, Ids(tie.Error!.Refusal!));
    }

    [Fact]
    public void A_type_is_found_in_its_family_and_an_unknown_family_names_the_close_ones()
    {
        const string Types = @"
door, window = El(900, 'Single Door'), El(901, 'Window Fixed')
all_types = [ElementType(1, '900 x 2100', family=door), ElementType(2, '800 x 2100', family=door), ElementType(3, '900 x 2100', family=window)]
";
        RunResult exact = Run(Prelude + Types + "result = [type_of('900 x 2100', family='Single Door').Id, type_of('800 x 2100').Id]\n");
        Assert.Null(exact.Error);
        Assert.Equal("[1,2]", exact.Value!.ToJsonString());

        RunResult tie = Run(Prelude + Types + "result = type_of('900 x 2100')\n");
        Assert.Equal(ToolRefusal.Ambiguous, tie.Error!.Refusal!["kind"]!.GetValue<string>());
        Assert.Equal(new long[] { 1, 3 }, Ids(tie.Error!.Refusal!));

        RunResult family = Run(Prelude + Types + "result = type_of('900 x 2100', family='Door', what='door type')\n");
        Assert.Equal(ToolRefusal.NotFound, family.Error!.Refusal!["kind"]!.GetValue<string>());
        Assert.Equal("family 'Door' not found among the door types; close names: 'Single Door', 'Window Fixed'", Sentence(family));
        Assert.Equal(new[] { "Single Door", "Window Fixed" }, Names(family.Error!.Refusal!));

        RunResult miss = Run(Prelude + Types + "result = type_of('900 x 2000', family='Single Door')\n");
        Assert.Equal(new long[] { 1, 2 }, Ids(miss.Error!.Refusal!));
    }

    [Fact]
    public void A_category_that_does_not_exist_names_the_close_ones()
    {
        RunResult r = Run(Prelude + "result = category('Column')\n");
        Assert.Equal(ToolRefusal.NotFound, r.Error!.Refusal!["kind"]!.GetValue<string>());
        Assert.Equal(new[] { "Columns", "Structural Columns" }, Names(r.Error!.Refusal!));
        Assert.StartsWith("category 'Column' not found; close names: 'Columns' (id -2000100)", Sentence(r), StringComparison.Ordinal);

        RunResult found = Run(Prelude + "result = category('walls').Id\n");
        Assert.Equal(-2000011L, found.Value!.GetValue<long>());
    }

    // ── an API limit is refused before the model is looked at ──────────────────────────────────

    [Theory]
    [InlineData("add_schedule_calculated_field.py", "formula", "Revit's API cannot write a schedule formula", "Schedule Properties > Fields > Calculated Value")]
    [InlineData("add_schedule_calculated_field.py", "percentage", "Revit's API cannot create a percentage column", "add_schedule_field")]
    [InlineData("create_spot_dimension.py", "slope", "Revit's API cannot create a spot slope", "place spot slopes in Revit")]
    public void A_kind_the_api_cannot_create_is_refused_first_as_an_api_limit(string script, string kind, string says, string instead)
    {
        // No schedule, view or element resolves here (the stand-ins have none): the refusal comes before any lookup.
        RunResult r = Run(Prelude + Resource(script), new JsonObject { ["schedule"] = "no such schedule", ["view"] = "no such view", ["kind"] = kind });
        Assert.NotNull(r.Error);
        Assert.StartsWith(says, Sentence(r), StringComparison.Ordinal);
        Assert.Equal(ToolRefusal.ApiLimit, r.Error!.Refusal!["kind"]!.GetValue<string>());
        Assert.Contains(instead, r.Error!.Refusal!["alternative"]!.GetValue<string>(), StringComparison.Ordinal);
        Assert.Contains(instead, Sentence(r), StringComparison.Ordinal);
    }

    [Theory]
    [InlineData("add_schedule_calculated_field.py")]
    [InlineData("create_spot_dimension.py")]
    public void A_kind_that_does_not_exist_is_a_bad_argument(string script)
    {
        RunResult r = Run(Prelude + Resource(script), new JsonObject { ["schedule"] = "S", ["view"] = "V", ["kind"] = "ratio" });
        Assert.Equal(ToolRefusal.BadArgument, r.Error!.Refusal!["kind"]!.GetValue<string>());
        Assert.Equal("kind", r.Error!.Refusal!["argument"]!.GetValue<string>());
    }

    // ── the prelude and the scripts share one namespace ─────────────────────────────────────────

    /// <summary>The helpers a refusal is built with. A tool script runs in the prelude's namespace: a script variable of
    /// one of these names would replace the helper for that run, and the next miss would fail on it.</summary>
    private const string Helpers = "refusal|refusal_kind|reworded|bad_argument|api_limit|name_key|closeness|close_names|candidate_rows|rows_said|not_found|ambiguous|family_name";

    [Fact]
    public void No_tool_script_binds_the_name_of_a_refusal_helper()
    {
        var binding = new System.Text.RegularExpressions.Regex(
            @"^\s*(def|class)\s+(" + Helpers + @")\b"
            + @"|(?<![\w.])(" + Helpers + @")\s*(=(?!=)|\+=)"
            + @"|\bfor\s+([\w ,]*,\s*)?(" + Helpers + @")\b"
            + @"|\b(as|global)\s+(" + Helpers + @")\b"
            + @"|\blambda\s+([\w ,]*,\s*)?(" + Helpers + @")\b",
            System.Text.RegularExpressions.RegexOptions.CultureInvariant, TimeSpan.FromSeconds(5));
        System.Reflection.Assembly assembly = typeof(TypedToolCatalog).Assembly;
        int scripts = 0;
        foreach (string resource in assembly.GetManifestResourceNames())
        {
            if (!resource.StartsWith(TypedToolCatalog.ResourcePrefix, StringComparison.Ordinal) || !resource.EndsWith(".py", StringComparison.Ordinal))
            {
                continue;
            }
            string file = resource[TypedToolCatalog.ResourcePrefix.Length..];
            if (file.StartsWith('_'))
            {
                continue;   // the preludes define the helpers (_common) or are a module of their own (_family)
            }
            scripts++;
            string[] lines = Resource(file).Split('\n');
            for (int i = 0; i < lines.Length; i++)
            {
                string code = lines[i].Split('#')[0];
                Assert.False(binding.IsMatch(code), file + " line " + (i + 1) + " binds a refusal helper of the prelude: " + lines[i].Trim());
            }
        }
        Assert.True(scripts > 200, "the typed tool scripts were not found");
        Assert.Matches(binding, "    closeness = 0");
        Assert.Matches(binding, "for i, ambiguous in pairs:");
        Assert.DoesNotMatch(binding, "    raise not_found('view', ref, items)");
        Assert.DoesNotMatch(binding, "    if refusal_kind(e) == 'ambiguous':");
    }

    [Fact]
    public void An_AutoCAD_tool_names_the_argument_it_misses()
    {
        using Stream s = typeof(TypedToolCatalog).Assembly.GetManifestResourceStream(TypedToolCatalog.AcadResourcePrefix + "_common.py")!;
        string common = new StreamReader(s).ReadToEnd().Replace("\r\n", "\n", StringComparison.Ordinal);
        int a = common.IndexOf("def bad_argument(", StringComparison.Ordinal);
        int b = common.IndexOf("\n\ndef clean_text(", a, StringComparison.Ordinal);
        Assert.True(a >= 0 && b > a, "part of the AutoCAD prelude not found");
        RunResult r = Run(common[a..b] + "\nresult = arg('layer', required=True)\n");
        Assert.Equal("argument 'layer' is required", Sentence(r));
        Assert.Equal("{\"kind\":\"bad_argument\",\"argument\":\"layer\"}", r.Error!.Refusal!.ToJsonString());

        RunResult offset = Run(common[a..b] + "\nresult = page([1, 2])\n", new JsonObject { ["offset"] = -1 });
        Assert.Equal("offset", offset.Error!.Refusal!["argument"]!.GetValue<string>());
    }

    // ── what the run keeps of a refusal, and the twin of the name comparison ───────────────────

    [Fact]
    public void Only_a_known_kind_is_kept_with_bounded_fields()
    {
        Assert.Null(ToolRefusal.Normalise(null));
        Assert.Null(ToolRefusal.Normalise(JsonValue.Create("bad_argument")));
        Assert.Null(ToolRefusal.Normalise(new JsonObject { ["argument"] = "x" }));
        Assert.Null(ToolRefusal.Normalise(new JsonObject { ["kind"] = "made_up" }));

        var candidates = new JsonArray();
        for (int i = 0; i < 9; i++)
        {
            candidates.Add(new JsonObject { ["id"] = i, ["name"] = "N" + i, ["extra"] = "dropped" });
        }
        candidates.Insert(0, JsonValue.Create("not a candidate"));
        JsonObject kept = ToolRefusal.Normalise(new JsonObject
        {
            ["kind"] = "not_found", ["candidates"] = candidates, ["alternative"] = new string('a', 900), ["other"] = 1,
        })!;
        Assert.Equal(new[] { "kind", "candidates", "alternative" }, kept.Select(kv => kv.Key));
        Assert.Equal(4, kept["candidates"]!.AsArray().Count);   // the first five entries, one of which is not an object
        Assert.Equal("{\"id\":0,\"name\":\"N0\"}", kept["candidates"]![0]!.ToJsonString());
        Assert.True(kept["alternative"]!.GetValue<string>().Length < 600);

        JsonObject noId = ToolRefusal.Normalise(new JsonObject { ["kind"] = "ambiguous", ["candidates"] = new JsonArray(new JsonObject { ["id"] = null, ["name"] = "Area" }) })!;
        Assert.Equal("{\"id\":null,\"name\":\"Area\"}", noId["candidates"]![0]!.ToJsonString());
    }

    [Fact]
    public void The_details_an_operation_gives_have_the_shape_a_script_gives()
    {
        JsonObject d = ToolRefusal.Details(ToolRefusal.Ambiguous, new (long, string?, string?)[] { (1, "Level 1", "FloorPlan"), (2, "Level 1", null) });
        Assert.Equal("{\"kind\":\"ambiguous\",\"candidates\":[{\"id\":1,\"name\":\"Level 1\",\"type\":\"FloorPlan\"},{\"id\":2,\"name\":\"Level 1\"}]}", d.ToJsonString());
        Assert.Equal(d.ToJsonString(), ToolRefusal.Normalise(d)!.ToJsonString());
    }

    [Fact]
    public void The_name_comparison_is_the_same_in_the_scripts_and_in_the_add_in()
    {
        string[] names =
        {
            "Level 1 - Plan", "Level 2 - Plan", "LEVEL_1_CEILING", "Section A", "Roof", "Site", "{3D}", "Level 10 - Plan", "Niveau 1",
            "Étage 1 - Plan d'étage", "A", "A1", "", "Rez-de-chaussée", "level 1",
        };
        string[] wanted = { "Level 1", "level-1 plan", "Plan", "étage 1", "A", "3D", "Roofs", "" };
        string list = "[" + string.Join(", ", names.Select(n => "'" + n.Replace("'", "\\'", StringComparison.Ordinal) + "'")) + "]";
        foreach (string w in wanted)
        {
            string q = "'" + w + "'";
            RunResult r = Run(Prelude + "names = " + list + "\nresult = [[closeness(n, " + q + ") for n in names], close_names(names, " + q + ", lambda n: n)]\n");
            Assert.Null(r.Error);
            double[] python = r.Value![0]!.AsArray().Select(v => v!.GetValue<double>()).ToArray();
            Assert.Equal(python, names.Select(n => ToolRefusal.Closeness(n, w)).ToArray());
            Assert.Equal(r.Value![1]!.AsArray().Select(v => v!.GetValue<string>()), ToolRefusal.Closest(names, n => n, w));
        }
        Assert.Equal(1.0, ToolRefusal.Closeness("Level 1", "level_1"));
        Assert.Equal(0.8, ToolRefusal.Closeness("Level 1", "Level 1 - Plan"));
        Assert.Equal(0.0, ToolRefusal.Closeness("Roof", "Site"));
        Assert.True(ToolRefusal.Closeness("Level 2 - Plan", "Level 1 - Plan") > ToolRefusal.Closeness("Section A", "Level 1 - Plan"));
    }
}
