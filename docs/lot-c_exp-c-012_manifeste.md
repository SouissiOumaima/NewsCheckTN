# EXP-C-012 — manifeste de la mesure unique (empreintes et comptes, aucune donnée)

Fichiers privés, non versionnés, conservés par Membre 4 (Wiem) pour la revue privée. Heures : date de modification des fichiers sur l'ordinateur de mesure, fuseau de cet ordinateur.

| Fichier (privé) | SHA-256 | Modifié |
|---|---|---|
| `data/interim/lot_c/nli/gold/reecritures_tn_v2_humain_gele.csv` | `1c91aa48f32bc14f44b5b7879fbd862677d3eb6582bbddc5526d00ff904797a5` | 2026-12-01T23:44:09+02:00 |
| `MESURE_FAITE_tn.json` (marqueur écrit avant la première inférence) | `74a2cb88dc0fbd2e2a11703d8f8a4fafca4a08705a099b8108884d4bc12294d1` | 2026-12-01T23:46:46+02:00 |
| `evaluation/results/lot-c_nli-gold_tn_test_20261201.json` | `34737ca14edbd6a0587131a4f79c61f03c3590b030cd2cc7157e40c8fa19464f` | 2026-12-01T23:46:46+02:00 |

## Commits

- `d49e303` : mise à jour du protocole, avant la construction du jeu ;
- `249f668` : gel (nom du fichier et SHA-256 dans `models/nli/gold_measure.py`), poussé avant la mesure ; code utilisé pour la mesure ;
- `0c98e69` puis `5c92ce2` : résultats et documentation, après la mesure.

## Effectifs

| Étape | Lettres arabes | Arabizi |
|---|---|---|
| Paires réécrites et vérifiées | 56 | 56 |
| Paires écartées (sens ou label = non : 8 sens, 4 label, dont 2 les deux) | −10 | −10 |
| Arabizi écartés par les vérificateurs, hors paires déjà écartées (8 au total, dont 2 déjà écartées) | — | −6 |
| **Gardées pour la mesure** | **46** | **40** |

`ia_utilisee` : vide sur les 56 lignes (ce n'est pas une preuve indépendante ; voir les confirmations écrites citées dans EXP-C-012).
