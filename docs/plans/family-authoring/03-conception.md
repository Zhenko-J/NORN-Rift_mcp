# Conception : création de familles et parité avec l'utilisateur

Principe de découpe : tout ce qui décide (quel document est possédé, quel chemin peut être écrit, quel document est la cible, quel nom est refusé) vit dans des classes **pures** de `Rift.Scripting` / `Rift.Core`, testables sans Revit. Les classes de `Rift.Revit` ne font que brancher ces décisions sur les événements et les appels de l'API.

## Fichiers

### Add-in

| Fichier | Rôle |
|---|---|
| `addin/src/Rift.Scripting/Runs/WritePermits.cs` (nouveau) | Chemins qu'un run a le droit d'écrire (`args.writes`), validés et normalisés. |
| `addin/src/Rift.Scripting/Runs/OwnedDocuments.cs` (nouveau) | Suivi pur des documents possédés par le run et des fichiers écrits ou qui l'auraient été ; décisions enregistrer sous / fermer. |
| `addin/src/Rift.Scripting/Runs/TargetResolver.cs` (nouveau) | Choix de la cible parmi les documents ouverts à partir de `expected_document`. |
| `addin/src/Rift.Scripting/Runs/IRunHost.cs` | `IWriteGuard` gagne `Owned`, `Files` ; `IRunHost.CreateWriteGuard(WritePermits, bool dryRun)`. `GuardReport` gagne `Owned`, `Files`. |
| `addin/src/Rift.Scripting/Runs/RunArgs.cs` | `Writes(request)`. |
| `addin/src/Rift.Scripting/Runs/RunQueryOp.cs` | `RunModify` : permis transmis au garde ; décision : un document possédé et refermé ne condamne plus ; reçu `documents` / `files`. |
| `addin/src/Rift.Scripting/ScriptPolicy.cs` | `DocumentAuthoring` (membres permis dans un run modify), `ForModify(refused)`, `EditFamily` ajouté aux membres refusés. |
| `addin/src/Rift.Scripting/Python/IronPythonEngine.cs`, `PythonPolicy.cs`, `CSharp/CSharpPolicy.cs` | Le jeu refusé dépend du chemin (`RunPurpose.Query` / `Modify`). |
| `addin/src/Rift.Scripting/Tools/_family.py` (nouveau) | Prélude des outils de famille, exposé aussi aux scripts de l'assistant comme module `rift_family`. |
| `addin/src/Rift.Scripting/Tools/{list_family_templates,create_family,edit_family,set_type_layers}.py` (nouveaux) | Les quatre outils typés ; en-tête `# rift-prelude: family` pour les trois premiers. |
| `addin/src/Rift.Scripting/Tools/TypedToolCatalog.cs` | Lecture de `# rift-prelude: family` ; numéros de ligne d'erreur qui tiennent compte des deux préludes. |
| `addin/src/Rift.Scripting/Tools/TypedToolOp.cs` | Transmet `rift_family` et `rift_dry_run` aux outils de famille. |
| `addin/src/Rift.Revit/Guard/WriteGuard.cs` | Branche `OwnedDocuments` sur `DocumentCreated` / `DocumentOpened` / `DocumentSavingAs` / `DocumentClosing` ; referme les documents possédés au désarmement. |
| `addin/src/Rift.Revit/Ops/RevitRunHost.cs` | Cible choisie par `TargetResolver` ; `uidoc` nul quand la cible n'est pas affichée. |
| `addin/src/Rift.Revit/Ops/DocumentOp.cs` | `save` avec `save_as` / `overwrite` ; `open` avec `background` ; `.rft` refusé à `open`. |
| `addin/src/Rift.Revit/Host.cs` | Passe le jeu refusé de chaque chemin au moteur. |
| `addin/src/Rift.Revit/Ops/SelfTestOp` (là où vivent les contrôles de `rift-mcp selftest`) | Quatre contrôles d'acceptation dans Revit (voir plan de tests). |

### Serveur

