# TAGADA ULTIMATE

IA de duel LeekScript 4. Version à budget réduit : [TAGADA_28.leek](TAGADA_28.leek).
Retour arrière : [TAGADA_ULTIMATE.leek](TAGADA_ULTIMATE.leek), sans le nouveau budget.
Le générateur `python -m src.tools.guard28` imprime le code autonome.
`python -m src.tools.trial28` compare le témoin et la variante anti-armure au niveau 97.
La recherche s’arrête à 18 % pour viser moins de 28 % avec les actions en cours.
Les contrôles ne peuvent pas interrompre un appel natif déjà lancé.
La boucle Potager compare le code au fichier à budget réduit et s'arrête dès
qu'un pic journalisé atteint 28 %. Voir [architecture](ARCHITECTURE.md) et [équipement](OPTIMAL_BUILD.md).

## Relancer hors ligne

Essais niveau 96 contre 19 profils physiques résistants, à équipement constant :

```bash
python -m src.tools.attrition 1851196114 3 attrition
python -m src.tools.attrition 1851196114 3 pierce
```

Le premier profil reprend les statistiques du duel étudié, pas le code privé.
Chaque essai compare à `select` et garde le Champion intact. Utiliser une nouvelle
graine de départ pour les séries suivantes. Le mode historique `ultimate final`
change aussi l'équipement : il ne valide pas à lui seul un changement de code.

Depuis la racine, utiliser Python 3.14, requests, python-dotenv, numpy, pytest, Java 25 et le moteur officiel. Le script `scripts/setup_generator.sh` prépare le moteur. Pour reproduire cette campagne, vérifier sa révision et le SHA-256 du JAR dans [les résultats](BENCHMARK_RESULTS.md).

```bash
python -m pytest -q
python -m src.tools.ultimate build
python -m src.tools.ultimate final
python -m src.tools.ultimate cycle --offset 10000
```

Le laboratoire écrit dans `.cache/` et refuse d’écraser une série. Changer le décalage entre campagnes. Les étapes individuelles sont `gear`, `train`, `more`, `advance`, `check`, `guard` et `final`. Le cycle propose une promotion après entraînement et vérification. Il ne modifie aucun compte. Renouveler les adversaires de validation avant de tirer des conclusions après plusieurs cycles.

## Progression et retour arrière

Après un changement de niveau, recalculer la première entrée du panneau à partir des champs total_* du profil, puces et armes comprises. Utiliser un fichier local avec `--panel`. La campagne fournie compare le remplacement de la puce 94 par la 22, et refuse une configuration initiale incompatible. Réviser cette liste lorsque l’inventaire change. Les statistiques effectives incluent déjà les composants.

L’ancienne IA est conservée sur le serveur. Pour revenir à la référence, sélectionner `tagada/tagadargb/main` et rééquiper Tranquillisant à la place d’Armure. Pour retrouver les sources originales sans toucher au répertoire courant, utiliser `git worktree add --detach ../tagada-reference 72e778f`. Les sauvegardes privées et rapports bruts restent hors Git.

## Reprise en ligne

`python -m src.tools.ultimate_snapshot ID` utilise les identifiants locaux du projet et écrit un point de reprise privé dans `.cache/snapshots/`. L’empreinte dépend du profil, de la réserve, du solde et du code d’entrée. Le fichier `reference.json` permet de refaire le comparatif de puces quand elles sont disponibles. La sauvegarde des dépendances de l’ancienne IA modulaire repose sur Git.

`python -m src.tools.ultimate_garden ID` reste en lecture seule par défaut. La boucle active requiert `--play` et, après une défaite ou un nul, l’identifiant du combat analysé via `--reviewed`. Elle utilise uniquement les adversaires proposés, vérifie les puces et le code, puis s’arrête au premier résultat négatif, à une erreur d’IA, au changement de niveau, en cas de changement du capital ou à l’épuisement du quota. Une requête de combat sans réponse laisse un marqueur pending. Vérifier l’historique avant de le lever. Aucun achat ni attribution de capital n’est automatisé.

## Laboratoire poison

```bash
python -m src.tools.poison_lab 150673843 12 0 1 2 3 4
python -m src.tools.poison_lab 98401 30 0 1
python -m src.tools.poison_lab 98501 10 0 5 6 7 8
python -m src.tools.poison_lab 98601 30 0 6
```

Le premier argument fixe la graine initiale, le deuxième le nombre de cartes par profil, les suivants les variantes. Le mode 0 reprend la livraison initiale avec Armure. Les neuf profils sont fixes. Les nouvelles graines mesurent donc la généralisation à la carte, sans garantir celle à de nouvelles IA.

## Essais de déplacement

```bash
python -m src.tools.spacing poison 100101 6 base six wait safe both bait both-14 both-34
python -m src.tools.spacing poison 100301 32 base both
python -m src.tools.spacing unseen 100401 10 base both
python -m src.tools.spacing poison 100701 30 base select
python -m src.tools.spacing unseen 100801 10 base select
python -m src.tools.spacing_report
```

Le rapport exige des séries complètes et un seul résultat par combinaison. Il refuse les erreurs, avertissements ou mesures d’opérations absentes et génère le CSV public à partir des seuls champs statistiques. Les empreintes des fichiers testés sur le serveur sont contrôlées dans `tests/ultimate/test_spacing.py`.

## Reconstituer une défaite

`python -m src.tools.duel_replay RAPPORT_LOCAL ID_ELEVEUR --maps 3` reprend la graine et les deux profils de combat, puis teste deux cartes adjacentes. Ajouter `--poison` pour donner la priorité au lance-flammes dans l’IA adverse de substitution. Le script écarte les entités neutres et les invocations du profil initial. Il ne prétend pas reproduire les décisions privées de l’adversaire.

## Initiative et attaques répétées

```bash
python -m src.tools.opening 1456646138 5 4 select brace early wide
python -m src.tools.opening 1456646137 10 3 select cover stall combo select-293 select-316 select-294 select-293-294
python -m src.tools.opening 111201 20 12 select combo
python -m src.tools.opening 111501 15 16 select counter
python -m src.tools.recent_trials
python -m src.tools.recent_trials pressure
```

Le nombre de profils désigne un panneau prédéfini. Les panneaux de 12 et 16 modifient volontairement la fréquence pour tester le désavantage d’initiative. Les essais de composants ajoutent les bonus sur les deux emplacements libres, sans achat. Le scénario pressure emploie une IA locale qui reproduit l’ordre de plusieurs actions observées.

## Niveau 95

`python -m src.tools.progression95` compare le profil observé aux variations de caractéristiques et au B-Laser. `python -m src.tools.dispel_trial` teste une politique de substitution inspirée du duel contre le niveau 98, avec retrait des bonus au deuxième tour. Les deux programmes sont entièrement locaux.

Pour tester le repli contre un adversaire protégé, exécuter `python -m src.tools.dispel_trial kite`, puis `python -m src.tools.dispel_trial validation` sur 60 autres cartes. Les sorties JSONL sont créées dans `.cache/` en mode exclusif. Archiver les résultats existants avant de répéter une campagne.

La commande `python -m src.tools.dispel_trial transfer` compare le Champion et hold sur six profils dotés d’Armure et Libération. Une fois les cinq séries terminées, `python -m src.tools.level95_report` vérifie chaque carte, profil, variante et budget avant de produire le CSV.
