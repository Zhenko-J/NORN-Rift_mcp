## years — RIFT pour Revit 2025, 2026 et 2027

Rien n'a été joué dans Revit (Revit appartient à l'utilisateur pendant le chantier ; seul Revit 2026 est installé sur le poste du mainteneur). Ce qui est prouvé hors Revit : `Release R25` et `Release R26` se construisent sans avertissement ni erreur et sont mis en place dans `addin/dist/2025` et `addin/dist/2026` avec leur `SHA256SUMS.txt` ; le code C# de `Rift.Revit` et `Rift.Addin` compile sans erreur ni avertissement contre l'API 2027 et les assemblages de référence de .NET 10 (vérification Roslyn hors SDK, le SDK .NET 10 n'étant pas installé) ; `ScriptApiYearsTests` passe sur les scripts embarqués ; `install.ps1` pose chaque année dans son dossier sur des dossiers temporaires.

À vérifier, année par année, sur une copie SANDBOX d'un projet :

### Revit 2026 (non-régression)

1. `dotnet build addin/rift.sln -c "Release R26"`, Revit fermé, `pwsh -File install.ps1 -Years 2026` : le ruban `NORN` / `RIFT` apparaît, `get_context` répond `version: 2026`.
2. `rift-mcp selftest` puis `rift-mcp selftest --write` sur la copie SANDBOX : mêmes résultats qu'avant la vague (aucune ligne nouvellement en échec).
3. `create_rebar` sur un poteau ou une poutre en béton (forme droite, `layout: single`), à blanc puis gardé : la barre est créée comme avant (chemin `RebarHookOrientation` inchangé en 2026).

### Revit 2025 (poste où Revit 2025 est installé)

4. `pwsh -File setup.ps1 -CheckOnly -Year 2025` : toutes les vérifications passent (« Revit 2025 installed (Release R25) », SDK 8.0.400 ou plus).
5. `pwsh -File setup.ps1 -Year 2025` (Revit fermé) : `%APPDATA%\Autodesk\Revit\Addins\2025\rift.addin` et `rift\SHA256SUMS.txt` présents ; Revit 2025 démarre, « Always Load » une fois, le panneau `RIFT` apparaît.
6. `rift-mcp doctor` : l'instance porte `"revit": "2025"` ; `get_context` répond `version: 2025`.
7. `rift-mcp selftest` puis `--write` sur une copie SANDBOX : compter les lignes `ok`, `skip` et `fail` ; toute ligne en échec qui passe en 2026 est une différence d'API à noter ici avec le message.
8. `run_query` avec `result = doc.Application.VersionNumber` : `"2025"` ; `list_view_templates`, `list_sheets`, `audit_template` preset `all` : réponses complètes (aucun `AttributeError` dans le journal du run).
9. `create_rebar` (forme droite) : chemin `RebarHookOrientation` (2025 n'a pas `BarTerminationsData`), barre créée.

### Revit 2027 (poste où Revit 2027 et le SDK .NET 10 sont installés)

10. `dotnet --list-sdks` montre un SDK 10 ; `dotnet build addin/rift.sln -c "Release R27"` : 0 avertissement, 0 erreur (les règles d'analyse du SDK 10 sont épinglées au jeu 8.0 ; si une règle IDE nouvelle casse le build, la noter ici).
11. `dotnet test addin/tests/Rift.Tests -c "Release R27"` : les tests tournent sous .NET 10 (moteur IronPython 3.4.2 compris) ; noter le total et les échecs.
12. `pwsh -File setup.ps1 -Year 2027` (Revit fermé) puis démarrer Revit 2027 : le panneau `RIFT` apparaît, la carte d'activité et la fenêtre Status s'ouvrent (WPF sous .NET 10), `get_context` répond `version: 2027`.
13. `rift-mcp selftest` puis `--write` sur une copie SANDBOX : comme au point 7.
14. `create_rebar` (forme droite et étrier) : chemin `BarTerminationsData` (sans crochet) ; vérifier que la barre a bien les terminaisons par défaut et la bonne orientation.
15. Un script C# (`run_query` `language: csharp`) : il compile en mémoire sous .NET 10 (Roslyn 4.8 embarqué) et répond.