| Fichier | Rôle |
|---|---|
| `server/src/rift_mcp/registry.py` | Quatre `ToolSpec` (`origin="rift"`), `save_document` / `open_document` décrits avec leurs nouveaux arguments. |
| `server/src/rift_mcp/tools/typed.py` | `ARGS` des quatre outils ; `writes` dérivé de `save_to` pour `create_family` / `edit_family`. |
| `server/src/rift_mcp/tools/run_modify.py` | Argument `writes`. |
| `server/src/rift_mcp/tools/operations.py` | `save_document(save_as, overwrite)`, `open_document(background)`. |
| `server/src/rift_mcp/lint.py` | E011 réduite à `Save` / `SynchronizeWithCentral` / `SaveCloudModel` ; nouvelle W006 pour `SaveAs` / `Close`. |
| `server/src/rift_mcp/mode.py` | Accord demandé quand un essai à blanc annonce un écrasement ; `document.save` avec `overwrite` demande l'accord. |
| `server/src/rift_mcp/server.py` | Instructions MCP : outils de famille, impossibilités et équivalents. |
| `docs/pamphlet/*.json`, `README.md` | Régénérés. |
| `docs/DECISIONS.md` | ADR-041. `docs/PROTOCOL.md` : `args.writes`, `documents`, `files`. `agents/first-session.md`. `CHANGELOG.md`. |

## Types et signatures (sans corps)

### C# — décisions pures (`Rift.Scripting.Runs`)

```csharp
/// args.writes : chemins absolus, extension .rfa / .rvt / .rte, normalisés (Path.GetFullPath), comparés sans casse.
public sealed class WritePermits
{
    public static WritePermits None { get; }
    public static WritePermits Parse(JsonNode? writes);          // OperationException BAD_REQUEST sur chemin relatif, extension refusée, plus de 20 chemins
    public IReadOnlyList<string> Paths { get; }
    public bool Allows(string path);
}

public enum OwnedHow { Created, Opened }
public enum SaveAsDecision { Allowed, DryRun, NotPermitted, NotOwned }

public sealed record OwnedDocument(string Title, OwnedHow How, string? SavedTo, bool Closed);
public sealed record FileWrite(string Path, bool Existed, bool Written);

/// Suit les documents nés pendant le run. La clé est un objet opaque (le Document côté Revit, une chaîne dans les tests).
public sealed class OwnedDocuments
{
    public OwnedDocuments(WritePermits permits, bool dryRun, Func<string, bool> fileExists);
    public void Note(object key, string title, OwnedHow how);       // idempotent
    public void NoteFromDiff(IEnumerable<(object Key, string Title)> before, IEnumerable<(object Key, string Title)> after); // filet si un événement manque
    public bool IsOwned(object key);
    public SaveAsDecision DecideSaveAs(object key, string path);    // DryRun : noté dans Files avec Written = false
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
    /// null ou vide : le document affiché. Sinon : titre exact ou chemin (sans casse) ; zéro ou plusieurs → OperationException.
    public static OpenDocumentInfo Pick(IReadOnlyList<OpenDocumentInfo> open, string? expected);
}
```

### C# — contrats modifiés

