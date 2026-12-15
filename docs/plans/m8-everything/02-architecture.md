# Porte 2 — Architecture : les fragments

Date : 2026-11-12. Lu avant d'écrire : `registry.py`, `tools/typed.py`, `tools/typed_m7.py`, `tools/operations.py`, `tools/files.py`, `mode.py`, `lint.py`, `server.py`, `selftest.py`, `catalog.py`, `prompts_m7.py` ; `ToolOp.cs`, `TypedToolCatalog.cs`, `TypedToolOp.cs`, `Host.cs`, `AcadHost.cs`, `Rift.Scripting.csproj` ; `TypedToolTests.cs`, `TypedToolConventionTests.cs`, `test_m7.py`, `test_registry.py`, `test_selftest.py` ; ADR-012, 032, 038, 042 ; le plan `m7-coverage`.

## Principe

Aucune nouvelle mécanique d'exécution : comme M7, M8 passe par les chemins existants (lecture typée, écriture typée, opération de l'add-in, outil servi par le serveur, prompt). Ce qui change, c'est **où un outil se déclare**. En M7, ajouter un outil touchait `registry.py`, `typed_m7.py`, `server.py`, parfois `mode.py`, `lint.py`, `operations.py`, `Host.cs` et des listes de tests : dix branches parallèles y seraient entrées en conflit. En M8, **un domaine est un module** qui déclare tout ce qu'il ajoute ; les fichiers partagés le découvrent.

| Chemin | Ce que le domaine crée | Ce qui le découvre |
|---|---|---|
| Lecture typée (`auto`) | `read(...)` + `args[...]` dans le fragment ; `Tools/<nom>.py` (`# rift-tool: read`) | registre (`TOOLS`, `FIXED_READ_OPS`), `typed.ARGS` et `typed.PAGED`, `server.py` (boucle sur `ARGS`), add-in (ressources `Tools\*.py`), tests C# (`tools.json`) |
| Écriture typée (`never_auto`) | `write(...)` + `args[...]` ; `Tools/<nom>.py` (`# rift-tool: write`, ou `write deletes`) | idem, plus `OVERWRITING_WRITES` (`overwrites=True`), `typed.DELETES` et `mode.DELETES` (`Fragment.deletes`), `typed.READ_PATHS` |
| Opération de l'add-in | `operation(...)` + `ops[nom] = Op(...)` ; une classe C# `[DiscoveredToolHandler]` | `operations.OPS`, `DOCUMENT_REQUIRED`/`OPTIONAL`, `mode.DOCUMENT_CHANGES`/`AGREEMENT` (`Op.changes`) ; `ToolHandlerDiscovery` dans `Host.cs` / `AcadHost.cs` |
| Outil servi par le serveur | `served(...)` + `served[nom] = Served(handler, args, revit, content)` ; `content=True` : le gestionnaire peut rendre un contenu MCP (`Image`) au lieu d'un dictionnaire | `server.py` (`tools/served.py`) |
| Prompt | `prompt(nom, description, gabarit)` dans `prompts` | registre (`PROMPTS`), `server.py` |
| Règle de lint | `lint_rules` (+ `guard_rules` levées en Loki) | `lint.RULES`, `lint.GUARD_RULES` |
| Exclusion | `excluded` ; `lifts` retire une exclusion existante | `registry.EXCLUDED` |
| Contrepartie fusionnée dans un outil existant | `merged_origins` | `registry.TOOLS` |
| Contrôle de recette | `selftest` (`SelftestCheck`), `to_check_in_revit` | `selftest.py`, `tools/assemble_m8.py` |

## Le serveur

### `rift_mcp/spec.py` (nouveau)
`ToolSpec`, `PromptSpec`, `ResourceSpec`, `Risk`, `Status`, `Wave` (`Wave` gagne `"M8"`). Module sans dépendance interne : un fragment construit ses `ToolSpec` sans importer le registre. `registry` réexporte tous ces noms (`from rift_mcp.registry import ToolSpec` reste valable).

