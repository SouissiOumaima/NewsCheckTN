# Lot C — Model 1 : audit Gold

Achref Chabene — 2 décembre 2026. Audit descriptif terminé sur les sorties
disponibles ; proposition à relire par les pairs. Ce document ne vaut pas
validation collective de toutes les exigences Gold du projet.

## Périmètre et traçabilité

Model 1 classe AFFIRMATION / OPINION / AUTRE ; il ne juge pas la vérité.
Le checkpoint déployé reste seed 42. Aucun entraînement, label, seuil ou
comportement du pipeline n'est modifié par cet audit (EXP-C-018).

Les prédictions des seeds 42, 123 et 2026 sont les exports privés du 21/11.
Le protocole de cette réanalyse est `docs/lot-c_model1_protocole_gold.md`
(commit 7889dff). Il a été écrit après les résultats Silver connus ; l'analyse
est donc descriptive, pas une nouvelle expérience indépendante préinscrite.

Corpus de 600 textes : P061–P600 synthétiques, générés avec ChatGPT puis
annotés par Achref ; version du générateur, dates et consignes non retrouvées.
Les 60 premiers textes ont une provenance distincte restant à documenter.
Le test de 120 contient 112 textes synthétiques. Pas d'accord humain
indépendant établi pour ces labels. Les mentions « original » dans les
métadonnées ne constituent pas des sources éditoriales identifiées.

Entrées vérifiées et conservées hors Git :

- corpus : SHA-256 `fbf35df619ed1b7af7aef7d85e3b0a7772414a3bba5df57aa1967d4e0aef37cd` ;
- split privé (CRLF) : `cabe7f9e4c116616ccc69c5da838fead08254474455932c434d5e45995f6f566` ;
- adaptateur seed 42 : `ae3af8f616f0bba8c861c3faa60eeeebd37cf9c7fed675194a7bd8fda7044698`.

Le split versionné a une empreinte brute différente (LF), déjà expliquée dans
EXP-B-013 ; mêmes 120 IDs. Le manifeste privé conserve les empreintes des
exports et des probabilités, sans publication des textes ni des annotations.

## Résultats par langue et écriture

Macro-F1 à trois classes fixes, moyenne ± écart-type d'échantillon sur trois seeds.

| Groupe | n | Moyenne ± écart-type | Seed 42 |
|---|---:|---:|---:|
| Tous | 120 | 0,7357 ± 0,0317 | 0,7108 |
| Français | 26 | 0,9148 ± 0,0000 | 0,9148 |
| Arabe | 30 | 0,6882 ± 0,0185 | 0,6989 |
| Tunisien, toutes écritures | 64 | 0,6863 ± 0,0567 | 0,6445 |
| Tunisien, lettres arabes | 18 | 0,8330 ± 0,1115 | 0,7963 |
| Tunisien, arabizi | 28 | 0,4900 ± 0,0273 | 0,5173 |
| Tunisien, mixte | 18 | 0,7077 ± 0,1006 | 0,5955 |

L'arabizi est le groupe le plus faible dans cette comparaison. Pour seed 42,
l'écart arabizi − reste est −0,244, IC95 bootstrap [−0,383 ; −0,093]. L'écart
tunisien global − reste est −0,170 [−0,351 ; +0,049] : pas de différence
établie dans cette comparaison. Bootstrap stratifié groupe/reste, 1 000
tirages, graine 20261202 ; analyses exploratoires multiples, sans correction
de multiplicité. Ces associations ne prouvent pas une cause linguistique :
genre, formulation, difficulté et distribution des labels peuvent différer.

Ne pas confondre la moyenne de trois seeds 0,7357 avec le checkpoint déployé
0,7108. Le bootstrap historique contre TF-IDF est celui de seed 42 :
Δ = +0,0673 [−0,0468 ; +0,1860], p = 0,254 (EXP-C-005), pas celui de la moyenne.

## Erreurs et explication du filtre

Seed 42 : 25 erreurs sur 120. Les 19 OPINION ont F1 = 0,500 et rappel = 0,421
(8 reconnues, 5 prédites AFFIRMATION, 6 AUTRE). AFFIRMATION : F1 = 0,882,
rappel = 0,952 ; AUTRE : F1 = 0,750, rappel = 0,711.

Pour documenter 30 erreurs distinctes, le registre privé utilise les 25 erreurs
seed 42 et 5 autres de seed 2026 : 22 tunisiennes, 6 arabes, 2 françaises.
Il ne s'agit pas de 30 erreurs du seul checkpoint déployé.

| Catégorie mécanique | n |
|---|---:|
| OPINION → AFFIRMATION | 7 |
| OPINION → AUTRE | 6 |
| AUTRE, modalité hypothétique | 8 |
| AFFIRMATION non reconnue | 4 |
| AUTRE, souhait | 2 |
| AUTRE, interrogatif | 1 |
| Autre confusion | 2 |

