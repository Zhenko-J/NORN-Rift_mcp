# Design: M6 — RIFT in AutoCAD

Written on 2026-10-29 after gate 2 was approved. Signatures, call stack, tests and uncertainties; no method bodies.

**N** = new, **M** = modified, **D** = moved without a change of behaviour. Everything under `Rift.Core` and `Rift.Scripting` is tested without Revit or AutoCAD.

## Files

### `addin/src/Rift.Scripting`

| File | Role |
|---|---|
| `HostProfile.cs` N | what distinguishes a host application for scripts: refused names, C# namespaces, refused types, tracked transaction types, blocked calls, busy code, display name |
| `ScriptPolicy.cs` M | `DeferredMembers` and `RevitEvents` stay (public, same values); `Default` and `WithEvents` become shortcuts to `HostProfile.Revit`; `Reason(name, refused)` keeps its phrase for Revit, `Reason(name, refused, profile)` names the host |
| `Runs/BlockedCalls.cs` M | `Classify(error)` / `ClassifyText(text)` unchanged for Revit; overload `ClassifyText(text, profile)` with the host's expression |
| `Runs/RunQueryOp.cs` M | receives the `HostProfile`; the two "in Revit" phrases take `profile.DisplayName` (Revit text identical) |
| `CSharp/CSharpEngine.cs` M | `CSharpHostShape.AutoCad(references)`; the engine receives the profile |
| `CSharp/CSharpPolicy.cs` M | `AllowedNamespaces` / `DeniedTypes` stay the Revit values; `CheckSymbols(body, model, offset, profile)` reads the profile's |
| `CSharp/CheckpointRewriter.cs` M | tracked transaction types read from the profile |
| `Python/IronPythonEngine.cs` M | no signature change: it already receives `refusedMembers`; the AutoCAD host passes `HostProfile.AutoCad.Refused` |
| `Tools/TypedToolCatalog.cs` M | `Load(assembly)` = Revit, **excludes** the `AutoCad` subfolder; `Load(assembly, HostProfile)`; `PreludeLines` becomes an instance property (two catalogues can coexist in the tests) |
| `Tools/AutoCad/_common.py` N | prelude of the AutoCAD tools: current transaction `tx`, `db`, `doc`, `layer_table()`, `block_table()`, `by_handle(h)`, `entity_summary(e)` |
| `Tools/AutoCad/acad_*.py` N | 19 typed tools (list below), same header `# rift-tool: read | write | write deletes` |

### `addin/src/Rift.Core`

| File | Role |
|---|---|
| `Discovery/DiscoveryFile.cs` M | constructor `(instancesDir, log, prefix = "revit")`; `FileName(pid)` and `KeyFileName(pid)` become instance members (the statics stay for Revit); `PurgeDeadPids` only touches its own prefix |
| `Discovery/InstanceInfo.cs` M | additive fields `host` (`revit` by default) and `host_version` |
| `Protocol/ErrorCodes.cs` M | `AcadBusy = "ACAD_BUSY"`, `WrongHost = "WRONG_HOST"` (the second is only produced by the server; it is declared for the shared table) |
| `Protocol/RequestRouter.cs` M | optional parameter `busyCode` (default `REVIT_BUSY`); the rest unchanged |
| `Control/ModalProbe.cs` D | the Win32 part of `Rift.Revit/Dispatch/BusyProbe.cs` (main window disabled, title of the modal box), unchanged; the Revit `BusyProbe` calls it |
| `Policy/Coexistence.cs` M | `Detect(names, patterns)` unchanged; `DefaultAgentPatternsFor(host)` (AutoCAD list empty) |

### `addin/src/Rift.AutoCAD` (N, `AutoCAD.NET` 25.1 references only)

