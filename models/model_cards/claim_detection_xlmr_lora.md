# Model Card — Model 1 : détection d'affirmations vérifiables

## Résumé

Ce modèle classe une phrase en `AFFIRMATION`, `OPINION` ou `AUTRE`. Dans le
pipeline NewsCheck TN, seule une prédiction `AFFIRMATION` avec une probabilité
d'au moins 0,50 est transmise aux étapes retrieval et NLI. Ce n'est ni un
fact-checker ni un modèle de véracité : une affirmation fausse peut être
`AFFIRMATION`.

## Modèle et entraînement

- Base : `FacebookAI/xlm-roberta-base`.
- Adaptation : PEFT / LoRA, rang 8, alpha 16, dropout 0,1, modules `query` et
  `value`.
- Tâche : classification de séquences à trois classes.
- Longueur maximale : 256 tokens ; 8 époques ; learning rate `2e-4` ; batch 8.
- Checkpoint utilisé par défaut dans l'API : `claim_detection_xlmr_lora_seed42`.
  Ce choix est fixé avant l'évaluation finale : il ne sélectionne pas le seed
  gagnant sur le test gelé.

## Données

Le corpus privé `claim_detection_600.jsonl` contient 600 phrases annotées pour
le Model 1 : 316 `AFFIRMATION`, 93 `OPINION`, 191 `AUTRE`. P061–P600 (540 textes)
sont synthétiques, générés avec ChatGPT puis annotés par Achref. La version,
les dates et les consignes précises de génération n'ont pas été retrouvées.
La provenance des 60 premiers textes reste à documenter séparément ; le mot
« original » dans les métadonnées ne prouve pas une origine éditoriale.
Le test contient 112 textes synthétiques sur 120. Aucun kappa indépendant
du corpus A1 ne doit être attribué à ces 600 labels sans correspondance établie.
Le jeu de test est figé à 120 exemples dans
`data/splits/claim_detection_multiclass_600_seed42.json`. Pour chaque seed,
les 480 exemples restants sont séparés en 408 entraînement et 72 validation.

Les langues attendues sont le français (FR), l'arabe standard (AR) et le
tunisien (TN, arabe ou arabizi). Les 60 phrases dont la métadonnée source était
générique `original` ont été ajoutées explicitement dans la table
`MANUAL_LANGUAGE_METADATA` du script de préparation. Cette révision est
traçable, sans modification du texte ou du label original.

## Résultats connus

Évaluation macro-F1 à trois classes sur le même test gelé de 120 phrases :

| Système | Macro-F1 |
| --- | ---: |
| TF-IDF caractères (3–5) + régression logistique | 0,6435 |
| Embeddings MiniLM figés + régression logistique | 0,6350 |
| XLM-R + LoRA — seed 42 | 0,7108 |
| XLM-R + LoRA — seed 123 | 0,7715 |
| XLM-R + LoRA — seed 2026 | 0,7250 |
| XLM-R + LoRA — moyenne ± écart-type | 0,7357 ± 0,0317 |

Résultats XLM-R par langue, moyenne ± écart-type sur trois seeds : FR
0,9148 ± 0,0000 ; AR 0,6882 ± 0,0185 ; TN 0,6863 ± 0,0567. Le bootstrap apparié
seed42 contre TF-IDF donne +0,0673 [−0,0468 ; 0,1860], p = 0,254 : l'amélioration
observée n'est pas statistiquement significative sur 120 exemples.

## Audit Gold descriptif (EXP-C-018, 02/12/2026)

- Tunisien par écriture, moyenne ± écart-type sur trois seeds : lettres arabes
  0,8330 ± 0,1115 (n=18), arabizi 0,4900 ± 0,0273 (n=28), mixte 0,7077 ± 0,1006 (n=18).
- Seed 42 : OPINION F1=0,500, rappel=0,421 ; registre privé de 30 erreurs distinctes
  (25 seed 42 + 5 seed 2026), catégories mécaniques proposées avec assistance IA,
  pas une adjudication humaine indépendante.
- Probabilités seed 42 rejouées hors réseau, 120 argmax historiques identiques :
  exactitude 0,7917, confiance moyenne 0,8294, ECE10 0,0660, Brier multiclasses
  (somme) 0,2726, AUROC des décisions correctes 0,8589. **Non calibré** ; descriptif
  sur un test déjà connu, pas une nouvelle validation indépendante.
- Filtre existant P(AFFIRMATION)≥0,5 : 65/120 retenues ; précision 0,8769,
  rappel 0,9048. Trois affirmations de référence perdues par rapport à l'argmax seul.
  Aucun seuil changé ; rejeter une phrase ne constitue pas un verdict d'abstention.
- Paraphrases humaines, biais par sujet et source éditoriale : **non mesurés**.

Méthode, cinq dimensions de limites et tableaux :
[audit détaillé](../../docs/report/04_model1_audit_gold.md).

## Utilisation prévue

- Aider à prioriser les énoncés vérifiables dans NewsCheck TN.
- Français, arabe standard et tunisien, sous réserve de validation par langue.
- L'API charge le checkpoint local indiqué par `CLAIM_DETECTOR_CHECKPOINT` ou,
  par défaut, `models/checkpoints/claim_detection_xlmr_lora_seed42`.

## Limites et risques

- Petit corpus (600 exemples) : les résultats peuvent varier selon la division
  ou la formulation.
- Les performances TN sont particulièrement sensibles au dialecte, à l'arabe
  mélangé et à l'arabizi.
- Une annotation erronée ou ambiguë se propage au modèle; les labels originaux
  doivent être validés par les responsables de l'annotation.
- Ne pas utiliser comme verdict factuel, source journalistique, ou décision à
  enjeu élevé sans vérification humaine et sources.

## Reproductibilité et suivi

Les commandes d'entraînement sont dans
`models/encoders/train_xlmr_claim_detection.py`; l'évaluation détaillée et le
fichier de 30 erreurs sont générés par
`models/encoders/evaluate_claim_detection.py`. Les paramètres et scores sont
aussi consignés dans `experiments.md`.

Le modèle est entraîné sur texte brut. Dans l'API, le texte brut est utilisé
pour l'inférence Model 1 ; le texte normalisé reste réservé aux étapes
linguistiques et de retrieval. Cette séparation garantit que l'inférence
correspond au protocole d'évaluation.
