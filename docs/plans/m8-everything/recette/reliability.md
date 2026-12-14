## reliability — rendre fiable ce qui existe

Rien n'a été joué dans Revit (Revit et AutoCAD appartiennent à l'utilisateur pendant le chantier). Tout ce qui suit est **non vérifié dans Revit** ; ce qui est prouvé hors Revit l'est par `test_m8_reliability.py` (faux add-in, vrai canal nommé) et `ReliabilityTests.cs` (vrai `PipeListener`, vrai moteur IronPython, vrai moteur C#). À jouer sur une copie SANDBOX d'un projet, avec l'add-in de cette branche installé (pas de build de test dans le Revit de travail : version distincte, Revit redémarré).

### 1. Annuler pendant l'attente (`list_jobs`, `cancel_job`)

1. Mode Heimdall. Appel A : `run_query {script: "i = 0\nwhile True:\n    i += 1\n", timeout_s: 120}`.
2. Pendant qu'il tourne (dans les 10 s), appel B : `list_jobs`. Attendu : `waiting` contient une ligne `tool: run_query`, `job_id` non vide, `state: running`, `age_s` qui croît d'un appel à l'autre ; `jobs` (côté add-in) contient le même `job_id`, `tool: run_query`.
3. Appel C : `cancel_job {job_id}`. Attendu : `cancel: requested` en moins de 3 s (le canal n'est plus tenu 25 s par l'appel A).
4. Attendu sur l'appel A : il se termine dans les 3 s qui suivent, sur un arrêt (`TIMEOUT`/`cancelled`, selon la réponse actuelle du moteur), Revit réactif.
5. Même chose avec un `run_modify` qui crée des niveaux dans une boucle de 30 s : après l'annulation, aucune entrée `Agent: …` dans la pile d'annulation, aucun niveau créé.
6. Client MCP qui affiche la progression (Claude Code) : pendant l'attente de l'appel A, une notification du type `run_query: job <id> running; cancel_job <id> stops it`. À noter si le client ne l'affiche pas (non bloquant : `list_jobs` suffit).
7. Carte d'activité Revit : pendant un travail long, plus de ligne `running` toutes les deux secondes ; la fin du travail s'affiche une fois.

### 2. Redécouverte dans le même appel