| File | Role |
|---|---|
| `Rift.AutoCAD.csproj` | `net8.0-windows`, `Private=false` on `acdbmgd`, `acmgd`, `accoremgd`; references `Rift.Core`, `Rift.Scripting`; `BannedApiAnalyzers` |
| `AcadHost.cs` | assembly, symmetric to `Rift.Revit/Host.cs` without ribbon or card; `StatusText()` |
| `Dispatch/AcadDispatcher.cs` | `IJobRunner`: queue, execution in command context from `Application.Idle`, busy probe |
| `Ops/AcadRunHost.cs` | `IRunHost` |
| `Ops/AcadContextOp.cs` | `op: context` (version, build, open documents, active document, active layout, selection, units, declared mode, policy) |
| `Ops/AcadDocumentOp.cs` | `document.open`, `document.save`, `document.close` (tools `acad_open_drawing`, `acad_save_drawing`, `acad_close_drawing`) |
| `Ops/AcadPlotOp.cs` | `acad.export_pdf`: one PDF per layout, outside the guard |
| `Guard/AcadReadGuard.cs` | `IRunGuard` |
| `Guard/AcadWriteGuard.cs` | `IWriteGuard` |
| `Guard/ObjectWatch.cs` | internal subscription to a database's `ObjectAppended / ObjectModified / ObjectErased`, collection of handles by layer and by class |
| `Serialization/AcadJson.cs` | `ForeignConverter` |
| `StatusCommand.cs` | `RIFTSTATUS` command (text on the command line) |

### `addin/src/Rift.AutoCAD.Bootstrap` (N)

| File | Role |
|---|---|
| `App.cs` | `IExtensionApplication`: `Initialize` creates the isolated context and calls `AcadHost.Start` by reflection; `Terminate` calls `Stop` |
| `RiftLoadContext.cs` | exact copy of the one in `Rift.Addin` (loader code, no dependency) |
| `bundle/PackageContents.xml` | `SeriesMin="R25.1" SeriesMax="R25.1"`, `LoadOnAutoCADStartup="True"`, `Platform="AutoCAD*"` |

### `addin/` and tests

| File | Role |
|---|---|
| `Directory.Build.props` M | configurations `Debug A26;Release A26` → `net8.0-windows`, `AcadVersion=2026`; the Revit configurations do not change |
| `rift.sln` M | the two new projects, built only in `A26` |
| `tests/Rift.Tests/HostProfileTests.cs` N, `DiscoveryFileTests.cs` M, `TypedToolTests.cs` M, `RequestRouterTests.cs` M, `ArchitectureTests.cs` M, `ScriptPolicyTests.cs` M, `CSharpEngineTests.cs` M | see the test plan |
| `tests/Rift.PipeHost/Program.cs` M | option `--host autocad`: fake host that writes `acad-<pid>.json` and answers `host: "autocad"` |

### `server/src/rift_mcp`

| File | Role |
|---|---|
| `discovery.py` M | `Instance.host`, `Instance.host_version`; `list_instances` reads `revit-*.json` and `acad-*.json`; `resolve_target(...)` replaces the direct use of `choose_target` (which stays for compatibility) |
| `registry.py` M | `ToolSpec.hosts: tuple[Host, ...] = ("revit",)`; common tools `("revit", "autocad")`; 19 `acad_*` as `("autocad",)` |
| `server.py` M | one client per instance (dictionary by pid); each tool call resolves its target through `resolve_target` |
| `client.py` M | `RevitClient` keeps its name; alias `RiftClient`; the log prefix follows `instance.host` |
| `errors.py` M | `WRONG_HOST` |
| `tools/typed.py` M | the `acad_*` go through the same path as the Revit typed tools |
| `selftest.py` M | `selftest --host autocad` (acceptance checks A1 to A6 on a drawing with a marker) |
| `install.py`, `cli.py` (`doctor`) M | `doctor` lists each application separately |

### Outside code

`setup.ps1` M (AutoCAD step), `docs/DECISIONS.md` (ADR-038, ADR-039), `docs/PROTOCOL.md` (2.1), `SECURITY.md` (limit of the AutoCAD guard), `README.md`, `agents/install.md`, `agents/first-session.md`, `CHANGELOG.md`.

## Types and signatures

### `Rift.Scripting/HostProfile.cs`

