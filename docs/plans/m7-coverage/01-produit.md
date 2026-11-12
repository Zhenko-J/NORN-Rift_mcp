# Porte 1 — Produit : tout ce qu'un humain fait dans Revit, par l'assistant, avec les garde-fous de RIFT

Date : 2026-11-05. Rédigé après les notes des quatre experts (`experts/`).

## Le problème, dans les mots de l'utilisateur

Un modeleur BIM qui travaille avec un assistant dans Revit lui demande des choses simples : « crée les niveaux R+1 à R+3 tous les 3 m », « trace les quatre murs de la cage d'escalier », « mets une pièce dans chaque local du rez-de-chaussée et étiquette-les », « cote les façades », « fais la coupe AA et pose-la sur la feuille A101 », « est-ce que ce poteau traverse une gaine ? », « quels murs sont sur le mauvais sous-projet ? », « sors-moi les quantités de béton par niveau ». Aujourd'hui, RIFT sait gérer le gabarit, les familles et les types, mais pour tout ce qui est *modéliser et documenter un projet*, l'assistant doit écrire un script à chaque fois : plus lent, plus fragile, sans garantie de résultat identique d'une fois sur l'autre, et avec un reçu moins lisible. Les autres assistants de Revit (celui de BIMWright surtout) ont déjà un outil tout prêt pour chacun de ces gestes, mais sans essai à blanc, sans accord avant de supprimer ou d'écraser, et sans journal.

L'utilisateur veut que RIFT fasse **tout ce que ces assistants font, et tout ce qu'un humain fait dans Revit**, mieux : chaque geste est un outil nommé, avec des arguments clairs en millimètres, un essai à blanc qui dit ce qui va changer, un reçu, une seule entrée « Annuler », et jamais un geste irréversible sans son accord.

## Ce qui sera possible, geste par geste

