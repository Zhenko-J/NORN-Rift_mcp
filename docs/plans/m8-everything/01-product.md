# Porte 1 — Produit : au-delà de la parité

Date : 2026-11-12. Rédigé après la livraison de M7 et la demande du mainteneur (« tous les lots et au-delà »).

## Le problème, dans les mots de l'utilisateur

Avec M7, l'assistant fait dans Revit tout ce que font les autres serveurs MCP, avec essai à blanc, reçu et accord. Restent les choses qu'un modeleur fait encore seul, ou qu'aucun serveur ne fait :

- « **Montre-moi** la coupe AA » : l'assistant décrit le modèle mais ne le voit pas ; il ne sait pas non plus qu'une boîte de dialogue de Revit attend une réponse et bloque tout.
- « Est-ce que cette méthode **existe dans ma version** de Revit ? » : l'assistant devine l'API au lieu de la lire ; il ne sait pas relire un tableur de valeurs à importer.
- « Mon bureau est encore en **Revit 2025** » : RIFT ne se construit que pour 2026.
- « Fais l'**escalier**, le garde-corps, la trémie, le mur-rideau » ; « **aligne**, ajuste, scinde, décale, réseau » ; « la plage de vue », « la boîte de coupe », « la légende de couleurs » : les gestes que M7 a laissés de côté.
- « Prépare la **nomenclature des matériaux**, les styles de ligne, les unités, active le **travail partagé** et crée les sous-projets, imprime » : réglages, nomenclatures, documents et travail partagé.
- « Le **circuit** de ce tableau », « l'isolation de ce réseau », « la ferme », « le ferraillage surfacique » : fluides et structure au-delà de la pose.
- « Corrige aussi le **DWG** » : AutoCAD n'est qu'en lecture.
- « Qu'est-ce qui a **changé** depuis ce matin ? », « fais-le sur **ces trois maquettes** » : comparer deux états, travailler sur plusieurs documents.
- Et, en fond, la **fiabilité** : un appel long qu'on ne peut pas annuler pendant qu'on l'attend, une instance de Revit relancée qui fait échouer l'appel en cours, un script qui défait le délai coopératif.

## Ce qui sera possible, domaine par domaine

1. **Fiabilité** (`reliability`) : annuler un travail en cours depuis le client, retrouver une instance relancée dans le même appel, délais de lecture du canal, rotation du secret limitée en fréquence, refus des appels qui défont le délai coopératif (expression régulière catastrophique), selftest à blanc outil par outil.
2. **Voir** (`see`) : une vue, une feuille ou une zone rendue comme image MCP dans la réponse ; lire une boîte de dialogue modale de Revit et y répondre avec l'accord de l'utilisateur.
3. **Connaître** (`know`) : `describe_api` (membres, surcharges, valeurs d'énumération de l'API chargée), import de valeurs de paramètres depuis un CSV ou un XLSX lu par le serveur, jeux d'outils activés en cours de session.
4. **Chaque année** (`years`) : RIFT construit pour d'autres années de Revit que 2026.
5. **Modéliser** (`modelling`) : escaliers, garde-corps, rampes, ouvertures et trémies, réseaux, meneaux et panneaux de murs-rideaux, terrain (toposolide), toit par extrusion, lignes de modèle, plans de référence, DirectShape, attacher un mur, profil de mur.
6. **Éditer, annoter, régler les vues** (`editing_annotation_views`) : aligner, ajuster/prolonger, scinder, décaler, réseau ; cotes d'élévation et de coordonnées, nuages de révision, composants de détail, symboles, étendues 2D des quadrillages et niveaux ; plage de vue, boîte de coupe, orientation et caméra 3D, vues dépendantes, duplication de légende, légendes de couleurs.
7. **Réglages, nomenclatures, travail partagé, documents** (`settings_schedules_worksharing_documents`) : nomenclatures de clés, métrés de matériaux, listes de feuilles, champs calculés ; styles et motifs de ligne, motifs de remplissage, styles d'objet, unités, types de texte et de cote, paramètres globaux, transfert de normes entre documents ; activer le travail partagé, créer des sous-projets, recharger la dernière version, emprunter et rendre ; nouveau document depuis un gabarit, enregistrer sous, imprimer.
8. **Fluides et structure** (`mep_structure`) : circuits, isolation, dimensionnement ; fermes, ferraillage surfacique et linéaire, modèle analytique.
9. **AutoCAD** (`autocad`) : écritures gardées dans AutoCAD (aujourd'hui six lectures).
10. **Au-delà** (`beyond`) : instantanés et comparaison de deux états du modèle, un outil exécuté sur plusieurs documents, et ce que le plan justifiera en route.

Et partout, ce que M7 garantit déjà : essai à blanc, reçu, une seule entrée « Annuler », accord avant ce qui ne s'annule pas, listes paginées, budgets de temps.

Correction de M7 : la porte 1 de M7 disait que l'API de Revit ne crée pas d'escaliers paramétriques. C'est faux : `StairsEditScope` les crée. Leur exclusion était un choix ; M8 la lève (ADR-043).

## Critères de réussite

| # | Critère | Mesure |
|---|---|---|
| 1 | **Ajouter un outil n'édite aucun fichier partagé.** | Le socle le prouve avec `list_scope_boxes` : un fragment, un script, un fichier de test, deux notes de plan, plus les listings régénérés. Les branches des domaines fusionnent sans conflit hors listings générés (régénérés après fusion). |
| 2 | **Mêmes garanties qu'en M7.** | `registry.validate()` applique ADR-012 et les règles de fragment à chaque outil M8 ; `test_m8.py` vérifie arguments, script ou gestionnaire, annotations, notes de plan ; les conventions des scripts M7 s'appliquent aux scripts M8. |
| 3 | **Chaque domaine livre ce que sa section promet**, ou écrit pourquoi pas (exclusion motivée, report). | `changelog/<domaine>.md` et `recette/<domaine>.md` de chaque domaine. |
| 4 | **Joué dans Revit avant d'être dit accepté.** | `05-acceptance.md` assemblé, joué sur une copie SANDBOX, coché avec date et résultat. |
| 5 | **Rien de privé.** | `tools/check_private_terms.ps1` passe sur chaque branche. |

## L'annonce avant la fonctionnalité

RIFT voit maintenant ce qu'il fait : une vue ou une feuille revient en image dans la conversation, et une boîte de dialogue de Revit ne bloque plus l'assistant sans que vous le sachiez. Il lit l'API de votre version de Revit au lieu de la deviner, importe vos tableurs de valeurs, et se construit pour plusieurs années de Revit. Escaliers, garde-corps, murs-rideaux, alignements, plages de vue, nomenclatures de matériaux, styles de ligne, travail partagé, circuits, fermes, et l'écriture gardée dans AutoCAD rejoignent les gestes déjà couverts — toujours à blanc d'abord, avec un reçu, une entrée « Annuler » et votre accord avant ce qui ne s'annule pas. Et vous pouvez demander ce qui a changé depuis ce matin.