```csharp
public sealed record HostProfile(
    string Name,                                   // "revit" | "autocad" — value of InstanceInfo.host
    string DisplayName,                            // "Revit" | "AutoCAD" — in error phrases
    IReadOnlySet<string> Refused,                  // deferred members + host events
    IReadOnlySet<string> Events,                   // "events" subset of Refused (for the phrase)
    IReadOnlySet<string> CSharpNamespaces,         // namespaces allowed to C# scripts
    IReadOnlySet<string> CSharpDeniedTypes,
    IReadOnlyList<string> TrackedTransactionTypes, // CheckpointRewriter
    Regex BlockedCall,                             // named group "op"
    IReadOnlyDictionary<string, string> BlockedOps,// op of the expression → save | save_as | close | sync | export | plot | command
    string BusyCode)                               // REVIT_BUSY | ACAD_BUSY
{
    public static HostProfile Revit { get; }       // built from the current constants, without copying them
    public static HostProfile AutoCad { get; }
    public HostProfile WithEvents(IEnumerable<string> extraEvents);   // events found by reflection on the loaded API
}
```

`HostProfile.AutoCad.Refused` (first draft, completed by reflection on `acdbmgd`/`acmgd` at startup):
- deferred: `SendStringToExecute`, `SendCommand`, `PostCommand`, `Command`, `CommandAsync`, `ExecuteInApplicationContext`, `ExecuteInCommandContextAsync`, `AddOverrule`, `Overrule`, `AddObjectOverrule`, `Register`, `ShowModalDialog`, `ShowModelessDialog`, `ShowModelessWindow`, `ShowAlertDialog`;
- documents: `Open`, `Add`, `AddDocument`, `CloseAll`, `CloseAndSave`, `CloseAndDiscard`, `ReadDwgFile`, `Save`, `SaveAs`, `Wblock`, `DxfOut`, `DxfIn`;
- plotting: `PlotFactory`, `PlotEngine`, `BeginPlot`, `BeginDocument`, `BeginPage`;
- events: all events of `Application`, `DocumentCollection`, `Document`, `Database`, `Editor` found by reflection (`Idle`, `ObjectModified`, `CommandWillStart`, …).

`HostProfile.AutoCad.CSharpNamespaces`: `System`, collections, LINQ, text, `Autodesk.AutoCAD.DatabaseServices`, `.Geometry`, `.Colors`, `.ApplicationServices` (types only — the refused members stay refused), `.EditorInput` (reading the selection). `Autodesk.Revit.*` is not included.

### `Rift.Scripting/CSharp/CSharpEngine.cs`

```csharp
public static CSharpHostShape AutoCad(IReadOnlyList<string> references);
// usings: System, System.Collections.Generic, System.Linq, System.Text,
//         Autodesk.AutoCAD.DatabaseServices, Autodesk.AutoCAD.Geometry
// parameters: "Document doc, Database db, Transaction tx, Editor ed"
```

The AutoCAD C# script has `doc, db, tx, ed, inputs, print, report_progress` in scope (Python: `doc`, `db`, `tx`, `ed`, `DbS`, `Geo`, `Acad`, `System`, `h`). `tx` is the guard's transaction: the script **does not open one** (opening a nested one remains allowed; it is under the guard's).

### `Rift.Core`

```csharp
public sealed class DiscoveryFile
{
    public DiscoveryFile(string instancesDir, FileLog log, string prefix = "revit");
    public string Prefix { get; }
    public string FileNameFor(int pid);      // "<prefix>-<pid>.json"
    public string KeyFileNameFor(int pid);   // "<prefix>-<pid>.key"
    public static string FileName(int pid);  // unchanged: "revit-<pid>.json"
    public static string KeyFileName(int pid);
    // Write, Delete, PurgeDeadPids: signatures unchanged, limited to the prefix
}

public sealed record InstanceInfo(/* current fields unchanged */)
{
    [JsonPropertyName("host")] public string Host { get; init; } = "revit";
    [JsonPropertyName("host_version")] public string? HostVersion { get; init; }
}

public RequestRouter(IEnumerable<IOperationHandler> handlers, JobTable jobs, IJobRunner apiThread, Func<TargetInfo> target, FileLog log,
    TimeSpan? startTimeout = null, TimeSpan? defaultTimeout = null, LeaseManager? lease = null, PauseGate? pause = null,
    string busyCode = ErrorCodes.RevitBusy);
```

### `Rift.AutoCAD`

