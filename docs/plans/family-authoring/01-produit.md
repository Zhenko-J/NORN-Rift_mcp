# Produit : création de familles et parité avec l'utilisateur

## Problème

Aujourd'hui l'assistant sait lire la maquette, changer des valeurs, appliquer des gabarits de vue, remplir des nomenclatures. Mais dès qu'il faut **fabriquer** quelque chose qui n'existe pas encore dans le projet, il s'arrête et rend la main.

- **Une famille.** Un meuble d'agencement, une étiquette de porte, un cartouche, un symbole, un profil, un composant de détail : l'assistant ne peut ni partir d'un gabarit de famille, ni enregistrer le fichier `.rfa`, ni le charger dans le projet. Le modeleur ouvre l'éditeur de familles et le fait lui-même, souvent en suivant les instructions que l'assistant lui dicte.
- **Un type système.** Un mur de 5 couches avec ses matériaux et ses épaisseurs, un sol, un toit, un plafond, un garde-corps, un type de texte ou de cote : c'est faisable à moitié, sans outil prévu pour, en écrivant un script à chaque fois.
- **Tout ce qui passe par un autre fichier que le projet ouvert.** Modifier une famille déjà chargée et la recharger, enregistrer sous un nouveau nom, répondre à la question « écraser la famille existante ? » : un humain le fait en trois clics, l'assistant en est empêché.

L'utilisateur veut un assistant qui fasse **tout ce qu'il ferait lui-même dans Revit**, avec les mêmes garanties qu'aujourd'hui : il voit d'abord ce qui va être fait, une modification gardée s'annule d'un seul « Annuler », et rien n'est écrasé ou supprimé sans son accord.

## Qui est l'utilisateur final

- **Le modeleur ou le dessinateur** qui a besoin d'une famille ou d'un type qui n'existe pas : il la décrit en une phrase (« une table de 160 × 80, hauteur 75, plateau 3 cm, quatre pieds carrés de 6 cm, trois tailles ») et veut la retrouver chargée, utilisable et réglable.
- **Le BIM manager** qui tient la bibliothèque et le gabarit : il veut des familles propres (paramètres nommés selon la charte, types, sous-catégories, matériaux), enregistrées au bon endroit, et des types système cohérents.
- **L'assistant** : il doit savoir, pour chaque demande, ce qu'il peut faire lui-même, ce que Revit ne permet pas par programme, et le dire plutôt que d'inventer un contournement.

## Proposition à arbitrer

1. **Créer n'importe quelle famille chargeable** à partir de n'importe quel gabarit de famille installé (modèle générique, mobilier, éclairage, annotation générique, étiquette, cartouche, composant de détail, profil…) : géométrie, paramètres et formules, types, cotes qui pilotent la forme, sous-catégories, matériaux, textes et étiquettes d'annotation. La famille est enregistrée en `.rfa` dans un dossier que l'utilisateur a choisi, puis chargée dans le projet si on le demande.
2. **Modifier une famille existante** : l'ouvrir depuis le projet ou depuis la bibliothèque, la changer, la réenregistrer et la recharger dans le projet ; les instances déjà posées suivent.
3. **Créer et régler n'importe quel type système** : murs, sols, toits, plafonds (couches, matériaux, épaisseurs, fonctions), murs-rideaux, garde-corps, escaliers, types de texte, de cote, de ligne, de remplissage.
4. **Plus largement, faire ce qu'un humain fait** : poser des éléments, des annotations, des vues et des feuilles, travailler dans un autre document que le projet affiché (une famille, un autre projet ouvert), enregistrer et enregistrer sous. Pour chaque chose que Revit ne permet pas par programme (par exemple certaines commandes qui n'existent que dans l'interface), RIFT le dit clairement et propose l'équivalent le plus proche.
5. **Les garanties restent celles des modes actuels.** En Heimdall : chaque création est d'abord jouée à blanc, sans écrire de fichier ni laisser de document ouvert, et décrite (ce qui sera créé, où le fichier sera écrit, ce qui sera chargé) ; écraser un fichier ou une famille existante est demandé dans le chat. En Loki : c'est fait tout de suite. Dans les deux modes : un seul « Annuler » dans le projet retire ce qui y a été chargé ou créé, aucun document de famille ne reste ouvert après la demande, et chaque création laisse une trace dans l'historique.

