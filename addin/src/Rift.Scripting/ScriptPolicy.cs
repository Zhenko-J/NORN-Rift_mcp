// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;

namespace Rift.Scripting;

/// <summary>
/// ADR-036: the Revit members and .NET types an assistant script may not name, in either language. They either leave code
/// that runs after the run and its guard have ended (events, posted commands, updaters, external events, dockable panes:
/// F-R1), or open, create or copy documents behind the guard's back (F-R14). C# refuses them on the bound symbol
/// (<c>CSharpPolicy</c>); Python on the syntax tree and again at run time through the guarded <c>getattr</c>
/// (<c>PythonPolicy</c>, <c>ImportGuard</c>). The event names here are the Revit 2026 API's; the add-in adds the ones it
/// finds by reflection on the loaded API (<see cref="WithEvents"/>), so a newer Revit cannot slip one through.
/// </summary>
public static class ScriptPolicy
{
    /// <summary>Members that schedule deferred code or act on documents outside the run.</summary>
    public static readonly IReadOnlySet<string> DeferredMembers = new HashSet<string>(StringComparer.Ordinal)
    {
        "PostCommand",
        "RegisterUpdater",
        "RegisterDockablePane",
        "OpenDocumentFile",
        "OpenAndActivateDocument",
        "OpenCloudDocument",
        "OpenBuildingComponentDocument",
        "CopyModel",
        "NewProjectDocument",
        "NewProjectTemplateDocument",
        "NewFamilyDocument",
        "NewTitleBlockDocument",
        "EditFamily",
        "ExternalEvent",
        "IExternalEventHandler",
        "UpdaterRegistry",
        "IUpdater",
    };

    /// <summary>
    /// ADR-041 §5: the members that create or open a document a modify run then owns (the guard closes it). Refused in
    /// <c>run_query</c>, allowed in a modify run (<see cref="ForModify"/>).
    /// </summary>
    public static readonly IReadOnlySet<string> DocumentAuthoring = new HashSet<string>(StringComparer.Ordinal)
    {
        "NewFamilyDocument", "NewProjectDocument", "NewProjectTemplateDocument", "NewTitleBlockDocument", "EditFamily", "OpenDocumentFile",
    };

    /// <summary><paramref name="refused"/> without <see cref="DocumentAuthoring"/>: the names refused in a modify run.</summary>
    public static IReadOnlySet<string> ForModify(IReadOnlySet<string> refused)
    {
        ArgumentNullException.ThrowIfNull(refused);
        return new HashSet<string>(refused.Where(n => !DocumentAuthoring.Contains(n)), StringComparer.Ordinal);
    }

    /// <summary>Events of <c>UIApplication</c>, <c>Application</c>, their controlled forms and <c>Document</c> (Revit 2026).</summary>
    public static readonly IReadOnlySet<string> RevitEvents = new HashSet<string>(StringComparer.Ordinal)
    {
        "ApplicationClosing", "ApplicationInitialized", "DialogBoxShowing", "DisplayingOptionsDialog",
        "DockableFrameFocusChanged", "DockableFrameVisibilityChanged", "DocumentChanged", "DocumentClosed", "DocumentClosing",
        "DocumentCreated", "DocumentCreating", "DocumentOpened", "DocumentOpening", "DocumentPrinted", "DocumentPrinting",
        "DocumentReloadedLatest", "DocumentReloadingLatest", "DocumentSaved", "DocumentSavedAs", "DocumentSaving",
        "DocumentSavingAs", "DocumentSynchronizedWithCentral", "DocumentSynchronizingWithCentral", "DocumentWorksharingEnabled",
        "ElementTypeDuplicated", "ElementTypeDuplicating", "FabricationPartBrowserChanged", "FailuresProcessing",
        "FamilyLoadedIntoDocument", "FamilyLoadingIntoDocument", "FileExported", "FileExporting", "FileImported", "FileImporting",
        "FormulaEditing", "Idling", "LinkedResourceOpened", "LinkedResourceOpening", "ProgressChanged", "SelectionChanged",
        "ThemeChanged", "TransferredProjectStandards", "TransferringProjectStandards", "ViewActivated", "ViewActivating",
        "ViewExported", "ViewExporting", "ViewPrinted", "ViewPrinting", "WorksharedOperationProgressChanged",
    };

    /// <summary>
    /// ADR-042 §7: members whose effect neither the run's transaction group nor Revit's undo restores — a link reloaded or
    /// unloaded, coordinates published into a linked file, elements or worksets borrowed from or given back to the central
    /// model, extensible-storage schemas erased. Refused to assistant scripts in Heimdall; the link operations
    /// (<c>reload_link</c>, <c>unload_link</c>) do the first with the user's agreement.
    /// </summary>
    public static readonly IReadOnlySet<string> OutsideUndoMembers = new HashSet<string>(StringComparer.Ordinal)
    {
        "PublishCoordinates",
        "Reload",
        "Unload",
        "LoadFrom",
        "CheckoutElements",
        "CheckoutWorksets",
        "RelinquishOwnership",
        "TransactWithCentral",
        "EraseSchemaAndAllEntities",
    };

    /// <summary>Every name refused in an assistant script: <see cref="DeferredMembers"/>, <see cref="RevitEvents"/> and <see cref="OutsideUndoMembers"/>.</summary>
    public static IReadOnlySet<string> Default { get; } = WithEvents(Array.Empty<string>());

    /// <summary><see cref="Default"/> plus event names found on the loaded Revit API.</summary>
    public static IReadOnlySet<string> WithEvents(IEnumerable<string> extraEvents)
    {
        ArgumentNullException.ThrowIfNull(extraEvents);
        return new HashSet<string>(DeferredMembers.Concat(RevitEvents).Concat(OutsideUndoMembers).Concat(extraEvents), StringComparer.Ordinal);
    }

    /// <summary>Why <paramref name="name"/> is refused, or null (the same sentence in both languages).</summary>
    public static string? Reason(string name, IReadOnlySet<string> refused)
    {
        ArgumentNullException.ThrowIfNull(refused);
        if (!refused.Contains(name))
        {
            return null;
        }
        if (OutsideUndoMembers.Contains(name))
        {
            return name is "Reload" or "Unload" or "LoadFrom"
                ? "a link reloaded or unloaded is not undone by Revit: use reload_link or unload_link (ADR-042)"
                : "Revit's undo does not restore what " + name + " does (central model, linked file or stored data): not available to scripts in Heimdall (ADR-042)";
        }
        if (RevitEvents.Contains(name) || !DeferredMembers.Contains(name))
        {
            return "Revit events are not available to scripts: the handler would run after the run and its guard";
        }
        return name.StartsWith("Open", StringComparison.Ordinal) || name.StartsWith("New", StringComparison.Ordinal) || name is "CopyModel" or "EditFamily"
            ? (DocumentAuthoring.Contains(name)
                ? "a query may not create or open documents: do it in run_modify or with create_family / edit_family (ADR-041)"
                : "scripts may not open, create or copy documents (use open_document)")
            : "deferred code is not available to scripts: it would run after the run and its guard";
    }
}