```csharp
public sealed class AcadHost : IDisposable
{
    public void Start(string bootstrapPath);
    public void Stop();
    public string StatusText();               // RIFT <version> · protocol 2.1 · client <name> since <time> · mode <heimdall|loki|—>
}

internal sealed class AcadDispatcher : IJobRunner
{
    public AcadDispatcher(int generation, FileLog log, Func<string?> modalProbe);
    public void Start();                       // subscribes to Application.Idle
    public void Stop();
    public void Enqueue(Job job);              // queue; the job starts at the next Idle
    public string? BusyReason();               // "command LINE in progress" | title of the modal box | null
    // Idle: if a job is waiting and no command is in progress,
    //       DocumentManager.ExecuteInCommandContextAsync(_ => RunJob(job), null)
}

internal sealed class AcadRunHost : IRunHost
{
    public AcadRunHost(Document active, Func<RiftConfig> config, FileLog log);
    public RunTarget Target { get; }          // UiApp = DocumentManager, App = Application, UiDoc = Document, Doc = Database
    public IReadOnlyDictionary<string, object?> Extras { get; }   // DbS, Geo, Acad, System, h, ed
    public ForeignConverter? Converter { get; }                     // AcadJson.TryConvert
    public IRunGuard CreateGuard();
    public IWriteGuard CreateWriteGuard();
    public IAskDialog? Ask => null;            // nothing is asked in AutoCAD (ADR-037)
}

internal sealed class AcadReadGuard : IRunGuard
{
    public AcadReadGuard(DocumentCollection docs, Document active, FileLog log);
    public void Arm();                         // top-level transaction on the active database; ObjectWatch on each open database
    public GuardReport Disarm(IReadOnlyList<object> leftovers);   // unsubscribes, Aborts everything, never throws
    public Transaction Transaction { get; }    // exposed to the script under the name tx
}

internal sealed class AcadWriteGuard : IWriteGuard
{
    public AcadWriteGuard(DocumentCollection docs, Document target, FileLog log);
    public void Arm(string title);
    public ChangeReceipt Changes { get; }      // ByCategory = by layer; Samples = (handle, class, layer)
    public bool FailureRolledBack { get; }
    public IReadOnlyList<string> Dialogs { get; }   // always empty
    public IReadOnlyList<OtherDocumentWrite> OtherDocuments { get; }
    public GuardReport Disarm(IReadOnlyList<object> leftovers, bool keep);   // Commit if keep and nothing left open, otherwise Abort
}

internal sealed class ObjectWatch : IDisposable
{
    public ObjectWatch(Database db);
    public IReadOnlyCollection<(string Handle, string Class, string Layer, ChangeKind Kind)> Seen { get; }
}

internal static class AcadJson
{
    public static bool TryConvert(object value, out object? json);
    // ObjectId → "handle:2A3F"; Handle → "2A3F"; Point3d/Vector3d → [x,y,z]; Point2d → [x,y];
    // Extents3d → {min, max}; Color → {method, index | rgb}; UnitsValue → name; Matrix3d → 16 numbers
}
```

### AutoCAD tools (`Tools/AutoCad/acad_*.py`)

