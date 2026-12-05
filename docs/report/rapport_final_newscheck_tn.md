# NewsCheck TN — Détection d'affirmations vérifiables et vérification assistée (FR / AR / Tunisien)

**Module :** Traitement Automatique des Langues (NLP) — ESPRIM  
**Projet :** P4 — NewsCheck TN  
**Équipe :** 6 membres — Lots A1 (Données), A2 (Normalisation & langue), B (Analyse linguistique), C (Modèles & NLI), D (RAG & verdicts), E (Intégration, API, tableau de bord & audit)  
**Date de consolidation :** 1er décembre 2026

---

## Résumé

La vérification automatique de l'information dans l'espace médiatique tunisien se heurte à deux verrous majeurs : le multilinguisme mêlé (français, arabe standard moderne et dialecte tunisien en écriture arabe ou en *arabizi* latin) et la propension des grands modèles de langue (LLM) à produire des verdicts plausibles mais non fondés sur des preuves vérifiables. **NewsCheck TN** répond à ces deux verrous par un pipeline modulaire et traçable en cinq étapes : (1) normalisation linguistique et identification de la langue et de l'écriture, (2) extraction linguistique d'affirmations (sujet-prédicat-objet, modalité, coréférence) et filtrage de vérifiabilité (*check-worthiness*), (3) recherche hybride de preuves (BM25 + embeddings denses + option cross-encoder), (4) inférence en langage naturel (NLI) déterminant la position de chaque preuve (`supports`, `refutes`, `neutral`), et (5) génération d'un verdict argumenté par LLM ouvert local contraint aux passages retrouvés, avec citations vérifiées, estimation d'incertitude et abstention en l'absence de preuves suffisantes.

L'évaluation couvre l'ensemble des paliers **Bronze**, **Silver** et **Gold**, assortie d'une reproduction publique sur **FEVER** (`EXP-C-017`, Recall@5 BM25 `0.819`, mise en évidence du biais d'hypothèse par ablation `claim-only`), de comparaisons multi-graines avec intervalles de confiance bootstrap à 95 %, d'audits humains de fidélité et d'invention de faits (`EXP-D-016`), d'un protocole de validation de LLM-juge (`EXP-D-017`), d'études de robustesse par invariance (`EXP-A2-016`, `EXP-B-014`, `EXP-E-002`) et d'audits de biais et de calibration (`EXP-B-015`, `EXP-C-014`, `EXP-D-021`, `EXP-E-002`). Les résultats montrent que la contrainte par le contexte élimine les identifiants de citations inventés (`0` citation hors contexte), mais ne suffit pas à garantir la fidélité sémantique des explications (`10/21` verdicts fidèles pour `17/21` exacts dans `EXP-D-016`).

---

## 1. Introduction et problématique

### 1.1 Contexte tunisien et défis NLP

La circulation de l'information en Tunisie combine, parfois au sein d'un même article ou commentaire de réseau social, trois variétés linguistiques et deux systèmes d'écriture : le **français** (FR), l'**arabe standard moderne** (MSA / AR) et le **dialecte tunisien** (TN), rédigé soit en caractères arabes, soit en **arabizi** (transcription latine enrichie de chiffres tels que `3` pour ع, `7` pour ح, `9` pour ق, `8` pour غ). Les outils NLP génériques sont conçus pour des langues à fortes ressources et peinent dès que l'énoncé combine dialecte, alternance codique (*code-switching*) et orthographe non standardisée.

Par ailleurs, la vérification factuelle ne se résume pas à un classifieur binaire « vrai / faux » :
1. **Distinguer le fait vérifiable de l'opinion** : une phrase subjective, un souhait ou une question rhétorique ne relèvent pas de la vérification factuelle.
2. **Retrouver des preuves pertinentes** dans un corpus multilingue où l'affirmation peut être formulée en tunisien (voire en arabizi) tandis que la source de vérification existe en arabe standard ou en français.
3. **Rendre chaque verdict traçable** : un LLM non contraint peut produire un verdict convaincant sans preuve ou inventer des chiffres absents des sources. Le système doit imposer des citations vérifiables, exposer son incertitude et s'abstenir lorsque la base ne permet pas de trancher.

### 1.2 Architecture bout-en-bout et contrats de données

Le dépôt est structuré comme un monorepo Python gouverné par un contrat de données unique défini dans `common/schemas.py` (`Document`, `Claim`, `Evidence`, `StanceResult`, `Verdict`), garantissant l'indépendance de développement entre les six lots tout en assurant une intégration continue vérifiée par `ruff` et `pytest`.

```
Texte brut (FR / AR / TN / arabizi)
   │
   ▼  [Lot A2 — normalization/]
Document(raw_text, text, lang ∈ {fr, ar, tn, unk}, script)
   │
   ▼  [Lot B — linguistic_analysis/]
Extraction linguistique : SPO, modalité, coréférence, titre/corps
   │
   ▼  [Lot C — models/ (Model 1)]
Filtrage check-worthiness : AFFIRMATION / OPINION / AUTRE (TF-IDF, XLM-R + LoRA)
   │
   ▼  [Lot D — rag_llm/retrieval/  ◄── Corpus de preuves Lot A1]
Retrieval hybride : BM25 + multilingual-e5-base (RRF k=60) + option bge-reranker-v2-m3
   │
   ▼  [Lot C — models/nli/ (Model 2)]
NLI par paire (affirmation, preuve) : supports / refutes / neutral (Bronze / mDeBERTa-v3)
   │
   ▼  [Lot D — rag_llm/]
Verdict argumenté : LLM ouvert local (Falcon-H1-3B JSON / Aya 8B) + gabarit de repli + incertitude NLI
   │
   ▼  [Lot E — pipeline.py, api/, frontend/, evaluation/]
API FastAPI (/check/detail, /verdict/detail, /health), interface web & tableau de bord Streamlit
```