### `rift_mcp/fragment.py` (nouveau)
- Enregistrements : `Fragment`, `Op`, `Served`, `PromptText`, `SelftestCheck`, `SelftestContext`, `SkipCheck`, `FragmentError`.
- Constructeurs : `read`, `write`, `operation`, `served`, `prompt` (vague `M8`, `implemented` par défaut).
- Types d'arguments réexportés de `typed_m7` : `REQUIRED`, `PAGE`, `Ref`, `Refs`, `Ids`, `Point`, `Points`, `Connector`.
- `load_fragments(package="rift_mcp.m8")` : `pkgutil.iter_modules` trié par nom, modules `_*` ignorés (aides partagées du paquet), chaque module doit définir `FRAGMENT` dont `domain` est son nom ; mis en cache (un seul chargement par processus).
- `fragment_problems(fragments)` : les règles propres aux fragments (§ « Règles »), appelées par `registry.validate()`.

**Règle d'import** : un module de fragment n'importe en tête que `rift_mcp.fragment` (et la bibliothèque standard). `registry`, `tools.typed`, `mode`, `lint`, `server`… chargent les fragments pendant leur propre import : un fragment qui les importerait en tête les verrait à moitié construits. Un gestionnaire ou un contrôle importe ce dont il a besoin **dans la fonction**. `test_m8.py` le vérifie dans un interpréteur neuf.

### `rift_mcp/m8/` (nouveau paquet)
`__init__.py` n'importe rien. Un module par domaine : `core.py` (socle), puis `reliability.py`, `see.py`, `know.py`, `years.py`, `modelling.py`, `editing_annotation_views.py`, `settings_schedules_worksharing_documents.py`, `mep_structure.py`, `autocad.py`, `beyond.py`. Un domaine qui a beaucoup de code serveur le range dans `m8/_<domaine>_*.py` (ignoré par le chargeur, importé paresseusement par le fragment).

### Fichiers partagés modifiés une fois par le socle (et plus jamais pour un outil)

