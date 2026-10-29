# Produit : M6 — RIFT dans AutoCAD

## Problème

Dans une agence qui travaille en Revit, AutoCAD n'a pas disparu : il reste l'outil des fichiers qui arrivent de l'extérieur et de ceux qu'on renvoie. Le plan du géomètre, le relevé de l'existant, les plans des bureaux d'études, les détails d'un fabricant arrivent en DWG ; les exports Revit repartent en DWG vers des partenaires qui n'ont pas Revit. Entre les deux, quelqu'un ouvre AutoCAD et fait à la main un travail répétitif et sans valeur : comprendre ce que contient le fichier (quels calques, quels blocs, quelles références externes, à quelle échelle, dans quelles unités), le nettoyer avant de l'insérer dans Revit (calques renommés selon la charte, objets parasites retirés, unités vérifiées), remplir les cartouches des présentations une par une, sortir les PDF.

Aujourd'hui, l'assistant qui sait déjà interroger et modifier la maquette Revit est aveugle dès qu'on passe dans AutoCAD. Le dessinateur doit lui décrire le DWG avec des captures d'écran, puis refaire lui-même chaque manipulation que l'assistant lui dicte. Et il n'existe aucun garde-fou commun : ce qui protège la maquette Revit (aperçu avant de garder, une entrée « Annuler » par modification, une trace de chaque demande) ne protège pas le dessin.

Ce que veut l'utilisateur : poser à son assistant, sur le dessin ouvert dans AutoCAD, les mêmes questions et les mêmes demandes que sur la maquette Revit — « qu'est-ce qu'il y a dans ce fichier ? », « mets les calques à la charte », « remplis les cartouches de toutes les présentations », « sors-moi les PDF » — avec les mêmes garanties, sans avoir à apprendre un deuxième outil.

## Qui est l'utilisateur final

- **Le dessinateur ou le BIM manager** qui reçoit et prépare des DWG : il a AutoCAD ouvert, parfois Revit à côté, et un assistant. Il veut savoir ce que contient un fichier et le remettre en forme vite, sans risque de casser l'original.
- **Le chef de projet** qui envoie un lot de plans en DWG ou en PDF : il veut que les cartouches soient justes et les fichiers sortis, pas passer une heure à cliquer présentation par présentation.
- **L'assistant** (Claude Code, Claude Desktop…) : il doit savoir s'il parle à Revit ou à AutoCAD, et ne jamais confondre les deux.

## Proposition à arbitrer

**Une seule installation de RIFT, deux logiciels.** L'assistant voit dans la même liste les Revit et les AutoCAD ouverts sur le poste ; chaque réponse dit à quel logiciel et à quel fichier elle s'adresse. Les modes Heimdall et Loki, choisis dans le chat, valent pour les deux. Alternative écartée par cette proposition : un produit séparé dans la suite NORN, avec sa propre installation — plus simple à expliquer, mais deux configurations à tenir et deux façons de travailler pour la même personne.

## Critère de réussite

