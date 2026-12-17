- **M8 — guarded writes in AutoCAD** (2026-11-12, ADR-044; fragment `server/src/rift_mcp/m8/autocad.py`): AutoCAD gets the modify path of Revit. A write runs under a new write guard (`AcadWriteGuard`): the drawing locked, one top-level transaction through which the script writes, the receipt read from the objects of the open transactions (added, modified, erased, counted by object class in `by_category` and by layer in `by_layer`, samples with `handle` and `layer`), committed when kept — in AutoCAD's command context, so one undo entry, with one line on the command line naming the change — and aborted for a dry run, a refusal, a failure, a timeout or a cancellation. Dry runs, reads and drawing operations now run in the application context: they no longer leave empty `EXECUTEFUNCTION` undo entries. The AutoCAD prelude reads through the guard's own transaction wrapper (`rift_tx`), so that no wrapper of an ended transaction reaches AutoCAD's finalizer. The AutoCAD script policy also refuses external-reference calls, open-close transactions and `WblockCloneObjects` (lint E070–E074 say so before sending). Fifteen typed tools: reads `acad_get_entities`, `acad_find_text`, `acad_list_styles` (text and dimension styles, linetypes, page setups), `acad_get_selection`, `acad_get_extents`; writes `acad_edit_layers`, `acad_create_entities` (line, polyline, circle, arc, text, mtext, hatch, dimension), `acad_transform_entities` (move, copy, rotate, scale, mirror), `acad_set_entity_properties`, `acad_insert_block`, `acad_set_block_attributes` (title blocks), `acad_edit_layouts` (create, rename, viewport), `acad_replace_text`, and the deleting `acad_erase_entities` and `acad_purge` (Heimdall asks). Five operations outside undo: `acad_edit_xrefs` (Heimdall asks), `acad_open_drawing`, `acad_save_drawing`, `acad_close_drawing` (Heimdall asks), `acad_export_pdf` (PDF or DWF per layout, page setups untouched). History (`history.list|record`) is served by AutoCAD too. Not yet exercised in AutoCAD (`docs/dev/plans/m8-everything/acceptance/autocad.md`).

<!--
## For the integrator

### Decisions taken alone (autocad domain)
- Audit excluded: AutoCAD's .NET API has no drawing audit (only `DBObject.Audit(AuditInfo)`, with no way to create the `AuditInfo`); the AUDIT command would require `SendStringToExecute`, which is refused. `acad_capture_view` excluded: no shared AutoCAD image mechanism; to be proposed when `see` has a reusable rendering.
- The AutoCAD operations have their own prefixes (`acaddoc.`, `acadxref.`, `acadplot.`) rather than `document.`: as long as `operations.make_tool` ignores `hosts`, an `acad_save_drawing` call would go to Revit; with `document.save` it would have saved the active Revit model. With these names Revit refuses.
- The undo entry stays named `EXECUTEFUNCTION` by AutoCAD (ADR-039, measured): the title is in the receipt, the history, the log and one line on the command line.
- Non-active drawings are only watched during a write (as for reads): a write committed elsewhere condemns the run but remains (no transaction to undo it); scripts have no access to the other drawings (`DocumentManager` refused).

### Shared files touched by this branch, and why
- `addin/src/Rift.Scripting/Runs/ChangeReceipt.cs`: additions only — `ChangeSample.Handle`/`Layer` and `ChangeReceipt.ByLayer` (init), emitted only when not null: the Revit JSON is unchanged.
- `addin/src/Rift.Scripting/HostProfile.cs` (AutoCAD part): `AcadOutsideUndoMembers` (xrefs, open-close transaction, `WblockCloneObjects`), `OpenCloseTransaction` refused in C#.
- `addin/src/Rift.AutoCAD/AcadHost.cs`: `run` and `tool` wrapped by `AcadContextGate` (command context only for a write that is not a dry run).
- `addin/src/Rift.AutoCAD/Ops/AcadRunHost.cs`, `Guard/AcadReadGuard.cs`: write guard, `rift_tx`.
- `addin/src/Rift.Scripting/Tools/AutoCad/_common.py`: AutoCAD prelude (`tx()` through `rift_tx`, write helpers) — specific to this domain.
- `addin/tests/Rift.Tests/AcadToolTests.cs`: the frozen list of the six M6 reads becomes "contains"; reads remain checked as before, writes by new checks.

