# Model 1 — Audit Gold des sorties figées

Date : 2026-12-02. Responsable : Achref, Lot C / Model 1.

Il s'agit d'une analyse descriptive, après consultation des résultats Silver,
pas d'une nouvelle évaluation indépendante ni d'un protocole préinscrit avant
le test historique. Aucun entraînement, choix de checkpoint, modification de
label, sélection de seuil ou intégration d'une nouvelle règle n'est autorisé
dans cette analyse. Seed 42 reste le checkpoint déployé.

## Données et contrôles

- Corpus privé de 600 lignes et split historique de 120 IDs.
- Exports privés des prédictions des seeds 42, 123 et 2026, déjà fournis au
  Lot B le 21/11 ; aucun texte dans les exports de prédictions.
- Vérifier unicité, labels, égalité exacte des IDs avec le split et empreintes.
- Rappeler la provenance : P061–P600 sont synthétiques, produits avec ChatGPT
  puis annotés par Achref ; version/date/consignes précises non retrouvées.
  Les 60 premières lignes ont une provenance distincte à documenter par A1.
  Ne pas assimiler le champ générique « original » à une source journalistique.

## Analyses fixées pour cette réanalyse

1. Macro-F1 à trois classes fixes et exactitude, globalement, par langue et
   écriture du tunisien ; trois seeds, moyenne et écart-type d'échantillon.
2. Écarts groupe − reste pour seed 42, IC bootstrap stratifié par groupe,
   1 000 tirages, graine 20261202. Groupes de moins de 15 : descriptifs sans IC.
   Comparaisons multiples exploratoires : pas de conclusion causale de biais.
3. Matrice de confusion et F1/rappel par classe. Registre de 30 erreurs
   distinctes par ID : priorité seed 42, puis 2026, puis 123, ordre des IDs.
   Catégories mécaniques à partir des labels et modalités ; proposées avec
   assistance IA, elles ne constituent pas une validation humaine des causes.
4. Si les probabilités ne sont pas déjà conservées, un export local hors réseau
   du checkpoint seed 42 peut les recalculer, sans entraînement. Les argmax
   doivent reproduire exactement les 120 prédictions archivées ; sinon arrêt.
   Ce rejeu est déclaré, il n'est pas une première mesure du test.
5. Fiabilité seed 42 : ECE (10 intervalles de largeur égale), Brier multiclasses,
   confiance moyenne et exactitude ; classement des décisions correctes par
   AUROC. Ces scores descriptifs ne calibrent pas le modèle.
6. Filtre existant : AFFIRMATION argmax et P(AFFIRMATION) ≥ 0,5. Rapporter
   passages retenus, précision et rappel de détection, sans modifier ce seuil.
   Un rejet du filtre n'est pas un verdict « preuves insuffisantes ».

## Question de recherche et limites à conserver

La comparaison règles du Lot B / Model 1 en tunisien est déjà mesurée dans
EXP-B-013 : 60 textes tunisiens communs, tâche binaire et trois seeds. Elle
reste distincte de la macro-F1 à trois classes sur les 120 textes du Model 1.

Les paraphrases humaines et les nouvelles données annotées ne sont pas
remplacées par des générations IA. Sans jeu indépendant validé, la robustesse
aux paraphrases humaines du Model 1 est non mesurée. Le biais par sujet et par
source éditoriale n'est pas quantifiable avec les seules métadonnées disponibles.
Ne pas attribuer au Model 1 la calibration du Lot B ou l'incertitude NLI du Lot D.

## Confidentialité et livrables

Entrées, probabilités et résultats détaillés dans des dossiers privés ignorés
par Git. Exports publics limités aux tableaux agrégés, méthode, empreintes et
limites ; aucun texte ni annotation privée à ajouter au dépôt. Le rapport et
la carte de modèle distinguent les mesures historiques des calculs de cet audit.