1. **Un DWG reçu est décrit en une demande.** Sur trois fichiers réels reçus de l'extérieur (un plan de géomètre, un plan de bureau d'études, un détail de fabricant), l'assistant donne en une seule demande la liste des calques avec leur nombre d'objets, les blocs utilisés et leur nombre d'insertions, les références externes et leur état, les unités et les présentations. Mesure : les chiffres sont comparés à ceux qu'affiche AutoCAD (gestionnaire des calques, commande de comptage, gestionnaire des références externes) — zéro écart.
2. **Le nettoyage d'un DWG prend moins de 5 minutes au lieu de 30.** Remettre les calques d'un fichier reçu à la charte de l'agence (table de correspondance fournie par l'utilisateur), retirer les objets parasites demandés et vérifier les unités. Mesure : chronométré sur les trois fichiers du critère 1, à la main puis avec l'assistant, sur le même poste.
3. **Rien n'est gardé sans que l'utilisateur l'ait voulu.** En Heimdall, chaque modification est d'abord jouée à blanc et décrite (combien d'objets ajoutés, modifiés, supprimés, par calque) ; une fois gardée, elle s'annule par **un seul** « Annuler » dans AutoCAD. Supprimer, purger ou fermer un dessin est demandé dans le chat avant d'être fait. Mesure : sur chaque outil qui modifie, un essai à blanc laisse le dessin identique (même liste d'objets, rien dans la pile d'annulation) et la modification gardée disparaît entièrement en un « Annuler ».
4. **L'assistant ne se trompe jamais de logiciel ni de fichier.** Avec Revit et AutoCAD ouverts en même temps, et deux dessins ouverts dans AutoCAD, une demande vise un fichier nommé ; si le fichier actif a changé entre-temps, la demande est refusée au lieu d'être appliquée au mauvais dessin. Mesure : le scénario est rejoué, le refus est explicite.
5. **Les cartouches et les PDF d'un lot sortent en une demande.** Sur un dessin de 10 présentations, remplir les attributs de cartouche à partir d'une liste et exporter un PDF par présentation. Mesure : les 10 cartouches sont justes à la relecture, les 10 PDF sont présents ; durée comparée à la même tâche à la main.
6. **Rien ne change pour Revit.** Toutes les vérifications existantes de RIFT côté Revit passent à l'identique après l'ajout d'AutoCAD. Mesure : la recette Revit existante est rejouée sans écart.

## L'annonce avant la fonctionnalité

> RIFT parle maintenant aussi à AutoCAD. Ouvrez un DWG reçu d'un géomètre ou d'un bureau d'études, demandez à votre assistant ce qu'il contient : calques, blocs, références externes, unités et présentations, en une réponse. Demandez-lui de remettre les calques à votre charte, de retirer ce qui encombre, de remplir les cartouches de toutes les présentations ou de sortir les PDF : en Heimdall, il vous montre d'abord ce qu'il va changer, chaque modification gardée s'annule d'un seul « Annuler », et rien n'est supprimé sans votre accord dans le chat. C'est la même installation, les mêmes modes et les mêmes garde-fous que pour Revit ; l'assistant voit les deux logiciels et dit toujours auquel il s'adresse.

## Ce que M6 ne fait pas (volontairement)

- **AutoCAD LT n'est pas concerné** : il ne permet pas à un programme extérieur de piloter le dessin. Seul AutoCAD complet est visé.
- **Une seule version : AutoCAD 2026**, comme Revit 2026 pour RIFT aujourd'hui.
- **Pas les objets métier des variantes verticales** (Civil 3D, AutoCAD Architecture, MEP) : seulement les objets du dessin AutoCAD courant (lignes, polylignes, textes, cotes, hachures, blocs et attributs, calques, références externes, présentations). Ces variantes fonctionnent, mais leurs objets propres ne sont lus que comme objets génériques.
- **Pas de passage automatique AutoCAD → Revit** (insérer le DWG nettoyé dans la maquette) : l'assistant peut enchaîner les deux à la demande, mais aucun outil ne le fait d'un bloc à ce jalon.
- **Pas de dessin « créatif »** (tracer un plan à partir d'une esquisse) : M6 lit, range, renseigne et exporte. Créer des objets simples (texte, ligne, bloc inséré) est permis ; produire un plan ne l'est pas.
- **Pas de bouton ni de fenêtre dans AutoCAD**, comme dans Revit depuis ADR-037 : rien n'est demandé dans AutoCAD ; une commande d'état dit seulement si RIFT est chargé, à qui il parle et depuis quand.

## Écrans

Pas d'interface nouvelle. Côté AutoCAD : une commande d'état tapée en ligne de commande, qui répond par quelques lignes de texte (RIFT chargé, version, assistant connecté, mode). Côté assistant : les réponses en texte et en tableaux, comme pour Revit.
