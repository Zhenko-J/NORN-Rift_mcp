// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

using Xunit;

using Rift.Scripting.Tools;

namespace Rift.Tests;

/// <summary>
/// ADR-042: the conventions every typed tool of M7 follows, checked on the script text so that a new tool cannot forget one
/// (plan <c>m7-coverage</c>, porte 3 § 4). Some apply to every shipped script; the others to the M7 scripts, the older ones
/// having been accepted in Revit with their own shape.
/// </summary>
public sealed class TypedToolConventionTests
{
    /// <summary>The scripts of M7 and of every later wave (ADR-043: M8 fragments follow the same conventions).</summary>
    private static readonly HashSet<string> M7 = new(
        TypedToolTests.ShippedTypedTools().Where(t => t.Wave is "M7" or "M8").Select(t => t.Name), StringComparer.Ordinal);

    public static IEnumerable<object[]> All() => TypedToolCatalog.Default.All.Select(t => new object[] { t.Name });

    public static IEnumerable<object[]> M7Tools() =>
        TypedToolCatalog.Default.All.Where(t => M7.Contains(t.Name)).Select(t => new object[] { t.Name });

    private static TypedTool Tool(string name) => TypedToolCatalog.Default.Find(name)!;

    private static string Body(string name) => Tool(name).Source.Split("# ---- tool body", 2)[1];

    /// <summary>Code with its comments removed, so that a word in a comment does not count.</summary>
    private static string Code(string name) => Regex.Replace(Body(name), @"(?m)^\s*#.*$", string.Empty);

    [Fact]
    public void The_m7_tools_are_in_the_catalogue()
    {
        Assert.NotEmpty(M7);
        Assert.All(M7, n => Assert.NotNull(TypedToolCatalog.Default.Find(n)));
    }

    // ── every shipped script ───────────────────────────────────────────────────────────────────

    /// <summary>M7 scripts only: an older script reads <c>ScheduleFieldId.IntegerValue</c>, which Revit 2026 still has.</summary>
    [Theory]
    [MemberData(nameof(M7Tools))]
    public void No_api_removed_in_revit_2026(string name) =>
        Assert.DoesNotMatch(@"\.IntegerValue\b|DisplayUnitType|\bParameterType\.|\bBuiltInParameterGroup\.|clr\.AddReference", Code(name));

    [Theory]
    [MemberData(nameof(All))]
    public void No_member_whose_effect_revit_cannot_undo(string name) =>
        Assert.DoesNotMatch(@"PublishCoordinates|\.(Reload|Unload|LoadFrom)\(|CheckoutElements|CheckoutWorksets|RelinquishOwnership|TransactWithCentral|EraseSchemaAndAllEntities", Code(name));

    [Theory]
    [MemberData(nameof(All))]
    public void No_document_opened_or_closed_outside_the_family_tools(string name)
    {
        if (!Tool(name).RunsAsAgent)
        {
            Assert.DoesNotMatch(@"\.Close\(|OpenAndActivateDocument|OpenDocumentFile\(|NewFamilyDocument\(|EditFamily\(", Code(name));
        }
    }

    // ── M7 scripts ─────────────────────────────────────────────────────────────────────────────

    [Theory]
    [MemberData(nameof(M7Tools))]
    public void A_write_reads_its_arguments_before_its_single_transaction(string name)
    {
        if (!Tool(name).Writes)
        {
            return;
        }
        string code = Code(name);
        int tx = code.IndexOf("with tx(\"" + name + "\")", StringComparison.Ordinal);
        Assert.True(tx > 0, name + ": one transaction named after the tool");
        Assert.Single(Regex.Matches(code, @"with tx\("));
        Assert.DoesNotMatch(@"\barg\(", code[tx..]);
    }