### To do in the shared files (not done here)
1. `server/src/rift_mcp/tools/operations.py`, `make_tool`: pass the tool's hosts, otherwise the `acad_*` operations go to Revit (refused there, thanks to their own prefixes):
   `async def run(**kwargs): return await guarded(kwargs.get("pid"), lambda c: call_op(c, tool, kwargs), get(tool).hosts)` (with `from ..registry import get` inside the function).
2. `server/src/rift_mcp/registry.py`, `MULTI_HOST` += `run_modify`, `record_change`, `get_change_records`, `cancel_job`; `server.py`: pass `rm.hosts`, `rc.hosts`, `gr.hosts`, `cj.hosts` to `guarded(...)` for these four tools. The AutoCAD add-in already serves `run` in modify mode, `history.*` and `job`. Adjust `test_registry.py::test_autocad_tools` (`run_modify` becomes multi-host). The `batch` tool stays Revit only (AutoCAD's `TypedToolOp` serves it, the server does not send it).
3. ADR-044 to add to `docs/DECISIONS.md`:

## ADR-044 — Guarded writes inside AutoCAD

Status: proposed 2026-11-12 (M8, domain autocad). Completes ADR-039 §3.

**Decision.**
1. **Write guard.** A modify run in AutoCAD (`run_modify`, the typed `acad_*` writes) locks the target drawing and opens one top-level transaction on it; scripts and typed tools write through it (the prelude's `tx()` returns the guard's owning wrapper, `rift_tx`). Other open drawings are watched only. Disarming stops watching, aborts what the script left open above the guard, then commits the guard's transaction when the run is kept or aborts it otherwise, always through the owning wrapper. A change seen by the target's object events while the guard's transaction is open was committed outside it and condemns the run (`outside_transaction`).
2. **Receipt.** Read from `TransactionManager.GetAllObjects` before the decision: new (not erased), modified, erased; counted by DXF class (`by_category`) and by layer (`by_layer`), up to 20 samples with `handle` and `layer`.
3. **Contexts.** A job enters AutoCAD's command context only when it may write and is not an explicit dry run: a kept change is one undo entry (`EXECUTEFUNCTION`, ADR-039), a dry run, a read, plotting, opening, saving, closing and external-reference operations leave no undo entry. A kept change prints one line on the command line with its title and counts.
4. **Outside undo.** External references (attach, overlay, detach, reload, unload, repath) are an operation with the user's agreement in Heimdall; saving is kept at once; closing (the active drawing included) asks in Heimdall; plotting writes files into a folder the user chose, with background plotting off for its duration and the layouts' page setups untouched (only the plotter is replaced, on a copy). Their add-in names are AutoCAD's own (`acaddoc.*`, `acadxref.*`, `acadplot.*`).
5. **Script policy.** In Heimdall the AutoCAD profile also refuses the xref calls, open-close transactions and `WblockCloneObjects`; lint E070–E074 name them before sending (lifted in Loki, like the policy).
6. **Excluded.** Drawing audit (no API without sending the AUDIT command) and an image of a view (no shared rendering yet).

**Consequences.** AutoCAD changes carry the same promise as Revit's: named, dry run by default, one undo entry, receipt, history, refused without a working mode, agreement before deleting or closing. The guard is weaker than Revit's in two places, to be stated in SECURITY.md: other drawings are only watched (a write there is reported, not undone), and saving or sending commands is refused by name, not vetoed. To be accepted in AutoCAD 2026: `docs/dev/plans/m8-everything/acceptance/autocad.md`.

3b. `tools/run_query.py::expected_document` reads `plan.dwg` as a path; in AutoCAD a drawing's title is its file name, so `RunQueryOp.CheckExpectedDocument` answers `DOCUMENT_MISMATCH` for `expected_document: "plan.dwg"` (the full path, which `get_context` gives, is needed). This branch's `acaddoc.*` operations accept both; for the rest, either say "pass the full path" in INSTRUCTIONS, or treat a non-absolute "path" as a title in `CheckExpectedDocument`.
4. `server.py` INSTRUCTIONS, proposed sentence: "In AutoCAD, changes go through the acad_ tools (or run_modify): dry run first, one undo entry when kept, receipts by class and layer; objects are named by handle, points are in drawing units."
5. `SECURITY.md`: the two limits stated in ADR-044's consequences.
-->
