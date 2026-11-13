// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

using Rift.Core.Protocol;
using Rift.Scripting.CSharp;

namespace Rift.Scripting;

/// <summary>
/// What differs between host applications for assistant scripts (ADR-038 §2): the member names refused in either language
/// (deferred code, document operations, events), the namespaces a C# script may reach, the transaction types the C#
/// checkpoints track, the blocked document calls named from a stack trace and the busy code. <see cref="Revit"/> is built
/// from the constants RIFT had before AutoCAD (<see cref="ScriptPolicy"/>, <see cref="CSharpPolicy"/>,
/// <see cref="Runs.BlockedCalls"/>) and must stay equal to them; <see cref="AutoCad"/> is AutoCAD's.
/// </summary>
public sealed partial class HostProfile
{
    private readonly Func<HostProfile, string, string?> _reason;
    private readonly Regex _blocked;
    private readonly IReadOnlyDictionary<string, string> _blockedOps;

    private HostProfile(string name, string displayName, string apiRoot, IReadOnlySet<string> deferred, IReadOnlySet<string> events,
        IReadOnlySet<string> csharpNamespaces, IReadOnlySet<string> csharpDeniedTypes, IReadOnlyList<string> trackedTransactionTypes,
        Regex blocked, IReadOnlyDictionary<string, string> blockedOps, string busyCode, Func<HostProfile, string, string?> reason)
    {
        Name = name;
        DisplayName = displayName;
        ApiRoot = apiRoot;
        Deferred = deferred;
        Events = events;
        Refused = new HashSet<string>(deferred.Concat(events), StringComparer.Ordinal);
        CSharpNamespaces = csharpNamespaces;
        CSharpDeniedTypes = csharpDeniedTypes;
        TrackedTransactionTypes = trackedTransactionTypes;
        _blocked = blocked;
        _blockedOps = blockedOps;
        BusyCode = busyCode;
        _reason = reason;
    }

    /// <summary><c>revit</c> or <c>autocad</c>: the value of <c>host</c> in discovery records.</summary>
    public string Name { get; }

    /// <summary>The host as sentences name it.</summary>
    public string DisplayName { get; }

    /// <summary>The namespace prefix of the host API (C# refuses deferred members only on its types).</summary>
    public string ApiRoot { get; }

    /// <summary>Members that leave code running after the run, or act on documents, commands or dialogs outside it.</summary>
    public IReadOnlySet<string> Deferred { get; }

    /// <summary>Event names of the host API (handlers would run after the run and its guard).</summary>
    public IReadOnlySet<string> Events { get; }

    /// <summary>Every name refused in an assistant script: <see cref="Deferred"/> and <see cref="Events"/>.</summary>
    public IReadOnlySet<string> Refused { get; }

    public IReadOnlySet<string> CSharpNamespaces { get; }

    public IReadOnlySet<string> CSharpDeniedTypes { get; }

    public IReadOnlyList<string> TrackedTransactionTypes { get; }

    public string BusyCode { get; }

