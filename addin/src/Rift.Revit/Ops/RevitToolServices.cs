// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;

using Rift.Core.Config;
using Rift.Core.Journal;
using Rift.Core.Logging;
using Rift.Scripting;
using Rift.Scripting.Runs;

namespace Rift.Revit.Ops;

/// <summary>
/// ADR-043: what the Revit host gives a discovered add-in operation (<see cref="DiscoveredToolHandlerAttribute"/>): an M8
/// handler is an <see cref="IToolHandler"/> of this assembly marked with the attribute, with a constructor taking this
/// record. Nothing else is edited to serve it (the host builds it, after the built-in handlers, before the typed tools).
/// </summary>
/// <param name="Log">The add-in log (never the console).</param>
/// <param name="Config">The current configuration (read at each call: it may be reloaded).</param>
/// <param name="RunQuery">The query and modify paths of <c>run_query</c> and the typed tools (guards, receipts, history).</param>
/// <param name="Journal">The run journal.</param>
/// <param name="Engine">The IronPython engine.</param>
/// <param name="RunHost">The run host of the active document.</param>
/// <param name="ForbiddenRoots">Folders an operation never writes into (RIFT's data and the add-in's own folder).</param>
public sealed record RevitToolServices(
    FileLog Log,
    Func<RiftConfig> Config,
    RunQueryOp RunQuery,
    RunJournal Journal,
    Func<IScriptEngine> Engine,
    Func<IRunHost> RunHost,
    IReadOnlyList<string> ForbiddenRoots);
