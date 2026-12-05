# Étude d'utilité NewsCheck - kit coordinateur et participants

État : outils prêts ; aucune session humaine réalisée par ce kit.
Complément proposé au protocole du 05/12, à valider avant les sessions.

## 1. Qui fait quoi

- Oumaima : 4 volontaires, disponibilité, expérience déclarée et pseudonymes p01-p04.
- Ghofran / équipe : 12 cas admissibles et références arbitrées, provenance et droits
  d'utilisation privée. Aucun cas déjà vu par les participants. Pas de référence affichée.
- Achref : vérification du planning, installation / préchauffage, suivi des incidents,
  récupération des exports et analyse. Le coordinateur ne suggère aucune réponse.
- Participants : décisions personnelles ; pas d'autre IA, pas d'échange de réponses.

Prévoir 60-75 minutes, deux entraînements distincts puis 12 cas par personne.
Le budget de 4 minutes est **indicatif** : l'outil signale le dépassement mais
continue de mesurer le temps réel. Ce choix doit être confirmé et figé avant
la session ; il remplace la proposition de limite stricte non encore validée.

## 2. Préparer les fichiers privés

Un JSONL de cas aveugles, une ligne par cas, champs autorisés seulement :
`case_id`, `text`, `lang` (fr/ar/tn), `topic` (facultatif).
Ne pas inclure le verdict, un commentaire d'arbitrage ou l'article de fact-checking
qui révèle directement la réponse. Le fichier de références reste séparé :
CSV `case_id,reference`, avec VRAI/FAUX/TROMPEUR/PREUVES_INSUFFISANTES.

Depuis la racine du dépôt (ou le dossier du kit décompressé) :

```powershell
python -X utf8 -m evaluation.utility_study prepare `
  --cases data/interim/platinum/cas_aveugles.jsonl `
  --participants p01 p02 p03 p04 `
  --output data/interim/platinum/session_01
```

Le dossier `coordinateur` conserve le planning et les SHA-256. Le dossier
`participants` contient l'HTML, son JavaScript et une fiche JSON par personne.
Chaque fiche ne contient que le parcours de cette personne, sans corrigé.
Envoyer seulement HTML + app.js + son JSON au participant, pas toutes les fiches.
Les formats et IDs sont contrôlés, mais les doublons sémantiques, le consentement
et les droits nécessitent une vérification humaine. Aucun de ces fichiers privés
ne doit être ajouté à Git ou à un service d'IA.

## 3. Déroulement d'une session

1. Noter commit, configuration, machine, corpus et disponibilité Internet. Décrire
   l'expérience des participants sous pseudonyme, sans coordonnées personnelles.
2. Démarrer NewsCheck sur le PC GPU de Hadil pour la condition assistée, sur
   `http://127.0.0.1:8000/app/`. Le lien n'est pas un accès au PC d'achref à distance.
   Le coordinateur vérifie /health puis préchauffe avec un entraînement distinct.
3. Fournir les mêmes moyens de recherche habituelle dans les deux conditions.
   Seule la condition assistée dispose en plus de NewsCheck. Ne pas confondre
   panne du système et erreur du participant : préserver les deux informations.
4. Ouvrir `outil_etude.html`, charger la fiche attribuée et confirmer la participation
   volontaire. Pour reprendre après une pause, charger sa sauvegarde JSON.
5. Cliquer « Démarrer le cas » : le texte apparaît et le chronomètre monotone démarre.
   Copier le texte si besoin. « Ouvrir NewsCheck » apparaît uniquement en mode assisté.
   L'absence de bouton ne verrouille pas un navigateur : le respect de la condition
   reste une consigne humaine, pas un contrôle technique inviolable.
6. Enregistrer la décision. Si le participant arrête sans décision, choisir
   « Cas non terminé » : aucun verdict n'est inventé. Un manque de preuve conclu
   par le participant reste une décision PREUVES_INSUFFISANTES, pas un abandon.
7. Les pauses se font entre cas, après export d'une sauvegarde. Ne pas suspendre
   le PC ni recharger la page pendant un cas. Une telle interruption rend le timing
   non exploitable sans décision documentée : ne pas reconstruire une durée fictive.
8. Exporter le CSV complet et la sauvegarde, transmettre en privé. Aucun score
   ou corrigé n'est affiché. Archiver les incidents et versions sans les masquer.

## 4. Fusion et analyse

```powershell
python -X utf8 -m evaluation.utility_study merge `
  --input data/interim/platinum/p01_complet.csv data/interim/platinum/p02_complet.csv `
          data/interim/platinum/p03_complet.csv data/interim/platinum/p04_complet.csv `
  --output data/interim/platinum/observations.csv

python -X utf8 -m evaluation.platinum study `
  --schedule data/interim/platinum/session_01/coordinateur/planning.csv `
  --observations data/interim/platinum/observations.csv `
  --references data/interim/platinum/references.csv `
  --output evaluation/results/platinum/utilite.json
```

Un `not_completed` explicite, sans verdict, compte comme échec de tâche ; son
temps réellement observé est conservé et son nombre est rapporté par condition.
Il n'est pas présenté comme un verdict factuellement faux. Un cas absent du CSV
reste une observation manquante : l'analyse complète est refusée, sans exclusion silencieuse.
Les anciens CSV sans colonne status restent compatibles et sont traités comme completed.

Les commentaires sont privés. Les agrégats ne contiennent ni textes, ni pseudonymes.
Les IC par participant ignorent la variance entre cas et sont très fragiles avec
4 personnes : ne pas généraliser à tous les utilisateurs ou nouvelles affirmations.
L'absence d'écart significatif sur les erreurs n'établit pas une non-infériorité.

## 5. Contrôles techniques et clôture

```powershell
python -m pytest tests/test_platinum.py tests/test_utility_study.py -q
node tests/test_study_ui.cjs
python -m ruff check .
```

Les essais logiciels fictifs ne remplacent pas les sessions humaines. Conserver
les fichiers de référence, planning, données, incidents et résultats sous SHA-256.
Après revue, intégrer les agrégats réellement mesurés au rapport et faire valider
la conclusion avec l'équipe / l'encadrante.