    /// <summary>Revit: exactly the policy RIFT applied before AutoCAD.</summary>
    public static HostProfile Revit { get; } = new(
        "revit", "Revit", "Autodesk.Revit",
        // ADR-042 §7: members whose effect Revit's undo does not restore are refused like deferred code.
        new HashSet<string>(ScriptPolicy.DeferredMembers.Concat(ScriptPolicy.OutsideUndoMembers), StringComparer.Ordinal), ScriptPolicy.RevitEvents,
        CSharpPolicy.AllowedNamespaces, CSharpPolicy.DeniedTypes,
        new[] { "Autodesk.Revit.DB.Transaction", "Autodesk.Revit.DB.SubTransaction", "Autodesk.Revit.DB.TransactionGroup" },
        RevitCall(), new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["SaveAs"] = "save_as", ["Save"] = "save", ["SaveCloudModel"] = "save", ["Close"] = "close",
            ["SynchronizeWithCentral"] = "sync", ["Export"] = "export",
        },
        ErrorCodes.RevitBusy, static (p, n) => ScriptPolicy.Reason(n, p.Refused));

    /// <summary>Commands posted to AutoCAD run after the run has ended, outside its guard (ADR-039 §4).</summary>
    public static readonly IReadOnlySet<string> AcadCommandMembers = new HashSet<string>(StringComparer.Ordinal)
    {
        "SendStringToExecute", "SendCommand", "PostCommand", "Command", "CommandAsync",
        "ExecuteInApplicationContext", "ExecuteInCommandContextAsync",
    };

    /// <summary>
    /// Drawing life cycle and files: AutoCAD cannot veto a save from an event, so these are refused by name (ADR-039 §4).
    /// <c>DocumentManager</c> closes the door to <c>Add</c>, <c>Open</c> and <c>CloseAll</c> without refusing the common name
    /// <c>Add</c> of every .NET collection.
    /// </summary>
    public static readonly IReadOnlySet<string> AcadDocumentMembers = new HashSet<string>(StringComparer.Ordinal)
    {
        "DocumentManager", "Open", "Save", "SaveAs", "CloseAndSave", "CloseAndDiscard", "CloseAll",
        "ReadDwgFile", "Wblock", "DxfOut", "DxfIn",
    };

    public static readonly IReadOnlySet<string> AcadPlotMembers = new HashSet<string>(StringComparer.Ordinal) { "PlotFactory", "PlotEngine" };

    public static readonly IReadOnlySet<string> AcadDialogMembers = new HashSet<string>(StringComparer.Ordinal)
    {
        "ShowModalDialog", "ShowModelessDialog", "ShowModalWindow", "ShowModelessWindow", "ShowAlertDialog",
    };

    /// <summary>Overrules and system variables: they outlive the run or are not rolled back with its transaction.</summary>
    public static readonly IReadOnlySet<string> AcadOtherMembers = new HashSet<string>(StringComparer.Ordinal)
    {
        "AddOverrule", "RemoveOverrule", "Overrule", "SetSystemVariable",
    };

    /// <summary>
    /// ADR-044: what the transaction of an AutoCAD run cannot take back. External references are attached, detached,
    /// reloaded, unloaded and bound outside it (the <c>acad_edit_xrefs</c> operation does it, on the user's agreement in
    /// Heimdall); an object opened through an open-close transaction is written when that transaction ends, whatever the
    /// guard decides; <c>WblockCloneObjects</c> writes into another database.
    /// </summary>
    public static readonly IReadOnlySet<string> AcadOutsideUndoMembers = new HashSet<string>(StringComparer.Ordinal)
    {
        "AttachXref", "OverlayXref", "DetachXref", "ReloadXrefs", "UnloadXrefs", "BindXrefs", "XBindXrefs", "ResolveXrefs",
        "StartOpenCloseTransaction", "OpenCloseTransaction", "WblockCloneObjects",
    };

    /// <summary>
    /// The event names of the AutoCAD 2026 API known at build time (<c>Application</c>, <c>DocumentCollection</c>,
    /// <c>Document</c>, <c>Database</c>, <c>Editor</c>); the add-in adds the ones it finds by reflection on those types
    /// (<see cref="WithEvents"/>). The per-object events of <c>DBObject</c> (<c>Modified</c>, <c>Erased</c>…) are left out:
    /// as names they are too common (a result key "Modified" would be refused), and a handler left on an object is stopped
    /// by the engine's sentinel between runs (ADR-036).
    /// </summary>
    public static readonly IReadOnlySet<string> AcadEvents = new HashSet<string>(StringComparer.Ordinal)
    {
        "Idle", "BeginQuit", "QuitWillStart", "QuitAborted", "EnterModal", "LeaveModal", "SystemVariableChanged",
        "SystemVariableChanging", "DocumentCreated", "DocumentCreateStarted", "DocumentToBeDestroyed", "DocumentDestroyed",
        "DocumentActivated", "DocumentBecameCurrent", "DocumentToBeActivated", "DocumentLockModeChanged",
        "CommandWillStart", "CommandEnded", "CommandCancelled", "CommandFailed", "UnknownCommand", "BeginDocumentClose",
        "CloseWillStart", "CloseAborted", "ObjectAppended", "ObjectModified", "ObjectErased", "ObjectOpenedForModify",
        "ObjectUnappended", "ObjectReappended", "BeginSave", "SaveComplete", "BeginWblockObjects", "BeginInsert",
        "PointMonitor", "SelectionAdded", "PromptedForSelection",
    };

    /// <summary>AutoCAD 2026 (ADR-038, ADR-039).</summary>
    public static HostProfile AutoCad { get; } = new(
        "autocad", "AutoCAD", "Autodesk.AutoCAD",
        new HashSet<string>(AcadCommandMembers.Concat(AcadDocumentMembers).Concat(AcadPlotMembers).Concat(AcadDialogMembers).Concat(AcadOtherMembers)
            .Concat(AcadOutsideUndoMembers), StringComparer.Ordinal),
        AcadEvents,
        new HashSet<string>(CSharpPolicy.AllowedNamespaces.Where(n => !n.StartsWith("Autodesk.", StringComparison.Ordinal)), StringComparer.Ordinal)
        {
            "Autodesk.AutoCAD.DatabaseServices",
            "Autodesk.AutoCAD.Geometry",
            "Autodesk.AutoCAD.Colors",
            "Autodesk.AutoCAD.ApplicationServices",
            "Autodesk.AutoCAD.EditorInput",
            "Autodesk.AutoCAD.Runtime",
        },
        new HashSet<string>(CSharpPolicy.DeniedTypes.Where(n => !n.StartsWith("Autodesk.", StringComparison.Ordinal)), StringComparer.Ordinal)
        {
            "Autodesk.AutoCAD.ApplicationServices.DocumentCollection",
            "Autodesk.AutoCAD.ApplicationServices.DocumentCollectionExtension",
            "Autodesk.AutoCAD.ApplicationServices.DocumentExtension",
            "Autodesk.AutoCAD.Runtime.Overrule",
            // ADR-044: written when it ends, outside the run's transaction.
            "Autodesk.AutoCAD.DatabaseServices.OpenCloseTransaction",
        },
        new[] { "Autodesk.AutoCAD.DatabaseServices.Transaction", "Autodesk.AutoCAD.DatabaseServices.OpenCloseTransaction" },
        AcadCall(), new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["SaveAs"] = "save_as", ["Save"] = "save", ["CloseAndSave"] = "close", ["CloseAndDiscard"] = "close",
            ["Wblock"] = "export", ["DxfOut"] = "export",
        },
        ErrorCodes.AcadBusy, static (p, n) => AcadReason(p, n));

    /// <summary>This profile with event names found on the loaded API (a newer host cannot slip one through).</summary>
    public HostProfile WithEvents(IEnumerable<string> extraEvents)
    {
        ArgumentNullException.ThrowIfNull(extraEvents);
        var events = new HashSet<string>(Events.Concat(extraEvents), StringComparer.Ordinal);
        return new HostProfile(Name, DisplayName, ApiRoot, Deferred, events, CSharpNamespaces, CSharpDeniedTypes, TrackedTransactionTypes,
            _blocked, _blockedOps, BusyCode, _reason);
    }

    /// <summary>Why <paramref name="name"/> is refused by this host, or null (the same sentence in both languages).</summary>
    public string? Reason(string name)
    {
        ArgumentNullException.ThrowIfNull(name);
        return Refused.Contains(name) ? _reason(this, name) : null;
    }

    /// <summary>The blocked document operation named by a stack trace text (save, save_as, close, sync, export), or null.</summary>
    public string? ClassifyBlocked(string? stackTrace)
    {
        if (string.IsNullOrEmpty(stackTrace))
        {
            return null;
        }
        Match m = _blocked.Match(stackTrace);
        return m.Success && _blockedOps.TryGetValue(m.Groups["op"].Value, out string? op) ? op : null;
    }

    /// <summary>Same as <see cref="ClassifyBlocked(string?)"/> on an exception chain.</summary>
    public string? ClassifyBlocked(Exception? error)
    {
        for (Exception? e = error; e is not null; e = e.InnerException)
        {
            string? name = ClassifyBlocked(e.StackTrace) ?? ClassifyBlocked(e.ToString());
            if (name is not null)
            {
                return name;
            }
        }
        return null;
    }

    private static string? AcadReason(HostProfile p, string name)
    {
        if (!p.Refused.Contains(name))
        {
            return null;
        }
        if (AcadCommandMembers.Contains(name))
        {
            return "sending commands to AutoCAD is not available to scripts: the command would run after the run and its guard";
        }
        if (AcadDocumentMembers.Contains(name))
        {
            return "scripts may not open, save, close or export drawings (use the acad_ tools)";
        }
        if (AcadPlotMembers.Contains(name))
        {
            return "plotting is not available to scripts (use acad_export_pdf)";
        }
        if (AcadDialogMembers.Contains(name))
        {
            return "dialogs are not available to scripts: nothing is asked in AutoCAD";
        }
        if (name == "SetSystemVariable")
        {
            return "system variables are not rolled back with the run: scripts may not set them";
        }
        if (AcadOutsideUndoMembers.Contains(name))
        {
            return name.Contains("Xref", StringComparison.Ordinal)
                ? "external references change outside the run's transaction: use acad_edit_xrefs"
                : "this writes outside the run's transaction, which could not take it back: open objects through the run's transaction";
        }
        if (AcadOtherMembers.Contains(name))
        {
            return "overrules are not available to scripts: they would act after the run and its guard";
        }
        return "AutoCAD events are not available to scripts: the handler would run after the run and its guard";
    }

    [GeneratedRegex(@"Autodesk\.Revit\.DB\.Document\.(?<op>SaveAs|SaveCloudModel|Save|Close|SynchronizeWithCentral|Export)\(")]
    private static partial Regex RevitCall();

    [GeneratedRegex(@"Autodesk\.AutoCAD\.(?:DatabaseServices\.Database\.(?<op>SaveAs|Save|Wblock|DxfOut)|ApplicationServices\.DocumentExtension\.(?<op>CloseAndSave|CloseAndDiscard))\(")]
    private static partial Regex AcadCall();
}
