# Conception : M6 — RIFT dans AutoCAD

Rédigée le 2026-10-29 après approbation de la porte 2. Signatures, pile d'appels, tests et incertitudes ; pas de corps de méthode.

**N** = nouveau, **M** = modifié, **D** = déplacé sans changement de comportement. Tout ce qui est sous `Rift.Core` et `Rift.Scripting` se teste sans Revit ni AutoCAD.

## Fichiers

### `addin/src/Rift.Scripting`

| Fichier | Rôle |
|---|---|
| `HostProfile.cs` N | ce qui distingue un logiciel hôte pour les scripts : noms refusés, espaces de noms C#, types refusés, types de transaction suivis, appels bloqués, code d'occupation, nom affiché |
| `ScriptPolicy.cs` M | `DeferredMembers` et `RevitEvents` restent (publics, mêmes valeurs) ; `Default` et `WithEvents` deviennent des raccourcis vers `HostProfile.Revit` ; `Reason(name, refused)` garde sa phrase pour Revit, `Reason(name, refused, profile)` nomme l'hôte |
| `Runs/BlockedCalls.cs` M | `Classify(error)` / `ClassifyText(text)` inchangés pour Revit ; surcharge `ClassifyText(text, profile)` avec l'expression de l'hôte |
| `Runs/RunQueryOp.cs` M | reçoit le `HostProfile` ; les deux phrases « in Revit » prennent `profile.DisplayName` (texte Revit identique) |
| `CSharp/CSharpEngine.cs` M | `CSharpHostShape.AutoCad(references)` ; le moteur reçoit le profil |
| `CSharp/CSharpPolicy.cs` M | `AllowedNamespaces` / `DeniedTypes` restent les valeurs Revit ; `CheckSymbols(body, model, offset, profile)` lit celles du profil |
| `CSharp/CheckpointRewriter.cs` M | types de transaction suivis lus dans le profil |
| `Python/IronPythonEngine.cs` M | aucun changement de signature : il reçoit déjà `refusedMembers` ; l'hôte AutoCAD passe `HostProfile.AutoCad.Refused` |
| `Tools/TypedToolCatalog.cs` M | `Load(assembly)` = Revit, **exclut** le sous-dossier `AutoCad` ; `Load(assembly, HostProfile)` ; `PreludeLines` devient une propriété d'instance (deux catalogues peuvent coexister dans les tests) |
| `Tools/AutoCad/_common.py` N | prélude des outils AutoCAD : transaction courante `tx`, `db`, `doc`, `layer_table()`, `block_table()`, `by_handle(h)`, `entity_summary(e)` |
| `Tools/AutoCad/acad_*.py` N | 19 outils typés (liste plus bas), même en-tête `# rift-tool: read | write | write deletes` |

### `addin/src/Rift.Core`

