// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;

using Rift.Core.Control;
using Rift.Core.Protocol;

namespace Rift.Scripting.Runs;

/// <summary>What the write policy decided for a write run: the policy applied, or the code that refuses the run.</summary>
/// <param name="Applied"><c>auto</c> (kept without asking) or <c>ask</c> (Keep/Discard in Revit); null when refused.</param>
/// <param name="RefusalCode"><c>MODE_REQUIRED</c> or null.</param>
/// <param name="Reason">Why the run is refused (<c>mode_required</c>), when it is.</param>
public sealed record PolicyDecision(string? Applied, string? RefusalCode, string? Reason)
{
    public bool Refused => RefusalCode is not null;
}

/// <summary>
/// ADR-037, as a pure function of the request: without a working mode (<see cref="WorkMode"/>) every change is refused with
/// <c>MODE_REQUIRED</c>; with Heimdall or Loki the document shown in Revit is written whatever its class (SANDBOX copies are
/// no longer required) with the requested policy, <c>auto</c> unless the call asked for <c>ask</c> (Keep/Discard in Revit).
/// The guards of Heimdall (dry run before keep, agreement before deleting) live in the server.
/// </summary>
public static class WritePolicy
{
    public const string Auto = "auto";
    public const string Ask = "ask";

    public static PolicyDecision Decide(string requested, string? mode)
    {
        if (requested is not (Auto or Ask))
        {
            throw new ArgumentException("policy must be auto or ask", nameof(requested));
        }
        return WorkMode.Parse(mode) is null
            ? new PolicyDecision(null, ErrorCodes.ModeRequired, "mode_required")
            : new PolicyDecision(requested, null, null);
    }

    /// <summary>The message of a refusal, without the document name (it reaches the activity card).</summary>
    public static string RefusalMessage(PolicyDecision decision) => WorkMode.RequiredMessage;
}