### 1.3 Questions de recherche traitées

Conformément au cahier des charges, le projet adresse les trois questions de recherche suivantes :
- **QR1** : *La détection d'affirmations par dépendances et modalité rivalise-t-elle avec un encodeur fine-tuné en tunisien ?* (traitée dans `EXP-B-013`).
- **QR2** : *Contraindre le LLM aux preuves retrouvées supprime-t-il les preuves inventées, et à quel coût en abstention ?* (traitée dans `EXP-D-009`, `EXP-D-010`, `EXP-D-015`, `EXP-D-016`, `EXP-D-018`).
- **QR3** : *Le NLI multilingue transfère-t-il vers des paires affirmation tunisienne / preuve française ?* (`EXP-C-012` : mesure sur un nouveau jeu humain rapportée dans la PR #54, encore non fusionnée ; limites et provenance distinguées des anciens jeux IA).

---

## 2. Données (Lot A1) et normalisation multilingue (Lot A2)

### 2.1 Constitution des corpus, guides et audits de qualité (Lot A1)

Le Lot A1 structure deux jeux principaux documentés par des Data Cards versionnées (`docs/data_card_v1.0_silver.md`, `docs/data_card_v1.2_silver_consolidee_proposition.md`), un guide d'annotation (`docs/annotation_guide_v1.1.md`) et un manifeste d'empreintes SHA-256 :

| Jeu de données | Effectif | Structure / classes | Partitions & contrôles |
|---|---:|---|---|
| **Corpus Model 1 — Détection d’affirmations** | 600 phrases, dont 540 synthétiques P061–P600 (ChatGPT, annotées par Achref) | AFFIRMATION 316, OPINION 93, AUTRE 191 ; provenance des 60 autres à compléter | 480 train+val / 120 test gelé (112 synthétiques) ; le kappa A1 ne valide pas ces labels sans correspondance établie |
| **Corpus NLI V6 (paires affirmation–preuve)** | 300 paires | `supports` (152), `refutes` (84), `neutral` (64) | Split par article (`nli_v3_by_article_seed42.json`) : 174 train, 33 val, 56 test, 37 brouillons exclus |
| **Jeu de test RAG / Verdicts (Tunifact v1)** | 21 affirmations, 84 passages | `vrai`, `faux`, `trompeur`, `preuves_insuffisantes` (9 FR, 7 AR, 5 TN) | Gel SHA-256 (`data/splits/lot_d_tunifact_v1.json`), 6 articles réservés hors entraînement NLI |
| **Jeu de dev RAG / Verdicts** | 20 affirmations (+ 10 hors sujet Gold) | 11 FR, 4 AR, 5 TN + 15 passages (`tests/fixtures/rag_llm/`) | Utilisé exclusivement pour la mise au point (prompt, abstention, INV `EXP-E-002`) |

**Audits de fuites et traçabilité (Gold A1).** Le script reproductible `scripts/audit_gold_a1_nli_v6.py` (testé dans `tests/test_audit_gold_a1_nli_v6_content.py`) vérifie l'absence totale de fuite exacte entre train, validation et test NLI sur cinq variables : `claim_id`, `evidence_id`, texte normalisé des affirmations, texte normalisé des preuves et `article_id` reconstruit (`0` chevauchement inter-partitions ; 6/6 articles réservés au Lot D confinés au test). L'audit documente en toute transparence trois limites structurantes :
1. **Couverture linguistique NLI** : le test NLI V6 contient `31` paires `ar/ar` et `25` paires `fr/fr`, mais **`0` paire explicitement tunisienne** et **`0` paire `fr/ar`**, interdisant toute conclusion directe sur le transfert cross-lingue tunisien/français.
2. **Réconciliation historique A1** : la comparaison entre la version historique du corpus de 600 phrases et la version humaine finale révèle `199` différences d'étiquettes (`137` train, `29` val, `33` test) ; les évaluations menées sur l'ancienne version ne sont pas transposées automatiquement sur la nouvelle.
3. **Droits de redistribution** : les textes complets issus de plateformes tierces (TArC, Tunifact) restent privés hors dépôt GitHub (`data/interim/`, `.gitignore`), seuls les identifiants de splits et les empreintes SHA-256 étant versionnés.

### 2.2 Normalisation, identification de langue/script et bruit (Lot A2)

Le Lot A2 fournit le point d'entrée unique `normalize(text) -> Document` (`normalization/normalize.py`) en bibliothèque standard Python :
- **Normalisation orthographique** : unification des variantes arabes (`أ/إ/آ → ا`, `ة → ه`, `ى → ي`), suppression des diacritiques et du *tatweel*, tout en préservant intégralement les nombres (`29/29` cas numériques intacts dans `EXP-A2-011`).
- **Identification d'écriture et de langue** :
  - *Tunisien en écriture arabe* : lexique reproductible de `78` marqueurs dialectaux filtrés contre la presse arabe (`UD Arabic-PADT`) et règle de négation discontinue `ma...ch` (`EXP-A2-002`, `EXP-A2-004`).
  - *Arabizi* : détection des chiffres intralexicaux (`2, 3, 5, 6, 7, 8, 9`, `EXP-A2-008`) complétée par une régression logistique sur n-grammes de caractères `1–4` (`normalization/resources/arabizi_ngrams.json`), entraînée sur `73 601` textes avec liste de mots neutres incluant les toponymes tunisiens afin d'éviter le biais de sujet (`22 → 0` fausses bascules français→arabizi dans `EXP-A2-005`).
- **Détection de bruit par perplexité** (`normalization/perplexity.py`, `EXP-A2-010`) : modèles de langue 4-grammes de caractères interpolés (un par écriture, seuil au 95e centile du dev) signalant les textes corrompus sans jamais les supprimer (`AUC ≥ 0.99` sur bruit de lettres et mélanges ; limite connue sur encodage latin dégradé `AUC = 0.53`).

#### Résultats Bronze, Silver et Gold du Lot A2

| Expérience | Évaluation / protocole | Résultat principal | Décision |
|---|---|---|---|
| `EXP-A2-007 / 009` | Double annotation TSAC (100 AR + 100 latin), adjudication + 45 erreurs | $\kappa = 0.84$ (latin), $\kappa = 0.65$ (arabe) ; 45 erreurs en 10 familles | Référence dev figée |
| `EXP-A2-011 / 014` | Baselines triviales + bootstrap apparié (1 000 tirages) + 3 graines arabizi + courbe | `eval_30` : macro-F1 **`0.94`** vs `0.50` alphabet seul (`+0.45`, IC95 `[+0.34 ; +0.55]`, $p < 0.001$) ; régression logistique **`0.834 ± 0.001`** vs MLP `0.800 ± 0.091`, `0` fausse alerte sur `816` phrases FR | Régression logistique conservée (stable, interprétable) |
| `EXP-A2-012 / 013` | Ablation lexique + affixes + filtrage Leipzig 300K | Rappel `tn` `0.51 → 0.61` (précision `1.00`), mais `1` alerte sur `680` phrases PADT test | Non activé (critère strict `0` alerte presse) |
| `EXP-A2-016` (Gold) | Robustesse INV (10 perturbations de surface, dev) | Règles : **`1` bascule sur `1 314` textes perturbés** (`12/15` couples robustes, `0` échec d'idempotence) vs fastText fragile sur 5 perturbations latines | Règles validées robustes en surface |
| `EXP-A2-017` (Gold) | Baseline externe `fastText lid.176` | Macro-F1 fastText `0.185` (AR) / `0.250` (latin) vs règles **`0.628`** / **`0.831`** (`p < 0.001`) ; rappel `tn` fastText = `0` | Supériorité établie sur un identifiant générique |
| `EXP-A2-018` (Gold) | Audit des fuites par empreintes SHA-256 (5 jeux, 10 paires) | `0` doublon interne, `0` chevauchement inter-jeux (brut et normalisé) | Intégrité des splits confirmée |
| `EXP-A2-019` (Gold) | Accord humain indépendant (3 annotateurs sur 300 test + 2 sur 160 communs) | Oumaima–Hadil $\kappa = 0.784$ (`0.818` hors `x`), **Fleiss 3 annotateurs $\kappa = 0.538$** (`0.685` hors `x`, majorité ≥ 2/3 `97.0 %`) ; communs 160 $\kappa = 0.443$ | Guide validé entre annotatrices ; écart ann. 1 expliqué par l'absence de `x` |
| `EXP-A2-015 / 020` (Gold) | Cascade lexique → `UBC-NLP/MARBERTv2` (3 graines, test gelé 300 textes + presse neuve 2020) | Rappel `tn` **`0.898 ± 0.021`** (lexique seul `0.392`), précision **`0.952 ± 0.011`**, mais `8.4 %` fausses alertes presse neuve (seuil `≤ 1 %`) et `eval_30` `0.913` vs `0.943` | **Non intégrée** à `normalize.py` (2 critères sur 4 manquants ; hypothèse de biais de registre commentaires vs presse) |
| `EXP-A2-021` (Gold) | Biais (5 sources, longueur), calibration arabizi, abstention & INV digrammes | `0/680` PADT, `0/416` GSD ; biais longueur AR écart `0.408` vs latin `0.000` ; arabizi `ECE 0.056`, `AUROC 0.938` ; abstention $\delta = 3.0$ exactitude sélective `0.945` (rappel `tn` `1.000`) ; INV `P11` fragile (`9.8 %`) | Clôt les audits biais, calibration et abstention du Lot A2 |

---

## 3. Analyse linguistique et extraction d'affirmations (Lot B)

Le Lot B (`linguistic_analysis/`) extrait les propositions vérifiables, leurs triplets **Sujet-Prédicat-Objet (SPO)**, leur **modalité** (`assertif`, `conditionnel`, `rapporté`, `interrogatif`, `opinion`) et résout les **coréférences** locales en combinant deux modes : un mode **règles** léger (sans parseur neuronal) et un mode **parseurs** (`spaCy` FR + `Stanza` AR).

### 3.1 Progression expérimentale et ablations (`EXP-B-001` à `EXP-B-011`)

- Sur le jeu de mise au point `eval_30` (`EXP-B-001` à `B-007`), l'enrichissement du lexique verbal, du traitement des compléments circonstanciels et des verbes de parole élève le score SPO exact de `0.46` à **`0.909`** (règles) et **`0.864`** (parseurs), contre `0.000` pour la baseline positionnelle.
- L'ablation (`EXP-B-009`) identifie le module de factualité comme le contributeur le plus critique (`−0.324` de macro-F1 sur `eval_30` s'il est retiré) et les verbes de parole (`−5/22` triplets).
- Sur le jeu jamais vu `P061–P600` (`540` textes, `EXP-B-010`), le système gelé atteint un **macro-F1 de détection de `0.771` (IC95 `[0.733 ; 0.806]`)** contre `0.345` pour la baseline majoritaire (`Δ = +0.426`, IC95 `[+0.391 ; +0.460]`), avec un rappel élevé (`0.986`) et une précision de `0.714`, ainsi qu'un macro-F1 de modalité de **`0.734`**. Aucune différence significative n'est établie entre le mode parseurs et le mode règles (`+0.004`, IC95 `[−0.004 ; +0.013]`).

### 3.2 Question de recherche 1, robustesse INV et calibration (`EXP-B-013` à `EXP-B-015`)

- **QR1 (`EXP-B-013`, 112 textes du test commun Lot B / Lot C)** :
  - Globalement, l'extracteur linguistique (`0.803`) n'est pas statistiquement séparable de TF-IDF (`0.825`) ni de `XLM-R + LoRA` (`0.851 ± 0.015`).
  - Sur le sous-ensemble **tunisien total** (`n = 60`), l'écart Lot B (`0.707`) − XLM-R (`0.816 ± 0.030`) vaut `−0.109 ± 0.030` (non établi sur aucune graine isolée).
  - En revanche, sur le **tunisien en lettres arabes** (`n = 18`), l'encodeur fine-tuné domine nettement : **`−0.365 ± 0.032`**, écart statistiquement établi sur les **3 graines**. Les dépendances et lexiques suffisent pour le français et l'arabe standard normé, mais décrochent face à la variation morphosyntaxique du dialecte tunisien en écriture arabe.
- **Robustesse INV (`EXP-B-014`, 7 perturbations sur 540 textes)** : le système est parfaitement invariant à la casse et aux diacritiques (`Δ = 0`), peu sensible aux fautes (`−0.019`), mais vulnérable à la **suppression de ponctuation** (`Δ = −0.137`, IC95 `[−0.178 ; −0.097]`, `12 %` de changements), car la détection des questions sans mot interrogatif repose sur le point d'interrogation (`39/40` erreurs concentrées sur ce cas).
- **Calibration de la confiance (`EXP-B-015`)** : le score de factualité `c_f` présente une sous-confiance systématique (`−0.158`, `ECE = 0.158`, `Brier = 0.182`), tout en restant discriminant pour classer les erreurs (`AUROC = 0.681`, IC95 `[0.641 ; 0.718]`). Un recalibrage a posteriori (Platt / isotonique) ajusté sur les 47 textes d'accord du pilote réduit l'ECE en mode règles (`−0.045`), mais dégrade le score de Brier en mode parseurs (`+0.023`), conduisant à ne pas l'intégrer sans jeu de calibration plus large.

---

## 4. Modèles supervisés, NLI (Lot C) et reproduction FEVER

### 4.1 Model 1 : Détection d'affirmations vérifiables (3 classes)

Évalué sur le test gelé de `120` phrases (`data/splits/claim_detection_multiclass_600_seed42.json`, classes `AFFIRMATION`, `OPINION`, `AUTRE`), l'encodeur `FacebookAI/xlm-roberta-base` adapté par **LoRA** ($r = 8$, $\alpha = 16$, dropout `0.1`, modules `query`/`value`, 8 époques, `lr = 2e-4`) est comparé sur **3 graines** (`42, 123, 2026`) aux baselines TF-IDF et embeddings figés (`EXP-C-003` à `C-010`) :

| Modèle (Model 1) | Macro-F1 (test, $n = 120$) | FR | AR | TN |
|---|---:|---:|---:|---:|
| Classe majoritaire | `0.230` | — | — | — |
| Embeddings MiniLM figés + LR (`EXP-C-006`) | `0.6350 ± 0.0000` | — | — | — |
| TF-IDF caractères (3–5) + LR (`EXP-C-010`, Bronze) | `0.6435` | `0.58` | `0.48` | `0.70` (AR) / `0.55` (arabizi) |
| **XLM-R + LoRA (3 graines, Silver)** | **`0.7357 ± 0.0317`** | **`0.9148 ± 0.0000`** | **`0.6882 ± 0.0185`** | **`0.6863 ± 0.0567`** |

L'ablation `raw` vs texte normalisé (`EXP-C-007`) favorise le texte brut (`0.7108` vs `0.6671`, $p = 0.188$), justifiant l'inférence Model 1 sur `raw_text` dans l'API. Sur `120` exemples, l'écart apparié `seed42` contre TF-IDF (`+0.0673`, IC95 `[−0.0468 ; +0.1860]`, $p = 0.254$) reste non significatif statistiquement, ce qui reflète la taille modeste du test.

**Audit Gold Model 1 (EXP-C-018, descriptif).** L'arabizi reste faible :
macro-F1 0,4900 ± 0,0273 (n=28, trois seeds). Pour seed42, OPINION a F1=0,500
et rappel=0,421. Le rejeu hors réseau reproduit 120 argmax archivés : ECE10=0,0660,
AUROC des décisions correctes=0,8589 ; le modèle n'est pas déclaré calibré.
Le filtre existant à 0,5 conserve 65 phrases (précision AFFIRMATION=0,8769,
rappel=0,9048). Aucun seuil ni modèle changé. Paraphrases humaines et biais
par sujet/source éditoriale non mesurés. Détails et limites :
[audit Model 1](04_model1_audit_gold.md).

### 4.2 Model 2 : Inférence en langage naturel (NLI — `supports / refutes / neutral`)

Évalué sur le test gelé NLI v3 (`n = 56` paires : `25` FR, `31` AR, `0` TN, découpé strictement par article), le modèle multilingue `MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7` est affiné sur les `174` paires d'entraînement (`lr = 1e-5`, époque 1 sélectionnée sur `val`, 3 graines `42, 123, 2026`, `EXP-C-011`) :

| Modèle (Model 2 — NLI) | Macro-F1 (test, $n = 56$) | FR (25) | AR (31) | Inversions `supports ↔ refutes` |
|---|---:|---:|---:|---:|
| Classe majoritaire | `0.194` | — | — | — |
| NLI Bronze lexical (`EXP-C-009`, 6 règles) | `0.471` `[0.33 ; 0.59]` | `0.50` | `0.40` | `16 / 30` erreurs |
| Ablation `mDeBERTa-v3-base` sans pré-entraînement XNLI | `0.427 ± 0.044` | — | — | — |
| `mDeBERTa-v3-xnli` zero-shot (`EXP-C-008`, float32) | `0.798` `[0.67 ; 0.89]` | `0.78` | `0.78` | `1 / 11` erreurs |
| **`mDeBERTa-v3-xnli` affiné (Silver, `EXP-C-011`)** | **`0.809 ± 0.000`** `[0.689 ; 0.905]` | **`0.745`** | **`0.841`** | **`1 / 10` erreurs** |

**Enseignements Gold du NLI (`EXP-C-014` à `C-016`) :**
- Le checkpoint principal reste la graine 42 d'EXP-C-011, moteur `NLI_BACKEND=fine-tuned`. Les trois graines donnent les mêmes prédictions sur les 56 paires du test v3 ; cela ne constitue pas trois tests indépendants.
- L'ablation démontre le rôle décisif du transfert XNLI (`0.809` vs `0.427` sans pré-entraînement NLI sur 174 paires). Le gain de l'affinage sur le zero-shot reste toutefois non significatif (`+0.011`, IC95 `[−0.052 ; +0.071]`, $p = 0.40$).
- **Polarité (`EXP-C-016`)** : contrairement au NLI Bronze dont plus de la moitié des erreurs sont des inversions graves (`16/30`), les modèles neuronaux se trompent majoritairement vers la classe prudente `neutral` (`7/10` erreurs pour le modèle affiné, une seule inversion `NLI-P010`).
- **Biais par langue, source et sujet (`EXP-C-014`)** : aucun écart significatif établi (FR `0.760` vs AR `0.871`, écart `−0.111` `[−0.311 ; +0.090]` ; `tunifact.org` `0.833` sur 48 paires vs `nawaat.org` `0.750` sur 8 paires ; catégories thématiques confondues avec deux articles concentrant `25/56` paires).
- **Seuil d'abstention (`EXP-C-015`)** : sélectionné uniquement sur `val` (`33` paires), aucun seuil $\tau > 0$ ne dépasse la marge de décision (`+0.03`), conduisant à conserver $\tau = 0$.

**Transfert tunisien (`EXP-C-012`, résultats rapportés par Wiem dans la
[PR #54](https://github.com/SouissiOumaima/NewsCheckTN/pull/54), encore brouillon
et non fusionnée à la vérification du 05/12).** Les anciens jeux générés par IA
restent hors évaluation. Wiem indique un accord d'équipe du 01/12 pour un
nouveau jeu écrit humainement et vérifié par une autre personne ; une seule
mesure est rapportée, sans nouvelle exécution par le Lot E.

- Lettres arabes, n=46 : écart apparié de macro-F1 réécriture − original de
  −0,059 [−0,194 ; +0,064] pour l'affiné et +0,003 [−0,149 ; +0,154] pour le
  zero-shot. **Perte non établie, pas preuve d'équivalence ni de transfert garanti.**
- Arabizi, n=40 : perte rapportée de −0,291 pour l'affiné, établie selon le
  protocole de #54. Les effectifs réduits et la sélection des paires limitent la portée.
- Le contrôle `tag_lang` à 47,8 % signalé par Wiem doit être cité séparément de
  la performance NLI ; ce n'est pas un score de véracité.
- **Paraphrases NLI (`EXP-C-013`) : non mesurées.** Ces résultats du Model 2 ne
  comblent pas l'absence de paraphrases humaines du Model 1 dans EXP-C-018.

La provenance humaine déclarée de ce nouveau jeu ne constitue pas une
autorisation des transmissions externes décrites dans #54 ; les décisions
collectives correspondantes restent distinctes de la revue du code et des résultats.

### 4.3 Reproduction publique sur FEVER (`EXP-C-017`)

Pour satisfaire l'exigence Silver de reproduction d'un benchmark standard en anglais (Thorne et al., NAACL 2018), le module `evaluation/fever_benchmark.py` évalue les briques du dépôt sur les splits publics `copenlu/fever_gold_evidence` (`valid.jsonl` pour l'entraînement supervisé stratifié, `test.jsonl` stratifié équilibré $n = 600$, `200` exemples par classe, SHA-256 vérifiés) :

1. **Retrieval BM25 (`BM25Index`, 400 requêtes vérifiables sur 599 passages uniques)** :
   - **Recall@5 = `0.819`**, **Hit@1 = `0.662`**, **Hit@5 = `0.848`**, **MRR = `0.746`**, contre `0.006` pour la baseline aléatoire (`Δ R@5 = +0.813`, IC95 `[0.776 ; 0.851]`, $p < 0.001$).
2. **Classification NLI 3 classes (`supports / refutes / neutral`, $n = 600$, 3 graines `13, 42, 2026`)** :
   - Classe majoritaire : macro-F1 **`0.167`** (exactitude `0.333`).
   - NLI Bronze lexical (`models.nli.bronze`) : macro-F1 **`0.359`** (exactitude `0.420`).
   - **TF-IDF (mots 1–2 + caractères 3–5) + Régression Logistique (`claim + evidence`)** : macro-F1 **`0.478 ± 0.015`** (exactitude `0.480 ± 0.015`, `ECE = 0.065`, `Brier = 0.235`), en gain significatif sur le NLI Bronze (`+0.104`, IC95 `[0.051 ; 0.156]`, $p < 0.001$).
   - **Ablation `claim-only` (sans aucune preuve)** : macro-F1 **`0.488 ± 0.012`** (écart `full − claim-only = −0.021`, IC95 `[−0.066 ; +0.025]`, $p = 0.808$).

Cette ablation reproduit un résultat classique de la littérature FEVER (Schuster et al., EMNLP 2019) : un modèle sac-de-mots linéaire ne parvient pas à modéliser l'interaction croisée entre prémisse et hypothèse et exploite principalement les biais lexicaux de l'affirmation. Elle justifie directement l'architecture Silver de NewsCheck TN combinant retrieval hybride et encodeur cross-attention (`mDeBERTa-v3`).

---

## 5. Retrieval RAG, verdicts par LLM contraint et audit Gold (Lot D)

### 5.1 Du BM25 au retrieval hybride et au re-ranking cross-encoder

Sur le jeu de test gelé Tunifact v1 (`18` affirmations avec preuve sur `84` passages, `EXP-D-008` et `EXP-D-020`) :

| Méthode de recherche | Recall@5 (test v1) | MRR (test v1) | Écart R@5 vs référence | Décision |
|---|---:|---:|---|---|
| Aléatoire (`EXP-D-007`) | `0.060` | — | — | Baseline triviale |
| BM25 seul (`EXP-D-008`) | `0.411` | `0.630` | — | Palier Bronze |
| Dense seul (`multilingual-e5-base`) | `0.394` | `0.630` | — | Ablation |
| **Hybride RRF (`BM25 + e5-base`, `k = 60`)** | **`0.446`** | **`0.646`** | `+0.035` `[-0.022 ; +0.111]`, $p = 0.17$ | **Retenu par défaut (Silver)** |
| **Hybride + `bge-reranker-v2-m3` (`EXP-D-020`)** | **`0.565`** | — | **`+0.119`** `[+0.037 ; +0.211]`, **$p = 0.003$** | **Adopté en option** (`RERANKER=off` par défaut : 2 bonnes réponses arabizi perdues sur dev) |

### 5.2 Verdicts par gabarit vs LLM ouvert local contraint aux preuves

Les expériences `EXP-D-010` à `EXP-D-015` évaluent les générateurs de verdict (température `0.3`, prompt `v1` contraint aux passages fournis, 3 graines `13, 42, 2026`, aucune donnée envoyée à une API externe pour les systèmes officiels) sur les `21` affirmations du test gelé Tunifact v1 :

| Système de verdict | Exactitude (test, $n = 21$) | Macro-F1 | Abstention justifiée | Tunisien (5) | Citations invalides |
|---|---:|---:|---:|---:|---:|
| Classe majoritaire (« faux ») | `0.524` | `0.172` | `0.000` | — | — |
| Gabarit + NLI Bronze (`EXP-D-010`) | `0.286` | `0.219` | `0.667` | `0.00` | `0` |
| Gabarit + NLI affiné Lot C (`EXP-D-011`) | `0.524` | `0.404` | `0.667` | `0.40` | `0` |
| **Aya Expanse 8B (4-bit, officiel Silver, `EXP-D-010`)** | **`0.730 ± 0.028`** | `0.410 ± 0.016` | `0.000` | `0.80` | **`0`** |
| Falcon-H1-7B (4-bit, `EXP-D-013`) | `0.698 ± 0.027` | **`0.628 ± 0.083`** | **`1.000`** | `0.60` | **`0`** |
| **Falcon-H1-3B local Ollama + JSON (`EXP-D-015`)** | **`0.762 ± 0.048`** | **`0.600`** | — | **`1.00` (5/5)** | **`0`** (`96.8 %` JSON valides) |

L'expérience `EXP-D-011` révèle en outre un résultat contre-intuitif important : intégrer le NLI affiné dans le **gabarit de repli** l'améliore significativement (`+0.238`, $p = 0.031$, arabe `0.29 → 0.86`), mais **injecter les étiquettes NLI dans le prompt du LLM dégrade le verdict** (`0.714 → 0.619`, H2 rejetée), car le LLM tend à suivre aveuglément les erreurs du NLI sur l'arabizi.

### 5.3 Audit Gold : preuves inventées, LLM-juge, abstention et incertitude NLI

1. **Audit humain de fidélité et de faits inventés (`EXP-D-016`, test v1, 21 verdicts Falcon graine 42)** :
   - `17 / 21` verdicts sont exacts sur l'étiquette, mais **seulement `10 / 21` sont fidèles** aux passages cités, et **`8 / 17`** sont simultanément exacts et fidèles.
   - `29 / 39` citations (`74 %`) sont pertinentes ; **`6 / 21` verdicts contiennent des faits inventés** (éléments absents des passages fournis), et `3` verdicts ne citent que des passages hors sujet (dont `2` en arabizi).
   - Ce constat prouve que **l'exactitude sur l'étiquette surestime la fiabilité réelle** et justifie un contrôle systématique des citations.
2. **Validation du LLM-juge local (`EXP-D-017`, dev 30 verdicts Falcon)** :
   - Protocole pré-inscrit sur 2 moitiés indépendantes (`mise_au_point` / `mesure`, seuil de validation $\kappa \ge 0.60$) testant `Qwen2.5-3B-Instruct` (prompts v1, v2, v3) et `Qwen2.5-7B-Instruct`.
   - Sur la moitié `mesure`, le meilleur candidat (`Qwen2.5-3B`, prompt v2) obtient $\kappa = -0.03$ (IC95 `[−0.47 ; +0.40]`) en fidélité, `0.00` en invention et `0.00` en pertinence. L'accord entre trois annotateurs humains sur la fidélité s'est également révélé instable. **Conclusion scientifique rigoureuse :** le juge local n'est **pas validé** ; l'audit de fidélité reste humain et le guide d'annotation de la fidélité doit être affiné avant tout déploiement d'un juge automatique.
3. **Abstention (`EXP-D-018`, dev 20 affirmations + 10 phrases hors sujet X-FACT/TN)** :
   - Sans règle post-hoc, `Falcon-H1-3B` atteint déjà **`1.00` d'abstention justifiée** (`12/12` sur les 3 graines, exactitude globale `0.778 ± 0.051`, couverture `0.533`). La règle `R-abst` ne se déclenche jamais (`0` application) et n'est donc pas retenue.
4. **Incertitude dérivée du NLI (`EXP-D-021`)** :
   - Formule sans paramètre : $u = 1 - \text{soutien NLI des passages cités}$ (à partir des probabilités du NLI affiné du Lot C).
   - **AUROC** pour détecter un verdict faux : **`0.96`** (IC95 `[0.87 ; 1.00]`, dev $n = 30$) et **`0.82`** (IC95 `[0.63 ; 0.96]`, test v1 descriptif $n = 21$), mais `ECE = 0.33` sur le test. L'indicateur est **adopté** comme score de classement des verdicts risqués et affiché dans l'interface avec la mention explicite *« indicateur estimé par le NLI, non calibré »*.

---

## 6. Intégration, API, tableau de bord et audit Gold bout-en-bout (Lot E)

### 6.1 Plateforme, API FastAPI et observabilité

Le Lot E relie les cinq modules dans `pipeline.py`, l'API FastAPI (`api/main.py`) et l'interface web multilingue (`frontend/`) :
- **Endpoints principaux** : `POST /check`, `POST /check/detail` (trace complète : texte normalisé, langue, écriture, candidats, filtrage Model 1, passages retrouvés, positions NLI, verdicts, moteur effectivement utilisé, latences par étape), `POST /verdict/detail` et `GET /health` (exposant l'état de préchargement du NLI affiné et la configuration active).
- **Contrôle des replis et traçabilité** : lorsqu'une sortie LLM échoue au contrôle JSON ou aux citations, le système bascule automatiquement vers le gabarit du Lot D et affiche explicitement `verdict_engine.used = template` ainsi que la raison du repli, sans jamais masquer un repli derrière le nom du LLM.
- **Tableau de bord Streamlit consolidé (`evaluation/dashboard/app.py` et `evaluation/dashboard/data.py`)** : agrège dynamiquement le journal `experiments.md` et l'ensemble des fichiers JSON de `evaluation/results/` en quatre vues interactives (synthèse par lot/palier, métriques par langue FR/AR/TN, onglet dédié aux audits Gold/FEVER, comparateur de runs avec écarts Δ), adossé à une bibliothèque de métriques partagées complète (`evaluation/metrics.py` : macro-F1, Recall@k, MRR, abstention, validité des citations, fidélité, ECE, Brier, kappa de Cohen, bootstrap apparié, audit de biais par sous-groupe).

### 6.2 Audit Gold bout-en-bout : INV paraphrases, biais et calibration (`EXP-E-002`)

Le module `evaluation/gold_robustness_bias.py` exécute un audit reproductible combinant **20 paraphrases sémantiques multilingues** (FR/AR/TN conservant nombres, dates et polarité), un **audit de biais par sujet, type de source et écriture** et une **mesure de calibration** sur le pipeline lexical de référence (`BM25 + NLI Bronze + gabarit`, bootstrap 1 000 tirages, graine `20261201`) :

| Dimension d'audit (`EXP-E-002`, $n = 20$) | Résultat observé | Interprétation |
|---|---|---|
| **Retrieval INV (paraphrases)** | R@5 `0.667 → 0.694`, MRR `0.907 → 0.944`, Jaccard@5 `0.746` | Le retrieval BM25 reste globalement stable (`Hit@5 = 0.944`), mais ~25 % du top-5 change sous synonymie. |
| **Verdict INV (paraphrases)** | Exactitude `0.500 → 0.450`, macro-F1 `0.375 → 0.341`, **taux de bascule `0.350` (`7/20`)** | Forte fragilité du NLI lexical aux reformulations (FR `36 %`, AR `50 %`, TN `20 %`), confirmant l'intérêt du NLI neuronal. |
| **Citations & abstention** | Citations valides **`1.000`**, abstention justifiée **`1.000`**, précision sélective `0.667 → 0.778` | Garantie stricte de traçabilité : aucun verdict sans passage valide issu du corpus. |
| **Calibration (gabarit)** | `ECE = 0.200`, `Brier = 0.248` | Confiance du gabarit non calibrée (à afficher comme indice non probabiliste). |
| **Biais par sujet / source / écriture** | Écart max macro-F1 : sujet **`0.600`** (`services_publics 0.822` vs `education 0.222`), source **`0.135`** (`presse 0.389` vs `réseaux sociaux 0.254`), écriture **`0.333`** (`latin 0.500` vs `arabe/arabizi 0.167`) | Biais marqué en défaveur des formulations non normées (réseaux sociaux, arabizi) et des sujets courts. |

---

## 7. Synthèse des questions de recherche, éthique, limites et perspectives

### 7.1 Réponses aux questions de recherche

1. **QR1 (Dépendances/modalité vs encodeur fine-tuné en tunisien)** : Sur le jeu commun (`EXP-B-013`), les règles linguistiques rivalisent avec TF-IDF et XLM-R + LoRA sur l'ensemble global (`0.803` vs `0.851 ± 0.015`, écart non établi), mais décrochent significativement sur le **tunisien en lettres arabes** (`−0.365 ± 0.032`, établi sur les 3 graines). Un pipeline hybride combinant extraction linguistique interprétable et encodeur multilingue est donc pertinent.
2. **QR2 (LLM contraint : suppression des preuves inventées et coût en abstention)** : Contraindre le LLM par le contexte et un vérificateur de schéma supprime **100 % des identifiants de citations invalides** (`0` citation hors contexte dans `EXP-D-010` et `EXP-D-015`). En revanche, la contrainte ne suffit pas à éliminer les **faits inventés dans le texte explicatif** (`6/21` dans `EXP-D-016`, fidélité `10/21`), et le coût en abstention dépend fortement du modèle : `Aya 8B` ne s'abstient jamais (`0.00` d'abstention justifiée), tandis que `Falcon-H1-3B/7B` atteint `1.00` d'abstention justifiée au prix d'une couverture réduite (`0.533` sur dev dans `EXP-D-018`).
3. **QR3 (Transfert NLI multilingue vers affirmation tunisienne / preuve française)** : Le test officiel NLI v3 reste FR/AR (56 paires). Sur le nouveau jeu humain d'EXP-C-012, Wiem rapporte une perte non établie en tunisien écrit en lettres arabes (affiné : −0,059 [−0,194 ; +0,064], n=46) et une perte établie en arabizi (−0,291, n=40). Les IC contenant zéro ne démontrent pas une équivalence. Résultats attribués à la PR #54, encore non fusionnée ; EXP-C-013 reste non mesurée.

### 7.2 Risques, éthique et conformité

- **Traçabilité obligatoire** : le contrat `Verdict` interdit l'émission d'un verdict tranché sans citation issue du corpus retrouvé ; en cas de preuves absentes, contradictoires ou insuffisantes, le système bascule sur `preuves_insuffisantes`.
- **Affichage honnête de l'incertitude** : aucune probabilité non calibrée n'est présentée comme une certitude statistique ; l'interface qualifie explicitement l'indicateur NLI (`EXP-D-021`) de score de classement non calibré.
- **Sujets politiques et biais de sources** : le retrieval renvoie jusqu'à `5` passages et le gabarit déclenche une abstention en cas de conflit de polarité (`CONFLICT_MARGIN`). Les biais de concentration des sources (`tunifact.org` vs `nawaat.org`) et de domaines sont mesurés et documentés.
- **Respect des CGU et données personnelles** : la configuration de démo bloque les appels LLM externes (`LLM_ALLOW_EXTERNAL=0`, Ollama local). Cela ne prouve pas l'absence de toute transmission historique : les envois externes déclarés pendant le développement et l'exposition de données sur des branches historiques sont documentés séparément et restent soumis aux décisions collectives. Ne pas republier de textes privés dans le rapport.

### 7.3 Limites actuelles et feuille de route Platinum

Les principales limites identifiées par nos audits forment une feuille de route directe vers le palier **Platinum** :
1. **Élargissement des jeux de test humains** : porter les verdicts de référence fact-checkers de `21` (Tunifact v1) vers un nouveau test élargi (cible `100` affirmations FR/AR/TN, sans équilibre artificiel). EXP-C-012 est rapportée sur le nouveau jeu humain de #54 ; sa revue reste à terminer. EXP-C-013 et les paraphrases humaines du Model 1 restent non mesurées et nécessitent des jeux distincts admissibles.
2. **Translittération arabizi → arabe** : aujourd'hui identifié avec une forte précision (`F1 = 0.94`), l'arabizi n'est pas encore translittéré, pénalisant le retrieval lexical et le NLI sur les rumeurs en latin tunisien.
3. **Négatifs de presse pour MARBERTv2** : réentraîner la cascade tunisienne du Lot A2 avec des exemples négatifs de presse arabe standard afin de ramener les fausses alertes sous `1 %` tout en conservant un rappel dialectal proche de `0.90`.
4. **Calibration probabiliste et évaluation avec des vérificateurs humains** : recalibrer l'incertitude NLI (`EXP-D-021`) par *temperature scaling* sur un jeu de calibration dédié, et mener une étude utilisateurs chronométrée (gain de temps et réduction des erreurs humaines face à un outil de vérification assistée).

---

## Références principales

- Thorne, J., Vlachos, A., Christodoulopoulos, C., & Mittal, A. (2018). *FEVER: a large-scale dataset for Fact Extraction and VERification*. NAACL-HLT 2018.
- Schuster, T., Shah, D., Yeo, Y. J. S., Ortiz, D., Santus, E., & Barzilay, R. (2019). *Towards Debiasing Fact Verification Models*. EMNLP-IJCNLP 2019.
- Gupta, A., & Srikumar, V. (2021). *X-FACT: A New Benchmark Dataset for Multilingual Fact Checking*. ACL-IJCNLP 2021.
- Conneau, A., et al. (2020). *Unsupervised Cross-lingual Representation Learning at Scale (XLM-R)*. ACL 2020.
- Abdul-Mageed, M., Elmadany, A., & Nagoudi, E. M. B. (2021). *ARBERT & MARBERT: Deep Bidirectional Transformers for Arabic*. ACL-IJCNLP 2021.
- Wang, L., et al. (2024). *Multilingual E5 Text Embeddings: A Technical Report*.