| Fichier | Rôle |
|---|---|
| `Discovery/DiscoveryFile.cs` M | constructeur `(instancesDir, log, prefix = "revit")` ; `FileName(pid)` et `KeyFileName(pid)` deviennent des membres d'instance (les statiques restent pour Revit) ; `PurgeDeadPids` ne touche que son préfixe |
| `Discovery/InstanceInfo.cs` M | champs additifs `host` (`revit` par défaut) et `host_version` |
| `Protocol/ErrorCodes.cs` M | `AcadBusy = "ACAD_BUSY"`, `WrongHost = "WRONG_HOST"` (le second n'est produit que par le serveur, il est déclaré pour la table partagée) |
| `Protocol/RequestRouter.cs` M | paramètre facultatif `busyCode` (défaut `REVIT_BUSY`) ; le reste inchangé |
| `Control/ModalProbe.cs` D | la partie Win32 de `Rift.Revit/Dispatch/BusyProbe.cs` (fenêtre principale désactivée, titre de la boîte modale), sans changement ; `BusyProbe` Revit l'appelle |
| `Policy/Coexistence.cs` M | `Detect(names, patterns)` inchangé ; `DefaultAgentPatternsFor(host)` (liste AutoCAD vide) |

### `addin/src/Rift.AutoCAD` (N, références `AutoCAD.NET` 25.1 seules)

| Fichier | Rôle |
|---|---|
| `Rift.AutoCAD.csproj` | `net8.0-windows`, `Private=false` sur `acdbmgd`, `acmgd`, `accoremgd` ; références `Rift.Core`, `Rift.Scripting` ; `BannedApiAnalyzers` |
| `AcadHost.cs` | assemblage, symétrique de `Rift.Revit/Host.cs` sans ruban ni carte ; `StatusText()` |
| `Dispatch/AcadDispatcher.cs` | `IJobRunner` : file, exécution en contexte de commande depuis `Application.Idle`, sonde d'occupation |
| `Ops/AcadRunHost.cs` | `IRunHost` |
| `Ops/AcadContextOp.cs` | `op: context` (version, build, documents ouverts, document actif, présentation active, sélection, unités, mode déclaré, politique) |
| `Ops/AcadDocumentOp.cs` | `document.open`, `document.save`, `document.close` (outils `acad_open_drawing`, `acad_save_drawing`, `acad_close_drawing`) |
| `Ops/AcadPlotOp.cs` | `acad.export_pdf` : un PDF par présentation, hors garde |
| `Guard/AcadReadGuard.cs` | `IRunGuard` |
| `Guard/AcadWriteGuard.cs` | `IWriteGuard` |
| `Guard/ObjectWatch.cs` | abonnement interne à `ObjectAppended / ObjectModified / ObjectErased` d'une base, collecte des handles par calque et par classe |
| `Serialization/AcadJson.cs` | `ForeignConverter` |
| `StatusCommand.cs` | commande `RIFTSTATUS` (texte sur la ligne de commande) |

### `addin/src/Rift.AutoCAD.Bootstrap` (N)

| Fichier | Rôle |
|---|---|
| `App.cs` | `IExtensionApplication` : `Initialize` crée le contexte isolé et appelle `AcadHost.Start` par réflexion ; `Terminate` appelle `Stop` |
| `RiftLoadContext.cs` | copie conforme de celle de `Rift.Addin` (code d'amorce, aucune dépendance) |
| `bundle/PackageContents.xml` | `SeriesMin="R25.1" SeriesMax="R25.1"`, `LoadOnAutoCADStartup="True"`, `Platform="AutoCAD*"` |

### `addin/` et tests

| Fichier | Rôle |
|---|---|
| `Directory.Build.props` M | configurations `Debug A26;Release A26` → `net8.0-windows`, `AcadVersion=2026` ; les configurations Revit ne changent pas |
| `rift.sln` M | les deux nouveaux projets, construits seulement en `A26` |
| `tests/Rift.Tests/HostProfileTests.cs` N, `DiscoveryFileTests.cs` M, `TypedToolTests.cs` M, `RequestRouterTests.cs` M, `ArchitectureTests.cs` M, `ScriptPolicyTests.cs` M, `CSharpEngineTests.cs` M | voir le plan de tests |
| `tests/Rift.PipeHost/Program.cs` M | option `--host autocad` : faux hôte qui écrit `acad-<pid>.json` et répond `host: "autocad"` |

### `server/src/rift_mcp`

| Fichier | Rôle |
|---|---|
| `discovery.py` M | `Instance.host`, `Instance.host_version` ; `list_instances` lit `revit-*.json` et `acad-*.json` ; `resolve_target(...)` remplace l'usage direct de `choose_target` (qui reste pour compatibilité) |
| `registry.py` M | `ToolSpec.hosts: tuple[Host, ...] = ("revit",)` ; outils communs `("revit", "autocad")` ; 19 `acad_*` en `("autocad",)` |
| `server.py` M | un client par instance (dictionnaire par pid) ; chaque appel d'outil résout sa cible par `resolve_target` |
| `client.py` M | `RevitClient` garde son nom ; alias `RiftClient` ; le préfixe de log suit `instance.host` |
| `errors.py` M | `WRONG_HOST` |
| `tools/typed.py` M | les `acad_*` passent par le même chemin que les outils typés Revit |
| `selftest.py` M | `selftest --host autocad` (vérifications de la recette A1 à A6 sur un dessin à marqueur) |
| `install.py`, `cli.py` (`doctor`) M | `doctor` liste chaque logiciel séparément |

### Hors code

`setup.ps1` M (étape AutoCAD), `docs/DECISIONS.md` (ADR-038, ADR-039), `docs/PROTOCOL.md` (2.1), `SECURITY.md` (limite de la garde AutoCAD), `README.md`, `agents/install.md`, `agents/first-session.md`, `CHANGELOG.md`.

## Types et signatures

### `Rift.Scripting/HostProfile.cs`

```csharp
public sealed record HostProfile(
    string Name,                                   // "revit" | "autocad" — valeur de InstanceInfo.host
    string DisplayName,                            // "Revit" | "AutoCAD" — dans les phrases d'erreur
    IReadOnlySet<string> Refused,                  // membres différés + événements de l'hôte
    IReadOnlySet<string> Events,                   // sous-ensemble « événements » de Refused (pour la phrase)
    IReadOnlySet<string> CSharpNamespaces,         // espaces de noms permis aux scripts C#
    IReadOnlySet<string> CSharpDeniedTypes,
    IReadOnlyList<string> TrackedTransactionTypes, // CheckpointRewriter
    Regex BlockedCall,                             // groupe nommé "op"
    IReadOnlyDictionary<string, string> BlockedOps,// op de l'expression → save | save_as | close | sync | export | plot | command
    string BusyCode)                               // REVIT_BUSY | ACAD_BUSY
{
    public static HostProfile Revit { get; }       // construit à partir des constantes actuelles, sans les recopier
    public static HostProfile AutoCad { get; }
    public HostProfile WithEvents(IEnumerable<string> extraEvents);   // événements trouvés par réflexion sur l'API chargée
}
```

`HostProfile.AutoCad.Refused` (premier jet, complété par réflexion sur `acdbmgd`/`acmgd` au démarrage) :
- différés : `SendStringToExecute`, `SendCommand`, `PostCommand`, `Command`, `CommandAsync`, `ExecuteInApplicationContext`, `ExecuteInCommandContextAsync`, `AddOverrule`, `Overrule`, `AddObjectOverrule`, `Register`, `ShowModalDialog`, `ShowModelessDialog`, `ShowModelessWindow`, `ShowAlertDialog` ;
- documents : `Open`, `Add`, `AddDocument`, `CloseAll`, `CloseAndSave`, `CloseAndDiscard`, `ReadDwgFile`, `Save`, `SaveAs`, `Wblock`, `DxfOut`, `DxfIn` ;
- traçage : `PlotFactory`, `PlotEngine`, `BeginPlot`, `BeginDocument`, `BeginPage` ;
- événements : tous les événements de `Application`, `DocumentCollection`, `Document`, `Database`, `Editor` trouvés par réflexion (`Idle`, `ObjectModified`, `CommandWillStart`, …).

`HostProfile.AutoCad.CSharpNamespaces` : `System`, collections, LINQ, texte, `Autodesk.AutoCAD.DatabaseServices`, `.Geometry`, `.Colors`, `.ApplicationServices` (types seulement — les membres refusés le restent), `.EditorInput` (lecture de la sélection). `Autodesk.Revit.*` n'y est pas.

### `Rift.Scripting/CSharp/CSharpEngine.cs`

```csharp
public static CSharpHostShape AutoCad(IReadOnlyList<string> references);
// usings : System, System.Collections.Generic, System.Linq, System.Text,
//          Autodesk.AutoCAD.DatabaseServices, Autodesk.AutoCAD.Geometry
// paramètres : "Document doc, Database db, Transaction tx, Editor ed"
```

Le script C# AutoCAD a `doc, db, tx, ed, inputs, print, report_progress` en portée (Python : `doc`, `db`, `tx`, `ed`, `DbS`, `Geo`, `Acad`, `System`, `h`). `tx` est la transaction de la garde : le script **n'en ouvre pas** (en ouvrir une imbriquée reste permis ; elle est sous celle de la garde).

### `Rift.Core`

```csharp
public sealed class DiscoveryFile
{
    public DiscoveryFile(string instancesDir, FileLog log, string prefix = "revit");
    public string Prefix { get; }
    public string FileNameFor(int pid);      // "<prefix>-<pid>.json"
    public string KeyFileNameFor(int pid);   // "<prefix>-<pid>.key"
    public static string FileName(int pid);  // inchangé : "revit-<pid>.json"
    public static string KeyFileName(int pid);
    // Write, Delete, PurgeDeadPids : signatures inchangées, limitées au préfixe
}

public sealed record InstanceInfo(/* champs actuels inchangés */)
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
    public string StatusText();               // RIFT <version> · protocole 2.1 · client <nom> depuis <heure> · mode <heimdall|loki|—>
}

internal sealed class AcadDispatcher : IJobRunner
{
    public AcadDispatcher(int generation, FileLog log, Func<string?> modalProbe);
    public void Start();                       // abonne Application.Idle
    public void Stop();
    public void Enqueue(Job job);              // file ; la tâche part au prochain Idle
    public string? BusyReason();               // "command LINE in progress" | titre de la boîte modale | null
    // Idle : si une tâche attend et qu'aucune commande n'est en cours,
    //        DocumentManager.ExecuteInCommandContextAsync(_ => RunJob(job), null)
}

internal sealed class AcadRunHost : IRunHost
{
    public AcadRunHost(Document active, Func<RiftConfig> config, FileLog log);
    public RunTarget Target { get; }          // UiApp = DocumentManager, App = Application, UiDoc = Document, Doc = Database
    public IReadOnlyDictionary<string, object?> Extras { get; }   // DbS, Geo, Acad, System, h, ed
    public ForeignConverter? Converter { get; }                     // AcadJson.TryConvert
    public IRunGuard CreateGuard();
    public IWriteGuard CreateWriteGuard();
    public IAskDialog? Ask => null;            // rien n'est demandé dans AutoCAD (ADR-037)
}

internal sealed class AcadReadGuard : IRunGuard
{
    public AcadReadGuard(DocumentCollection docs, Document active, FileLog log);
    public void Arm();                         // transaction de haut niveau sur la base active ; ObjectWatch sur chaque base ouverte
    public GuardReport Disarm(IReadOnlyList<object> leftovers);   // désabonne, Abort de tout, ne lève jamais
    public Transaction Transaction { get; }    // exposée au script sous le nom tx
}

internal sealed class AcadWriteGuard : IWriteGuard
{
    public AcadWriteGuard(DocumentCollection docs, Document target, FileLog log);
    public void Arm(string title);
    public ChangeReceipt Changes { get; }      // ByCategory = par calque ; Samples = (handle, classe, calque)
    public bool FailureRolledBack { get; }
    public IReadOnlyList<string> Dialogs { get; }   // toujours vide
    public IReadOnlyList<OtherDocumentWrite> OtherDocuments { get; }
    public GuardReport Disarm(IReadOnlyList<object> leftovers, bool keep);   // Commit si keep et rien d'ouvert, sinon Abort
}

internal sealed class ObjectWatch : IDisposable
{
    public ObjectWatch(Database db);
    public IReadOnlyCollection<(string Handle, string Class, string Layer, ChangeKind Kind)> Seen { get; }
}

internal static class AcadJson
{
    public static bool TryConvert(object value, out object? json);
    // ObjectId → "handle:2A3F" ; Handle → "2A3F" ; Point3d/Vector3d → [x,y,z] ; Point2d → [x,y] ;
    // Extents3d → {min, max} ; Color → {method, index | rgb} ; UnitsValue → nom ; Matrix3d → 16 nombres
}
```

### Outils AutoCAD (`Tools/AutoCad/acad_*.py`)

| Outil | Type | Entrées | Sortie |
|---|---|---|---|
| `acad_describe_drawing` | read | — | `units`, `layers[{name, objects}]`, `blocks[{name, inserts, attributes}]`, `xrefs[{name, path, status, nested}]`, `layouts[{name, tab_order, titleblocks}]`, `counts` (critère 1, une demande) |
| `acad_list_layers` | read | `name_like?` | nom, couleur, type de ligne, épaisseur, gelé, verrouillé, éteint, traçable, objets |
| `acad_list_blocks` | read | `name_like?`, `include_anonymous=false` | définitions, attributs (étiquette, invite, constante), insertions par espace |
| `acad_list_xrefs` | read | — | nom, chemin enregistré, chemin trouvé, état, superposée/attachée, imbrication |
| `acad_list_layouts` | read | — | présentations, format, échelle de tracé, cartouches = références de bloc à attributs de l'espace papier, avec valeurs |
| `acad_find_entities` | read | `layer?`, `class?`, `space = model\|paper\|all`, `within?`, `limit=500` | handle, classe, calque, emprise |
| `acad_map_layers` | write | `mapping[{from, to}]`, `create_missing=true`, `properties?` | renomme si `to` n'existe pas, sinon **déplace** les objets de `from` vers `to` ; le calque `from` vidé **reste** (le retirer = `acad_purge`, confirmé) |
| `acad_set_layer_properties` | write | `items[{layer, color?, linetype?, lineweight?, frozen?, locked?, off?, plottable?}]` | — |
| `acad_move_to_layer` | write | `handles[]` ou `filter`, `layer` | — |
| `acad_set_block_attributes` | write | `items[{layout? \| handle?, block?, tag, value}]` | une valeur par attribut ; une étiquette absente → erreur de l'élément, pas de tout le lot |
| `acad_add_text` | write | `space`, `layout?`, `point`, `text`, `height`, `layer?`, `style?` | handle |
| `acad_add_line` | write | `space`, `layout?`, `start`, `end`, `layer?` | handle |
| `acad_insert_block` | write | `space`, `layout?`, `block`, `point`, `scale=1`, `rotation=0`, `layer?`, `attributes?` | handle |
| `acad_set_units` | write | `insunits`, `measurement?` | — |
| `acad_erase_entities` | write deletes | `handles[]` | confirmé dans le chat en Heimdall |
| `acad_purge` | write deletes | `kinds[layers, blocks, linetypes, text_styles, dim_styles]`, `names?` | confirmé dans le chat en Heimdall ; essai à blanc = liste de ce qui partirait |
| `acad_open_drawing` | op | `path`, `read_only=false` | `document.open` |
| `acad_save_drawing` | op | `expected_document`, `save_as?` | `document.save` |
| `acad_close_drawing` | op | `expected_document`, `save=false` | `document.close`, confirmé dans le chat en Heimdall |
| `acad_export_pdf` | op | `layouts[] \| "all"`, `folder` | un PDF par présentation, chemins écrits |

(20 lignes : `acad_export_pdf` est servi par `AcadPlotOp`, les trois `*_drawing` par `AcadDocumentOp` ; les 16 autres sont des scripts du catalogue.)

### Serveur

```python
Host = Literal["revit", "autocad"]

@dataclass(frozen=True, slots=True)
class Instance:
    # champs actuels inchangés
    host: Host = "revit"
    host_version: str | None = None

def resolve_target(
    instances: list[Instance], *, hosts: tuple[Host, ...], pid: int | None = None, pinned: int | None = None
) -> Instance:
    """pid donné : il doit être dans `hosts`, sinon WRONG_HOST (rien n'est envoyé).
    Cible épinglée d'un hôte de `hosts` : elle.
    Sinon les instances de `hosts` : une seule → elle ; aucune → NO_TARGET (phrase nommant l'hôte) ;
    plusieurs → AMBIGUOUS_TARGET avec la liste {pid, host, document}."""

@dataclass(frozen=True)
class ToolSpec:
    # champs actuels inchangés
    hosts: tuple[Host, ...] = ("revit",)
```

## Pile d'appels

**Lecture : `acad_describe_drawing`**

```
assistant → server.py tool acad_describe_drawing
  → resolve_target(instances, hosts=("autocad",), pinned=…)          # WRONG_HOST / NO_TARGET / AMBIGUOUS_TARGET ici
  → clients[pid].call("tool", {name, inputs})                         # bail, signature, tube rift-acad-<pid>
AutoCAD, fil du tube :
  PipeListener → RequestAuthenticator → RequestRouter → ToolOp → TypedToolOp (catalogue AutoCAD)
  → JobTable.Add → AcadDispatcher.Enqueue
AutoCAD, fil principal :
  Application.Idle → ExecuteInCommandContextAsync → AcadDispatcher.RunJob
  → RunQueryOp.Execute(mode: query, host = AcadRunHost, profile = AutoCad)
    → PythonPolicy (profil AutoCad) → compile
    → AcadReadGuard.Arm  (transaction tx, ObjectWatch)
    → IronPythonEngine.Run(_common.py + acad_describe_drawing.py)
    → AcadReadGuard.Disarm → Abort ; ObjectWatch vide → outcome ok
    → RunJournal.Write → résultat
  ← réponse signée {target: {pid, host: "autocad", document: {title, path}}}
```

**Modification en Heimdall : `acad_map_layers`**

```
server : mode heimdall, dry_run absent → true
  → resolve_target → call tool {name, inputs, dry_run: true, expected_document}
AutoCAD : … → RunQueryOp.RunModify
    → expected_document == document actif ? sinon DOCUMENT_CHANGED
    → AcadWriteGuard.Arm("acad_map_layers")
    → script
    → Changes (ObjectWatch de la base cible) ; OtherDocuments (ObjectWatch des autres)
    → Disarm(keep: false) → Abort                 # essai à blanc
  ← reçu {added, modified, deleted, by_category: par calque, samples}
server : l'assistant relit, rappelle dry_run: false (mêmes arguments, sinon DRY_RUN_FIRST comme Revit)
AutoCAD : même chemin → Disarm(keep: true) → Commit dans la commande en cours → une entrée d'annulation
```

**Suppression en Heimdall : `acad_purge`** — même chemin ; à `dry_run: false` le serveur répond `CONFIRM_IN_CHAT` avec un jeton (mécanisme existant de `TypedTool.Deletes`) ; `confirm_change` seulement sur un oui de l'utilisateur.

**Export : `acad_export_pdf`** — `op: tool acad.export_pdf` → `AcadPlotOp` sur le fil principal, **hors garde** et hors transaction, `PlotEngine` en arrière-plan désactivé (`BACKGROUNDPLOT` mis à 0 le temps de l'export puis remis), chemins contrôlés par `ExportPaths` ; réponse = liste des fichiers écrits.

**Occupation** — `RequestRouter` attend `startTimeout` (30 s) que la tâche démarre ; sinon `ACAD_BUSY` + `AcadDispatcher.BusyReason()`.

## Plan de tests

Assertions écrites **avant** les tests. Chacune échoue sur le code actuel.

### C# (`Rift.Tests`, sans AutoCAD)

1. `HostProfileTests.Revit_profile_is_the_current_policy` : `HostProfile.Revit.Refused` **égale** `ScriptPolicy.Default` ; `CSharpNamespaces` égale `CSharpPolicy.AllowedNamespaces` ; `BusyCode == "REVIT_BUSY"` ; les traces Revit des tests actuels de `BlockedCalls` donnent les mêmes valeurs par le profil.
2. `HostProfileTests.AutoCad_refuses_deferred_and_document_calls` : pour chaque nom de `SendStringToExecute, ExecuteInCommandContextAsync, ReadDwgFile, SaveAs, CloseAndSave, PlotFactory, Idle, ObjectModified`, `ScriptPolicy.Reason(n, AutoCad.Refused, AutoCad)` n'est pas nul et contient « AutoCAD » ou « documents ».
3. `ScriptPolicyTests.Python_script_naming_SendStringToExecute_is_refused_in_AutoCad` : `PolicyError` avant exécution, ligne exacte.
4. `CSharpEngineTests.AutoCad_shape_refuses_Revit_namespace` : un script C# qui cite `Autodesk.Revit.DB.Wall` est refusé avec le profil AutoCAD ; un script qui cite `Autodesk.AutoCAD.DatabaseServices.LayerTableRecord` passe la politique (compilation contre des faux types de même nom dans l'assemblage de test).
5. `BlockedCallsTests.AutoCad_trace_SaveAs` : `ClassifyText("at Autodesk.AutoCAD.DatabaseServices.Database.SaveAs(String fileName, DwgVersion version)", AutoCad) == "save_as"` ; la même trace avec le profil Revit rend `null`.
6. `DiscoveryFileTests.Prefixes_do_not_touch_each_other` : `acad-<pid>.json` écrit par le préfixe `acad` ; `PurgeDeadPids` du préfixe `acad` laisse un `revit-<pid-mort>.json` en place, et inversement.
7. `DiscoveryFileTests.InstanceInfo_host_fields` : le JSON d'une instance Revit contient `"host":"revit"` **et** toujours `"revit_version"` ; celui d'AutoCAD `"host":"autocad"` et `"host_version":"25.1"`.
8. `TypedToolTests.AutoCad_catalogue` : `Load(asm, AutoCad).Names` = les 16 scripts, tous préfixés `acad_` ; `Load(asm).Names` (Revit) **ne contient aucun** `acad_` et a toujours 66 noms ; `acad_purge` et `acad_erase_entities` ont `Deletes == true`.
9. `RequestRouterTests.Busy_code_comes_from_host` : un faux `IJobRunner` qui ne démarre jamais → `ACAD_BUSY` avec `busyCode: AcadBusy`, `REVIT_BUSY` sans paramètre.
10. `ArchitectureTests` : `Rift.Core` et `Rift.Scripting` ne référencent ni `RevitAPI` ni `acdbmgd` ; `Rift.AutoCAD` ne référence pas `RevitAPI` ; `Rift.Revit` ne référence pas `acdbmgd`.

### Python (`server/tests`)

11. `unit/test_discovery.py::test_lists_both_hosts` : un dossier avec `revit-1.json` et `acad-2.json` → deux instances, `host` = `revit` et `autocad` ; un ancien `revit-3.json` sans champ `host` → `host == "revit"`.
12. `unit/test_discovery.py::test_resolve_target` (table) : {1 Revit, 1 AutoCAD} → outil `acad_*` va à AutoCAD, outil Revit à Revit, outil commun sans épingle → `AMBIGUOUS_TARGET` ; épingle AutoCAD + outil Revit → Revit ; `pid` Revit donné à un outil `acad_*` → `WRONG_HOST` et **zéro** trame envoyée (transport factice compté) ; aucun AutoCAD → `NO_TARGET` dont la phrase cite AutoCAD.
13. `unit/test_registry.py::test_autocad_tools` : tout nom `acad_*` a `hosts == ("autocad",)` ; aucun autre outil n'est AutoCAD seul ; `acad_purge`, `acad_erase_entities`, `acad_close_drawing` sont en `ask` dans les règles de permission générées ; `rift-mcp tools --check` passe.
14. `e2e/test_pipehost_autocad.py` : `Rift.PipeHost --host autocad` → `get_context` rend `host: "autocad"` par le vrai tube signé.

### Recette dans AutoCAD 2026 (sur des copies à marqueur `SANDBOX`, `rift-mcp selftest --host autocad` pour A1-A6)

| # | Vérifie | Assertion |
|---|---|---|
| A1 | une entrée d'annulation | `acad_map_layers` gardé, puis un seul `U` : `acad_list_layers` identique à avant, objet par objet |
| A2 | essai à blanc sans trace | après chaque outil d'écriture à blanc : `DBMOD` reste `0` sur un dessin juste ouvert, `acad_describe_drawing` identique |
| A3 | écriture déguisée | `run_query` qui ajoute une ligne → `WRITE_IN_QUERY`, `DBMOD == 0` |
| A4 | sauvegarde refusée | `run_query` qui appelle `db.SaveAs` → `PolicyError` avant exécution ; date du fichier inchangée |
| A5 | mauvais dessin | deux dessins ouverts ; essai à blanc sur A, l'utilisateur passe sur B, garde → `DOCUMENT_CHANGED`, B intact |
| A6 | occupation | commande `LIGNE` en cours → `ACAD_BUSY` dont la raison cite la commande ; rien n'est exécuté après coup |
| A7 | critère 1 | trois DWG reçus : chiffres de `acad_describe_drawing` = gestionnaire des calques, `COUNT`, gestionnaire des références externes |
| A8 | critère 5 | 10 présentations : 10 cartouches justes, 10 PDF |
| A9 | critère 4 | Revit et AutoCAD ouverts : `list_targets` montre les deux ; chaque outil va au bon logiciel |
| A10 | critère 6 | `rift-mcp selftest` Revit et la recette Revit existante sans écart |
| A11 | critère 2 | nettoyage des trois DWG chronométré à la main puis avec l'assistant |

## Décisions dont je suis le moins sûr

1. **Contexte de commande depuis `Idle`** pour avoir une entrée d'annulation par modification. Si `ExecuteInCommandContextAsync` ne crée pas d'entrée propre, ou crée une entrée au nom illisible, le repli est une commande enregistrée `RIFTRUN` lancée par `SendStringToExecute` depuis `Idle` : l'entrée d'annulation portera alors le nom `RIFTRUN`, pas le titre de la modification (le titre reste dans le journal). → tranche 1.
2. **Variables système et en-tête du dessin hors transaction.** `INSUNITS`, `MEASUREMENT` et les variables système ne sont peut-être pas défaites par l'annulation d'une transaction. Si c'est le cas, `acad_set_units` mémorise et restaure la valeur à l'essai à blanc, et `run_query` ne peut pas garantir `WRITE_IN_QUERY` sur ces valeurs (limite écrite dans `SECURITY.md`). → tranche du nettoyage.
3. **Garde de lecture sur les dessins non actifs.** Ouvrir une transaction sur une base non active exige de verrouiller son document ; si ça gêne l'utilisateur ou échoue, la garde ne couvre que le dessin actif et les autres sont seulement surveillés (`ObjectWatch`), comme le mode `watch` de Revit (ADR-007).
4. **Liste des noms refusés côté AutoCAD** : `Open`, `Add`, `Save` sont des noms courts, refusés partout dans le script — un `list.Add` Python ou un `List<T>.Add` C# est-il touché ? Dans Revit, la politique résout le symbole (C#) et le receveur au moment de l'appel (Python, `getattr` gardé) ; il faut vérifier que les deux restent précis sur ces noms banals avant de les mettre dans la liste, sinon les qualifier (`DocumentCollection.Add`).
5. **Traçage PDF sans garde.** Le traçage peut modifier des propriétés de présentation (`PlotSettings`) si on lui en donne d'autres ; on n'en donne aucune (tracé avec la mise en page enregistrée). Une présentation sans mise en page valide est sautée et signalée.
6. **Comptage par calque** (critère 1) : espace objet + espaces papier, sans le contenu des blocs. Si `COUNT` ou le gestionnaire comptent autrement, on aligne la convention sur eux et on l'écrit dans la description de l'outil.