| Tool | Type | Inputs | Output |
|---|---|---|---|
| `acad_describe_drawing` | read | — | `units`, `layers[{name, objects}]`, `blocks[{name, inserts, attributes}]`, `xrefs[{name, path, status, nested}]`, `layouts[{name, tab_order, titleblocks}]`, `counts` (criterion 1, one request) |
| `acad_list_layers` | read | `name_like?` | name, colour, linetype, lineweight, frozen, locked, off, plottable, objects |
| `acad_list_blocks` | read | `name_like?`, `include_anonymous=false` | definitions, attributes (tag, prompt, constant), insertions per space |
| `acad_list_xrefs` | read | — | name, saved path, found path, state, overlay/attached, nesting |
| `acad_list_layouts` | read | — | layouts, paper size, plot scale, title blocks = block references with attributes in paper space, with values |
| `acad_find_entities` | read | `layer?`, `class?`, `space = model\|paper\|all`, `within?`, `limit=500` | handle, class, layer, extents |
| `acad_map_layers` | write | `mapping[{from, to}]`, `create_missing=true`, `properties?` | renames if `to` does not exist, otherwise **moves** the objects from `from` to `to`; the emptied `from` layer **stays** (removing it = `acad_purge`, confirmed) |
| `acad_set_layer_properties` | write | `items[{layer, color?, linetype?, lineweight?, frozen?, locked?, off?, plottable?}]` | — |
| `acad_move_to_layer` | write | `handles[]` or `filter`, `layer` | — |
| `acad_set_block_attributes` | write | `items[{layout? \| handle?, block?, tag, value}]` | one value per attribute; a missing tag → error for that item, not for the whole batch |
| `acad_add_text` | write | `space`, `layout?`, `point`, `text`, `height`, `layer?`, `style?` | handle |
| `acad_add_line` | write | `space`, `layout?`, `start`, `end`, `layer?` | handle |
| `acad_insert_block` | write | `space`, `layout?`, `block`, `point`, `scale=1`, `rotation=0`, `layer?`, `attributes?` | handle |
| `acad_set_units` | write | `insunits`, `measurement?` | — |
| `acad_erase_entities` | write deletes | `handles[]` | confirmed in the chat in Heimdall |
| `acad_purge` | write deletes | `kinds[layers, blocks, linetypes, text_styles, dim_styles]`, `names?` | confirmed in the chat in Heimdall; dry run = list of what would go |
| `acad_open_drawing` | op | `path`, `read_only=false` | `document.open` |
| `acad_save_drawing` | op | `expected_document`, `save_as?` | `document.save` |
| `acad_close_drawing` | op | `expected_document`, `save=false` | `document.close`, confirmed in the chat in Heimdall |
| `acad_export_pdf` | op | `layouts[] \| "all"`, `folder` | one PDF per layout, paths written |

(20 rows: `acad_export_pdf` is served by `AcadPlotOp`, the three `*_drawing` by `AcadDocumentOp`; the other 16 are catalogue scripts.)

### Server

```python
Host = Literal["revit", "autocad"]

@dataclass(frozen=True, slots=True)
class Instance:
    # current fields unchanged
    host: Host = "revit"
    host_version: str | None = None

def resolve_target(
    instances: list[Instance], *, hosts: tuple[Host, ...], pid: int | None = None, pinned: int | None = None
) -> Instance:
    """pid given: it must be in `hosts`, otherwise WRONG_HOST (nothing is sent).
    Pinned target of a host in `hosts`: that one.
    Otherwise the instances of `hosts`: exactly one → that one; none → NO_TARGET (phrase naming the host);
    several → AMBIGUOUS_TARGET with the list {pid, host, document}."""

@dataclass(frozen=True)
class ToolSpec:
    # current fields unchanged
    hosts: tuple[Host, ...] = ("revit",)
```

## Call stack

**Read: `acad_describe_drawing`**

```
assistant → server.py tool acad_describe_drawing
  → resolve_target(instances, hosts=("autocad",), pinned=…)          # WRONG_HOST / NO_TARGET / AMBIGUOUS_TARGET here
  → clients[pid].call("tool", {name, inputs})                         # lease, signature, pipe rift-acad-<pid>
AutoCAD, pipe thread:
  PipeListener → RequestAuthenticator → RequestRouter → ToolOp → TypedToolOp (AutoCAD catalogue)
  → JobTable.Add → AcadDispatcher.Enqueue
AutoCAD, main thread:
  Application.Idle → ExecuteInCommandContextAsync → AcadDispatcher.RunJob
  → RunQueryOp.Execute(mode: query, host = AcadRunHost, profile = AutoCad)
    → PythonPolicy (AutoCad profile) → compile
    → AcadReadGuard.Arm  (transaction tx, ObjectWatch)
    → IronPythonEngine.Run(_common.py + acad_describe_drawing.py)
    → AcadReadGuard.Disarm → Abort; ObjectWatch empty → outcome ok
    → RunJournal.Write → result
  ← signed answer {target: {pid, host: "autocad", document: {title, path}}}
```

**Change in Heimdall: `acad_map_layers`**

```
server: mode heimdall, dry_run absent → true
  → resolve_target → call tool {name, inputs, dry_run: true, expected_document}
AutoCAD: … → RunQueryOp.RunModify
    → expected_document == active document? otherwise DOCUMENT_CHANGED
    → AcadWriteGuard.Arm("acad_map_layers")
    → script
    → Changes (ObjectWatch of the target database); OtherDocuments (ObjectWatch of the others)
    → Disarm(keep: false) → Abort                 # dry run
  ← receipt {added, modified, deleted, by_category: by layer, samples}
server: the assistant reviews, calls again with dry_run: false (same arguments, otherwise DRY_RUN_FIRST as in Revit)
AutoCAD: same path → Disarm(keep: true) → Commit within the current command → one undo entry
```

