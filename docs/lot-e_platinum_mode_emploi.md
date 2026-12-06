# Platinum — mode d'emploi hors ligne

Ces commandes préparent les mesures du protocole
[Platinum](lot-e_protocole_platinum.md). **Aucun résultat réel n'est fourni.**
Pas de GPU ni d'API externe pour ces outils ; scikit-learn est déjà dans requirements.txt.
Conserver les fichiers d'entrée dans `data/interim/platinum/` et les sorties dans
`evaluation/results/platinum/` (ignorés par Git). Ne jamais ajouter ces dossiers au commit.

## A. Ce qu'Achref doit recevoir pour la calibration

De Hadil, par canal privé : CSV des sorties figées d'une même configuration,
manifeste (commit, corpus, modèles, prompt, graines, éventuels replis) et références
validées. Dev sert au calibrateur ; le nouveau test reste inaccessible jusqu'au gel.
Un résultat historique descriptif ne remplace pas ce nouveau test.

Pour le CSV annoncé par Hadil (dev + Tunifact test v1), préciser dans tout bilan
et tout JSON associé : **test historique déjà utilisé, analyse descriptive**.
Le dev annoncé contient 30 verdicts et peu de niveaux d'incertitude ; rapporter
les points/plateaux obtenus plutôt qu'une précision probabiliste non démontrée.
ECE de cet outil = **10 intervalles** ; EXP-D-021 utilisait **5 intervalles** :
ne pas comparer directement les deux valeurs comme un gain de calibration.

En-tête CSV, sans textes :

```csv
id,article_id,split,configuration,uncertainty,reference,prediction
```

Consigner le nombre de phrases soumises, filtrées par Model 1, invalides, en repli
et disposant d'un indicateur NLI. Le CSV mesure cette dernière population ; ne
pas extrapoler ses résultats à tous les textes entrés dans l'application.
Les mêmes labels sont utilisés pour les références et les prédictions :
VRAI, FAUX, TROMPEUR, PREUVES_INSUFFISANTES.
Utiliser le point décimal pour les nombres dans les CSV.

Depuis la racine du dépôt, après gel et validation du protocole :

```powershell
python -X utf8 -m evaluation.platinum calibration `
  --input data/interim/platinum/verdicts_figes.csv `
  --output evaluation/results/platinum/calibration.json
```

Le JSON conserve les agrégats, le calibrateur numérique et les empreintes,
sans textes, IDs de cas ou noms de participants. Il reste privé par défaut.
La réussite de la commande ne signifie pas que la calibration améliore le système.
Comparer Brier et ECE avant/après, les IC des différences et les effectifs ;
l'AUROC n'est pas une mesure de calibration. Lire les critères d'adoption du protocole.
L'interface conserve « indicateur, non calibré » tant qu'aucune adoption n'est validée.

## B. Préparer l'étude avec des humains

Avant de lancer : participants volontaires, cas admissibles et références
arbitrées, consentement, durée maximale, matériel et procédure fixés.
Choisir des nombres pairs de participants et de cas. Exemple de **planning**
avec des identifiants fictifs à remplacer ; ce ne sont pas des données d'étude :

```powershell
python -X utf8 -m evaluation.platinum schedule `
  --participants participant_01 participant_02 participant_03 participant_04 `
  --cases cas_01 cas_02 cas_03 cas_04 cas_05 cas_06 `
          cas_07 cas_08 cas_09 cas_10 cas_11 cas_12 `
  --output data/interim/platinum/planning.csv
```

Chaque humain voit chaque cas une seule fois, dans une seule condition.
Distribuer seulement sa séquence, sans références ni autres réponses.
Séparer les cas d'entraînement de ceux de l'étude. Les cas ne doivent pas avoir
été vus pendant la répétition de la démo par les participants concernés.

Le coordinateur complète les observations réellement recueillies :

```csv
participant_id,case_id,order,condition,seconds,prediction
```

Les quatre premières colonnes viennent du planning, sans réattribution.
`condition` = manual ou assisted ; `seconds` = temps humain total strictement positif.
Le fichier de références, caché aux participants, contient :

```csv
case_id,reference
```

```powershell
python -X utf8 -m evaluation.platinum study `
  --schedule data/interim/platinum/planning.csv `
  --observations data/interim/platinum/observations.csv `
  --references data/interim/platinum/references.csv `
  --output evaluation/results/platinum/utilite.json
```

La commande refuse une étude incomplète ou un planning déséquilibré. En cas
d'abandon, préserver la trace et documenter un amendement avant une nouvelle
analyse ; ne pas supprimer après coup les participants qui ont de mauvais scores.
Les différences de temps et taux d'erreur sont assisté − manuel ; un temps
négatif est favorable. Le gain relatif est positif si le temps diminue.
Les IC sont bootstrapés par participant, pas par réponse indépendante.
L'absence de différence établie sur les erreurs n'est pas une preuve de sécurité.

## C. Contrôles et diffusion

```powershell
python -m pytest tests/test_platinum.py -q
python -m ruff check .
git diff --check
```

Les tests sont entièrement fictifs : ils ne mesurent ni Falcon, ni des humains.
Le logiciel ne certifie pas l'identité des annotateurs, leur indépendance, les
droits des sources ou l'authenticité des observations : ces preuves restent à joindre.
Tous les outils refusent d'écraser une sortie existante. Une nouvelle sortie
ne doit pas servir à sélectionner le meilleur passage du test.

Après les mesures validées : compléter le rapport, obtenir la relecture et
examiner un paquet public contenant uniquement les éléments autorisés.
Ne publier aucun corpus, planning, observation individuelle ou trace par cette commande.

## Message prêt à envoyer — aucune transmission effectuée

**Objet : Platinum NewsCheck TN — fichiers et validations nécessaires côté Lot E**

Bonjour à tous,

J'ai préparé le protocole et les outils hors ligne pour la calibration et l'étude
d'utilité. Aucun nouveau score réel n'est encore annoncé.

Hadil, pouvons-nous fixer la configuration du verdict et préparer les sorties
dev/test, leurs références et le manifeste, pour calibrer l'indicateur NLI sans
utiliser le test pour le réglage ? Les rejets Model 1 et replis seront comptés à part.

Ghofran et Oumaima, pouvons-nous confirmer le jeu trilingue admissible, les droits
de diffusion, les références arbitrées et les volontaires pour l'étude humaine ?
La répartition de mes 25 cas reste à confirmer.

Oumaima et Wiem, la PR #55 reste à relire. Les limites Gold non mesurées y sont
explicites ; elles ne sont pas levées par la préparation Platinum.

Avec l'encadrante, confirmons aussi le périmètre du module quantique et de la
généralisation à un second jeu. Nous pourrons ensuite geler le protocole commun,
exécuter les mesures et compléter le rapport avec les résultats réellement obtenus.

Merci,
Achref
