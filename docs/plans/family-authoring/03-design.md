# Design: family creation and parity with the user

Splitting principle: everything that decides (which document is owned, which path may be written, which document is the target, which name is refused) lives in **pure** classes of `Rift.Scripting` / `Rift.Core`, testable without Revit. The `Rift.Revit` classes only wire these decisions onto the API's events and calls.

## Files

### Add-in

| File | Role |
|---|---|
| `addin/src/Rift.Scripting/Runs/WritePermits.cs` (new) | Paths a run is allowed to write (`args.writes`), validated and normalised. |
| `addin/src/Rift.Scripting/Runs/OwnedDocuments.cs` (new) | Pure tracking of the documents owned by the run and of the files written or that would have been; save as / close decisions. |
| `addin/src/Rift.Scripting/Runs/TargetResolver.cs` (new) | Choice of the target among the open documents from `expected_document`. |
| `addin/src/Rift.Scripting/Runs/IRunHost.cs` | `IWriteGuard` gains `Owned`, `Files`; `IRunHost.CreateWriteGuard(WritePermits, bool dryRun)`. `GuardReport` gains `Owned`, `Files`. |
| `addin/src/Rift.Scripting/Runs/RunArgs.cs` | `Writes(request)`. |
| `addin/src/Rift.Scripting/Runs/RunQueryOp.cs` | `RunModify`: permits passed to the guard; decision: an owned document closed again no longer condemns; receipt `documents` / `files`. |
| `addin/src/Rift.Scripting/ScriptPolicy.cs` | `DocumentAuthoring` (members allowed in a modify run), `ForModify(refused)`, `EditFamily` added to the refused members. |
| `addin/src/Rift.Scripting/Python/IronPythonEngine.cs`, `PythonPolicy.cs`, `CSharp/CSharpPolicy.cs` | The refused set depends on the path (`RunPurpose.Query` / `Modify`). |
| `addin/src/Rift.Scripting/Tools/_family.py` (new) | Prelude of the family tools, also exposed to the assistant's scripts as the `rift_family` module. |
| `addin/src/Rift.Scripting/Tools/{list_family_templates,create_family,edit_family,set_type_layers}.py` (new) | The four typed tools; header `# rift-prelude: family` for the first three. |
| `addin/src/Rift.Scripting/Tools/TypedToolCatalog.cs` | Reading of `# rift-prelude: family`; error line numbers that account for both preludes. |
| `addin/src/Rift.Scripting/Tools/TypedToolOp.cs` | Passes `rift_family` and `rift_dry_run` to the family tools. |
| `addin/src/Rift.Revit/Guard/WriteGuard.cs` | Wires `OwnedDocuments` onto `DocumentCreated` / `DocumentOpened` / `DocumentSavingAs` / `DocumentClosing`; closes the owned documents again on disarming. |
| `addin/src/Rift.Revit/Ops/RevitRunHost.cs` | Target chosen by `TargetResolver`; `uidoc` null when the target is not shown. |
| `addin/src/Rift.Revit/Ops/DocumentOp.cs` | `save` with `save_as` / `overwrite`; `open` with `background`; `.rft` refused by `open`. |
| `addin/src/Rift.Revit/Host.cs` | Passes the refused set of each path to the engine. |
| `addin/src/Rift.Revit/Ops/SelfTestOp` (where the `rift-mcp selftest` checks live) | Four acceptance checks in Revit (see test plan). |

### Server

