// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;

using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;

using Rift.AutoCAD.Guard;
using Rift.AutoCAD.Serialization;
using Rift.Core.Config;
using Rift.Core.Logging;
using Rift.Core.Policy;
using Rift.Core.Protocol;
using Rift.Scripting;
using Rift.Scripting.Runs;

using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Rift.AutoCAD.Ops;

/// <summary>
/// What a run sees inside AutoCAD (ADR-038): the active drawing as target (its file, title and class of ADR-009), the
/// script variables <c>doc</c> (the drawing), <c>db</c> (its database), <c>ed</c> (its editor), <c>DbS</c>, <c>Geo</c>,
/// <c>Acad</c> (the AutoCAD namespaces), <c>System</c> and <c>h</c> (a handle in hexadecimal to its <c>ObjectId</c>), the
/// AutoCAD converter and a fresh <see cref="AcadReadGuard"/>. Created on the main thread for each run. The Revit names
/// <c>uiapp</c>, <c>app</c> and <c>uidoc</c> are None.
/// </summary>
internal sealed class AcadRunHost : IRunHost
{
    private readonly Document _doc;
    private readonly FileLog _log;

    public AcadRunHost(Document doc, Func<RiftConfig> config, FileLog log)
    {
        _doc = doc;
        _log = log;
        Database db = doc.Database;
        string? path = AcadContextOp.PathOf(doc);
        RiftConfig settings = config();
        // Positional order of the C# shape: Doc, UiDoc, UiApp, App = doc, db, ed, null (CSharpHostShape.AutoCad).
        Target = new RunTarget(doc.Editor, null!, db, doc, Path.GetFileName(doc.Name), path,
            DocumentClassifier.Name(DocumentClassifier.Classify(path, settings)), null, settings.CoexistWithOtherAgents);
        Func<string, ObjectId> byHandle = hex =>
            db.GetObjectId(false, new Handle(long.Parse(hex, NumberStyles.HexNumber, CultureInfo.InvariantCulture)), 0);
        Extras = new Dictionary<string, object?>
        {
            ["doc"] = doc,
            ["db"] = db,
            ["ed"] = doc.Editor,
            ["uiapp"] = null,
            ["app"] = null,
            ["uidoc"] = null,
            ["DbS"] = new ScriptNamespace("Autodesk.AutoCAD.DatabaseServices"),
            ["Geo"] = new ScriptNamespace("Autodesk.AutoCAD.Geometry"),
            ["Acad"] = new ScriptNamespace("Autodesk.AutoCAD.ApplicationServices"),
            ["System"] = new ScriptNamespace("System"),
            ["h"] = byHandle,
        };
    }

    public RunTarget Target { get; }

    public IReadOnlyDictionary<string, object?> Extras { get; }

    public ForeignConverter? Converter => AcadJson.TryConvert;

    public IRunGuard CreateGuard() => new AcadReadGuard(_doc, _log);

    /// <summary>The active drawing, or <c>NO_DOCUMENT</c> before anything runs.</summary>
    public static IRunHost Current(Func<RiftConfig> config, FileLog log) =>
        new AcadRunHost(AcApp.DocumentManager.MdiActiveDocument
            ?? throw new OperationException(ErrorCodes.NoDocument, "no drawing is open in AutoCAD", refused: true), config, log);
}
