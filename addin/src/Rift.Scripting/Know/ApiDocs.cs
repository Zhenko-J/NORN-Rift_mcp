// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml;
using System.Xml.Linq;

namespace Rift.Scripting.Know;

/// <summary>The documentation of one API type or member, as its XML documentation file writes it, flattened to plain text.</summary>
/// <param name="Summary">What it is or does.</param>
/// <param name="Remarks">Conditions, caveats and notes (null when the file has none).</param>
/// <param name="Returns">What a method returns.</param>
/// <param name="Parameters">Each parameter's text, by parameter name.</param>
/// <param name="Exceptions">Each exception it may throw: the exception type's short name and when.</param>
/// <param name="Since">The Revit year that introduced it, when the file says.</param>
public sealed record ApiDoc(
    string? Summary,
    string? Remarks,
    string? Returns,
    IReadOnlyDictionary<string, string> Parameters,
    IReadOnlyList<(string Type, string When)> Exceptions,
    string? Since);

/// <summary>
/// The XML documentation file that ships beside an API assembly (<c>RevitAPI.xml</c> next to <c>RevitAPI.dll</c> in the
/// Revit folder or a reference package), read on this machine and never redistributed. Entries are matched to the members
/// <see cref="ApiAssembly"/> reads by owner, name and parameter types written the short way on both sides
/// (<c>IList&lt;ElementId&gt;</c>), so an overload gets its own text; when the types cannot be told apart a single
/// overload of that arity still matches. The file is read with DTDs prohibited and no external resolution.
/// </summary>
public sealed class ApiDocs
{
    private static readonly Dictionary<string, string> s_primitives = new(StringComparer.Ordinal)
    {
        ["Boolean"] = "bool", ["Char"] = "char", ["SByte"] = "sbyte", ["Byte"] = "byte", ["Int16"] = "short",
        ["UInt16"] = "ushort", ["Int32"] = "int", ["UInt32"] = "uint", ["Int64"] = "long", ["UInt64"] = "ulong",
        ["Single"] = "float", ["Double"] = "double", ["String"] = "string", ["Object"] = "object", ["Void"] = "void",
    };

    private static readonly Regex s_token = new(@"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*", RegexOptions.CultureInvariant, TimeSpan.FromSeconds(1));
    private static readonly Regex s_spaces = new(@"\s+", RegexOptions.CultureInvariant, TimeSpan.FromSeconds(1));
    private static readonly Regex s_arity = new(@"`+\d+", RegexOptions.CultureInvariant, TimeSpan.FromSeconds(1));

    private readonly Dictionary<string, ApiDoc> _types = new(StringComparer.Ordinal);
    private readonly Dictionary<string, List<(string[] Parameters, ApiDoc Doc)>> _members = new(StringComparer.Ordinal);

    private ApiDocs()
    {
    }

    /// <summary>How many types and members the file documents.</summary>
    public int Count { get; private set; }

    /// <summary>The documentation file beside the assembly at <paramref name="assemblyPath"/>, or null when there is none or it cannot be read.</summary>
    public static ApiDocs? Beside(string assemblyPath)
    {
        ArgumentException.ThrowIfNullOrEmpty(assemblyPath);
        string xml = Path.ChangeExtension(assemblyPath, ".xml");
        if (!File.Exists(xml))
        {
            return null;
        }
        try
        {
            using FileStream stream = File.OpenRead(xml);
            return Read(stream);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or XmlException)
        {
            return null;
        }
    }

    /// <summary>Reads an XML documentation stream (<c>&lt;doc&gt;&lt;members&gt;&lt;member name="M:..."&gt;</c>).</summary>
    public static ApiDocs Read(Stream stream)
    {
        ArgumentNullException.ThrowIfNull(stream);
        var docs = new ApiDocs();
        var settings = new XmlReaderSettings
        {
            DtdProcessing = DtdProcessing.Prohibit,
            XmlResolver = null,
            IgnoreComments = true,
            IgnoreProcessingInstructions = true,
        };
        using var reader = XmlReader.Create(stream, settings);
        reader.MoveToContent();
        while (!reader.EOF)
        {
            if (reader.NodeType == XmlNodeType.Element && reader.Name == "member")
            {
                string? id = reader.GetAttribute("name");
                if (XNode.ReadFrom(reader) is XElement member && id is not null)
                {
                    try
                    {
                        docs.Add(id, member);
                    }
                    catch (Exception ex) when (ex is ArgumentException or InvalidOperationException or FormatException)
                    {
                        // One malformed entry never costs the others (nor describe_api itself).
                    }
                }
                continue;
            }
            reader.Read();
        }
        return docs;
    }