| File | Role |
|---|---|
| `server/src/rift_mcp/registry.py` | Four `ToolSpec` (`origin="rift"`), `save_document` / `open_document` described with their new arguments. |
| `server/src/rift_mcp/tools/typed.py` | `ARGS` of the four tools; `writes` derived from `save_to` for `create_family` / `edit_family`. |
| `server/src/rift_mcp/tools/run_modify.py` | `writes` argument. |
| `server/src/rift_mcp/tools/operations.py` | `save_document(save_as, overwrite)`, `open_document(background)`. |
| `server/src/rift_mcp/lint.py` | E011 reduced to `Save` / `SynchronizeWithCentral` / `SaveCloudModel`; new W006 for `SaveAs` / `Close`. |
| `server/src/rift_mcp/mode.py` | Agreement requested when a dry run announces an overwrite; `document.save` with `overwrite` requests agreement. |
| `server/src/rift_mcp/server.py` | MCP instructions: family tools, impossibilities and equivalents. |
| `docs/pamphlet/*.json`, `README.md` | Regenerated. |
| `docs/DECISIONS.md` | ADR-041. `docs/PROTOCOL.md`: `args.writes`, `documents`, `files`. `agents/first-session.md`. `CHANGELOG.md`. |

## Types and signatures (without bodies)

### C# — pure decisions (`Rift.Scripting.Runs`)

```csharp
/// args.writes: absolute paths, extension .rfa / .rvt / .rte, normalised (Path.GetFullPath), compared case-insensitively.
public sealed class WritePermits
{
    public static WritePermits None { get; }
    public static WritePermits Parse(JsonNode? writes);          // OperationException BAD_REQUEST on a relative path, refused extension, more than 20 paths
    public IReadOnlyList<string> Paths { get; }
    public bool Allows(string path);
}

public enum OwnedHow { Created, Opened }
public enum SaveAsDecision { Allowed, DryRun, NotPermitted, NotOwned }

public sealed record OwnedDocument(string Title, OwnedHow How, string? SavedTo, bool Closed);
public sealed record FileWrite(string Path, bool Existed, bool Written);

/// Tracks the documents born during the run. The key is an opaque object (the Document on the Revit side, a string in the tests).
public sealed class OwnedDocuments
{
    public OwnedDocuments(WritePermits permits, bool dryRun, Func<string, bool> fileExists);
    public void Note(object key, string title, OwnedHow how);       // idempotent
    public void NoteFromDiff(IEnumerable<(object Key, string Title)> before, IEnumerable<(object Key, string Title)> after); // safety net if an event is missing
    public bool IsOwned(object key);
    public SaveAsDecision DecideSaveAs(object key, string path);    // DryRun: recorded in Files with Written = false
    public bool MayClose(object key);
    public void Saved(object key, string path);
    public void Closed(object key);
    public IReadOnlyList<object> StillOpen { get; }
    public IReadOnlyList<OwnedDocument> Report { get; }
    public IReadOnlyList<FileWrite> Files { get; }
}

public sealed record OpenDocumentInfo(object Key, string Title, string? Path, bool IsFamily, bool IsActive);

public static class TargetResolver
{
    /// null or empty: the document shown. Otherwise: exact title or path (case-insensitive); zero or several → OperationException.
    public static OpenDocumentInfo Pick(IReadOnlyList<OpenDocumentInfo> open, string? expected);
}
```

### C# — modified contracts

```csharp
public interface IWriteGuard
{
    // existing: Arm, Changes, FailureRolledBack, Dialogs, OtherDocuments, DocumentsOpened, Disarm
    IReadOnlyList<OwnedDocument> Owned => Array.Empty<OwnedDocument>();
    IReadOnlyList<FileWrite> Files => Array.Empty<FileWrite>();
}

public sealed record GuardReport(...)
{
    public IReadOnlyList<OwnedDocument> Owned { get; init; }
    public IReadOnlyList<FileWrite> Files { get; init; }
    public bool OwnedLeftOpen { get; init; }                         // an owned document could not be closed again
}

public interface IRunHost
{
    IWriteGuard CreateWriteGuard(WritePermits permits, bool dryRun);  // replaces the version without arguments
}

internal static class RunArgs
{
    public static WritePermits Writes(RequestEnvelope request);
    public static string? ExpectedDocument(RequestEnvelope request);
}

public enum RunPurpose { Query, Modify }

public static class ScriptPolicy
{
    public static readonly IReadOnlySet<string> DocumentAuthoring;    // NewFamilyDocument, NewProjectDocument, NewTitleBlockDocument, EditFamily, OpenDocumentFile
    public static IReadOnlySet<string> ForModify(IReadOnlySet<string> refused); // refused \ DocumentAuthoring
}

// IronPythonEngine / CSharpEngine
CompileResult Compile(string script, ScriptTrust trust, RunPurpose purpose);
```

