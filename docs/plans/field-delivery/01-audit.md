# Field delivery: audit

Branch `field-delivery`, 2026-12-11. Nothing was fixed during the audit: a failure becomes a finding.

## Automatic

No command talked to Revit. Audit machine: the session's RIFT MCP server was running and locked
`server/.venv/Scripts/rift-mcp.exe`, so `uv run` (which resynchronises the environment) failed with
`os error 32`. The `uv` commands were therefore run with `--no-sync` (same result, without reinstallation).
This is not a defect of the repository (see finding `N-1`).

| Command | Result | Remark |
|---|---|---|
| `dotnet build addin/rift.sln -c "Release R26"` | OK, 0 warnings | already checked the same day on this commit, not replayed |
| `dotnet test addin/tests/Rift.Tests -c "Release R26"` | OK, 3900 passed | already checked the same day on this commit, not replayed |
| `dotnet build addin/rift.sln -c "Release R25"` | OK, 0 warnings, 0 errors | |
| `uv run --directory server pytest -q` | OK, 853 passed (2 min 46) | with `--no-sync` |
| `uv run --directory server ruff check .` | OK, "All checks passed!" | with `--no-sync` |
| `uv run --directory server ruff format --check .` | OK, 95 files already formatted | with `--no-sync` |
| `uv run --directory server rift-mcp tools --check` | OK | with `--no-sync` |
| `uv run --directory server rift-mcp schemas --check` | OK | with `--no-sync` |
| `uv run --directory server rift-mcp permissions --check` | OK | with `--no-sync` |
| `uv run --directory server python ../tools/gen_pamphlet.py --check` | OK | CI invocation (`.github/workflows`, step "schemas, permissions and generated tool listings") |
| `dotnet run --project tools/revit_api_years -- --check` | OK, "revit-api-years.json is up to date" | |

The `uv ... ` commands without `--no-sync` all failed with the same message (file used by another process) as long
as the MCP server held the executable: this is a workstation effect, not a check failure.

## Reviews

Six read-only reviews, nothing played in Revit. The findings are merged in the table below (R1 to R70): the
`batch` and trust Shipped duplicate (reviews 1 and 4) and the ignored `Commit()` status (reviews 2, 3 and 4) form
only one line each, at the highest severity.

- **1, core** (Revit code reviewer, opus): 1 blocker, 3 to fix, 4 minor, verdict blocked. Not covered:
  `server.py` (choose_mode, confirm_change), `typed.py`, `run_query.py`, `run_modify.py`, `lint.py`; ChangeReceipt,
  DocumentClassifier, OwnedDocuments, AskDialog, LeaseManager, JobTable, CSharpEngine, dialog.*, DocumentOp, LinkOp;
  AutoCAD.
- **2, modelling** (opus): 0 blockers, 3 to fix, 10 minor. Covers the `modelling.py` fragment and the scripts
  `Tools/Model/*`, `Rooms/create_room.py`, `_common.py`. Areas not specified by the review; Revit semantics to play.
- **3, editing, annotation, views and sheets** (opus): 0 blockers, 5 to fix, 9 minor. Covers the
  `editing_annotation_views.py` fragment and the associated scripts. Not covered: not specified; several points
  remain doubts.
- **4, families** (opus): 2 blockers, 7 to fix, 12 minor, verdict blocked. Covers `_family.py`, `_common.py`,
  `Families/*`, `set_type_parameters.py` and the C# side (WriteGuard, OwnedDocuments, WritePermits, RunQueryOp,
  FamilyPrelude, TypedToolOp). Not covered: the rest of the server outside `typed.py` and `mode.py`.
- **5, interface** (sonnet): 0 blockers, 2 to fix, 9 minor, mergeable after the 2 "to fix". Not covered:
  not specified.
- **6, security**: 2 blockers, 1 to fix, 3 minor. Covers the Heimdall script policy (ADR-036), file paths, model
  data, field sharing (ADR-047), the pipe ACL, network listening. Checked without finding: pipe ACL, no socket,
  `result_ref`, write paths, guarded `exec`/`eval`, `ask` list.