    /// <summary>The documentation of a type, by its full name (<see cref="ApiType.FullName"/>); null when the file has none.</summary>
    public ApiDoc? ForType(ApiType type)
    {
        ArgumentNullException.ThrowIfNull(type);
        return _types.TryGetValue(StripGenerics(type.FullName), out ApiDoc? doc) ? doc : null;
    }

    /// <summary>The documentation of <paramref name="member"/> declared in <paramref name="declaredIn"/>; null when no entry matches.</summary>
    public ApiDoc? ForMember(ApiType declaredIn, ApiMember member)
    {
        ArgumentNullException.ThrowIfNull(declaredIn);
        ArgumentNullException.ThrowIfNull(member);
        string name = member.Kind == ApiMemberKind.Constructor ? "#ctor" : StripGenerics(member.Name);
        string key = Key(Prefix(member.Kind), StripGenerics(declaredIn.FullName), name);
        if (!_members.TryGetValue(key, out List<(string[] Parameters, ApiDoc Doc)>? candidates))
        {
            return null;
        }
        if (member.Kind is not (ApiMemberKind.Method or ApiMemberKind.Constructor or ApiMemberKind.Property))
        {
            return candidates[0].Doc;
        }
        string[] wanted = member.Parameters.Select(p => Normalize(p.Type)).ToArray();
        foreach ((string[] parameters, ApiDoc doc) in candidates)
        {
            if (parameters.Length == wanted.Length && parameters.Zip(wanted).All(x => x.First == "?" || x.First == x.Second))
            {
                return doc;
            }
        }
        List<(string[] Parameters, ApiDoc Doc)> sameArity = candidates.Where(c => c.Parameters.Length == wanted.Length).ToList();
        return sameArity.Count == 1 ? sameArity[0].Doc : null;
    }

    private void Add(string id, XElement member)
    {
        if (id.Length < 3 || id[1] != ':')
        {
            return;
        }
        char prefix = id[0];
        string rest = id[2..];
        ApiDoc doc = Parse(member);
        if (prefix == 'T')
        {
            _types.TryAdd(s_arity.Replace(rest, string.Empty), doc);
            Count++;
            return;
        }
        if (prefix is not ('M' or 'P' or 'F' or 'E'))
        {
            return;
        }
        int open = rest.IndexOf('(', StringComparison.Ordinal);
        int close = rest.LastIndexOf(')');
        if (open >= 0 && close < open)
        {
            // A truncated id (RevitAPIIFC.xml of Revit 2026 has two, cut inside their parameter list): skipped.
            return;
        }
        string path = open < 0 ? rest : rest[..open];
        string args = open < 0 ? string.Empty : rest[(open + 1)..close];
        int dot = path.LastIndexOf('.');
        if (dot <= 0)
        {
            return;
        }
        string name = path[(dot + 1)..];
        if (name.Contains('#', StringComparison.Ordinal) && name != "#ctor")
        {
            // An explicit interface implementation: not a public member of the type.
            return;
        }
        string owner = s_arity.Replace(path[..dot], string.Empty);
        string[] parameters = SplitTopLevel(args).Select(NormalizeXml).ToArray();
        string key = Key(prefix, owner, s_arity.Replace(name, string.Empty));
        if (!_members.TryGetValue(key, out List<(string[] Parameters, ApiDoc Doc)>? list))
        {
            _members[key] = list = new List<(string[] Parameters, ApiDoc Doc)>();
        }
        list.Add((parameters, doc));
        Count++;
    }

    private static string Key(char prefix, string owner, string name) => prefix + ":" + owner + "." + name;

    private static char Prefix(ApiMemberKind kind) => kind switch
    {
        ApiMemberKind.Constructor or ApiMemberKind.Method => 'M',
        ApiMemberKind.Property => 'P',
        ApiMemberKind.Event => 'E',
        _ => 'F',
    };

    private static ApiDoc Parse(XElement member)
    {
        var parameters = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (XElement p in member.Elements("param"))
        {
            string? name = (string?)p.Attribute("name");
            string? text = Text(p);
            if (name is not null && text is not null)
            {
                parameters.TryAdd(name, text);
            }
        }
        var exceptions = new List<(string Type, string When)>();
        foreach (XElement e in member.Elements("exception"))
        {
            string? when = Text(e);
            if (when is not null)
            {
                exceptions.Add((CrefName((string?)e.Attribute("cref") ?? string.Empty), when));
            }
        }
        return new ApiDoc(Text(member.Element("summary")), Text(member.Element("remarks")), Text(member.Element("returns")),
            parameters, exceptions, Text(member.Element("since")));
    }