`WriteGuard` (Revit): the constructor takes `WritePermits` and `dryRun`, creates an `OwnedDocuments`. `OnDocumentCreated` / `OnDocumentOpened` → `Note`. `OnSavingAs`: owned document → `DecideSaveAs` (`Allowed` lets it through, otherwise `Cancel`); user document → blocked as today. `OnClosing`: `MayClose` lets an owned document through. `Disarm`: `NoteFromDiff` (documents before `Arm` / after the script), then for each `StillOpen`: roll back its remaining transactions, `Close(false)`, `Closed`, before any decision on the target.

`RunQueryOp.RunModify`: condemns if `others.Count > 0`, if `report.OwnedLeftOpen`, or if a **non-owned** document was opened (impossible in practice, kept out of caution); otherwise the usual decision. `result["documents"]`, `result["files"]` added; the history takes them over.

### Python — `_family.py` prelude (`rift_family` module for the assistant)

Lengths in millimetres, like the rest of RIFT.

```python
def templates(language=None) -> list[dict]          # {name, path, category, language}
def template_path(ref: str) -> str                  # name ("Mobilier métrique", French install) or path; ValueError with the list if unknown
def new_family(template_ref: str) -> Document       # app.NewFamilyDocument; owned document
def open_family(family_or_path) -> Document         # doc.EditFamily(family) or app.OpenDocumentFile(.rfa); refuses in-place / non-editable
def family_tx(fdoc, name: str)                      # context manager: transaction + shipped preprocessor (warnings deleted, errors → rollback and ValueError with the messages)
def ref_plane(fdoc, name, offset_mm, axis, view=None) -> ReferencePlane     # axis: "x" | "y" | "z"
def param(fdoc, name, kind, instance=False, group=None, formula=None, value=None) -> FamilyParameter
                                                    # kind: length | number | integer | yesno | text | material | angle
def set_type(fdoc, name, values: dict) -> FamilyType                         # creates the type if missing (NewType before Set)
def label_dim(fdoc, plane_a, plane_b, param_name, view=None) -> Dimension    # labelled dimension that drives
def box(fdoc, left, right, front, back, bottom, top, material=None, subcategory=None) -> Extrusion  # extrusion locked to six planes
def extrusion(fdoc, profile_mm, start_mm, end_mm, plane="ref_level", material=None, subcategory=None) -> Extrusion
def sweep(fdoc, path_mm, profile_mm, material=None, subcategory=None) -> Sweep
def revolution(fdoc, profile_mm, axis_mm, start_deg=0, end_deg=360, material=None, subcategory=None) -> Revolution
def subcategory(fdoc, name, line_weight=None, color=None, material=None) -> Category
def detail_lines(fdoc, points_mm, line_style=None) -> list[DetailCurve]      # 2D families (annotation, detail, profile)
def filled_region(fdoc, loop_mm, region_type=None) -> FilledRegion
def text(fdoc, content, at_mm, text_type=None) -> TextNote
def label(fdoc, parameter, at_mm, template_family=None) -> Element           # see decision 1
def flex(fdoc) -> dict                              # each type applied then regenerated: {type: "ok" | [messages]}
def save_as(fdoc, path, overwrite=False) -> dict    # respects rift_dry_run and args.writes; {path, existed, written}
def load(fdoc, project, overwrite=False, overwrite_parameters=False) -> Family  # finds the family again by name after reload
def place(project, family, type_name, level=None, at_mm=(0, 0, 0), view=None) -> FamilyInstance
```

### Python — tool arguments (server `ARGS`, `inputs` on the script side)

