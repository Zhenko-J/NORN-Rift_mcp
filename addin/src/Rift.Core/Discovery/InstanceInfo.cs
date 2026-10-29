// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Text.Json.Serialization;

namespace Rift.Core.Discovery;

/// <summary>
/// Shareable metadata of one host instance, written to <c>instances\revit-&lt;pid&gt;.json</c> or
/// <c>instances\acad-&lt;pid&gt;.json</c> (ADR-003, ADR-038). <see cref="Host"/> and <see cref="HostVersion"/> are additions of
/// protocol 2.1; an AutoCAD record leaves <see cref="RevitVersion"/> empty.
/// </summary>
public sealed record InstanceInfo(
    int Pid,
    [property: JsonPropertyName("process_start_utc")] DateTimeOffset ProcessStartUtc,
    string Transport,
    string Pipe,
    [property: JsonPropertyName("revit_version")] string RevitVersion,
    string Build,
    string Engine,
    [property: JsonPropertyName("addin_version")] string AddinVersion,
    int Generation,
    string Protocol,
    IReadOnlyList<string> Capabilities,
    [property: JsonPropertyName("written_utc")] DateTimeOffset WrittenUtc)
{
    public const string RevitHost = "revit";
    public const string AcadHost = "autocad";

    /// <summary><c>revit</c> or <c>autocad</c>; a record without it is Revit's.</summary>
    [JsonPropertyName("host")]
    public string Host { get; init; } = RevitHost;

    /// <summary>Version of the host application (Revit: same as <see cref="RevitVersion"/>; AutoCAD: <c>2026</c>).</summary>
    [JsonPropertyName("host_version")]
    public string? HostVersion { get; init; }
}
