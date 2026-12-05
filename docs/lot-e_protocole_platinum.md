# Lot E / Model 1 — préparation Platinum

Version du 05/12/2026, Achref. **Protocole proposé, avant toute nouvelle mesure.**
Les outils de ce dossier ne constituent ni des résultats, ni une validation humaine.

## Attendus et état vérifiable

Le cahier des charges P4 demande un jeu trilingue publié, la calibration de
l'incertitude, une étude avec des vérificateurs humains (temps gagné, erreurs)
et un rapport de niveau atelier. La grille commune mentionne également une
généralisation à un second jeu ou une seconde langue et un module quantique
comparé : confirmer avec l'encadrante son périmètre applicable et son responsable.

| Élément | État / responsabilité |
|---|---|
| Audit Model 1, EXP-C-018 | PR #55 ouverte au 05/12 ; relecture Oumaima/Wiem attendue ; limites Gold toujours visibles |
| Calibration de l'incertitude du verdict | Outil hors ligne préparé par Achref ; sorties dev/test de Hadil requises ; non mesurée |
| Étude d'utilité | Plan et outils préparés par Achref ; participants et sessions réelles requis ; non réalisée |
| Jeu trilingue diffusable | Autorisations, double annotation et gel à coordonner A1/équipe ; aucune publication autorisée par ce protocole |
| Rapport atelier | Structure et registre de preuves préparés ; résultats absents laissés non mesurés |
| Généralisation | Nouveau jeu indépendant à faire valider ; des traces de répétition ne le remplacent pas |
| Module quantique | Applicabilité et attribution à confirmer avec l'encadrante ; non mesuré |

## 1. Calibration : distinguer deux objets

Les probabilités du Model 1 concernent AFFIRMATION / OPINION / AUTRE.
L'indicateur NLI du Lot D concerne le soutien au verdict. ECE Model 1 = 0,066
(EXP-C-018, analyse descriptive) n'est pas une calibration de Falcon.
EXP-D-021 déclare l'indicateur NLI non calibré. Aucun affichage ni seuil de
l'application n'est changé ici.

### Cible et données

Cible binaire fixée : `erreur = 1` si le verdict diffère du verdict de référence,
sinon 0. Une abstention est correcte si la référence est PREUVES_INSUFFISANTES ;
ce n'est pas automatiquement une erreur ou un succès. La calibration estime
P(verdict incorrect), pas la vérité de l'affirmation ni la fidélité de l'explication.

CSV privé UTF-8 : `id,article_id,split,configuration,uncertainty,reference,prediction`.
`split` vaut `dev` ou `test`. Les verdicts autorisés sont VRAI, FAUX, TROMPEUR,
PREUVES_INSUFFISANTES ; `uncertainty` est un nombre fini dans [0,1].
Une seule configuration figée par fichier (commit, modèles, prompt, recherche,
NLI, incertitude, cache et graines consignés dans un manifeste privé).
Les IDs sont uniques, les articles dev/test disjoints. Les doublons textuels ou
sémantiques restent à auditer avant le gel : un article_id différent ne les exclut pas.

Les sorties doivent inclure tous les verdicts éligibles du protocole, sans choisir
ceux qui sont faciles ou bien prédits. Consigner séparément les rejets Model 1,
les replis et les sorties invalides ; ne pas leur inventer une incertitude NLI.
Décrire la population effectivement calibrée. Aucune suppression après examen du test.

### Méthode fixée

Régression isotone croissante, ajustée **uniquement sur dev**, valeurs hors du
domaine dev ramenées à ses bornes. Dev doit contenir au moins un succès et une
erreur ; sinon la mesure est refusée. Pas de sélection de méthode ni de seuil
sur test. Une unique application au nouveau test gelé.

Avant/après sur test : Brier binaire (0–1), ECE à 10 intervalles fixes, AUROC
de l'erreur si les deux classes existent ; nombre d'observations hors domaine dev.
Bootstrap apparié par article des différences calibré − brut (1 000 tirages,
graine 20261205), en conservant ensemble les affirmations d'un même article.
Les IC sur petit effectif restent fragiles. Le Brier est le critère principal :
avec un seul article test, aucun IC n'est estimé et aucune adoption n'est établie.
Une éventuelle adoption nécessite une amélioration dont l'IC95 est entièrement
négatif, revue du diagramme de fiabilité et accord du Lot D/équipe.
Sinon conserver l'indicateur non calibré et rapporter le résultat négatif.
Ne pas déclarer la calibration garantie pour chaque langue ou sous-groupe.

Les tests historiques Tunifact v1 et Model 1 sont déjà connus : toute réanalyse
de ceux-ci reste descriptive. Elle ne devient pas un nouveau test Platinum.
Consigner les empreintes et le commit avant de mesurer ; publier seulement les
agrégats après contrôle. Ne pas relancer Falcon simplement pour obtenir un meilleur score.

## 2. Étude d'utilité humaine

Population : personnes faisant réellement une tâche de vérification ; décrire
leur expérience. Objectif pratique : au moins 4 participants et 12 cas, sans
prétendre qu'il s'agit d'un calcul de puissance. Si moins : étude pilote déclarée.
Information préalable, participation volontaire, IDs pseudonymes ; pas de noms
ni d'e-mails dans les résultats versionnés. Valider le dispositif avec l'encadrante.

