// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;

using Rift.Core.Config;
using Rift.Core.Journal;
using Rift.Core.Logging;
using Rift.Scripting;
using Rift.Scripting.Runs;

namespace Rift.AutoCAD.Ops;

/// <summary>
/// ADR-043: what the AutoCAD host gives a discovered add-in operation (<see cref="DiscoveredToolHandlerAttribute"/>): an
/// <see cref="IToolHandler"/> of this assembly marked with the attribute, with a constructor taking this record.
/// </summary>
/// <param name="Log">The add-in log.</param>
/// <param name="Config">The current configuration.</param>
/// <param name="RunQuery">The query and modify paths of <c>run_query</c> and the typed tools.</param>
/// <param name="Journal">The run journal, when it could be opened.</param>
/// <param name="Engine">The IronPython engine.</param>
/// <param name="RunHost">The run host of the active drawing.</param>
public sealed record AcadToolServices(
    FileLog Log,
    Func<RiftConfig> Config,
    RunQueryOp RunQuery,
    RunJournal? Journal,
    Func<IScriptEngine> Engine,
    Func<IRunHost> RunHost);
