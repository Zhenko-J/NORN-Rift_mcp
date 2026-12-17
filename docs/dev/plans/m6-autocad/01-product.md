# Product: M6 — RIFT in AutoCAD

## Problem

In a practice that works in Revit, AutoCAD has not disappeared: it remains the tool for the files that come in from outside and those that are sent back. The surveyor's plan, the survey of the existing building, the engineering consultants' plans, a manufacturer's details arrive as DWG; Revit exports go back out as DWG to partners who do not have Revit. In between, someone opens AutoCAD and does repetitive, low-value work by hand: understanding what the file contains (which layers, which blocks, which external references, at what scale, in which units), cleaning it up before inserting it into Revit (layers renamed to the standard, stray objects removed, units checked), filling in the title blocks of the layouts one by one, producing the PDFs.

Today, the assistant that can already query and modify the Revit model is blind as soon as you switch to AutoCAD. The drafter has to describe the DWG to it with screenshots, then redo by hand every manipulation the assistant dictates. And there is no common guard rail: what protects the Revit model (preview before keeping, one "Undo" entry per change, a trace of every request) does not protect the drawing.

What the user wants: to ask their assistant, about the drawing open in AutoCAD, the same questions and the same requests as about the Revit model — "what is in this file?", "bring the layers to the standard", "fill in the title blocks of all the layouts", "give me the PDFs" — with the same guarantees, without having to learn a second tool.

## Who the end user is

- **The drafter or the BIM manager** who receives and prepares DWGs: they have AutoCAD open, sometimes Revit alongside, and an assistant. They want to know what a file contains and reformat it quickly, without risk of breaking the original.
- **The project manager** who sends a set of drawings as DWG or PDF: they want the title blocks to be correct and the files produced, not to spend an hour clicking layout after layout.
- **The assistant** (Claude Code, Claude Desktop…): it must know whether it is talking to Revit or to AutoCAD, and never confuse the two.

## Proposal to decide

**One RIFT installation, two applications.** The assistant sees the Revit and AutoCAD instances open on the machine in the same list; each answer says which application and which file it addresses. The Heimdall and Loki modes, chosen in the chat, apply to both. Alternative set aside by this proposal: a separate product in the NORN suite, with its own installation — simpler to explain, but two configurations to maintain and two ways of working for the same person.

## Success criteria

1. **A received DWG is described in one request.** On three real files received from outside (a surveyor's plan, an engineering consultant's plan, a manufacturer's detail), the assistant gives in a single request the list of layers with their object counts, the blocks used and their insertion counts, the external references and their state, the units and the layouts. Measure: the figures are compared with those AutoCAD shows (layer manager, count command, external references manager) — zero difference.
2. **Cleaning up a DWG takes less than 5 minutes instead of 30.** Bringing the layers of a received file to the practice's standard (mapping table supplied by the user), removing the requested stray objects and checking the units. Measure: timed on the three files of criterion 1, by hand then with the assistant, on the same machine.
3. **Nothing is kept unless the user wanted it.** In Heimdall, every change is first dry-run and described (how many objects added, modified, deleted, by layer); once kept, it is undone by **a single** "Undo" in AutoCAD. Deleting, purging or closing a drawing is asked in the chat before it is done. Measure: on every tool that modifies, a dry run leaves the drawing identical (same list of objects, nothing in the undo stack) and the kept change disappears entirely with one "Undo".
4. **The assistant never gets the application or the file wrong.** With Revit and AutoCAD open at the same time, and two drawings open in AutoCAD, a request targets a named file; if the active file has changed in the meantime, the request is refused instead of being applied to the wrong drawing. Measure: the scenario is replayed, the refusal is explicit.
5. **The title blocks and PDFs of a set come out in one request.** On a drawing with 10 layouts, fill in the title block attributes from a list and export one PDF per layout. Measure: the 10 title blocks are correct on review, the 10 PDFs are present; duration compared with the same task done by hand.
6. **Nothing changes for Revit.** All existing RIFT checks on the Revit side pass identically after AutoCAD is added. Measure: the existing Revit acceptance is replayed without difference.

## The announcement before the feature

> RIFT now also talks to AutoCAD. Open a DWG received from a surveyor or an engineering consultant, ask your assistant what it contains: layers, blocks, external references, units and layouts, in one answer. Ask it to bring the layers to your standard, to remove the clutter, to fill in the title blocks of all the layouts or to produce the PDFs: in Heimdall, it first shows you what it is going to change, every kept change is undone with a single "Undo", and nothing is deleted without your agreement in the chat. It is the same installation, the same modes and the same guard rails as for Revit; the assistant sees both applications and always says which one it is addressing.

## What M6 does not do (on purpose)

- **AutoCAD LT is out of scope**: it does not allow an external program to drive the drawing. Only full AutoCAD is targeted.
- **A single version: AutoCAD 2026**, like Revit 2026 for RIFT today.
- **No business objects of the vertical variants** (Civil 3D, AutoCAD Architecture, MEP): only the objects of the plain AutoCAD drawing (lines, polylines, texts, dimensions, hatches, blocks and attributes, layers, external references, layouts). These variants work, but their own objects are read only as generic objects.
- **No automatic AutoCAD → Revit handover** (inserting the cleaned DWG into the model): the assistant can chain the two on request, but no tool does it in one go at this milestone.
- **No "creative" drawing** (drafting a plan from a sketch): M6 reads, tidies, fills in and exports. Creating simple objects (text, line, inserted block) is allowed; producing a plan is not.
- **No button or window in AutoCAD**, as in Revit since ADR-037: nothing is asked in AutoCAD; a status command only says whether RIFT is loaded, whom it is talking to and since when.

## Screens

No new interface. On the AutoCAD side: a status command typed on the command line, which answers with a few lines of text (RIFT loaded, version, assistant connected, mode). On the assistant side: answers in text and tables, as for Revit.