    [Theory]
    [MemberData(nameof(M7Tools))]
    public void A_read_leaves_the_selection_and_the_view_alone(string name)
    {
        if (!Tool(name).Writes)
        {
            Assert.DoesNotMatch(@"SetElementIds|\.ActiveView\s*=|RequestViewChange|ShowElements|RefreshActiveView|TaskDialog", Code(name));
        }
    }

    [Theory]
    [MemberData(nameof(M7Tools))]
    public void A_read_that_takes_a_limit_answers_one_page(string name)
    {
        string code = Code(name);
        if (!Tool(name).Writes && code.Contains("arg(\"limit\"", StringComparison.Ordinal))
        {
            Assert.Contains("page(", code, StringComparison.Ordinal);
        }
    }

    [Theory]
    [MemberData(nameof(M7Tools))]
    public void A_write_that_creates_in_a_loop_caps_what_it_lists(string name)
    {
        string code = Code(name);
        bool loopCreates = LoopCreates(code);
        if (Tool(name).Writes && loopCreates)
        {
            Assert.Contains("listed(", code, StringComparison.Ordinal);
        }
    }

    private static readonly Regex s_create = new(@"\.Create\(|NewFamilyInstance\(|NewRoom|NewDimension\(|NewTag|NewDetailCurve\(", RegexOptions.None, TimeSpan.FromSeconds(1));

    /// <summary>
    /// Whether a <c>for</c> loop creates elements in its body, read line by line (indentation gives the body). A loop over a
    /// literal tuple (two plan types, say) is bounded by the script itself and does not count.
    /// </summary>
    private static bool LoopCreates(string code)
    {
        string[] lines = code.Split('\n');
        for (int i = 0; i < lines.Length; i++)
        {
            string line = lines[i];
            string trimmed = line.TrimStart();
            if (!trimmed.StartsWith("for ", StringComparison.Ordinal) || !trimmed.TrimEnd().EndsWith(':') || trimmed.Contains(" in (", StringComparison.Ordinal))
            {
                continue;
            }
            int indent = line.Length - trimmed.Length;
            for (int j = i + 1; j < lines.Length; j++)
            {
                string body = lines[j];
                if (body.Trim().Length == 0)
                {
                    continue;
                }
                if (body.Length - body.TrimStart().Length <= indent)
                {
                    break;
                }
                if (s_create.IsMatch(body))
                {
                    return true;
                }
            }
        }
        return false;
    }

    [Theory]
    [MemberData(nameof(M7Tools))]
    public void The_answer_is_a_dictionary(string name) =>
        Assert.Matches(@"(?m)^\s*result\s*=\s*(\{|page\(|dict\(|[A-Za-z_]\w*\s*$)", Code(name));

    [Theory]
    [MemberData(nameof(M7Tools))]
    public void No_bare_exception_and_no_file_access(string name)
    {
        string code = Code(name);
        Assert.DoesNotMatch(@"raise Exception\(|(?m)^\s*raise\s*$", code);
        Assert.DoesNotMatch(@"System\.IO|\bFile\.|\bDirectory\.|\bopen\(|StreamWriter|codecs", code);
    }

    [Theory]
    [MemberData(nameof(M7Tools))]
    public void Lengths_go_out_in_millimetres(string name)
    {
        string code = Code(name);
        if (Regex.IsMatch(code, @"get_BoundingBox|\.Volume\b|\.Area\b|DistanceTo|ComputeCentroid|\.Elevation\b|\.Length\b"))
        {
            Assert.True(code.Contains("MM", StringComparison.Ordinal) || code.Contains("pt_mm(", StringComparison.Ordinal), name);
        }
    }

    [Theory]
    [MemberData(nameof(M7Tools))]
    public void Text_written_into_the_model_is_cleaned(string name)
    {
        string code = Code(name);
        if (Tool(name).Writes && Regex.IsMatch(code, @"arg\(""(name|text|description|issued_by|issued_to|comments)""\)"))
        {
            Assert.Contains("clean_text(", code, StringComparison.Ordinal);
        }
    }
}
