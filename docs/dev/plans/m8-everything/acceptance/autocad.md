## autocad — kept writes in AutoCAD

Nothing has been run in AutoCAD or in Revit (they belong to the user during the work). Every check below is done on a **throwaway copy** of a drawing (name marked `SANDBOX`), in the mode chosen by the user, after the user has installed the build. Every AutoCAD API name used by the scripts was checked by reflection on the `AutoCAD.NET` 25.1.0 reference assemblies; the C# is compiled against them. What follows can only be checked by running it.

### Modification path (ADR-044)

1. **One undo entry.** `acad_edit_layers {operation: create, items: [{name: "RIFT-TEST"}]}` as a dry run then kept (same arguments, `dry_run: false`): the command line shows a line `RIFT kept "acad_edit_layers": 1 added…`; a single `U` makes the layer disappear (`acad_list_layers` identical to before).
2. **Dry run without a trace.** After a dry run of each write: the undo drop-down list gains no `EXECUTEFUNCTION` entry (the dry run runs in the application context); `acad_describe_drawing` is identical; no `*Cancel*` on the command line.
3. **Receipt.** `acad_create_entities` of three lines on a layer `A`: `changes.added == 3`, `by_category.LINE.added == 3`, `by_layer.A.added == 3`, three samples carrying `handle` and `layer`; the handles answer `acad_get_entities`.
4. **No finalizer.** Chain 20 reads and 10 dry-run writes then force a garbage collection (let AutoCAD run for 2 min): no "unhandled exception" box (ADR-039: the prelude now goes through `rift_tx`, the wrapper that owns the transaction).
5. **Nested transaction.** When `run_modify` is opened to AutoCAD (see the changelog, "For the integrator"): a script that opens and commits a nested transaction must be kept. If it comes back `rolled_back` with the note `outside_transaction:N`, AutoCAD raises object events on the nested commit: note it; the guard will have to ignore events while its transaction is open.
6. **Wrong drawing.** Two drawings open, dry run on A, the user activates B, keep: `DOCUMENT_MISMATCH`, B untouched.
7. **Cancellation in progress.** `cancel_job` on a long write (2000 entities): `rolled_back`, reason `cancelled`, nothing remains.

### Tools

8. `acad_transform_entities mirror` of a circle and a text: the copied circle keeps a normal `(0,0,1)` (mirror through a vertical plane, not through a 3D line).
9. `acad_insert_block` of a block with attributes: the given values are visible, the others keep the definition's default value.
10. `acad_set_block_attributes {items: [{block: "<title block>", layout: "A1", values: {...}}]}`: only the values that change are rewritten; a missing tag is in `skipped`, the rest is done.
11. `acad_edit_layouts create` then `add_viewport` (scale 0.01): the viewport is on and shows the model around `view_center` at 1:100; the active layout does not change; as a dry run, the layout is not created (LayoutManager under the guard's transaction, to check).
12. `acad_replace_text` as a dry run: the `changes` list (old → new) is complete; a formatted MText whose match is split by a code is in `skipped`.
13. `acad_purge` as a dry run lists the empty layers; kept (Heimdall asks for consent), they disappear; one `U` brings them back.
14. `acad_get_selection` after a selection made by hand: the handles match; the selection stays.

### Operations outside undo

15. `acad_export_pdf` of two layouts into a chosen folder: two PDFs, `BACKGROUNDPLOT` returns to its value, no progress window remains, the layouts do not change (page setup intact).
16. `acad_edit_xrefs reload` then `detach` of an external reference; `attach` of a DWG at point `[0,0]`: the reference is inserted in model space. Heimdall asks for consent before each one.
17. `acad_save_drawing save_as` to a new `.dwg`; `acad_close_drawing save: false` on a second drawing, then on the active drawing (consent asked in Heimdall).
18. `acad_open_drawing` of a `.dwg`: it becomes active; a `.dwt` is refused.

Added at integration (routing and drawing name):

19. Revit and AutoCAD open, no `pid`: `acad_save_drawing` goes to AutoCAD, `save_document` to Revit; with the other host's `pid`, `WRONG_HOST` without sending anything.
20. `run_modify`, `get_change_records`, `record_change`, `list_jobs` and `cancel_job` with AutoCAD's `pid`: served by AutoCAD.
21. `expected_document: "plan.dwg"` (the file name alone) on `run_modify` and on an `acad_*` write: accepted for the active drawing `plan.dwg`, `DOCUMENT_MISMATCH` for `other.dwg`; the full path works too.
22. `get_context` in AutoCAD: `policy.milestone` is `M8`, `run_modes` `[query, modify]`.