```python
# list_family_templates (read)
{"language": str | None, "category": str | None}

# create_family (write)
{"template": str, "name": str, "body": str, "language": "python" | "csharp" = "python",
 "save_to": str | None,          # folder (the .rfa takes name) or .rfa path
 "load": bool = True, "overwrite": bool = False, "overwrite_parameters": bool = False,
 "place": {"type": str, "level": str | None, "at_mm": [x, y, z], "view": str | None} | None,
 "flex": bool = True}

# edit_family (write)
{"family": str | None, "path": str | None, "body": str, "language": "python" | "csharp" = "python",
 "save_to": str | None, "reload": bool = True, "overwrite_parameters": bool = False, "flex": bool = True}

# set_type_layers (write)
{"type": str, "new_name": str | None,
 "layers": [{"function": "structure|substrate|insulation|finish1|finish2|membrane", "material": str | None,
             "thickness_mm": float, "core": bool = False, "wraps": bool = False}],
 "wrapping": {"inserts": str | None, "ends": str | None} | None}

# run_modify: new argument
{"writes": list[str] | None}

# save_document: new arguments; open_document: new argument
{"save_as": str | None, "overwrite": bool = False}
{"background": bool = False}
```

Server side: `writes` of the family tools = `[save_to resolved to an .rfa path]` (folder + `name.rfa` if `save_to` is a folder); `edit_family` with `path` and without `save_to` → nothing is written.

### Python — server

```python
# lint.py
RULES: ...  # E011: r"\.(Save|SynchronizeWithCentral|SaveCloudModel)\s*\(" ; W006: r"\.(SaveAs|Close)\s*\("

# mode.py
def overwrites(changes_run: dict) -> list[str]           # files[].existed + family_replaced from the receipt
class ModeState:
    _overwrites: dict[str, list[str]]                     # fingerprint → what would be overwritten
    def after(...)  # also records _overwrites[fp]
    async def before(...)  # agreement if needs_agreement(...) or _overwrites.get(fp)
def needs_agreement(op, args) -> bool                     # + document.save with overwrite=True
```

## Call stack

`create_family` in Heimdall, dry run then keep:

1. MCP client → `server.create_family(...)` (typed tool) → `typed.call`: `ARGS` validation, `writes` derived from `save_to`, lint of the `body`.
2. `ModeState.before("tool", args, expected_document)`: on keep, requires the fingerprint of a dry run; if `_overwrites[fp]` → `_agreement` (form or `CONFIRM_IN_CHAT`).
3. `client.request("tool", {name, inputs, dry_run, writes, expected_document})` → signed pipe → `RequestRouter` → `TypedToolOp.Execute("create_family")`.
4. `RunQueryOp.RunFixedModify(request, …, extras{rift_dry_run, rift_family})` → `RunModify` → `TargetResolver.Pick` (via `RevitRunHost`) → `WritePolicy.Decide` → `engine.Compile(create_family.py, Shipped, Modify)` → `host.CreateWriteGuard(RunArgs.Writes(request), dryRun)` → `guard.Arm(title)`.
5. `engine.Run`: `create_family.py` → `rift_family.new_family` → `app.NewFamilyDocument` → `DocumentCreated` → `OwnedDocuments.Note` → `family_tx` → `exec(body)` (compiled by the engine with `RunPurpose.Modify` and the assistant's trust level) → `flex` → `save_as` (`rift_dry_run` → `Files` only; otherwise `SaveAs` → `OnSavingAs` → `DecideSaveAs = Allowed`) → `load` (`fdoc.LoadFamily(project, options)` under the target's group) → optional `place` → `result`.
6. `finally`: `SafeChanges`, `SafeElsewhere` → `guard.Disarm(leftovers, keep)`: `NoteFromDiff`, close each owned document again, then assimilate (keep) or roll back (dry run) the target's group, roll back the groups of the other documents.
7. `RunModify`: decision, `result.changes`, `result.documents`, `result.files`, history, log.
8. Back to the server → `ModeState.after`: fingerprint of the dry run + `_overwrites[fp]`.