Ce que Revit ne permet pas par programme, confirmé par la recherche (`00-recherche.md`) et donc hors périmètre, avec l'équivalent que l'assistant proposera :
- **les familles et masses in situ** ne se créent ni ne se modifient par programme → une famille chargeable construite à part, ou une forme importée directement dans le projet (moins souple qu'une in situ) ;
- **une nouvelle famille système** (une famille de murs, pas un type de mur) n'existe pas en dehors de Revit lui-même → un nouveau type dans la famille système existante ;
- **fermer le document affiché** ne se fait pas directement → l'assistant le dit, ou il passe par un autre document.

Hors périmètre aussi : les extensions tierces (Dynamo, autres add-ins), qui ne sont pas des gestes Revit — en Loki, un script peut déjà les appeler.

Ni bimwright ni pyRevit ne savent aujourd'hui créer une famille ou régler les couches d'un mur par un outil prévu pour : RIFT serait le premier.

## Critère de réussite

1. **Une famille paramétrique en une demande.** Sur trois meubles d'agencement décrits en une phrase chacun (avec trois types chacun), la famille est créée, enregistrée, chargée et posée sans geste manuel. Mesure : chaque type, posé dans le projet, a les dimensions demandées à 1 mm près ; changer chaque paramètre dans la famille la fait suivre sans erreur ni avertissement (essai de flexion de tous les types).
2. **Les familles d'annotation.** Une étiquette de porte qui affiche le numéro et la largeur, un symbole d'annotation générique, un cartouche A3 avec ses étiquettes liées aux paramètres de feuille. Mesure : posés dans le projet, ils affichent les bonnes valeurs ; le cartouche passe la vérification habituelle de l'agence.
3. **Les types système.** Un mur de 5 couches, un sol, un toit, un plafond, un type de texte et un type de cote décrits par l'utilisateur. Mesure : couches, matériaux, épaisseurs et fonctions comparés à la demande dans la boîte de dialogue « Modifier l'assemblage » de Revit — zéro écart.
4. **Modifier puis recharger.** Une famille chargée et posée 20 fois est modifiée (une cote, un paramètre ajouté) puis rechargée. Mesure : les 20 instances suivent, les valeurs d'instance sont conservées, le projet a une seule entrée « Annuler » pour le rechargement.
5. **La liste des 30 gestes.** Une liste de 30 gestes courants d'un modeleur (annexée en porte 2, validée par l'utilisateur) est rejouée par l'assistant. Mesure : chacun est fait sans geste manuel, ou refusé avec l'explication de ce que Revit ne permet pas et l'équivalent proposé — aucun échec silencieux.
6. **Rien n'est perdu ni écrasé.** En Heimdall, un essai à blanc ne laisse ni fichier écrit, ni document ouvert, ni changement dans le projet ; écraser un `.rfa` ou une famille chargée est toujours demandé dans le chat. Mesure : chaque scénario des critères 1 à 4 est d'abord joué à blanc et le dossier, la liste des documents ouverts et la pile d'annulation sont comparés avant et après.

## L'annonce avant la fonctionnalité

RIFT fabrique maintenant ce qui manque. Décrivez une famille — un meuble, une étiquette, un cartouche, un profil — et l'assistant la construit à partir du gabarit de famille qui convient, avec ses paramètres, ses types et ses cotes, l'enregistre dans votre bibliothèque et la charge dans le projet. Il crée et règle aussi les types de murs, de sols, de toits, de textes et de cotes, modifie une famille déjà chargée et la recharge. En Heimdall, vous voyez d'abord ce qui va être créé et rien n'est écrasé sans votre accord ; en Loki, c'est fait tout de suite. Ce que Revit ne permet pas de faire par programme, l'assistant vous le dit au lieu de faire semblant.

## Écrans

Pas d'interface nouvelle : tout passe par le chat. Le panneau RIFT, la carte d'activité et l'historique affichent les créations comme les autres modifications.
