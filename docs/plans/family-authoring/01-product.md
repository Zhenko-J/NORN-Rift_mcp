# Product: family creation and parity with the user

## Problem

Today the assistant can read the model, change values, apply view templates, fill in schedules. But as soon as it has to **make** something that does not yet exist in the project, it stops and hands back control.

- **A family.** A piece of fitted furniture, a door tag, a title block, a symbol, a profile, a detail component: the assistant can neither start from a family template, nor save the `.rfa` file, nor load it into the project. The modeller opens the Family Editor and does it themselves, often following the instructions the assistant dictates.
- **A system type.** A 5-layer wall with its materials and thicknesses, a floor, a roof, a ceiling, a railing, a text or dimension type: it can be half done, without a tool designed for it, by writing a script every time.
- **Anything that goes through a file other than the open project.** Editing an already loaded family and reloading it, saving under a new name, answering the "overwrite the existing family?" question: a human does it in three clicks, the assistant is prevented from doing it.

The user wants an assistant that does **everything they would do themselves in Revit**, with the same guarantees as today: they first see what will be done, a kept change is undone with a single "Undo", and nothing is overwritten or deleted without their agreement.

## Who the end user is

- **The modeller or drafter** who needs a family or a type that does not exist: they describe it in one sentence ("a 160 × 80 table, height 75, 3 cm top, four 6 cm square legs, three sizes") and want to find it loaded, usable and adjustable.
- **The BIM manager** who maintains the library and the template: they want clean families (parameters named according to the standard, types, subcategories, materials), saved in the right place, and consistent system types.
- **The assistant**: for each request it must know what it can do itself, what Revit does not allow programmatically, and say so rather than invent a workaround.

## Proposal to decide

1. **Create any loadable family** from any installed family template (generic model, furniture, lighting, generic annotation, tag, title block, detail component, profile…): geometry, parameters and formulas, types, dimensions that drive the shape, subcategories, materials, annotation text and labels. The family is saved as `.rfa` in a folder the user chose, then loaded into the project if requested.
2. **Edit an existing family**: open it from the project or from the library, change it, save it again and reload it into the project; the instances already placed follow.
3. **Create and set up any system type**: walls, floors, roofs, ceilings (layers, materials, thicknesses, functions), curtain walls, railings, stairs, text, dimension, line and fill types.
4. **More broadly, do what a human does**: place elements, annotations, views and sheets, work in a document other than the project shown (a family, another open project), save and save as. For anything Revit does not allow programmatically (for example some commands that exist only in the user interface), RIFT says so clearly and proposes the closest equivalent.
5. **The guarantees remain those of the current modes.** In Heimdall: each creation is first dry-run, without writing a file or leaving a document open, and described (what will be created, where the file will be written, what will be loaded); overwriting an existing file or family is asked in the chat. In Loki: it is done at once. In both modes: a single "Undo" in the project removes what was loaded or created there, no family document remains open after the request, and each creation leaves a trace in the history.

What Revit does not allow programmatically, confirmed by the research (`00-research.md`) and therefore out of scope, with the equivalent the assistant will propose:
- **in-place families and masses** can neither be created nor edited programmatically → a loadable family built separately, or a shape imported directly into the project (less flexible than an in-place family);
- **a new system family** (a wall family, not a wall type) does not exist outside Revit itself → a new type in the existing system family;
- **closing the document shown** cannot be done directly → the assistant says so, or works through another document.

Also out of scope: third-party extensions (Dynamo, other add-ins), which are not Revit actions — in Loki, a script can already call them.

Neither bimwright nor pyRevit can today create a family or set a wall's layers with a tool designed for it: RIFT would be the first.

## Success criterion

1. **A parametric family in one request.** For three pieces of fitted furniture each described in one sentence (with three types each), the family is created, saved, loaded and placed without any manual action. Measure: each type, placed in the project, has the requested dimensions within 1 mm; changing each parameter in the family makes it follow without error or warning (flex test of all types).
2. **Annotation families.** A door tag showing the number and the width, a generic annotation symbol, an A3 title block with its labels linked to the sheet parameters. Measure: placed in the project, they show the right values; the title block passes the office's usual check.
3. **System types.** A 5-layer wall, a floor, a roof, a ceiling, a text type and a dimension type described by the user. Measure: layers, materials, thicknesses and functions compared with the request in Revit's "Modifier l'assemblage" dialog (French install; "Edit Assembly") — zero deviation.
4. **Edit then reload.** A family loaded and placed 20 times is edited (one dimension, one parameter added) then reloaded. Measure: the 20 instances follow, instance values are kept, the project has a single "Undo" entry for the reload.
5. **The list of 30 actions.** A list of 30 common modeller actions (appended at gate 2, approved by the user) is replayed by the assistant. Measure: each is done without any manual action, or refused with the explanation of what Revit does not allow and the proposed equivalent — no silent failure.
6. **Nothing is lost or overwritten.** In Heimdall, a dry run leaves no file written, no document open and no change in the project; overwriting an `.rfa` or a loaded family is always asked in the chat. Measure: each scenario of criteria 1 to 4 is first dry-run and the folder, the list of open documents and the undo stack are compared before and after.

## The announcement before the feature

RIFT now makes what is missing. Describe a family — a piece of furniture, a tag, a title block, a profile — and the assistant builds it from the right family template, with its parameters, types and dimensions, saves it in your library and loads it into the project. It also creates and sets up wall, floor, roof, text and dimension types, edits an already loaded family and reloads it. In Heimdall, you first see what will be created and nothing is overwritten without your agreement; in Loki, it is done at once. What Revit does not allow programmatically, the assistant tells you instead of pretending.

## Screens

No new interface: everything goes through the chat. The RIFT panel, the activity card and the history show creations like the other changes.