The doubts (reviews 1, 3, 4, 5) move to the state "to check in acceptance".

## Acceptance

Not played in Revit: Revit belongs to the user during the workstream. The "to check in acceptance" doubts below are
listed, with what to do and what to expect, in `03-delivery-acceptance.md` §5 (R6 first).

## Findings

| id | area | severity | finding | evidence | state |
|---|---|---|---|---|---|
| N-1 | workstation / tooling | minor | `uv run` without `--no-sync` fails when the RIFT MCP server is running: the venv exe is locked | `error: failed to remove file ...\server\.venv\Scripts\rift-mcp.exe ... (os error 32)` | open, to note in the verification documentation if useful |
| R1 | core, families | blocker | `batch` runs its items without `trust` (default Shipped): the body of `create_family`/`edit_family` passes without Heimdall policy; refuse any `RunsAsAgent` item in a batch | addin/src/Rift.Scripting/Tools/TypedToolOp.cs:72-73,107-108; RunQueryOp.cs:146-148 | fixed (0b89f49) |
| R2 | families | blocker | the .rfa is written (SaveAs) before the decision to keep: a failure or Cancel leaves the file, and with overwrite the original is lost while the message says "rolled back" (touches ADR-041 §1, new ADR) | Families/create_family.py:63-80; edit_family.py:61-67; RunQueryOp.cs:278-332 | fixed (f12b4da) |
| R3 | families | blocker | `F.load` names the family after `fdoc.Title`: can overwrite a user's "Family1" family without consent, fails if `name` exists | _family.py:990-999; create_family.py:65-69 | fixed (f12b4da) |
| R4 | security | blocker | Heimdall's Python policy can be bypassed through `string.Formatter` and `typing.get_type_hints` (module copies that keep the real globals: `getattr`, `eval`, real builtins) | addin/src/Rift.Scripting/Python/ImportGuard.cs:51-57,214-238; PythonPolicy.cs:147-155 | fixed (96b63e3, 7cdf359) |
| R5 | security | blocker | the C# policy can be bypassed through `Delegate.CreateDelegate(..., "PostCommand")`: `System.Delegate` missing from `DeniedTypes`, the name is only a literal | addin/src/Rift.Scripting/CSharp/CSharpPolicy.cs:55-68,198-207 | fixed (9eebd28) |
| R6 | core | to fix | `Leftovers` only looks for open transactions in the script's globals: a Transaction opened in a function or cut by the timeout makes `TransactionGroup.RollBack` fail (doubt, not played) | IronPythonEngine.cs:322-329; WriteGuard.cs:176-202; ReadGuard.cs:106-125 | to check in acceptance |
| R7 | core | to fix | with no mode held, the add-in adopts the mode declared by any admitted request: a 2nd client in Loki imposes Loki on the holder | addin/src/Rift.Core/Protocol/RequestRouter.cs:136-141; client.py:255-258; mode.py:119-125 | fixed (78aa22b) |
| R8 | core | to fix | Heimdall: a `run_modify` whose dry run announces `deleted > 0` is kept without asking for consent (only typed `DELETES` and `batch` ask for it) | server/src/rift_mcp/mode.py:159,375-386 | fixed (0ceb4a2) |
| R9 | modelling | to fix | `Level.Elevation` (depends on the elevation base) mixed with internal Z values: wrong level, rooms misjudged, false receipt on a project with a non-zero base | _common.py:494; Rooms/create_room.py:88; Model/create_level.py:10,34; Model/place_family_instance.py:108,130 | fixed (1267a68) |
| R10 | modelling | to fix | `create_level` also applies `plan_template` to the ceiling plan: probable exception from the `ViewTemplateId` setter | Model/create_level.py:30-32 | fixed (1267a68) |
| R11 | modelling | to fix | "to check in Revit" semantics not played: Z of toposolid points, Z of `NewFamilyInstance`, inner loops of `Ceiling.Create`, Z of stair runs (to play on a project with a non-zero base) | domains/modelling.py; create_toposolid.py:22; place_family_instance.py:87,129-131; create_ceiling.py:29; create_stairs.py:121,168 | open |
| R12 | modelling, editing-views, families | to fix | the status of `Start()`/`Commit()` is ignored (RolledBack without exception): empty family saved, false receipt, AttributeError hiding Revit's message; raise if not Committed | _common.py:421-426; _family.py:148-153; create_stairs.py:203,208; edit_wall_profile.py:89 | fixed (5e9d18f) |
| R13 | editing-views | to fix | copy to a level: only the base level is reassigned, base offset and top constraint ignored (wall with zero or negative height) (doubt, to play) | Model/copy_elements_between.py:111-119 | to check in acceptance |
| R14 | editing-views | to fix | the default `center` reference of a dimension looks for a `Line` in the wall geometry: the default path for wall dimensions fails | Annotation/create_dimension.py:17,133-140 | fixed (73f5174) |
| R15 | editing-views | to fix | `align_elements` with `lock` on a wall as reference, or a wall without `wall_face`: `geometry_line_ref` returns None, refusal although walls are announced | Model/align_elements.py:49-55,63-66 | fixed (73f5174) |
| R16 | editing-views | to fix | `align_elements` in `center`: family moved by its `LocationPoint` but lock on the center plane, `NewAlignment` raises if the origin is not on that plane | Model/align_elements.py:67-71,87-90 | fixed (73f5174) |
| R17 | editing-views | to fix | temporary view modes are probably not undone by cancelling the dry run: the view changes in Heimdall (doubt) | ViewsAndSheets/set_temporary_view_mode.py:41-53 | to check in acceptance |
| R18 | families | to fix | `flex()` detects nothing: constraint failures come out at Commit, not at `Regenerate()` | _family.py:950-965; create_family.py:57-62 | fixed (5e9d18f) |
| R19 | families | to fix | in dry run `F.save_as` exits before `SaveAs`: `DecideSaveAs` never called, Heimdall does not ask for overwrite consent for a `run_modify` | _family.py:978-979; OwnedDocuments.cs:124-140 | fixed (f12b4da) |
| R20 | families | to fix | `FamilyElementVisibilitySettings` and `IsShownWhenCut` do not exist: `F.visibility` raises NameError on every call | _family.py:752-760 | fixed (5e9d18f) |
| R21 | families | to fix | `ELEM_REFERENCE_NAME` values possibly shifted (12 Not a Ref, 13 Strong, 14 Weak) (doubt) | _family.py:19-22,270-273 | T-14: confirmed in T6 acceptance, fixed on 2026-12-14 (replayed in acceptance on 2026-12-14, passed) |
| R22 | families | to fix | `NewBlend` with two coplanar profiles (doubt) | _family.py:647-660 | T-15: confirmed in T6 acceptance (`code 1` for any shape), fixed on 2026-12-14 (replayed in acceptance on 2026-12-14, passed) |
| R23 | interface | to fix | `PaintToggle` not protected in `Ribbon.Build`: an exception in the LED rendering prevents the creation of the status, mode and history buttons | addin/src/Rift.Revit/Ui/Ribbon.cs:101 | fixed (b4b6e0f) |
| R24 | interface | to fix | `Build()` called from the `DispatcherTimer` without a guard, and the icon decodings only catch `InvalidOperationException`: unhandled exception in Revit's dispatcher | addin/src/Rift.Ui/Windows/RiftWindow.cs:147,182; StatusWindow.cs:114,290; Look.cs:252-259 | fixed (b4b6e0f) |
| R25 | security | to fix | field sharing pushes the whole runs folder every hour (script, request, result, history, logs, config) while `field-report` only reads `response.json`; redaction is partial, first upload covers 14 days | server/src/rift_mcp/share.py:187-196; support.py:164-170; field.py:124 | fixed (578b9d6) |
| R26 | core | minor | `Completed?.Invoke` outside try and `EnqueueUi` only catches `OperationException`: connection closed without response after a kept change, possible retry | RequestRouter.cs:224; Host.cs:574-584 | open |
| R27 | core | minor | second `Raise()` after TimedOut only logged: misleading `REVIT_BUSY` after 30 s | addin/src/Rift.Revit/Dispatch/RevitDispatcher.cs:158-162 | open |
| R28 | core | minor | `expected_document` by title only: two documents with the same title pass | addin/src/Rift.Scripting/Runs/RunQueryOp.cs:765-767 | open |
| R29 | core | minor | `_stopping.Dispose()` after a Join bounded to 2 s, ExternalEvent never released | PipeListener.cs:102-103; Host.cs:309-343 | open |
| R30 | modelling | minor | `getattr(ElementTypeGroup, group)` without default: the fallback chain is useless | create_railing.py:15-16; create_stairs.py:104-105 | open |
| R31 | modelling | minor | `base_offset_mm` silently ignored on a railing | create_railing.py:58-62 | open |
| R32 | modelling | minor | `edit_wall_profile` outline on the location line, may be outside the sketch plane (doubt) | edit_wall_profile.py:30-36,87 | to check in acceptance |
| R33 | modelling | minor | `edit_slab_shape` sets all points to `bb.Max.Z` (doubt) | edit_slab_shape.py:17,28,37 | checked in T6 acceptance on 2026-12-14 (Revit 2026.3), nothing to fix |
| R34 | modelling | minor | `edit_toposolid`: presence in 2026 of `CanBeExcavatedBy`/`ExcavateBy`/`RemoveExcavationBy`, order of `CreateSubDivision` (doubt) | edit_toposolid.py:28,34-38 | checked in T6 acceptance on 2026-12-14 (Revit 2026.3), nothing to fix |
| R35 | modelling | minor | roof slope written and read back with the same assumption: read back through `ROOF_SLOPE` | create_roof.py:101-112 | open |
| R36 | modelling | minor | unbounded horizontal distance in `create_wall_sweep` | create_wall_sweep.py:28-40 | open |
| R37 | modelling | minor | `UV(at[0], at[1])` before the length check: IndexError in `create_room` | Rooms/create_room.py:57-59 | open |
| R38 | modelling | minor | reference plane in a sheet, schedule or 3D view: raw API exception | create_reference_plane.py:17 | open |
| R39 | editing-views | minor | `place_line_based_detail` accepts a sheet: raw exception | Annotation/place_line_based_detail.py:10-12,24 | open |
| R40 | editing-views | minor | schedule on sheet: the point is the top-left corner, not the center (doubt) | Sheets/place_view_on_sheet.py:10-17 | to check in acceptance |
| R41 | editing-views | minor | color fill scheme values in internal units, not in mm | ViewsAndSheets/list_color_fill_schemes.py:13-24; edit_color_fill.py:20-31,86,99 | open |
| R42 | editing-views | minor | image scaling: center not guaranteed (doubt) | Model/reshape_elements.py:283-284,317-318 | to check in acceptance |
| R43 | editing-views | minor | `TagText`/`HasLeader`/`TagOrientation` outside try: one tag makes the whole list fail | Annotation/list_annotations.py:59-60 | open |
| R44 | editing-views | minor | `crop` not refused on a legend | ViewsAndSheets/set_view_properties.py:94 | open |
| R45 | editing-views | minor | `lock true` on an already locked 3D view (doubt) | ViewsAndSheets/set_3d_view.py:140-141 | to check in acceptance |
| R46 | editing-views | minor | element-by-element copy: joins lost, a single `CopyElements` per level would be enough | Model/copy_elements_between.py:102-103 | open |
| R47 | families | minor | sweep profile in the path plane (doubt) | _family.py:626-643 | checked in T6 acceptance on 2026-12-14 (Revit 2026.3), nothing to fix |
| R48 | families | minor | `written:true` as early as the SavingAs pre-event: confirm on SavedAs | WriteGuard.cs:503-511 | fixed (f12b4da) |
| R49 | families | minor | `edit_family` overwrites the source by SaveAs to its own path (doubt) | edit_family.py:44-45,62; WriteGuard.cs:501 | checked in T6 acceptance on 2026-12-14 (Revit 2026.3), nothing to fix |
| R50 | families | minor | family by id with a folder `save_to`: names computed differently, systematic refusal | typed.py:637-644; edit_family.py:41-43 | open |
| R51 | families | minor | `nest` ignores `on` and leaves an orphan SketchPlane | _family.py:938 | open |
| R52 | families | minor | `shared` written on the host side then ignored | _family.py:943-946 | open |
| R53 | families | minor | annotation without `view`: takes the ActiveView of the displayed document | _family.py:1035 | open |
| R54 | families | minor | `LoadFamily` null on overwrite: returns the old family instead of raising | _family.py:995-999 | fixed (f12b4da) |
| R55 | families | minor | `box` locks in the plan view, elevation as fallback (doubt) | _family.py:603-608 | checked in T6 acceptance on 2026-12-14 (Revit 2026.3), nothing to fix |
| R56 | families | minor | `set_type_layers` accepts non-contiguous cores | set_type_layers.py:60-61 | open |
| R57 | families | minor | `set_type_parameters` accepts an instance id | Elements/set_type_parameters.py:7-8 | open |
| R58 | families | minor | `duplicate_family_type` does not find system families: fallback `ElementType.FamilyName` | duplicate_family_type.py:5-7 | open |
| R59 | interface | minor | `UiWindows.Show` registers in `s_open` before `Show()`: if `Show()` raises, the panel never reopens | RiftWindow.cs:234-237 | open |
| R60 | interface | minor | `ThemeChanged`, `ViewActivated`, `DocumentClosing` never unsubscribed | Ribbon.cs:149; Host.cs:118,128 | open |
| R61 | interface | minor | theme API ≥ 2024, irrelevant as long as targets stay ≥ 2025 | Ribbon.cs:366-376 | open |
| R62 | interface | minor | static `Glass.Changed` unsubscribed only on `Unloaded` (doubt) | Kit/GlassButton.cs:94-99 | to check in acceptance |
| R63 | interface | minor | click on the flyout starts `DragMove`, Esc closes the window instead of the flyout (doubt) | RiftWindow.cs:90-110; GlassButton.cs:57-75 | to check in acceptance |
| R64 | interface | minor | `TogglePause` touches a `PushButton` from a WPF click outside an API context (doubt) | Host.cs:374-377,434; StatusWindow.cs:87 | to check in acceptance |
| R65 | interface | minor | icon and scale cached at the first DPI, not invalidated on `OnDpiChanged` | StatusWindow.cs:111; Ribbon.cs:64,76 | open |
| R66 | interface | minor | `Coexistence.Detect` (GetAssemblies) twice per second on the UI thread | Host.cs:416; StatusWindow.cs:75-79 | open |
| R67 | interface | minor | fixed widths designed for Space Mono, to check with the Consolas fallback | Look.cs:61; Design/tokens.xaml:13,65-66 | open |
| R68 | security | minor | the Python policy passes when parsing fails (fail-open): safety based on the identity of two grammars, no exploit demonstrated | addin/src/Rift.Scripting/Python/PythonPolicy.cs:65-69; ExceptNarrower.cs:63-78 | fixed (3faca69) |
| R69 | security | minor | `to_csv` does not neutralise cells starting with `=`, `+`, `-` or `@` (formula injection on opening in Excel) | server/src/rift_mcp/tools/ops.py:79-85 | fixed (578b9d6) |
| R70 | security | minor | `field-report` decompresses `response.json` without a size limit (decompression bomb) | server/src/rift_mcp/field.py:154 | fixed (578b9d6) |
| R71 | modelling | minor | leftovers of Level.Elevation used as an internal elevation or difference: dz of the copy between storeys (no effect as long as both levels have the same base), sort of the host project's levels in _family.py (1200), selftest_tools.py probe (levels above) | Model/copy_elements_between.py:99; Tools/_family.py:1200; server/src/rift_mcp/selftest_tools.py:264-265 | open, after delivery |

No blocker finding `A-n`: all commands of the automatic audit pass.
