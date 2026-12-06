# Lot E — dossier de préparation Platinum

Achref (Lot E) — version du 05/12/2026, complément du 06/12/2026. **Préparation technique ; validation Platinum non acquise.**

## Contribution disponible

Le pipeline intégré expose les composants, les citations, les latences et les
replis. La démo Falcon locale et l'audit Gold restent documentés séparément.
L'outil `evaluation.platinum` ajoute deux possibilités hors ligne sans changer
l'API, les modèles ou l'affichage de confiance :

1. Ajuster sur dev un calibrateur isotone de l'indicateur d'erreur du verdict,
   l'appliquer à un test séparé et comparer ECE/Brier/AUROC avec IC appariés
   par article. Contrôles de séparation, de configuration et de valeurs.
2. Préparer un planning contrebalancé, puis analyser les temps et erreurs
   réellement observés chez des vérificateurs humains, avec IC par participant.
   Contrôle des observations manquantes, doublons et déviations du planning.

Les tests utilisent exclusivement des cas fictifs. Ils vérifient le logiciel,
pas l'utilité de NewsCheck ni la fiabilité de Falcon.
Le kit local de passation chronomètre les cas et exporte les décisions personnelles
sans afficher les références. Il n'inclut aucun participant ni cas réel par défaut.
Les observations non terminées explicites sont comptées comme échecs de tâche,
séparément des verdicts faux. Une observation absente n'est pas supprimée silencieusement.
Le bootstrap par participant ignore la variance entre cas et reste fragile avec 4 personnes.

## Précisions de calibration communiquées par Hadil (06/12)

Les sorties annoncées par le Lot D comprennent le dev et **Tunifact test v1**,
déjà utilisé au Silver et au Gold. Toute calibration évaluée sur ce test sera
**descriptive**, pas une nouvelle validation indépendante Platinum. Cette
qualification doit accompagner le JSON de résultats et les tableaux du rapport ;
le nom de fichier « test » ne prouve pas son caractère inédit.

Hadil indique un dev de **30 verdicts**, avec des incertitudes souvent à 0 ou 1.
Un calibrateur isotone sur un si petit ensemble risque d'être très grossier :
décrire le nombre de valeurs distinctes et les points/plateaux réellement ajustés,
sans prétendre à une estimation fine de probabilité. Aucune forme de calibrateur
ni aucun résultat réel n'est constaté ici tant que le CSV n'a pas été traité.

L'outil Lot E utilise **ECE à 10 intervalles fixes**. EXP-D-021 rapporte une
ECE à **5 intervalles**, dont 0,33 sur son test. Ces deux chiffres ne sont pas
directement comparables : toujours préciser le nombre d'intervalles, la cible
et la population. La comparaison avant/après doit utiliser les mêmes observations
et la même définition ; ne pas attribuer au calibrateur un gain causé par le binning.

## Registre des preuves à compléter

| Attendu | Preuve à joindre | État au 05/12 |
|---|---|---|
| Jeu FR/AR/TN publié | URL de diffusion, licence autorisée, Data Card, guide, annotations/arbitrages, SHA-256 | Non établi |
| Calibration de l'incertitude | Données dev/test figées, manifeste, Brier/ECE avant-après, IC, décision Lot D/équipe | Non mesurée par ce dossier |
| Étude d'utilité | Participants et protocole validés, observations réelles, temps/erreurs et IC, écarts documentés | Non réalisée |
| Généralisation | Jeu indépendant et mesure unique après gel, limites et comparaison | À confirmer/exécuter |
| Module quantique (grille commune) | Périmètre confirmé et comparaison s'il est applicable | À attribuer avec l'encadrante |
| Rapport atelier | Problématique, travaux liés, données/licences, méthode, résultats, discussion, limites, reproductibilité | Dossier préparé, résultats absents non remplacés |

Le score de confiance Model 1 et l'incertitude NLI du verdict ne sont pas le même
objet. Un audit ECE descriptif ne suffit pas à déclarer le système calibré.
Le temps de réponse du serveur ne mesure pas à lui seul le temps gagné par un humain.
Un test synthétique ou une vidéo de démonstration ne remplace pas une étude d'utilité.

## Conditions de clôture côté Achref

- Conserver les limites du dossier Gold Model 1 (#55 désormais fusionnée), sans les déclarer résolues.
- Fixer avec Hadil les entrées et la configuration de calibration ; recevoir les
  fichiers privés autorisés après gel, exécuter la mesure une seule fois sur le nouveau test.
- Organiser les sessions réelles avec le coordinateur, préserver l'indépendance
  des références et archiver les observations privées avec leurs empreintes.
- Intégrer les seuls agrégats validés au rapport ; décrire explicitement tout
  élément non mesuré, échec de calibration ou absence de gain d'utilité.
- Obtenir l'accord de diffusion et la relecture scientifique collective ; publier
  seulement les ressources dont les droits sont établis.

Protocole : [lot-e_protocole_platinum.md](../lot-e_protocole_platinum.md).
Commandes et message de coordination : [mode d'emploi](../lot-e_platinum_mode_emploi.md).

Le présent document ne prétend pas que ces dépendances ont été remplies.