1. **Modéliser** : niveaux, axes, murs (droits ou courbes, porteurs ou non), sols, plafonds, toits, portes, fenêtres, mobilier et tout composant posé sur un point, un hôte ou dans une vue ; déplacer, tourner, copier, symétriser, épingler ; joindre ; changer le type ; grouper ; affecter une phase ou un sous-projet ; cacher ou isoler dans une vue.
2. **Pièces et surfaces** : lister, créer (à un point ou automatiquement dans chaque local fermé d'un niveau), tracer des séparateurs, lire les limites, les portes et fenêtres, les finitions ; surfaces.
3. **Annoter** : étiqueter un élément ou toute une catégorie dans une vue, poser des textes, créer des cotes (alignées, linéaires, angulaires, radiales), tracer des lignes de détail et des régions, gérer les notes clés, trouver les étiquettes vides et les éléments non cotés.
4. **Mesurer** : boîte englobante, centre, surfaces, volumes, distance entre deux éléments, ce qui se trouve dans un volume, les chevauchements et les collisions entre deux catégories, un lancer de rayon.
5. **Organiser** : sous-projets, phases, groupes, assemblages, sélections enregistrées, sélection courante, révisions, informations du projet, point de base et de topographie, statistiques du modèle.
6. **Documenter** : créer des vues (plan, plafond, coupe, élévation, dessin, 3D) et des cartels, régler échelle, cadrage, phase, niveau de détail ; dupliquer une feuille, lire et arranger la mise en page, jeux de feuilles, configurations d'impression et d'export, analyse des noms de vues.
7. **Matériaux** : identité, couleur, motifs, actifs thermique et structurel, quantités par matériau.
8. **Lire un élément** : ses relations (hôte, groupe, vue, jonctions, étiquettes, cotes, nomenclatures), un audit des familles, les formules et les éléments d'une nomenclature.
9. **Échanger** : exports DWF, DGN, FBX, CSV/JSON des paramètres, fichier de paramètres partagés ; import ou lien d'un DWG ; lier, recharger, décharger un modèle Revit ; acquérir les coordonnées d'un lien ; fichiers récents.
10. **Structure** : poteaux, poutres, fondations, armatures, charges, jonctions d'ossature.
11. **Fluides et électricité** : systèmes, connecteurs, déconnexions, gaines, tuyaux, chemins de câbles, conduits, raccords, connexions, classification, tableaux électriques.
12. **Analyses et procédures guidées** : les sept procédures composées de BIMWright (revue de collisions, aller-retour de données, normalisation des noms, documentation des pièces, jeu de feuilles, métré, nettoyage des vues) deviennent des procédures guidées où chaque étape reste visible et annulable.
13. **Et dans tous les outils** : les longues listes se lisent page par page ; les relevés coûteux ont un budget de temps et disent ce qu'ils n'ont pas vérifié ; les outils qui écrasent quelque chose le déclarent ; une création par centaines demande l'accord.

Ce que RIFT refusera clairement, avec l'équivalent : escaliers paramétriques, options de conception, familles en place, masses, légende vide (l'API de Revit ne les crée pas), publier des coordonnées dans un fichier lié (écrit un fichier de l'utilisateur hors de toute annulation), un dialogue dans Revit, les profils d'agence et la télémétrie d'usage propres à BIMWright.

> Corrigé le 2026-11-12 par ADR-043 : les escaliers paramétriques **se créent** par l'API (`StairsEditScope`) ; les laisser hors de M7 était un choix, levé en M8 (`docs/plans/m8-everything/`).

## Critères de réussite (mesurables, sur une copie jetable d'un gabarit)

| # | Critère | Mesure |
|---|---|---|
| 1 | **Couverture** : chacun des 154 outils BIMWright non couverts a un sort écrit : un outil RIFT (nouveau ou étendu), une procédure guidée, ou une exclusion motivée. | Le registre généré le prouve : tout outil BIMWright est cité par un outil, un prompt ou la liste des exclus ; une vérification mécanique le contrôle en intégration continue. |
| 2 | **Modéliser un projet mieux qu'à la main** : un projet témoin (2 niveaux, 4 axes, 4 murs, 1 sol, 1 plafond, 2 portes, 1 fenêtre, 3 pièces étiquetées, cotes des façades, 1 coupe, 1 feuille avec 2 vues et une nomenclature, 1 révision, 1 groupe, 1 sélection enregistrée) est produit en une passe. | Chaque dimension relue à ±0,5 mm, chaque surface à ±0,01 m² ; aucun avertissement Revit ajouté ; une entrée « Annuler » par geste ; la passe à blanc ne laisse rien ; la passe réelle tient en moins de 5 minutes. |
| 3 | **Mesurer juste** : distance, boîte, centre, surfaces et volumes des éléments du projet témoin ; une collision entre deux murs qui se croisent est trouvée, et son absence après déplacement aussi. | Valeurs égales aux formules attendues (mm, m², m³) ; la collision est signalée avec les deux ids et le volume commun. |
| 4 | **Rien d'irréversible sans accord** : décharger un lien, créer plus de 1 000 éléments d'un coup, écraser un fichier, supprimer quoi que ce soit. | En mode Heimdall, chacun de ces cas répond par une question dans le chat ; en Loki, aucun. |
| 5 | **Lisible page par page** : toute liste longue renvoie son total, sa page et la page suivante ; un relevé de collisions à budget court dit « partiel » et ce qui reste. | Deux pages consécutives ne se recouvrent pas et couvrent tout ; `coverage: partial` apparaît avec un budget d'une seconde sur un grand modèle. |
| 6 | **Même qualité que les outils existants** : chaque nouvel outil a ses arguments décrits, est annoté lecture/écriture/écrase, compile et est relu par les mêmes tests que les 106 outils actuels. | Build, tests unitaires et listings générés verts ; aucun nom privé dans le dépôt. |

Les critères 2 à 5 se jouent dans Revit quand il sera rouvert (`prototypes/model_recette.py`, `rift-mcp selftest`) ; le critère 1 et le critère 6 se jouent sans Revit.

## L'annonce avant la fonctionnalité

RIFT fait maintenant dans Revit tout ce qu'un modeleur fait à la main : niveaux, axes, murs, sols, plafonds, toits, composants, pièces, étiquettes, cotes, textes, vues, coupes, feuilles, révisions, groupes, sous-projets, matériaux, liens, exports, structure et fluides — 90 outils de plus, soit 196 au total, plus 7 procédures guidées. Chaque geste s'essaie à blanc, rend un reçu, tient dans une seule entrée « Annuler », et rien d'irréversible ne se fait sans votre accord. Les relevés longs se lisent page par page et disent ce qu'ils n'ont pas eu le temps de vérifier. Ce que l'API de Revit ne permet pas (escaliers paramétriques, options de conception, familles en place) est refusé clairement, avec l'équivalent à faire.