**Deletion in Heimdall: `acad_purge`** — same path; at `dry_run: false` the server answers `CONFIRM_IN_CHAT` with a token (existing `TypedTool.Deletes` mechanism); `confirm_change` only on a yes from the user.

**Export: `acad_export_pdf`** — `op: tool acad.export_pdf` → `AcadPlotOp` on the main thread, **outside the guard** and outside any transaction, background `PlotEngine` disabled (`BACKGROUNDPLOT` set to 0 for the duration of the export, then restored), paths checked by `ExportPaths`; answer = list of files written.

**Busy** — `RequestRouter` waits `startTimeout` (30 s) for the job to start; otherwise `ACAD_BUSY` + `AcadDispatcher.BusyReason()`.

## Test plan

Assertions written **before** the tests. Each one fails on the current code.

### C# (`Rift.Tests`, without AutoCAD)

1. `HostProfileTests.Revit_profile_is_the_current_policy`: `HostProfile.Revit.Refused` **equals** `ScriptPolicy.Default`; `CSharpNamespaces` equals `CSharpPolicy.AllowedNamespaces`; `BusyCode == "REVIT_BUSY"`; the Revit traces of the current `BlockedCalls` tests give the same values through the profile.
2. `HostProfileTests.AutoCad_refuses_deferred_and_document_calls`: for each name of `SendStringToExecute, ExecuteInCommandContextAsync, ReadDwgFile, SaveAs, CloseAndSave, PlotFactory, Idle, ObjectModified`, `ScriptPolicy.Reason(n, AutoCad.Refused, AutoCad)` is not null and contains "AutoCAD" or "documents".
3. `ScriptPolicyTests.Python_script_naming_SendStringToExecute_is_refused_in_AutoCad`: `PolicyError` before execution, exact line.
4. `CSharpEngineTests.AutoCad_shape_refuses_Revit_namespace`: a C# script that cites `Autodesk.Revit.DB.Wall` is refused with the AutoCAD profile; a script that cites `Autodesk.AutoCAD.DatabaseServices.LayerTableRecord` passes the policy (compiled against fake types of the same name in the test assembly).
5. `BlockedCallsTests.AutoCad_trace_SaveAs`: `ClassifyText("at Autodesk.AutoCAD.DatabaseServices.Database.SaveAs(String fileName, DwgVersion version)", AutoCad) == "save_as"`; the same trace with the Revit profile returns `null`.
6. `DiscoveryFileTests.Prefixes_do_not_touch_each_other`: `acad-<pid>.json` written with the `acad` prefix; `PurgeDeadPids` of the `acad` prefix leaves a `revit-<dead-pid>.json` in place, and vice versa.
7. `DiscoveryFileTests.InstanceInfo_host_fields`: the JSON of a Revit instance contains `"host":"revit"` **and** still `"revit_version"`; the AutoCAD one `"host":"autocad"` and `"host_version":"25.1"`.
8. `TypedToolTests.AutoCad_catalogue`: `Load(asm, AutoCad).Names` = the 16 scripts, all prefixed `acad_`; `Load(asm).Names` (Revit) **contains no** `acad_` and still has 66 names; `acad_purge` and `acad_erase_entities` have `Deletes == true`.
9. `RequestRouterTests.Busy_code_comes_from_host`: a fake `IJobRunner` that never starts → `ACAD_BUSY` with `busyCode: AcadBusy`, `REVIT_BUSY` without the parameter.
10. `ArchitectureTests`: `Rift.Core` and `Rift.Scripting` reference neither `RevitAPI` nor `acdbmgd`; `Rift.AutoCAD` does not reference `RevitAPI`; `Rift.Revit` does not reference `acdbmgd`.

### Python (`server/tests`)