| Fichier | Ce qu'il prend des fragments |
|---|---|
| `registry.py` | `CURRENT_WAVE = "M8"`, titre ; `FRAGMENTS` ; `TOOLS` + outils des fragments (et `merged_origins` sur les outils existants) ; `FIXED_READ_OPS` + `tool:` des outils `auto` ; `OVERWRITING_WRITES` + `Fragment.overwriting` ; `EXCLUDED` − `lifts` + `excluded` ; `PROMPTS` + prompts ; `validate()` appelle `fragment_problems` et refuse un outil M8 qui reprend une contrepartie encore exclue. |
| `tools/typed.py` | `ARGS` + `Fragment.args` (un nom déjà pris est refusé à l'import) ; `PAGED` (limite 1–5000) ; `DELETES` + `Fragment.deletes` ; `READ_PATHS` + `Fragment.read_paths`. |
| `tools/operations.py` | `OPS` + `Fragment.ops` ; `DOCUMENT_REQUIRED` (liens + `Op.document == "required"`) et `DOCUMENT_OPTIONAL` décident de `expected_document` dans la signature et l'appel. |
| `tools/served.py` (nouveau) | signature depuis `Served.args` (+ `pid` si `revit`), erreurs en réponses (`RiftError`, `OSError` → `WRITE_FAILED`, `ValueError` → `BAD_REQUEST`). |
| `mode.py` | `DELETES` + `Fragment.deletes` ; `DOCUMENT_AGREEMENT` + `Op.changes == "agreement"` ; `DOCUMENT_CHANGES` + `Op.changes != "none"`. |
| `lint.py` | `RULES` + `Fragment.lint_rules` (code déjà pris par RIFT refusé) ; `GUARD_RULES` + `Fragment.guard_rules`. |
| `server.py` | outils typés et opérations : déjà enregistrés depuis `ARGS` et `OPS` ; en plus, outils servis (`Fragment.served`) et prompts des fragments. |
| `selftest.py` | après ses propres contrôles, ceux des fragments (`<domaine>.<nom>`), une écriture seulement avec `--write` sur une copie SANDBOX ; `run_fragment_checks` sert aux tests de domaine. |

`catalog.py` n'a pas changé : README, `tools.json`, schémas et permissions sortent du registre, donc des fragments.

### Règles (`fragment_problems` + `validate`)
- ADR-012 inchangé, appliqué à chaque outil M8 : `auto` seulement pour une lecture fixe, lecture seule, non destructive ; destructif seulement `never_auto` ; noms uniques ; vague connue ; hôtes ; `acad_*` ⇔ AutoCAD seul.
- Un outil M8 est de la vague `M8`, nommé `lower_snake_case`, d'**un seul genre** : typé (`remote_op == "tool:<nom>"`, arguments dans `args`), opération (`remote_op == "tool:<op>"` avec `ops[nom].op == <op>`, de forme `préfixe.verbe`), ou servi (`remote_op == "server.<nom>"`, gestionnaire dans `served`).
- Les arguments n'incluent jamais ce que le serveur ajoute (`expected_document`, `dry_run`, `policy`, `allow_reference`, `timeout_s`, `pid` ; `pid` seulement pour un outil servi) ; chaque argument est décrit ; pas de doublon.
- Une lecture typée est `auto` et en lecture seule ; une écriture typée `never_auto` ; un typé n'est jamais `ask`.
- `deletes` ⊆ écritures typées du fragment, construites avec `deletes=True` ; leur script commence par `# rift-tool: write deletes` (vérifié par `test_registry.py` et `test_m8.py`).
- Une opération qui change un document (`Op.changes` `kept` ou `agreement`) est `never_auto` et `document="required"` ; une opération `auto` ne change rien.
- Codes de lint `E###` (erreur) ou `W###` (avertissement), uniques dans RIFT ; `guard_rules` ⊆ codes du fragment.
- Prompt : gabarit qui se formate avec son seul argument (accolades littérales doublées).
- Un outil M8 ne reprend pas une contrepartie encore dans `EXCLUDED` : le fragment la lève (`lifts`) d'abord.

## L'add-in

- **Scripts** : déjà découverts. `Rift.Scripting.csproj` embarque `Tools\*.py` (et `Tools\AutoCad\*.py`) par motif ; `TypedToolCatalog` lit l'en-tête de chaque ressource ; `TypedToolTests` et `TypedToolConventionTests` tirent leurs listes de `docs/pamphlet/tools.json` (copié dans la sortie de test). Un script de plus = un fichier de plus. Les conventions des scripts M7 s'appliquent maintenant aussi aux scripts de vague M8.
- **Opérations C#** : `Rift.Scripting/Runs/ToolHandlerDiscovery.cs` (nouveau) définit `[DiscoveredToolHandler]` et `ToolHandlerDiscovery.Create(assembly, services, préfixesRéservés)`. `Host.cs` (Revit) et `AcadHost.cs` (AutoCAD) construisent les gestionnaires intégrés, puis **les classes marquées de leur assemblage, triées par nom complet**, puis `TypedToolOp` (préfixe vide, en dernier). Refus avant tout service : classe marquée qui n'est pas un `IToolHandler` concret, sans constructeur prenant les services de l'hôte (`RevitToolServices`, `AcadToolServices`), préfixe vide ou sans point final, préfixe égal à un autre ou commençant par un autre (intégré ou découvert). Aucun tableau partagé à éditer.
- Code C# sans Revit d'un domaine (décisions pures, formats) : dans `Rift.Scripting/<Domaine>/` ou `Rift.Core/<Domaine>/`, pour être testé par xUnit (`Rift.Tests` ne référence pas `Rift.Revit`).

## Ce qu'un agent crée (et rien d'autre)

| Ajouter… | Fichiers créés |
|---|---|
| (a) une lecture typée | `server/src/rift_mcp/m8/<domaine>.py` (ou une entrée de plus dedans) ; `addin/src/Rift.Scripting/Tools/<nom>.py` ; `server/tests/unit/test_m8_<domaine>.py` ; `docs/plans/m8-everything/acceptance/<domaine>.md` ; `docs/plans/m8-everything/changelog/<domaine>.md` |
| (b) une écriture typée | les mêmes ; script `# rift-tool: write` (ou `write deletes`) avec une seule transaction `with tx("<nom>")` |
| (c) une opération C# | les fichiers serveur de (a) sans script ; `addin/src/Rift.Revit/Ops/<Nom>Op.cs` (ou `Rift.AutoCAD/Ops/`) ; ses décisions pures dans `addin/src/Rift.Scripting/<Domaine>/…` et `addin/tests/Rift.Tests/<Nom>Tests.cs` |
| (d) un outil servi par le serveur | les fichiers serveur de (a) sans script ; code long dans `server/src/rift_mcp/m8/_<domaine>_<sujet>.py` |
| (e) un prompt | une entrée `prompts` dans le fragment ; un test dans `test_m8_<domaine>.py` |

Puis **régénérer** (jamais éditer à la main) : `README.md` (table), `docs/pamphlet/tools.json`, `schemas.json`, `permissions.claude.json`, `index.html` (`RECIPE.md` donne les commandes).

## Ce qui reste partagé

| Fichier | Pourquoi | Règle |
|---|---|---|
| Listings générés (`README.md` entre les marqueurs, `docs/pamphlet/*`) | sortent du registre entier | chaque branche les régénère ; à la fusion, en cas de conflit, prendre n'importe quel côté puis **régénérer** |
| `addin/src/Rift.Scripting/Tools/_common.py` | prélude de tous les scripts | un agent n'y ajoute rien : il écrit l'aide dans son script ; une aide utile à plusieurs domaines est signalée dans `changelog/<domaine>.md` pour l'intégrateur |
| `server.py` (`INSTRUCTIONS`, < 5 000 caractères) | un seul texte pour le client | l'intégrateur l'écrit à la fin ; un domaine propose sa phrase dans `changelog/<domaine>.md` |
| `docs/PROTOCOL.md`, `SECURITY.md`, `agents/first-session.md` | documents uniques | idem : proposés dans le fichier du domaine, intégrés à la fin |
| `CHANGELOG.md`, `05-acceptance.md`, `00-status.md` | documents uniques | assemblés par l'intégrateur (`tools/assemble_m8.py --changelog`) |
| Code de cœur (`client.py`, transport, `RequestRouter`, `Directory.Build.props`, `.csproj`, `rift.sln`) | `reliability` et `years` sont du code partagé par nature | ces deux domaines sont fusionnés **en premier** ; `know` (jeux d'outils activés en session) peut toucher `server.py` et passe ensuite ; une image se rend déjà par `Served(content=True)` (`04-slices.md`) |

## Flux de bout en bout (exemple : `list_scope_boxes`)

1. Import de `rift_mcp.registry` → `load_fragments()` importe `rift_mcp.m8.core` → `FRAGMENT.tools` rejoint `TOOLS` ; `tool:list_scope_boxes` rejoint `FIXED_READ_OPS`.
2. Import de `tools.typed` → `ARGS["list_scope_boxes"]` (nom, `include_users`, `limit`, `offset`) ; `PAGED` borne `limit`.
3. `build_server` → la boucle des outils typés enregistre `list_scope_boxes` (`auto`, `readOnlyHint`).
4. Appel → `call_typed` → `op: tool {name: list_scope_boxes, inputs}` → `TypedToolOp` → `RunFixed` → `_common.py` + `list_scope_boxes.py` → `page(...)` → réponse paginée.
5. `rift-mcp selftest` → `core.list_scope_boxes_page`.

## Gabarits exacts

### Fragment : `server/src/rift_mcp/m8/<domaine>.py`

```python
# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``<domaine>`` (ADR-043): <what the domain adds, in one sentence>."""

from __future__ import annotations

from typing import Any

from ..fragment import (
    PAGE,
    REQUIRED,
    Fragment,
    Op,
    Ref,
    Refs,
    SelftestCheck,
    SelftestContext,
    Served,
    operation,
    prompt,
    read,
    served,
    write,
)


async def _export_rows(client: Any, *, folder: str, overwrite: bool = False) -> dict[str, Any]:
    """A served tool: RIFT modules are imported inside the function (import rule)."""
    from ..tools import typed

    out = await typed.call_typed(client, "<a_read>", False, {"limit": 500})
    return {"ok": True, "rows": out["result"]["total"], "folder": folder}


async def _check_read(ctx: SelftestContext) -> str:
    from ..tools import typed

    out = await typed.call_typed(ctx.client, "<a_read>", False, {"limit": 1})
    assert "total" in out["result"], out["result"]
    return f"{out['result']['total']} item(s)"


FRAGMENT = Fragment(
    domain="<domaine>",  # the module's name
    title="<short title>",
    tools=(
        read("<a_read>", "<toolset>", "<One or two sentences.>", "rvt-mcp:<tool>"),
        write("<a_write>", "<toolset>", "<Description.>", overwrites=True),
        write("<a_delete>", "<toolset>", "<Description.>", deletes=True),
        operation("<an_op>", "<toolset>", "<Description.>", "<prefix>.<verb>", risk="never_auto"),
        served("<a_served_tool>", "<toolset>", "<Description.>"),
    ),
    args={
        "<a_read>": [("category", str | None, None, "only this category")] + PAGE,
        "<a_write>": [("element", Ref, REQUIRED, "element id or name")],
        "<a_delete>": [("elements", Refs, REQUIRED, "element ids or names")],
    },
    ops={
        "<an_op>": Op(
            "<prefix>.<verb>",
            [("label", str, REQUIRED, "what the user calls it")],
            timeout_s=300,
            document="required",  # none | optional | required
            changes="agreement",  # none | kept | agreement
        ),
    },
    served={
        "<a_served_tool>": Served(
            _export_rows,
            [
                ("folder", str, REQUIRED, "absolute folder the user chose"),
                ("overwrite", bool, False, "replace an existing file"),
            ],
        ),
    },
    deletes=frozenset({"<a_delete>"}),
    prompts=(prompt("<a_prompt>", "<Description.>", "Steps for {scope}: 1. ... 2. ..."),),
    excluded={"rvt-mcp:<tool>": "<why RIFT does not take it over>"},
    lifts=frozenset(),  # e.g. {"rvt-mcp:revit_stairs"} when a tool takes it over
    lint_rules=(),  # (("E019", "error", re.compile(r"..."), "message"),)
    selftest=(SelftestCheck("<a_read>_page", _check_read),),
    to_check_in_revit=("<one point to check in Revit, observable and measured>",),
)
```

Seuls `domain` et `title` sont obligatoires ; un fragment ne déclare que ce qu'il a. Le modèle réel est `m8/core.py`.

### Script typé : `addin/src/Rift.Scripting/Tools/<nom>.py`

```python
# rift-tool: read
# <What the tool answers>. inputs: category, limit, offset
cat_ref = arg("category")
rows = []
for el in FilteredElementCollector(doc).WhereElementIsNotElementType():
    if cat_ref and cat_name(el) != cat_ref:
        continue
    rows.append({"id": iid(el.Id), "name": name_of(el)})
result = page(rows, order="id", name="items")
```

```python
# rift-tool: write
# <What the tool changes>. inputs: element, value
el = element(arg("element", required=True))
value = clean_text(arg("value", required=True))
with tx("<nom>"):
    el.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS).Set(value)
result = {"element": iid(el.Id), "value": value}
```

Conventions vérifiées sans Revit (`TypedToolTests`, `TypedToolConventionTests`) : en-tête exact en première ligne (`# rift-tool: read`, `write`, `write deletes`) ; IronPython 3.4 ; imports permis seulement (le prélude `_common.py` importe déjà `Autodesk.Revit.DB`, `System`, `json`, `re`, `math`) ; une lecture n'ouvre aucune transaction et ne change ni la sélection ni la vue active ; une lecture à `limit` répond par `page(` ; une écriture lit ses arguments avant **une seule** `with tx("<nom>")` ; une création en boucle liste par `listed(` ; le résultat est un dictionnaire ; longueurs en mm (`MM`, `pt_mm(`) ; texte écrit dans le modèle passé par `clean_text(` ; ni `System.IO`, ni `raise Exception(`, ni `raise` nu ; aucun membre hors annulation (`PublishCoordinates`, `Reload`, `Unload`, `LoadFrom`…) ; ni ouverture ni fermeture de document ; `ValueError` avec un message clair quand un argument ne se résout pas.

### Opération C# : `addin/src/Rift.Revit/Ops/<Nom>Op.cs`

```csharp
// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Text.Json.Nodes;
using System.Threading;

using Rift.Core.Protocol;
using Rift.Scripting.Runs;

namespace Rift.Revit.Ops;

/// <summary>ADR-043, domain beyond: <c>snapshot.take</c> and <c>snapshot.compare</c>.</summary>
[DiscoveredToolHandler]
internal sealed class SnapshotOp : IToolHandler
{
    private readonly RevitToolServices _services;

    public SnapshotOp(RevitToolServices services) => _services = services;

    public string Prefix => "snapshot.";

    public IEnumerable<string> Names => new[] { "snapshot.take", "snapshot.compare" };

    /// <summary>False only for a name that never changes a document (ADR-039).</summary>
    public bool MayWrite(string name, RequestEnvelope request) => false;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        // request.Args["inputs"] carries the tool's arguments; refuse with
        // new OperationException(ErrorCodes.BadRequest, "...", refused: true).
        throw new NotImplementedException();
    }
}
```

AutoCAD : même chose dans `addin/src/Rift.AutoCAD/Ops/`, constructeur `(AcadToolServices services)`.

### Test de domaine : `server/tests/unit/test_m8_<domaine>.py`

```python
# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``<domaine>`` (ADR-043): <what these tests prove>."""

from __future__ import annotations

from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp.registry import get
from rift_mcp.tools import typed


def test_a_read_is_a_fixed_read() -> None:
    spec = get("<a_read>")
    assert (spec.wave, spec.risk, spec.read_only) == ("M8", "auto", True)


async def test_a_read_sends_its_inputs() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    page = {"items": [], "total": 0, "next_offset": None}
    addin.answer(
        "tool", {"status": "ok", "result": {"tool": "<a_read>", "result": page, "run": {}}}
    )
    await typed.call_typed(_client(addin), "<a_read>", False, {"category": "Walls"})
    assert addin.calls[1]["args"]["inputs"] == {"category": "Walls"}
```

`test_m8.py` vérifie déjà, pour chaque fragment : forme du fragment, règle d'import, arguments et script (en-tête compris), gestionnaire C# trouvé par son préfixe, annotations servies, `expected_document` et `dry_run` des écritures, prompts servis, listes annexes, présence de `test_m8_<domaine>.py`, `recette/<domaine>.md`, `changelog/<domaine>.md`, `tools.json` à jour, pagination bornée. Le fichier du domaine teste ce qui est propre au domaine (arguments envoyés, refus avant envoi, comportement du gestionnaire servi, prompts, contrôles de selftest avec un faux add-in, lint).
