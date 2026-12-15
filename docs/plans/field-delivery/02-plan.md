# Livraison terrain — plan d'exécution

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** livrer un `NORN-Setup.exe` qui installe toute la suite NORN (six add-ins, polices, serveur RIFT, skills
Claude, dossier de terrain) avec un RIFT audité et recetté dans Revit 2026.

**Architecture:** trois lots. Lot 1 dans RIFT (audit, recette, corrections, fichier de démarrage `agents/connect.md`).
Lot 2 dans NORN_Core, NORN_Edda, NORN_Texture (paquet de bundle sans installation). Lot 3 dans NORN_Forge
(`05_Source/scripts/build-installer.ps1`, `05_Source/installer/src/*.cs`) et dans les skills du vault.

**Tech Stack:** C# (.NET 8 add-ins, C# 5 / .NET Framework 4.8 pour l'installeur, compilé par `csc.exe`),
PowerShell 7, Python 3.13 (serveur RIFT, uv), IronPython 3.4 (scripts d'outils), xUnit, pytest.

**Spec:** `docs/plans/field-delivery/00-design.md` (validée le 2026-12-11).

## Global Constraints

- Revit 2026 obligatoire ; les builds 2025 restent tels qu'ils sont, 2027 hors périmètre.
- RIFT et NORN_Core sont des dépôts publics : aucun nom d'agence, de client, de pays, de gabarit ni chemin de poste ;
  `tools/check_private_terms.ps1` doit passer. NORN_Forge et le vault sont privés.
- Revit appartient au mainteneur : aucun appel `mcp__rift__*`, aucune commande `rift-mcp` qui parle à Revit, aucune
  installation tant qu'il n'a pas écrit dans le chat qu'il libère Revit. Ne jamais fermer Revit ni un document.
- Ne rien supprimer d'existant sans accord du mainteneur (éléments, fichiers, skills, variables).
- Le poste qui installe n'a besoin de rien d'autre que Windows 10/11, Revit 2026 et Claude : ni .NET, ni uv, ni Python,
  ni PowerShell 7.
- Fin de chaque tâche RIFT : build `Release R26` sans avertissement, `Rift.Tests` vert, `pytest`, `ruff`, listings
  `--check`, ligne `CHANGELOG.md` (section `Unreleased`).
- Le serveur embarqué est pris par `git archive` au commit de l'add-in : tout ce qui part doit être commité.
- Le dossier parent des dépôts contient des crochets : PowerShell avec `-LiteralPath`, jamais de `cd` Bash dedans.
- Commits RIFT : identité locale `Zhenko-J`, fin de message `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Skills déjà présents en jonction** (poste du mainteneur : `~/.claude/skills/norn-trace` est une jonction vers le
   vault) : l'installeur ne doit ni écrire dedans ni le supprimer à la désinstallation. Test : Task 12, cas
   « dossier existant sans marqueur ou point de réanalyse → ignoré ».
2. **`RIFT_SHARE_DIR` déjà posée et valide** (poste du mainteneur, dossier synchronisé) : gardée telle quelle, aucun dossier
   créé. Test : Task 12, cas « variable valide → inchangée ».
3. **Documents redirigés vers un dossier synchronisé** : le dossier de terrain suit `Environment.SpecialFolder.MyDocuments`, pas
   `%USERPROFILE%\Documents`. Test : Task 12, chemin calculé par `MyDocuments`.
4. **Premier lancement de Claude Code sans dossier `~/.claude/skills`** : l'installeur le crée. Test : Task 12.
5. **Revit ouvert pendant l'installation** : refus, code 3, rien de posé (comportement existant à garder avec les
   nouvelles lignes). Test : Task 14, `/silent` en aperçu avec un faux `Revit.exe` absent/présent si l'aperçu le
   permet, sinon vérifié à la main et noté.

---

## Lot 1 — RIFT au top

### Task 1: Commiter la branche de design

**Files:** les 15 modifiés et 7 nouveaux de `git status` (`addin/src/Rift.Ui/**`, `addin/src/Rift.Revit/**`,
`addin/tests/Rift.Tests/{DesignTests,RibbonIconTests,UiTests}.cs`, `addin/Directory.Build.props`, `CHANGELOG.md`,
`docs/DECISIONS.md`, `CLAUDE.md`) ; `docs/plans/field-delivery/00-design.md`, `02-plan.md`.

- [ ] **Step 1:** `dotnet build addin/rift.sln -c "Release R26"` → `0 Warning(s)`, `0 Error(s)`.
- [ ] **Step 2:** `dotnet test addin/tests/Rift.Tests -c "Release R26"` → aucun échec.
- [ ] **Step 3:** `pwsh -File tools/check_private_terms.ps1` → aucun terme. Lire `CLAUDE.md` (nouveau) : il ne doit
  contenir aucun terme privé ; sinon le signaler, ne pas le commiter.
- [ ] **Step 4:** vérifier que `CHANGELOG.md` `Unreleased` décrit l'identité visuelle ; sinon ajouter la ligne.
- [ ] **Step 5:** deux commits sur `design/identite-i` : « UI: design identity I (Noir / Sable) » (code + tests +
  changelog + ADR), « Plans: field delivery design and plan » (docs/plans/field-delivery).
- [ ] **Step 6:** `git push -u origin design/identite-i`, `gh pr create --base main` (corps : résumé + ligne
  `🤖 Generated with [Claude Code](https://claude.com/claude-code)`). Ne pas fusionner (Task 7).

### Task 2: Audit automatique

**Files:** Create `docs/plans/field-delivery/01-audit.md` (sections : Automatique, Relectures, Recette, Constats
— tableau `id | zone | gravité | constat | preuve | état`).

- [ ] **Step 1:** lancer et noter le résultat de chaque commande : `dotnet build addin/rift.sln -c "Release R25"`,
  `uv run --directory server pytest -q`, `uv run --directory server ruff check .`,
  `uv run --directory server ruff format --check .`, `uv run --directory server rift-mcp tools --check`,
  `rift-mcp schemas --check`, `rift-mcp permissions --check`, `uv run --directory server python ../tools/gen_pamphlet.py --check`,
  `dotnet run --project tools/revit_api_years -- --check`.
- [ ] **Step 2:** chaque échec devient un constat `A-n` (gravité bloquant) dans `01-audit.md`.
- [ ] **Step 3:** commit « Field delivery: automatic audit ».

### Task 3: Relectures indépendantes

**Files:** Modify `docs/plans/field-delivery/01-audit.md` (section Relectures, constats `R-n`).

- [ ] **Step 1:** lancer en parallèle, en lecture seule, un relecteur `revit-api-reviewer` par zone, chacun avec la
  consigne « constats gradués bloquant / à corriger / mineur, avec fichier:ligne et preuve ; ne rien modifier ; aucun
  appel Revit » :
  1. socle : canal nommé et secret, `WriteGuard`, modes (`server/src/rift_mcp/mode.py` et côté add-in), politique de
     document, reçus ;
  2. modélisation : `server/src/rift_mcp/m8/modelling.py` et ses scripts `addin/src/Rift.Scripting/Tools/**` ;
  3. édition, annotation, vues et feuilles : `m8/editing_annotation_views.py` et scripts ;
  4. familles : `create_family`, `edit_family`, `rift_family` ;
  5. interface de la branche de design : `addin/src/Rift.Ui/**`, `addin/src/Rift.Revit/Ui/**` (thread UI, fuites de
     ressources, thème qui suit Revit) ;
  6. sécurité du serveur (relecteur `general-purpose`) : garde de script Heimdall, chemins de fichiers, données du
     modèle traitées comme données.
- [ ] **Step 2:** reporter chaque constat dans `01-audit.md`. Écarter un constat seulement avec la preuve qu'il est
  faux (citer le code), noté « écarté ».
- [ ] **Step 3:** commit « Field delivery: review findings ».

### Task 4: Corrections (boucle par constat)

**Files:** selon le constat ; test dans `addin/tests/Rift.Tests/` (C#) ou `server/tests/unit/` (Python).

Pour chaque constat bloquant ou « à corriger », dans l'ordre de gravité :
- [ ] **Step 1:** écrire le test qui reproduit le constat, nommé d'après lui (ex. `test_r3_heimdall_refuses_open`).
- [ ] **Step 2:** le lancer → échec attendu.
- [ ] **Step 3:** corriger au plus court.
- [ ] **Step 4:** test vert, puis la suite complète du langage concerné.
- [ ] **Step 5:** ligne `CHANGELOG.md`, état « corrigé » dans `01-audit.md`, commit « Fix R-n: <résumé> ».
Les mineurs restent « ouvert » dans `01-audit.md`.

### Task 5: Fichier de démarrage pour Claude

**Files:** Create `agents/connect.md` ; Modify `agents/README.md`, `AGENTS.md` (une ligne chacun) ;
Test `server/tests/unit/test_agents_connect.py`.

**Interfaces:** Produces `agents/connect.md`, lu par Task 11 (copié en `rift-connect/SKILL.md` avec un en-tête
`name: rift-connect` / `description:` ajouté au build). Le fichier ne porte donc pas d'en-tête YAML.

- [ ] **Step 1: test qui échoue**

```python
CONNECT = Path(__file__).parents[3] / "agents" / "connect.md"

def test_connect_guide_exists_and_is_short():
    text = CONNECT.read_text(encoding="utf-8")
    assert len(text) < 6000

def test_connect_guide_names_the_steps():
    text = CONNECT.read_text(encoding="utf-8")
    for word in ("get_context", "TARGET_LOST", "Always Load", "Heimdall", "Loki",
                 "choose_mode", "first-session.md", "user's language"):
        assert word in text

def test_connect_guide_codes_are_documented_in_readme():
    text = CONNECT.read_text(encoding="utf-8")
    readme = (CONNECT.parents[1] / "README.md").read_text(encoding="utf-8")
    for code in ("PAUSED", "LEASE_HELD", "REVIT_BUSY", "AGENT_CONFLICT", "MODE_REQUIRED"):
        assert code in text and code in readme
```

- [ ] **Step 2:** `uv run --directory server pytest tests/unit/test_agents_connect.py -q` → FAIL (fichier absent).
- [ ] **Step 3:** écrire `agents/connect.md` en anglais, dans l'ordre de la spec § Lot 1.6 : vérifier que le serveur
  `rift` est là (Claude Code : `/mcp` ; sinon redémarrer Claude, puis relancer NORN-Setup) ; `get_context` ;
  `TARGET_LOST` → ouvrir Revit, *Always Load*, rappeler une fois ; demander Heimdall ou Loki (une ligne chacun,
  jamais choisi par Claude), `choose_mode` ; renvoi à `first-session.md` ; tableau des cinq codes avec la conduite à
  tenir ; « answer in the user's language ». Ajouter une ligne vers lui dans `agents/README.md` et `AGENTS.md`.
- [ ] **Step 4:** test vert ; `check_private_terms.ps1` vert.
- [ ] **Step 5:** commit « Agents: connect guide for a fresh Claude ».

### Task 6: Recette dans Revit — bloquée jusqu'à l'accord du mainteneur

**Files:** Modify `docs/plans/m8-everything/acceptance/{core,reliability,see,know,modelling,editing_annotation_views,settings_schedules_worksharing_documents}.md`,
`docs/plans/m8-everything/00-status.md`, `docs/plans/field-delivery/01-audit.md`, `docs/plans/family-authoring/05-acceptance.md`.

**Liste à jouer : `docs/plans/field-delivery/03-delivery-acceptance.md`** (revue finale I4) : fichiers M8 ci-dessus,
recette des familles (les deux sections ajoutées après ADR-050 et R12/R18/R20), politique de script Heimdall,
`audit_template(_write)`, et chaque doute « à vérifier en recette » de `01-audit.md`, R6 d'abord. Elle fait foi pour
le Step 3.

- [ ] **Step 0:** attendre que le mainteneur écrive qu'il libère Revit et désigne un projet. Lui demander d'en faire
  une copie nommée avec `SANDBOX` et de l'ouvrir (ou la faire par `save_document_as` sur son accord).
- [ ] **Step 1:** `get_context` : document actif = la copie SANDBOX, sinon arrêt. Mode : demandé au mainteneur.
- [ ] **Step 2:** `uv run --directory server rift-mcp selftest --tools` → noter chaque échec en constat `T-n`.
- [ ] **Step 3:** jouer `03-delivery-acceptance.md` dans l'ordre : les points des fichiers de recette listés (pour
  `settings_schedules_worksharing_documents.md` : nomenclatures et `save_document_as` seulement), un aller-retour
  `create_family` → `edit_family` et tout `family-authoring/05-acceptance.md` (sections ADR-050 et R12/R18/R20), la
  politique de script, `audit_template` / `audit_template_write` vers un dossier temporaire, puis les doutes de l'audit
  (R6 d'abord). Cocher chaque point : réussi / échec (`T-n`) / limite connue (écrite).
- [ ] **Step 4:** les `T-n` bloquants ou « à corriger » passent par la boucle de Task 4, puis on rejoue le point.
- [ ] **Step 5:** `00-status.md` de M8 : tranche 11, ce qui est joué ; commit « Recette M8: field delivery scope ».

### Task 7: Fusion et build de livraison

- [ ] **Step 1:** critère « au top » de la spec vérifié dans `01-audit.md` (aucun bloquant ouvert, recette jouée).
- [ ] **Step 2:** `addin/Directory.Build.props` : `<Version>1.1.0</Version>` ; `CHANGELOG.md` : `Unreleased` → `1.1.0 —
  2026-12-<jour>`. Commit, push.
- [ ] **Step 3:** fusionner la PR dans `main` (`gh pr merge --merge`), `git checkout main`, `git pull`.
- [ ] **Step 4:** `dotnet build addin/rift.sln -c "Release R26"` et `-c "Release R25"` sur `main` propre → `addin/dist/2026`
  et `2025` avec `SHA256SUMS.txt` ; `Rift.Addin.dll` porte `1.1.0+<commit de main>`.

## Lot 2 — Les autres plugins prêts à embarquer

### Task 8: Paquet sans installation dans l'outil de bundle de NORN Core

**Files:** Modify `NORN_Core/tools/Deploy-NornBundle.ps1` ; Modify `NORN_Core/CHANGELOG.md`.

**Interfaces:** Produces `Deploy-NornBundle.ps1 -Manifest <psd1> -RevitVersions <years> -Package -OutDir <dir>` :
écrit `<OutDir>\<BundleName>.bundle.zip` (dossier racine `<BundleName>.bundle`) et
`<OutDir>\<BundleName>.bundle.zip.meta.txt` (`name=<DisplayName>`, `version=<version>`), n'installe rien, ne vérifie
pas Revit, ne retire aucun ancien bundle. Code de sortie non nul si tests ou build échouent.

- [ ] **Step 1:** test manuel qui échoue : `pwsh -File tools/Deploy-NornBundle.ps1 -Manifest samples/NornSample/norn.bundle.psd1 -Package -OutDir $env:TEMP\nb`
  → erreur « paramètre -Package inconnu ».
- [ ] **Step 2:** ajouter `[switch]$Package` et `[string]$OutDir` (obligatoire avec `-Package`) ; réutiliser la
  préparation du bundle en dossier temporaire, puis zipper au lieu de remplacer le bundle installé.
- [ ] **Step 3:** relancer la commande du Step 1 → zip et meta présents ; `NornSample.bundle` absent de
  `%APPDATA%\Autodesk\ApplicationPlugins` (inchangé).
- [ ] **Step 4:** tests du dépôt (`dotnet test NornCore.sln`) verts ; commit, push.

### Task 9: Manifestes de bundle pour Edda et Texture, Trace vérifié

**Files:** Create `NORN_Edda/norn.bundle.psd1`, `NORN_Texture/norn.bundle.psd1` (champs du modèle de Trace, valeurs
reprises de leurs `scripts/deploy-revit-addin.ps1` : projet, tests, binaires, `revit/*.addin`,
`revit/PackageContents.xml`, anciens bundles).

**Interfaces:** Consumes Task 8. Produces trois manifestes que Task 11 passe à `Deploy-NornBundle.ps1 -Package`.

- [ ] **Step 1:** pour chacun des trois plugins : `Deploy-NornBundle.ps1 -Manifest <psd1> -RevitVersions 2026 -Package -OutDir $env:TEMP\nb`
  → tests et build verts, zip produit.
- [ ] **Step 2:** comparer le contenu du zip à ce que pose le script `deploy-revit-addin.ps1` du plugin (même liste de
  fichiers) ; un écart = corriger le manifeste.
- [ ] **Step 3:** commit dans chaque dépôt « Bundle manifest for NORN-Setup », push. Les scripts de déploiement
  existants restent en place.

## Lot 3 — L'installeur NORN-Setup

### Task 10: Skills Claude prêts pour un poste installé

**Files:** Modify vault `norn-texture/SKILL.md` et `README.md`, `norn-trace/SKILL.md`.

- [ ] **Step 1:** `norn-texture` : ajouter « Sur un poste installé par NORN-Setup, lancer les scripts avec
  `%LOCALAPPDATA%\NORN\rift-server\python\python.exe` (pillow, numpy, openpyxl présents) ; sans accès à la
  bibliothèque partagée, le repli local s'applique. »
- [ ] **Step 2:** `norn-trace` : vérifier que la procédure ne dépend d'aucun chemin du poste du mainteneur ; sinon
  écrire la variante « poste installé ».
- [ ] **Step 3:** ligne `CHANGELOG.md` de chaque skill.

### Task 11: `build-installer.ps1` — trois add-ins, Python pour Texture, skills, dossier de terrain

**Files:** Modify `NORN_Forge/05_Source/scripts/build-installer.ps1`.

**Interfaces:**
- Consumes : Task 7 (dist RIFT), Task 8–9 (`-Package`), Task 5 (`agents/connect.md`), Task 10 (skills).
- Produces ressources : `NornTrace.bundle.zip`, `NornEdda.bundle.zip`, `NornTexture.bundle.zip` (+ `.meta.txt`) ;
  `claude.skills.zip` (racine : `rift-connect/`, `norn-trace/`, `norn-texture/`, chacun avec un fichier
  `.norn-setup` contenant `version=<stamp>`) ; meta du serveur avec `share_dir=` par défaut
  `%DOCUMENTS%\NORN\RIFT-Terrain` (jeton `%DOCUMENTS%` résolu par l'exe, Task 12).

- [ ] **Step 1:** paramètres `-SkipTrace`, `-SkipEdda`, `-SkipTexture`, `-TraceDir`, `-EddaDir`, `-TextureDir`,
  `-CoreDir`, `-SkillsDir` (défaut : dossier des skills BIM du vault privé, lu par une variable d'environnement ou paramètre), `-SkipSkills`.
- [ ] **Step 2:** pour Trace, Edda, Texture : appeler `Deploy-NornBundle.ps1 -Package -OutDir $stagingDir`, ajouter zip
  et meta aux ressources et au résumé.
- [ ] **Step 3:** après l'installation des dépendances du serveur : `uv pip install --python $pyExe pillow numpy openpyxl`
  et contrôle `& $pyExe -I -c "import PIL, numpy, openpyxl"`.
- [ ] **Step 4:** skills : copier `norn-trace` et `norn-texture` (sans `CHANGELOG.md`), générer `rift-connect/SKILL.md` =
  en-tête YAML (`name: rift-connect`, `description: Connect to RIFT (Revit) on this machine and start a session — use
  when the user asks to connect to RIFT, to Revit, or to work in their Revit model.`) + `agents/connect.md` ; un
  `.norn-setup` par skill ; zipper en `claude.skills.zip`.
- [ ] **Step 5:** défaut `$RiftShareDir = '%DOCUMENTS%\NORN\RIFT-Terrain'`.
- [ ] **Step 6:** `pwsh -File 05_Source/scripts/build-installer.ps1 -Preview -SkipTests` → exe d'aperçu construit,
  résumé avec six add-ins, skills, serveur.

### Task 12: L'exe — dossier de terrain et skills

**Files:** Modify `NORN_Forge/05_Source/installer/src/RiftServer.cs`, `Program.cs` ; Create
`NORN_Forge/05_Source/installer/src/ClaudeSkills.cs` (ajouté à la liste `csc` de `build-installer.ps1`).

**Interfaces:**
- `RiftServer.EnsureShareDir(string metaValue, string cliOverride) : string` (note d'affichage) : valeur =
  `cliOverride` sinon `metaValue` ; `%DOCUMENTS%` → `Environment.GetFolderPath(SpecialFolder.MyDocuments)` ;
  variable utilisateur absente **ou** dossier qu'elle désigne inexistant → crée le dossier et pose la variable ;
  variable posée et dossier existant → rien.
- `ClaudeSkills.Install(string skillsRoot) : List<string>` et `ClaudeSkills.Uninstall(string skillsRoot)` ;
  `skillsRoot` = `%USERPROFILE%\.claude\skills`. Install : crée `skillsRoot` si absent ; pour chaque skill du zip, si
  le dossier cible n'existe pas → l'écrire ; s'il existe **avec** `.norn-setup` et n'est pas un point de réanalyse →
  le remplacer ; sinon (jonction, lien, dossier sans marqueur) → ne rien toucher, ligne « kept (not installed by
  NORN-Setup) ». Uninstall : supprime seulement les dossiers avec `.norn-setup` qui ne sont pas des points de
  réanalyse.
- Ligne de commande : `/share-dir:"<chemin>"`, `/no-skills`.

- [ ] **Step 1:** en mode `UI_PREVIEW` (dossiers temporaires), écrire un scénario `-Preview` qui crée dans le
  `skillsRoot` d'aperçu : `norn-trace` en jonction vers un dossier témoin, `norn-texture` sans marqueur ; lancer
  l'exe d'aperçu `/silent` → attendu : le témoin et `norn-texture` inchangés, `rift-connect` écrit avec
  `.norn-setup`. Puis `/silent /uninstall` → `rift-connect` retiré, témoin intact. Ce scénario est d'abord rouge.
- [ ] **Step 2:** implémenter `ClaudeSkills` et l'appeler depuis l'installation et la désinstallation de
  `Program.cs`, une ligne par skill dans la carte (`Ui.cs`) comme pour les polices.
- [ ] **Step 3:** implémenter `EnsureShareDir` et `/share-dir:` ; cas d'aperçu : variable absente → dossier
  `…\NORN\RIFT-Terrain` sous le dossier Documents d'aperçu créé ; variable vers dossier existant → inchangée.
- [ ] **Step 4:** scénario du Step 1 vert ; mettre à jour `05_Source/installer/README.md` (six add-ins, skills,
  dossier de terrain, options) ; commit, push.

### Task 13: Guide de poste et texte pour Claude Desktop (anglais)

**Files:** Create `NORN_Forge/07_Outputs/deliverables/NORN-Setup-Guide.md` (+ PDF généré avec le skill pdf, design
sobre), `NORN_Forge/07_Outputs/deliverables/RIFT-for-Claude-Desktop.md` (= `agents/connect.md` + une ligne « paste
this into the instructions of a Claude project »).

- [ ] **Step 1:** guide : sections Requirements, Install, First start, Troubleshooting, contenu de la spec § Guide de
  poste ; entièrement en anglais, y compris titres et légendes.
- [ ] **Step 2:** relecture : aucun mot français restant (recherche des accents `é è à ç`), aucun chemin du poste du
  mainteneur.

### Task 14: Exe final

- [ ] **Step 1:** `pwsh -File 05_Source/scripts/build-installer.ps1` (sans `-Preview`) → `NORN-Setup-<date>.exe`, résumé :
  FORGE, PRESS, RIFT 1.1.0, TRACE, EDDA, TEXTURE, serveur, skills, cinq polices.
- [ ] **Step 2:** aperçu `/silent` puis `/silent /uninstall` de cet exe en `-Preview` : codes 0.
- [ ] **Step 3:** quand le mainteneur a fermé Revit lui-même et l'a dit : `NORN-Setup-<date>.exe /silent` sur son
  poste → code 0 ; vérifier qu'une relance donne « already there » partout et que ses jonctions de skills et son
  `RIFT_SHARE_DIR` sont intacts.
- [ ] **Step 4:** `00-status.md` du chantier field-delivery (Create, comme les autres chantiers) : ce qui est fait,
  ce qui n'a pas été joué (poste vierge, domaines hors usage) ; commit RIFT.