`edit_family`: same stack, `open_family` at step 5. `set_type_layers`: current stack of a write tool, without an owned document. `run_modify` of an assistant script that calls `rift_family`: steps 4 to 7 with `writes` supplied by the assistant.

## Test plan

Each assertion is written before its test; none passes on the current code.

### Add-in (`dotnet test addin/tests/Rift.Tests`)

| # | Assertion | Test | Why it fails today |
|---|---|---|---|
| A1 | `WritePermits.Parse` refuses a relative path, an extension other than `.rfa/.rvt/.rte`, more than 20 paths; `Allows` compares case-insensitively after normalisation (`C:\a\..\b\x.rfa` = `c:\B\X.RFA`). | `WritePermitsTests` | The class does not exist. |
| A2 | `OwnedDocuments.DecideSaveAs`: owned document + allowed path + no dry run → `Allowed`; same in a dry run → `DryRun` and `Files` contains `{path, existed, written: false}`; path not allowed → `NotPermitted`; document not recorded → `NotOwned`. | `OwnedDocumentsTests` | The class does not exist. |
| A3 | `NoteFromDiff` records a document that appeared without an event; `StillOpen` no longer contains a `Closed` document. | `OwnedDocumentsTests` | Same. |
| A4 | `TargetResolver.Pick`: without an expectation → the document shown; title of an open document not shown → that one; two matches → `BAD_REQUEST` "several open documents match"; none → `EXPECTED_DOCUMENT_MISMATCH`. | `TargetResolverTests` | The class does not exist; the target is always the document shown. |
| A5 | A kept modify run whose fake guard reports an owned document **closed again** is kept (`kept: true`, no `reason`), and the response carries `documents` and `files`. | `RunModifyOpTests` | A non-empty `DocumentsOpened` condemns the run (`ReasonDocumentOpened`). |
| A6 | An owned document **left open** (`OwnedLeftOpen`) condemns the run with `reason: owned_document_left_open`. | `RunModifyOpTests` | The reason does not exist. |
| A7 | `RunModify` passes `args.writes` to the guard (`CreateWriteGuard` receives the paths) and the dry-run flag. | `RunModifyOpTests` | `CreateWriteGuard()` takes no arguments. |
| A8 | In Heimdall, an assistant script that calls `app.NewFamilyDocument(p)` compiles in `Modify` and gives `PolicyError` in `Query`; `doc.EditFamily(f)` gives `PolicyError` in `Query`; `OpenAndActivateDocument` and `PostCommand` remain refused in `Modify`. | `ScriptPolicyTests` (Python and C#) | Creation members are refused everywhere; `EditFamily` is refused nowhere. |
| A9 | The catalogue embeds `list_family_templates` (read) and `create_family`, `edit_family`, `set_type_layers` (write); the first three have the `_family` prelude; all compile under IronPython 3.4; an error on line 3 of the tool script is reported as line 3. | `TypedToolTests` | The scripts do not exist; only one prelude is known. |
| A10 | `_family.py`: `save_as` in a dry run does not call `SaveAs` and returns `{written: false}`; a path absent from `writes` raises `ValueError`; `family_tx` turns a validation error into a `ValueError` carrying the messages. Run against Python doubles of the Revit objects in the IronPython engine. | `FamilyPreludeTests` | The prelude does not exist. |
| A11 | `document.open` of an `.rft` is refused ("use create_family"); `document.save` with a relative `save_as` or one whose extension differs from the document's is refused. Pure validation extracted (`DocumentArgs`). | `DocumentArgsTests` | `.rft` is opened as is; `save_as` does not exist. |

### Server (`uv run --directory server --extra dev pytest -q`)

| # | Assertion | Test | Why it fails today |
|---|---|---|---|
| S1 | `fdoc.SaveAs(p)` and `fdoc.Close(False)` give the W006 warning, not an error; `doc.Save()` still gives E011. | `test_lint.py` | E011 covers `SaveAs` and `Close`. |
| S2 | Heimdall: a dry run whose receipt contains `files: [{existed: true}]` makes the corresponding keep subject to agreement (`CONFIRM_IN_CHAT`, then passes after `confirm_change`); without `existed`, direct keep. | `test_mode.py` | Agreement depends only on a fixed list of tools. |
| S3 | `save_document` with `overwrite: true` requests agreement in Heimdall, not in Loki. | `test_mode.py` | `document.save` never asks anything. |
| S4 | `create_family` with `save_to` = folder sends `writes: [<folder>\<name>.rfa]`; with a relative `save_to` → `BAD_REQUEST` before sending. | `test_typed.py` | The tool does not exist. |
| S5 | `run_modify(writes=[…])` passes `writes` and two different lists give two different fingerprints. | `test_run_modify.py` | The argument does not exist. |
| S6 | The registry, `ARGS` and the embedded scripts name the same tools; `rift-mcp tools --check`, `schemas --check`, `permissions --check` pass; the writes are `never_auto`. | `test_registry.py`, `test_typed.py` | The tools do not exist. |

### In Revit (acceptance, `rift-mcp selftest` + criteria scenarios)

| # | Assertion | Where |
|---|---|---|
| R1 | `NewFamilyDocument` raises `DocumentCreated` during a run; `fdoc.LoadFamily(project)` succeeds while the `Agent:` group is open on the project; `SaveAs` of the family document succeeds in the same situation; `Close(false)` on disarming leaves no document. | New selftest check `family_lifecycle` (new project document, never a user document) |
| R2 | Dry run of `create_family`: no file in the folder, list of open documents identical, undo stack identical. | Check `family_dry_run` |
| R3 | Keep: a single "Agent: create_family …" entry in the undo stack; "Undo" removes the family. | Check `family_keep_undo` |
| R4 | Criteria 1 to 6 of gate 1, run on a document the user designates. | Final slices |

## Least certain decisions

1. **Labels in annotation families.** I know of no API call that creates a label linked to a parameter in a tag or a title block. If the API does not allow it, `label()` will copy a label from an existing family of the same kind (copy between documents) then change its parameter, which may not be allowed either. **Check**: first check of the "annotation" slice; if neither works, **back to gate 1**: criterion 2 would become "start from an existing tag or title block and modify it".
2. **Loading into the project under an open transaction group** (`fdoc.LoadFamily(project)` and `SaveAs` of the family document during the `Agent:` group). This is the heart of "a single Undo". **Check**: R1, in the tracer bullet. **Fallback**: two stages — the family is built and saved outside the group (in a temporary folder in a dry run, deleted at the end), then loaded under the group; the receipt then says that a temporary file existed.
3. **The body as a script rather than a JSON description.** More powerful, but the assistant writes code for each family and the dry run does not read an intent. **Check**: criterion 1 (three pieces of furniture); if the scripts are long or fragile, add in a following slice a JSON description for parametric boxes, translated to the same helpers.
4. **Raw `SaveAs` from an assistant script during a dry run.** The guard cancels it, so the script fails instead of continuing. The typed tools and `rift_family.save_as` never call it in a dry run; a raw script must go through `rift_family.save_as`. **Check**: the error message says so; to revisit if usage shows repeated failures.
5. **Tracking of owned documents.** If `DocumentCreated` / `DocumentOpened` are not raised for `NewFamilyDocument` / `EditFamily` during a run, `NoteFromDiff` (documents before `Arm` / after the script) takes over. **Check**: R1.
6. **Non-shown target.** The tools that work in the view (`select_elements`, `show_element`, `activate_view`, those that read `ActiveView`) will refuse a non-shown target; `uidoc` is `None` in the script. Risk of existing scripts that assume `uidoc`. **Check**: existing tests pass + one test per tool concerned.
7. **The preprocessor shipped in `family_tx`** deletes warnings and turns errors into `ValueError`. It may hide warnings useful to the modeller (unsatisfied constraints); `flex()` still reports them type by type. **Check**: criterion 1 (zero warnings on flexing).