    /// <summary>An element's text on one line: references shown by short name, markup dropped, whitespace collapsed.</summary>
    private static string? Text(XElement? element)
    {
        if (element is null)
        {
            return null;
        }
        var sb = new StringBuilder();
        Append(sb, element);
        string text = s_spaces.Replace(sb.ToString(), " ").Trim();
        return text.Length == 0 ? null : text;
    }

    private static void Append(StringBuilder sb, XElement element)
    {
        foreach (XNode node in element.Nodes())
        {
            switch (node)
            {
                case XText t:
                    sb.Append(t.Value);
                    break;
                case XElement e when e.Name.LocalName is "see" or "seealso":
                    string? shown = (string?)e.Attribute("langword") ?? (e.IsEmpty ? null : e.Value);
                    sb.Append(string.IsNullOrWhiteSpace(shown) ? CrefName((string?)e.Attribute("cref") ?? string.Empty) : shown);
                    break;
                case XElement e when e.Name.LocalName is "paramref" or "typeparamref":
                    sb.Append((string?)e.Attribute("name"));
                    break;
                case XElement e when e.Name.LocalName is "para" or "br":
                    sb.Append(' ');
                    Append(sb, e);
                    sb.Append(' ');
                    break;
                case XElement e when e.Name.LocalName is "item":
                    sb.Append(" - ");
                    Append(sb, e);
                    break;
                case XElement e when e.Name.LocalName is "code" && e.Attribute("source") is not null:
                    // A pointer to a snippet file that is not shipped: nothing to show.
                    break;
                case XElement e:
                    Append(sb, e);
                    break;
            }
        }
    }

    /// <summary>A cref shown the short way: <c>T:A.B.Wall</c> → <c>Wall</c>, <c>M:A.B.Wall.Create(...)</c> → <c>Wall.Create</c>.</summary>
    private static string CrefName(string cref)
    {
        string s = cref.Length > 2 && cref[1] == ':' ? cref[2..] : cref;
        bool isType = cref.StartsWith("T:", StringComparison.Ordinal);
        int open = s.IndexOf('(', StringComparison.Ordinal);
        if (open >= 0)
        {
            s = s[..open];
        }
        s = s_arity.Replace(s, string.Empty);
        string[] parts = s.Split('.');
        return isType || parts.Length < 2 ? parts[^1] : parts[^2] + "." + parts[^1];
    }

    /// <summary>A parameter type as <see cref="ApiAssembly"/> writes it, reduced to the comparable form.</summary>
    internal static string Normalize(string type)
    {
        // ApiAssembly already moved ref/out into the parameter's modifier: the type alone remains.
        string s = type.Replace(" ", string.Empty, StringComparison.Ordinal);
        return s_token.Replace(s, m => LastSegment(m.Value));
    }

    /// <summary>A parameter type as an XML documentation id writes it (<c>System.Collections.Generic.IList{Autodesk.Revit.DB.ElementId}@</c>), reduced the same way.</summary>
    internal static string NormalizeXml(string type)
    {
        if (type.StartsWith('`'))
        {
            // A generic parameter (``0): any type matches.
            return "?";
        }
        string s = type.TrimEnd('@').Replace('{', '<').Replace('}', '>');
        s = Regex.Replace(s, @"\[[0-9:,]*\]", m => "[" + new string(',', m.Value.Count(c => c == ',')) + "]", RegexOptions.CultureInvariant, TimeSpan.FromSeconds(1));
        s = s_token.Replace(s, m =>
        {
            string last = LastSegment(m.Value);
            return s_primitives.TryGetValue(last, out string? keyword) && m.Value.StartsWith("System.", StringComparison.Ordinal) ? keyword : last;
        });
        return Regex.Replace(s, @"``?\d+", "?", RegexOptions.CultureInvariant, TimeSpan.FromSeconds(1));
    }

    private static string LastSegment(string dotted)
    {
        int dot = dotted.LastIndexOf('.');
        return dot < 0 ? dotted : dotted[(dot + 1)..];
    }

    private static string StripGenerics(string name)
    {
        int cut = name.AsSpan().IndexOfAny('<', '`');
        return cut < 0 ? name : name[..cut];
    }

    private static IEnumerable<string> SplitTopLevel(string args)
    {
        if (args.Length == 0)
        {
            yield break;
        }
        int depth = 0;
        int start = 0;
        for (int i = 0; i < args.Length; i++)
        {
            char c = args[i];
            if (c is '{' or '[')
            {
                depth++;
            }
            else if (c is '}' or ']')
            {
                depth--;
            }
            else if (c == ',' && depth == 0)
            {
                yield return args[start..i];
                start = i + 1;
            }
        }
        yield return args[start..];
    }
}