```csharp
public interface IWriteGuard
{
    // existant : Arm, Changes, FailureRolledBack, Dialogs, OtherDocuments, DocumentsOpened, Disarm
    IReadOnlyList<OwnedDocument> Owned => Array.Empty<OwnedDocument>();
    IReadOnlyList<FileWrite> Files => Array.Empty<FileWrite>();
}

public sealed record GuardReport(...)
{
    public IReadOnlyList<OwnedDocument> Owned { get; init; }
    public IReadOnlyList<FileWrite> Files { get; init; }
    public bool OwnedLeftOpen { get; init; }                         // un document possédé n'a pas pu être refermé
}

public interface IRunHost
{
    IWriteGuard CreateWriteGuard(WritePermits permits, bool dryRun);  // remplace la version sans argument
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

`WriteGuard` (Revit) : le constructeur prend `WritePermits` et `dryRun`, crée un `OwnedDocuments`. `OnDocumentCreated` / `OnDocumentOpened` → `Note`. `OnSavingAs` : document possédé → `DecideSaveAs` (`Allowed` laisse passer, sinon `Cancel`) ; document de l'utilisateur → bloqué comme aujourd'hui. `OnClosing` : `MayClose` laisse passer un document possédé. `Disarm` : `NoteFromDiff` (documents avant `Arm` / après le script), puis pour chaque `StillOpen` : annuler ses transactions restantes, `Close(false)`, `Closed`, avant toute décision sur la cible.

`RunQueryOp.RunModify` : condamne si `others.Count > 0`, si `report.OwnedLeftOpen`, ou si un document **non possédé** a été ouvert (cas impossible en pratique, gardé par prudence) ; sinon décision habituelle. `result["documents"]`, `result["files"]` ajoutés ; l'historique les reprend.

### Python — prélude `_family.py` (module `rift_family` pour l'assistant)

Longueurs en millimètres, comme le reste de RIFT.

```python
def templates(language=None) -> list[dict]          # {name, path, category, language}
def template_path(ref: str) -> str                  # nom ("Mobilier métrique") ou chemin ; ValueError avec la liste si inconnu
def new_family(template_ref: str) -> Document       # app.NewFamilyDocument ; document possédé
def open_family(family_or_path) -> Document         # doc.EditFamily(famille) ou app.OpenDocumentFile(.rfa) ; refuse in situ / non éditable
def family_tx(fdoc, name: str)                      # gestionnaire de contexte : transaction + préprocesseur livré (avertissements supprimés, erreurs → annulation et ValueError avec les messages)
def ref_plane(fdoc, name, offset_mm, axis, view=None) -> ReferencePlane     # axis : "x" | "y" | "z"
def param(fdoc, name, kind, instance=False, group=None, formula=None, value=None) -> FamilyParameter
                                                    # kind : length | number | integer | yesno | text | material | angle
def set_type(fdoc, name, values: dict) -> FamilyType                         # crée le type si absent (NewType avant Set)
def label_dim(fdoc, plane_a, plane_b, param_name, view=None) -> Dimension    # cote étiquetée qui pilote
def box(fdoc, left, right, front, back, bottom, top, material=None, subcategory=None) -> Extrusion  # extrusion verrouillée sur six plans
def extrusion(fdoc, profile_mm, start_mm, end_mm, plane="ref_level", material=None, subcategory=None) -> Extrusion
def sweep(fdoc, path_mm, profile_mm, material=None, subcategory=None) -> Sweep
def revolution(fdoc, profile_mm, axis_mm, start_deg=0, end_deg=360, material=None, subcategory=None) -> Revolution
def subcategory(fdoc, name, line_weight=None, color=None, material=None) -> Category
def detail_lines(fdoc, points_mm, line_style=None) -> list[DetailCurve]      # familles 2D (annotation, détail, profil)
def filled_region(fdoc, loop_mm, region_type=None) -> FilledRegion
def text(fdoc, content, at_mm, text_type=None) -> TextNote
def label(fdoc, parameter, at_mm, template_family=None) -> Element           # voir décision 1
def flex(fdoc) -> dict                              # chaque type appliqué puis regénéré : {type: "ok" | [messages]}
def save_as(fdoc, path, overwrite=False) -> dict    # respecte rift_dry_run et args.writes ; {path, existed, written}
def load(fdoc, project, overwrite=False, overwrite_parameters=False) -> Family  # retrouve la famille par son nom après rechargement
def place(project, family, type_name, level=None, at_mm=(0, 0, 0), view=None) -> FamilyInstance
```

### Python — arguments des outils (`ARGS` du serveur, `inputs` côté script)

```python
# list_family_templates (read)
{"language": str | None, "category": str | None}