1. `get_context` (sans `pid`), noter `target.pid`.
2. Fermer Revit (par l'utilisateur), le relancer, rouvrir la copie SANDBOX, attendre le ruban RIFT.
3. `get_context` sans `pid` : attendu `ok: true` **au premier appel**, avec `rediscovered: {from_pid, to_pid, reason: TARGET_LOST}` ; plus de `TARGET_LOST` suivi d'un second appel.
4. Avec `switch_target` épinglé sur l'ancien pid : attendu `TARGET_LOST` (la redécouverte ne déplace jamais une cible choisie par l'utilisateur).
5. Un `run_modify` en cours au moment de la fermeture de Revit : attendu une erreur, jamais une seconde exécution sur la nouvelle instance (l'historique de la nouvelle instance ne contient pas ce changement).

### 3. Délais du canal et rotation du secret

1. `rift-mcp doctor` répond comme avant (sonde `health` bornée à 10 s).
2. Rotation : envoyer 25 trames mal signées en moins d'une minute (script de test hors Revit sur le nom du canal) ; attendu une seule rotation (`generation` +1 dans le fichier de découverte), le journal de l'add-in trace la retenue ; le client MCP continue de fonctionner. Après 5 minutes, dix nouveaux échecs font tourner le secret une seconde fois.
3. Un client qui se connecte au canal sans rien envoyer est déconnecté après 10 s (journal : `the client stalled`) ; pendant ces 10 s les appels de RIFT attendent puis passent.

### 4. Expressions régulières et autres appels sans événement de trace

Dans `run_query`, mode Heimdall et Loki (ADR-052 : le délai de correspondance vaut aussi en Loki ; jouer les points 1, 2 et 5 dans les deux modes), `timeout_s: 60` :

1. `import re\nresult = re.match(r'^(a+)+$', 'a' * 40 + '!')` → erreur `RegexMatchTimeout` (« a regular expression ran longer than 5 s… ») en 5 s environ ; Revit reste réactif.
2. `from System.Text.RegularExpressions import Regex\nresult = Regex.IsMatch('a' * 40 + '!', r'^(a+)+$')` → même erreur.
3. `import re\nresult = re.sub(r'\s+', ' ', 'a  b')` → `'a b'` (les motifs ordinaires marchent, sans coût visible sur `audit_families`, qui en compile beaucoup : comparer sa durée avant et après).
4. `import time\ntime.sleep(600)` avec `timeout_s: 3`, en Heimdall et en Loki (ADR-053) → `TIMEOUT` en 3 à 4 s ; `cancel_job` arrête aussi le script pendant le `sleep`. Un appel dont le propre job dépasse son délai répond `TIMEOUT` avec `details.job_id` et `own_job: true`, jamais `TARGET_BUSY`.
5. C# : `return System.Text.RegularExpressions.Regex.IsMatch("aaa", "a+");` → refus de compilation « needs a match timeout » ; avec `TimeSpan.FromSeconds(1)` en dernier argument, le script s'exécute.
6. Outil typé qui compile un motif fourni par l'assistant : `analyze_view_names {pattern: "^(a+)+$"}` sur un projet dont une vue s'appelle `aaaa…a!` (40 a) → erreur de script en 5 s environ au lieu d'un Revit figé.

### 5. `rift-mcp selftest --tools`

1. Sur la copie SANDBOX, mode Heimdall ou Loki tenu par l'add-in : `rift-mcp selftest --tools`. Attendu : une ligne `probe` (`n reference(s)`), puis **une ligne par outil typé** (≈160), chacune `ok`, `refused`, `failed` (avec l'erreur) ou `skipped` (avec la raison : « the model has no link… », « changes the user's active view… »).
2. Après coup : la pile d'annulation de Revit est inchangée ; `get_change_records` ne montre que des reçus `dry_run`.
3. Sur un document qui n'est pas une copie SANDBOX : une seule ligne `tools failed: needs a SANDBOX copy…`, aucun outil joué.
4. Relever les `failed` : ce sont des outils cassés **ou** des arguments minimaux à corriger dans `SELFTEST_ARGS` (`server/src/rift_mcp/selftest_tools.py`). Les arguments non vérifiables hors Revit, à confirmer ici : modèle de famille `Metric Generic Model` (nom selon la langue installée), `set_material_assets {thermal: {conductivity}}`, `create_rebar` sur le premier sol (doit être un hôte béton), `create_dimension` sur les deux premiers murs (parallèles ou non), `create_mep_fitting` sur les deux premières gaines.
5. `rift-mcp selftest --tools --only create_wall,list_levels` : deux lignes outils seulement.

### 6. Le mode de travail ne change que par le titulaire du bail (audit R7)

Revit juste ouvert (aucun mode tenu, bouton `mode` du ruban sur « no mode »), deux clients MCP sur le même Revit : A (l'assistant) et B (un second client, serveur lancé avec un mode Loki retenu, ou un `rift-mcp` de lecture).

1. A fait une écriture (dry run d'un `create_text_note`) sans avoir appelé `choose_mode` : `MODE_REQUIRED` côté serveur, rien ne change dans Revit.
2. B fait une lecture (`get_context`, `list_levels`) en déclarant Loki : la lecture passe, le ruban reste sur « no mode », `get_context` de B montre `mode: null` ; le journal de l'add-in ne trace aucun changement de mode.
3. A appelle `choose_mode heimdall` : ruban sur Heimdall (« set by » le nom de A). B relit en Loki : la lecture passe, le ruban reste Heimdall ; une écriture de B répond `LEASE_HELD`, un `choose_mode loki` de B aussi.
4. A, le serveur redémarré avec son mode retenu après un redémarrage de Revit : sa première écriture (dry run) fixe le mode sur l'add-in ; ses lectures avant cette écriture ne le fixent pas.

### 7. Heimdall demande avant de garder du code de l'assistant qui supprime (audit R8, ADR-051)

Sur une copie SANDBOX, mode Heimdall :

1. `run_modify` qui supprime deux lignes de détail (`doc.Delete(...)`), en dry run : reçu `deleted: 2`. Le même appel avec `dry_run: false` : formulaire du client (« … deletes or cannot be undone from Revit. Go ahead? Dry run: 0 added, 0 modified, 2 deleted. First deleted ids: … ») ou `CONFIRM_IN_CHAT` avec un jeton ; les ids cités sont bien ceux des deux lignes ; rien n'est gardé avant `confirm_change`. Après l'accord : gardé, une entrée d'annulation `Agent: …`.
2. Un `run_modify` qui ne fait que renommer (reçu `deleted: 0`) est gardé après son dry run sans question. Même essai avec une commande figée (`run_baked_tool`) qui supprime : la garde demande.
3. `edit_curtain_grid {operation: remove_segments}` : demande l'accord ; `add_grid_lines` : gardé sans question.
4. Outils typés dont le reçu compte des suppressions dues à Revit, **sans** question attendue : `edit_wall_profile` (anciennes lignes d'esquisse), `change_element_type` sur un mur-rideau, `set_mep_size` / `connect_mep_elements` (raccords remplacés), `edit_family` qui recharge une famille ; seul ou dans un `batch`. Relever un outil typé qui supprime des éléments de l'utilisateur sans le dire par son nom ou ses arguments : il doit entrer dans `DELETES` ou `REMOVING_ARGUMENTS`.
5. Mode Loki : le même `run_modify` est gardé à la première demande, sans question.

### 8. L'interface ne fait jamais tomber Revit (audit R23, R24)

1. Laisser la fenêtre Status et la fenêtre d'activité ouvertes une heure pendant le travail normal : Revit ne signale aucune exception, la fenêtre se met à jour ; le journal de l'add-in ne contient aucune ligne `ui: ... refresh failed`, ou au plus une isolée.
2. Basculer pause / reprise puis Heimdall / Loki une vingtaine de fois de suite (ruban et chat) : les trois LED et l'image du bouton de mode suivent à chaque fois, aucune ligne `ribbon: toggle LEDs failed`.
3. Passer Revit du thème clair au thème sombre et inversement, fenêtres ouvertes : LED, icônes du ruban et fenêtres suivent, sans ligne `ui:` ou `ribbon:` d'échec.
4. Si des lignes `ui: ... refresh failed (n in a row)` apparaissent, la fenêtre se rafraîchit plus lentement (jusqu'à 30 s) mais Revit reste debout, et le rythme normal revient dès que la cause disparaît ; relever la cause dans la ligne.