11. `unit/test_discovery.py::test_lists_both_hosts`: a folder with `revit-1.json` and `acad-2.json` → two instances, `host` = `revit` and `autocad`; an old `revit-3.json` without a `host` field → `host == "revit"`.
12. `unit/test_discovery.py::test_resolve_target` (table): {1 Revit, 1 AutoCAD} → `acad_*` tool goes to AutoCAD, Revit tool to Revit, common tool without a pin → `AMBIGUOUS_TARGET`; AutoCAD pin + Revit tool → Revit; Revit `pid` given to an `acad_*` tool → `WRONG_HOST` and **zero** frames sent (counted fake transport); no AutoCAD → `NO_TARGET` whose phrase cites AutoCAD.
13. `unit/test_registry.py::test_autocad_tools`: every `acad_*` name has `hosts == ("autocad",)`; no other tool is AutoCAD-only; `acad_purge`, `acad_erase_entities`, `acad_close_drawing` are `ask` in the generated permission rules; `rift-mcp tools --check` passes.
14. `e2e/test_pipehost_autocad.py`: `Rift.PipeHost --host autocad` → `get_context` returns `host: "autocad"` through the real signed pipe.

### Acceptance in AutoCAD 2026 (on copies with the `SANDBOX` marker, `rift-mcp selftest --host autocad` for A1-A6)

| # | Checks | Assertion |
|---|---|---|
| A1 | one undo entry | `acad_map_layers` kept, then a single `U`: `acad_list_layers` identical to before, object by object |
| A2 | dry run without trace | after each write tool in dry run: `DBMOD` stays `0` on a freshly opened drawing, `acad_describe_drawing` identical |
| A3 | disguised write | `run_query` that adds a line → `WRITE_IN_QUERY`, `DBMOD == 0` |
| A4 | save refused | `run_query` that calls `db.SaveAs` → `PolicyError` before execution; file date unchanged |
| A5 | wrong drawing | two drawings open; dry run on A, the user switches to B, keep → `DOCUMENT_CHANGED`, B intact |
| A6 | busy | `LIGNE` command (French install; `LINE` in English) in progress → `ACAD_BUSY` whose reason cites the command; nothing is executed afterwards |
| A7 | criterion 1 | three received DWGs: figures of `acad_describe_drawing` = layer manager, `COUNT`, external references manager |
| A8 | criterion 5 | 10 layouts: 10 correct title blocks, 10 PDFs |
| A9 | criterion 4 | Revit and AutoCAD open: `list_targets` shows both; each tool goes to the right application |
| A10 | criterion 6 | Revit `rift-mcp selftest` and the existing Revit acceptance without difference |
| A11 | criterion 2 | cleanup of the three DWGs timed by hand then with the assistant |

## Decisions I am least sure about

1. **Command context from `Idle`** to get one undo entry per change. If `ExecuteInCommandContextAsync` does not create a proper entry, or creates an entry with an unreadable name, the fallback is a registered command `RIFTRUN` launched by `SendStringToExecute` from `Idle`: the undo entry will then carry the name `RIFTRUN`, not the title of the change (the title stays in the log). → slice 1.
2. **System variables and drawing header outside the transaction.** `INSUNITS`, `MEASUREMENT` and system variables may not be undone by rolling back a transaction. If so, `acad_set_units` stores and restores the value on a dry run, and `run_query` cannot guarantee `WRITE_IN_QUERY` on these values (limit written in `SECURITY.md`). → cleanup slice.
3. **Read guard on non-active drawings.** Opening a transaction on a non-active database requires locking its document; if this bothers the user or fails, the guard only covers the active drawing and the others are only watched (`ObjectWatch`), like Revit's `watch` mode (ADR-007).
4. **List of refused names on the AutoCAD side**: `Open`, `Add`, `Save` are short names, refused everywhere in the script — is a Python `list.Add` or a C# `List<T>.Add` affected? In Revit, the policy resolves the symbol (C#) and the receiver at call time (Python, guarded `getattr`); both must be checked to stay precise on these common names before putting them in the list, otherwise qualify them (`DocumentCollection.Add`).
5. **PDF plotting without a guard.** Plotting can modify layout properties (`PlotSettings`) if given other ones; none are given (plotted with the saved page setup). A layout without a valid page setup is skipped and reported.
6. **Count per layer** (criterion 1): model space + paper spaces, without block contents. If `COUNT` or the manager count differently, the convention is aligned on them and written in the tool's description.