Deux conditions : `manual` (recherche habituelle) et `assisted` (mêmes moyens
plus NewsCheck). Même budget indicatif de temps, même matériel, même définition du départ
et de la fin ; cas d'entraînement séparés, résultat de référence caché. Les humains
peuvent utiliser NewsCheck seulement dans la condition assistée ; aucune autre IA
ne réalise leur décision ou leur annotation.

Préchauffer l'API et les modèles avec un cas d'entraînement distinct avant chaque
session ; fixer cette règle avant le gel. Le temps de vérification inclut les
attentes du système pendant le cas, mais pas l'installation initiale. Archiver
la configuration et les incidents ; ne pas soustraire après coup une latence
défavorable à la condition assistée.

Plan contrebalancé à taille paire : chaque participant voit chaque cas **une fois**.
Chaque cas apparaît dans les deux conditions chez des participants différents.
Moitié des cas dans chaque condition pour chaque participant ; ordre mélangé
avec graine fixe 20261205, fixé avant la session. Ne pas remplacer des cas après
avoir vu les réponses. Préserver aussi la liste des abandons et écarts au protocole.

CSV de planning privé : `participant_id,case_id,order,condition`.
CSV de référence séparé, caché aux participants : `case_id,reference`.
CSV des observations : colonnes du planning plus `seconds,prediction`.
Le coordinateur saisit le temps réellement observé, pas une estimation a posteriori.
Ce temps est le temps humain total, pas uniquement la latence de l'API.
Complément proposé avant les séances : budget indicatif de 4 minutes, sans arrêt
automatique ; le temps mesuré continue après dépassement. Un participant peut
déclarer `not_completed` sans verdict : compter un échec de tâche et rapporter
son nombre séparément, sans le confondre avec un verdict factuellement faux.
Les CSV sans colonne status gardent le comportement historique `completed`.
Ce complément doit être accepté avant la séance, pas sélectionné après les résultats.
Le script contrôle que le fichier correspond exactement au planning complet,
sans répétition d'un cas pour une même personne ; les sessions incomplètes ne
sont pas analysées silencieusement comme une étude complète.

Critères : temps moyen par condition chez chaque participant, différence
assisté − manuel et gain relatif ; taux d'erreur par condition et différence.
Bootstrap par participant des différences, 1 000 tirages, graine 20261205.
Pas de conclusion « temps gagné » si l'IC recouvre zéro ; pas de conclusion
« pas plus d'erreurs » sur la seule absence de significativité. Rapporter les
compromis. Les moyens bruts entre conditions seuls ne prouvent pas la causalité.
Le bootstrap par participant ne rééchantillonne pas les cas : il ignore leur
variabilité. Avec 4 participants, ses IC restent très fragiles, même s'ils sont étroits.

Kit de passation : [guide pratique](lot-e_etude_utilite_guide.md) et outil local
`evaluation/study_ui/index.html`. Les tests fictifs ne sont pas une étude humaine.

Noter langue/sujet/source dans un fichier de métadonnées privé pour contrôler
la diversité et décrire les exclusions avant la session. Ne pas prétendre que
ces sous-groupes sont suffisamment puissants pour une comparaison statistique.

## 3. Publication du jeu trilingue

Avant tout dépôt public : inventaire des droits par élément (affirmation,
extrait de preuve, annotation, métadonnées), accord des contributeurs, décision
de l'équipe et contrôle des licences avec l'encadrante. Une URL publique ne
constitue pas à elle seule une autorisation de republier son texte.

Le paquet candidat doit comprendre FR/AR/TN, guide versionné, provenance réelle
(IA déclarée si applicable), annotations indépendantes et arbitrages tracés,
splits sans fuite, manifeste SHA-256 et licence autorisée. À défaut de droits,
publier éventuellement schémas/scripts/liens autorisés : ne pas appeler cela
« jeu trilingue publié ». Ne pas utiliser les réécritures NLI suspendues sans
décision collective couvrant leur usage.

## 4. Répartition à confirmer et clôture

- **Achref / Lot E** : outils, tests, protocole, intégration des résultats validés,
  rapport et répétition finale ; seconde revue de #55 et catégories d'erreurs humaines à organiser.
- **Hadil / Lot D** : sorties figées avec incertitudes et références, manifeste
  de configuration, partition dev/test indépendante, avis sur l'adoption ; GPU pour la démo.
- **Ghofran + Oumaima / équipe** : jeu trilingue, provenance/licences, références
  et arbitrages, participants ; répartition des 25 cas d'Achref toujours à confirmer.
- **Wiem / Lot C NLI** : checkpoint/version figés et limites du NLI ; décision
  collective sur les données transmises indépendante de la fusion du code.
- **Mouhib / Lot A2** : normalisation/langues et limites d'écriture documentées.
- **Encadrante / équipe** : périmètre Platinum, étude, publication et validation finale.

Ces lignes sont des dépendances proposées, pas des engagements reçus ni des
messages envoyés. Après réception des fichiers autorisés, fixer l'identifiant
d'expérience avec le responsable du journal et commiter le protocole avant
le calcul. Aucun numéro d'expérience ou score réel n'est inventé ici.