Ces catégories sont dérivées automatiquement des labels et modalités avec
assistance IA. Elles décrivent les confusions, pas leurs causes cognitives,
et ne sont pas présentées comme une adjudication humaine indépendante.
Une validation humaine des catégories causales reste à faire si exigée.

## Fiabilité et sélection existante

Les exports du 21/11 ne conservaient que les argmax. Les probabilités seed 42
ont donc été recalculées localement sur CPU, hors réseau, sans apprentissage,
sur texte brut (256 tokens). Les 120 argmax reproduisent exactement les
prédictions archivées ; sinon l'export aurait été refusé. Ce rejeu du test
connu n'est pas une nouvelle validation indépendante. Aucun calibrateur ajusté.

| Indicateur seed 42, n=120 | Valeur |
|---|---:|
| Exactitude | 0,7917 |
| Confiance maximale moyenne | 0,8294 |
| ECE, 10 intervalles de largeur égale | 0,0660 |
| Brier multiclasses, somme sur les 3 classes | 0,2726 |
| AUROC de la confiance pour classer les décisions correctes | 0,8589 |

La confiance moyenne dépasse l'exactitude d'environ 0,038. L'ECE ponctuelle
sur ce petit test majoritairement synthétique ne certifie pas la calibration.
Le Brier multiclasses (somme, étendue 0–2) n'est pas directement comparable au
Brier binaire du Lot B ou du verdict. Pas d'IC calculé pour ces indicateurs.

Le filtre déjà déployé exige AFFIRMATION argmax et P(AFFIRMATION) ≥ 0,5 :

| Filtre isolé, sans extraction ni verdict | Retenues | Précision AFFIRMATION | Rappel AFFIRMATION |
|---|---:|---:|---:|
| AFFIRMATION argmax seul | 73 | 0,8219 | 0,9524 |
| Filtre existant, seuil 0,5 | 65 | 0,8769 | 0,9048 |

Le seuil écarte 8 prédictions AFFIRMATION, dont 3 affirmations de référence.
Ce compromis précision/rappel est décrit, sans nouveau seuil choisi sur le test.
Un rejet Model 1 ne constitue pas une abstention du verdict final : la phrase
n'est pas envoyée au retrieval/NLI. Aucune garantie de contrôle du risque.

## Question de recherche et robustesse

EXP-B-013 traite la comparaison règles linguistiques / encodeur en tunisien :
sur 60 textes tunisiens communs du test, macro-F1 **binaire** Lot B = 0,707,
XLM-R = 0,816 ± 0,030 ; différence Lot B − XLM-R = −0,109 ± 0,030, non établie
pour chaque seed. Le sous-groupe tunisien en lettres arabes (n=18) présente
un écart −0,365 ± 0,032 établi pour les trois seeds selon le protocole du Lot B.
Ce résultat est attribué à EXP-B-013, pas à une nouvelle mesure exécutée ici.
Il reste distinct de la macro-F1 à trois classes du tableau précédent.

Le jeu de paraphrases humaines indépendant du Model 1 n'est pas disponible
(confirmation d'Achref le 02/12). **Robustesse aux paraphrases humaines : non
mesurée.** Les perturbations ou réécritures IA ne remplacent pas cette mesure.
L'ablation raw/normalisé d'EXP-C-007 reste un résultat historique différent :
0,7108 contre 0,6671, baisse non établie (p=0,188).

## Limitations à cinq dimensions

1. **Données et annotation** : test majoritairement synthétique, un annotateur,
   historique de génération incomplet ; 8 autres textes de provenance à préciser.
2. **Langue et domaine** : petits groupes ; arabizi faible ; source éditoriale
   et sujet non documentés suffisamment pour mesurer leurs biais.
3. **Évaluation** : réanalyse post hoc du test déjà connu ; pas de nouveau jeu
   indépendant ni paraphrases humaines ; comparaisons exploratoires multiples.
4. **Confiance et usage** : probabilités non calibrées ; pertes de rappel du
   filtre ; aucune déduction sur la vérité ni sur le risque en production.
5. **Explicabilité et intégration** : catégories d'erreurs mécaniques sans
   validation humaine indépendante ; la démo illustre le parcours, pas une
   nouvelle mesure de performance. Les rejets arabizi peuvent bloquer toute la suite.

## Reproduction et clôture du périmètre

`models.evaluation.audit_model1_gold` lit les trois CSV id/label_predit et le
corpus privé ; `models.evaluation.export_model1_probabilities` rejoue seulement
seed 42, hors réseau, si les probabilités manquent. Les commandes sont dans
`docs/model1_reproducibility.md`. Les tableaux agrégés sans IDs/textes sont
conservés dans `docs/report/model1_gold_aggregates.json` ; les sorties détaillées
restent ignorées par Git. Les tests ne lisent que des données fictives.

Le dossier d'audit est livré avec ses limites. La robustesse humaine, les biais
par sujet/source et une validation humaine des catégories ne sont pas déclarés
terminés. Leur absence doit rester visible dans le rapport et la soutenance.