# create_family (write)
{"template": str, "name": str, "body": str, "language": "python" | "csharp" = "python",
 "save_to": str | None,          # dossier (le .rfa prend name) ou chemin .rfa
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

# run_modify : nouvel argument
{"writes": list[str] | None}

# save_document : nouveaux arguments ; open_document : nouvel argument
{"save_as": str | None, "overwrite": bool = False}
{"background": bool = False}
```

Côté serveur : `writes` des outils de famille = `[save_to résolu en chemin .rfa]` (dossier + `name.rfa` si `save_to` est un dossier) ; `edit_family` avec `path` et sans `save_to` → rien n'est écrit.

### Python — serveur

```python
# lint.py
RULES: ...  # E011 : r"\.(Save|SynchronizeWithCentral|SaveCloudModel)\s*\(" ; W006 : r"\.(SaveAs|Close)\s*\("

# mode.py
def overwrites(changes_run: dict) -> list[str]           # files[].existed + family_replaced du reçu
class ModeState:
    _overwrites: dict[str, list[str]]                     # empreinte → ce qui serait écrasé
    def after(...)  # enregistre aussi _overwrites[fp]
    async def before(...)  # accord si needs_agreement(...) ou _overwrites.get(fp)
def needs_agreement(op, args) -> bool                     # + document.save avec overwrite=True
```

## Pile d'appels

`create_family` en Heimdall, essai à blanc puis conservation :

1. Client MCP → `server.create_family(...)` (outil typé) → `typed.call` : validation `ARGS`, `writes` dérivé de `save_to`, lint du `body`.
2. `ModeState.before("tool", args, expected_document)` : en conservation, exige l'empreinte d'un essai à blanc ; si `_overwrites[fp]` → `_agreement` (formulaire ou `CONFIRM_IN_CHAT`).
3. `client.request("tool", {name, inputs, dry_run, writes, expected_document})` → canal signé → `RequestRouter` → `TypedToolOp.Execute("create_family")`.
4. `RunQueryOp.RunFixedModify(request, …, extras{rift_dry_run, rift_family})` → `RunModify` → `TargetResolver.Pick` (via `RevitRunHost`) → `WritePolicy.Decide` → `engine.Compile(create_family.py, Shipped, Modify)` → `host.CreateWriteGuard(RunArgs.Writes(request), dryRun)` → `guard.Arm(title)`.
5. `engine.Run` : `create_family.py` → `rift_family.new_family` → `app.NewFamilyDocument` → `DocumentCreated` → `OwnedDocuments.Note` → `family_tx` → `exec(body)` (compilé par le moteur avec `RunPurpose.Modify` et la confiance de l'assistant) → `flex` → `save_as` (`rift_dry_run` → `Files` seulement ; sinon `SaveAs` → `OnSavingAs` → `DecideSaveAs = Allowed`) → `load` (`fdoc.LoadFamily(project, options)` sous le groupe de la cible) → `place` éventuel → `result`.
6. `finally` : `SafeChanges`, `SafeElsewhere` → `guard.Disarm(leftovers, keep)` : `NoteFromDiff`, refermer chaque document possédé, puis assimiler (conservation) ou annuler (essai) le groupe de la cible, annuler les groupes des autres documents.
7. `RunModify` : décision, `result.changes`, `result.documents`, `result.files`, historique, journal.
8. Retour serveur → `ModeState.after` : empreinte de l'essai à blanc + `_overwrites[fp]`.

`edit_family` : même pile, `open_family` à l'étape 5. `set_type_layers` : pile actuelle d'un outil d'écriture, sans document possédé. `run_modify` d'un script de l'assistant qui appelle `rift_family` : étapes 4 à 7 avec `writes` fourni par l'assistant.

## Plan de tests

Chaque assertion est écrite avant son test ; aucune ne passe sur le code actuel.

### Add-in (`dotnet test addin/tests/Rift.Tests`)

| # | Assertion | Test | Pourquoi elle échoue aujourd'hui |
|---|---|---|---|
| A1 | `WritePermits.Parse` refuse un chemin relatif, une extension hors `.rfa/.rvt/.rte`, plus de 20 chemins ; `Allows` compare sans casse après normalisation (`C:\a\..\b\x.rfa` = `c:\B\X.RFA`). | `WritePermitsTests` | La classe n'existe pas. |
| A2 | `OwnedDocuments.DecideSaveAs` : document possédé + chemin permis + pas d'essai → `Allowed` ; même chose en essai → `DryRun` et `Files` contient `{path, existed, written: false}` ; chemin non permis → `NotPermitted` ; document non noté → `NotOwned`. | `OwnedDocumentsTests` | La classe n'existe pas. |
| A3 | `NoteFromDiff` note un document apparu sans événement ; `StillOpen` ne contient plus un document `Closed`. | `OwnedDocumentsTests` | Idem. |
| A4 | `TargetResolver.Pick` : sans attente → le document affiché ; titre d'un document ouvert non affiché → lui ; deux correspondances → `BAD_REQUEST` « several open documents match » ; aucune → `EXPECTED_DOCUMENT_MISMATCH`. | `TargetResolverTests` | La classe n'existe pas ; la cible est toujours le document affiché. |
| A5 | Un run modify gardé dont le faux garde rapporte un document possédé **refermé** est conservé (`kept: true`, pas de `reason`), et la réponse porte `documents` et `files`. | `RunModifyOpTests` | `DocumentsOpened` non vide condamne le run (`ReasonDocumentOpened`). |
| A6 | Un document possédé **resté ouvert** (`OwnedLeftOpen`) condamne le run avec `reason: owned_document_left_open`. | `RunModifyOpTests` | La raison n'existe pas. |
| A7 | `RunModify` transmet `args.writes` au garde (`CreateWriteGuard` reçoit les chemins) et le drapeau d'essai. | `RunModifyOpTests` | `CreateWriteGuard()` ne prend aucun argument. |
| A8 | En Heimdall, un script de l'assistant qui appelle `app.NewFamilyDocument(p)` compile en `Modify` et donne `PolicyError` en `Query` ; `doc.EditFamily(f)` donne `PolicyError` en `Query` ; `OpenAndActivateDocument` et `PostCommand` restent refusés en `Modify`. | `ScriptPolicyTests` (Python et C#) | Les membres de création sont refusés partout ; `EditFamily` n'est refusé nulle part. |
| A9 | Le catalogue embarque `list_family_templates` (lecture) et `create_family`, `edit_family`, `set_type_layers` (écriture) ; les trois premiers ont le prélude `_family` ; tous compilent sous IronPython 3.4 ; une erreur à la ligne 3 du script d'outil est rapportée ligne 3. | `TypedToolTests` | Les scripts n'existent pas ; un seul prélude est connu. |
| A10 | `_family.py` : `save_as` en essai à blanc n'appelle pas `SaveAs` et rend `{written: false}` ; un chemin absent de `writes` lève `ValueError` ; `family_tx` transforme une erreur de validation en `ValueError` portant les messages. Exécuté contre des doublures Python des objets Revit dans le moteur IronPython. | `FamilyPreludeTests` | Le prélude n'existe pas. |
| A11 | `document.open` d'un `.rft` est refusé (« use create_family ») ; `document.save` avec `save_as` relatif ou d'extension différente du document est refusé. Validation pure extraite (`DocumentArgs`). | `DocumentArgsTests` | `.rft` est ouvert tel quel ; `save_as` n'existe pas. |

### Serveur (`uv run --directory server --extra dev pytest -q`)

| # | Assertion | Test | Pourquoi elle échoue aujourd'hui |
|---|---|---|---|
| S1 | `fdoc.SaveAs(p)` et `fdoc.Close(False)` donnent l'avertissement W006, pas d'erreur ; `doc.Save()` donne toujours E011. | `test_lint.py` | E011 couvre `SaveAs` et `Close`. |
| S2 | Heimdall : un essai à blanc dont le reçu contient `files: [{existed: true}]` rend la conservation correspondante soumise à accord (`CONFIRM_IN_CHAT`, puis passage après `confirm_change`) ; sans `existed`, conservation directe. | `test_mode.py` | L'accord ne dépend que d'une liste fixe d'outils. |
| S3 | `save_document` avec `overwrite: true` demande l'accord en Heimdall, pas en Loki. | `test_mode.py` | `document.save` ne demande jamais rien. |
| S4 | `create_family` avec `save_to` = dossier envoie `writes: [<dossier>\<name>.rfa]` ; avec `save_to` relatif → `BAD_REQUEST` avant l'envoi. | `test_typed.py` | L'outil n'existe pas. |
| S5 | `run_modify(writes=[…])` transmet `writes` et deux listes différentes donnent deux empreintes différentes. | `test_run_modify.py` | L'argument n'existe pas. |
| S6 | Le registre, `ARGS` et les scripts embarqués nomment les mêmes outils ; `rift-mcp tools --check`, `schemas --check`, `permissions --check` passent ; les écritures sont `never_auto`. | `test_registry.py`, `test_typed.py` | Les outils n'existent pas. |

### Dans Revit (acceptation, `rift-mcp selftest` + scénarios des critères)

| # | Assertion | Où |
|---|---|---|
| R1 | `NewFamilyDocument` lève `DocumentCreated` pendant un run ; `fdoc.LoadFamily(projet)` réussit pendant que le groupe `Agent:` est ouvert sur le projet ; `SaveAs` du document de famille réussit dans la même situation ; `Close(false)` au désarmement ne laisse aucun document. | Nouveau contrôle `family_lifecycle` du selftest (document de projet neuf, jamais un document de l'utilisateur) |
| R2 | Essai à blanc de `create_family` : aucun fichier dans le dossier, liste des documents ouverts identique, pile d'annulation identique. | Contrôle `family_dry_run` |
| R3 | Conservation : une seule entrée « Agent: create_family … » dans la pile d'annulation ; « Annuler » retire la famille. | Contrôle `family_keep_undo` |
| R4 | Critères 1 à 6 de la porte 1, joués sur un document que l'utilisateur désigne. | Tranches finales |

## Décisions les moins sûres

1. **Les étiquettes (labels) dans les familles d'annotation.** Je ne connais pas d'appel de l'API qui crée un label lié à un paramètre dans une étiquette ou un cartouche. Si l'API ne le permet pas, `label()` copiera un label d'une famille existante du même type (copie entre documents) puis changera son paramètre, ce qui n'est peut-être pas permis non plus. **Vérification** : premier contrôle de la tranche « annotation » ; si ni l'un ni l'autre ne marche, **retour arrière en porte 1** : le critère 2 deviendrait « partir d'une étiquette ou d'un cartouche existant et le modifier ».
2. **Charger dans le projet sous un groupe de transactions ouvert** (`fdoc.LoadFamily(projet)` et `SaveAs` du document de famille pendant le groupe `Agent:`). C'est le cœur du « un seul Annuler ». **Vérification** : R1, dans la balle traçante. **Repli** : deux temps — la famille est construite et enregistrée hors groupe (dans un dossier temporaire en essai à blanc, supprimé à la fin), puis chargée sous groupe ; le reçu dit alors qu'un fichier temporaire a existé.
3. **Le corps en script plutôt qu'une description JSON.** Plus puissant, mais l'assistant écrit du code à chaque famille et l'essai à blanc ne lit pas une intention. **Vérification** : critère 1 (trois meubles) ; si les scripts sont longs ou fragiles, ajouter en tranche suivante une description JSON pour les boîtes paramétriques, traduite vers les mêmes aides.
4. **`SaveAs` brut d'un script de l'assistant pendant un essai à blanc.** Le garde l'annule, donc le script échoue au lieu de continuer. Les outils typés et `rift_family.save_as` ne l'appellent jamais en essai ; un script brut doit passer par `rift_family.save_as`. **Vérification** : le message d'erreur le dit ; à revoir si l'usage montre des échecs répétés.
5. **Repérage des documents possédés.** Si `DocumentCreated` / `DocumentOpened` ne sont pas levés pour `NewFamilyDocument` / `EditFamily` pendant un run, `NoteFromDiff` (documents avant `Arm` / après le script) prend le relais. **Vérification** : R1.
6. **Cible non affichée.** Les outils qui travaillent dans la vue (`select_elements`, `show_element`, `activate_view`, ceux qui lisent `ActiveView`) refuseront une cible non affichée ; `uidoc` vaut `None` dans le script. Risque de scripts existants qui supposent `uidoc`. **Vérification** : passage des tests existants + un test par outil concerné.
7. **Le préprocesseur livré dans `family_tx`** supprime les avertissements et transforme les erreurs en `ValueError`. Il cache peut-être des avertissements utiles au modeleur (contraintes non respectées) ; `flex()` les remonte quand même type par type. **Vérification** : critère 1 (zéro avertissement à la flexion).
