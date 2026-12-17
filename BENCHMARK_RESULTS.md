# Duels locaux

## Niveau 97 — seuil de recherche 18 %, limite visée 28 %

Graine 970028, 18 profils physiques et 4 profils magie, même IA adverse
de substitution. 10 victoires et 12 défaites par variante. Anti-armure
transforme une défaite en victoire mais perd une carte gagnée par le témoin.
Pics journalisés de TAGADA : 6,789 % (témoin), 6,792 % (anti-armure).
Le témoin réutilise le parcours des cases pour les tentatives d'une même
décision et interrompt les boucles coûteuses. Aucune supériorité statistique
en Potager ne découle de cet échantillon.

## Niveau 96 — usure contre 19 profils, trois graines

[Résultats appariés](benchmarks/attrition96.csv). Le témoin 0e4c7574 a été
rejoué dans chaque série : 228 simulations, pas 228 situations indépendantes.
Témoin 26/57, bulbe 27/57 (+3, −2), anti-armure 29/57 (+3, −0).
Aucun nul, avertissement ou erreur observé ; pic global 37,09 %.
Les trois versions perdent les trois cartes du premier profil (niveau 99).
Programme adverse de substitution. Seuil de 240 paires par variante non atteint :
pas de promotion ni de nouveau combat officiel.

Moteur officiel déjà disponible localement, dépôt à f74b3a1cbe254d5f2b745bd86c8034f4341e477e. JAR exécuté de SHA-256 `5d0902bdb27a25bd678735cfd9cdd50e8dd6bf2a28dfa5ffdf722d8ebf10737a`. Java 25 et BatchMain. Les profils viennent de rapports réels, épurés des identifiants. Chaque adversaire du tableau joue avec TAGADA initiale, y compris les profils spécialisés. Les IA adverses du Potager ne sont pas connues.

|Étape|Graines incluses|Duels|Résultat par candidat|
|---|---|---:|---|
|gear|94101–94112|792|Référence 23/72, Armure 30, doubles pistolets 14, Magnum 17, lance-flammes 15. Composants à la place du CD.|
|train|94201–94218|1 944|Référence 26/108, Armure 44, variante a4 avec Armure 49.|
|more|94301–94312|2 952|Référence 20/72, Armure 32, meilleures paires de composants 41. Ajout sur emplacements libres.|
|advance|94401–94420|1 080|Référence 38/120, Armure 46, meilleurs essais d’approche 50.|
|check|95101–95120|1 440|Référence 255/480, Armure 384, a4 378.|
|guard|96101–96120|480|Armure et version assemblée 123/240 chacune.|
|final|97101–97120|960|Référence 255/480, version assemblée avec Armure 372.|

Les 9 648 observations des sept séries sont dans [le journal CSV](benchmarks/ultimate.csv). Aucun nul ni erreur journalisée dans ces séries. Le pic observé sur les deux IA est de 72,93 % en vérification et de 57,67 % dans les duels finaux de la version assemblée. Le journal de fin de tour n’est pas un compteur exhaustif.

En plus, un démarrage à froid a enregistré deux victoires et une erreur Java (« Truncated class file ») pendant la compilation concurrente de BatchMain. Les trois autres résultats du lot interrompu n’ont pas été archivés. La compilation préalable a résolu le problème. Le diagnostic séquentiel sur douze profils a produit cinq victoires et sept défaites. Ces essais techniques sont hors classement.

## Validation

Les six premiers profils difficiles servent à l’entraînement. Les six suivants servent au diagnostic et à la non-régression. Les 24 derniers, de niveaux 90 à 100, sont distincts et réservés à la vérification puis à la finale sur d’autres graines. Ces deux campagnes partagent donc leurs profils. Les adversaires sont issus de l’historique, sans garantie de représentativité.

La finale donne 77,50 % contre 53,13 %, soit 117 victoires supplémentaires et 108 défaites. Gain sur 17 profils, égalité sur 7, recul sur 0. Le test des signes unilatéral donne p = 0,00000763 sous hypothèse d’indépendance des profils. Face aux niveaux supérieurs, le résultat passe de 85 à 158 victoires sur 260. Face à au moins 150 de résistance, de 31 à 48 sur 80. Contre les trois profils à magie élevée, 60/60. Le test spécialisé après la défaite réelle montre la limite de ce dernier chiffre.

## Après la défaite au poison

Les [2 646 duels supplémentaires](benchmarks/poison.csv) incluent 2 070 tests spécialisés et 576 contrôles de régression sur les 36 profils généralistes, graines 98701 à 98708. Le Challenger 6 gagne 206/288 contre 201/288. Aucun nul, avertissement ou erreur enregistré. Le pic sur ces contrôles atteint 53,21 %. Le contrôle se relance par `python -m src.tools.poison_lab regress`.

Au total, 12 294 duels locaux complets classés, hors essais techniques. Les deux journaux CSV donnent les résultats individuels. Le premier contient aussi les trois lignes du démarrage interrompu. Les étapes ne sont pas indépendantes entre elles. Une moyenne globale ne représenterait aucune version jouable.

## Reprise du 16 décembre

Les [2 508 duels appariés](benchmarks/spacing.csv) emploient l’équipement Armure. Le nom base correspond ici à c807e37f. Les résultats des 12 294 duels précédents restent rattachés à leurs versions respectives.

|Graines|Comparaison|Référence|Challenger|
|---|---|---:|---:|
|100101–100106|Exploration, 8 variantes de 54 duels|10/54|Meilleur score 17/54 pour bait|
|100301–100332|Poison, both|50/288|79/288|
|100401–100410|Autres profils, both|199/240|199/240|
|100701–100730|Poison, select|56/270|85/270|
|100801–100810|Autres profils, select|208/240|208/240|

La version ciblée gagne 10,74 points face au poison. Sept profils progressent et deux restent stables. Le test des signes unilatéral donne p = 0,0078125 sur les profils de ce panneau, sous hypothèse d’indépendance. Les profils spécialisés sont déjà connus, les cartes sont nouvelles. Le témoin généraliste utilise 24 configurations absentes des panneaux précédents et l’ancienne logique modulaire. Aucun de ces profils ne réunit les conditions du nouveau plan contre le lance-flammes. Ce contrôle vérifie la stabilité hors spécialité. Il ne valide pas de nouvelles IA privées. Aucun nul, avertissement ou erreur dans ces séries. Le pic enregistré pour les deux camps est de 30,88 %.

Six reconstitutions hors classement, sur trois graines incluant celle de la défaite initiale, donnent deux victoires et une défaite par version. La graine d’origine reste perdante pour les deux programmes.

## Ouverture défensive et initiative

Le [journal détaillé des 1 460 duels](benchmarks/opening.csv) contient toutes les séries suivantes. Aucun nul, avertissement ou incident recensé. Pic tous participants confondus de 57,62 %.

- Sur quatre profils dont un cas extrême de niveau 301 et cinq cartes, la référence gagne 3/20. Les trois ouvertures Solidification puis Armure gagnent 4/20 chacune.
- Sur trois profils proches, la référence gagne 7/30. La recherche d’abri et la temporisation donnent chacune 13/30. Leur combinaison avec la protection immédiate donne 14/30. Les variantes d’équipement sont détaillées dans OPTIMAL_BUILD.
- Sur les 12 profils de validation, trois observés et neuf avec fréquence portée à 170, la référence gagne 148/240, le plan combiné 156/240. Sept profils progressent, un recule. Le test des signes donne p = 0,0352. Le seuil de 0,025 n’est pas franchi.
- Sur 16 autres profils avec fréquence simulée à 170, la version counter limite la modification de la temporisation aux adversaires physiques plus rapides. Le résultat baisse de 144 à 141 victoires sur 240. Six profils progressent, quatre reculent, six sont stables. Rejet.
- Les 120 reconstitutions des trois défaites et les 60 duels contre pressure sont détaillés dans DEFEAT_ANALYSIS. Certaines graines de diagnostic sont réutilisées. Les volumes comptent les exécutions, pas des observations toutes indépendantes.

Un diagnostic antérieur de dix duels comparait c807e37f et cdc72318 contre le niveau 97 sur cinq cartes. Chacune a obtenu une victoire et quatre défaites. Les essais techniques et les campagnes classées sont distincts.

## Niveau 95

Le [journal détaillé](benchmarks/level95.csv) réunit les 400 essais de configuration décrits dans OPTIMAL_BUILD, 105 essais exploratoires sur quinze cartes, 180 essais sur 60 nouvelles cartes et 120 contrôles sur six profils. La validation utilise les graines 951600 à 951659, distinctes de la sélection. Contre le même programme de substitution dispel, le Champion gagne 35/60, hold 44/60 et delay 34/60. Un seul profil participe à ce test, donc ces résultats ne suffisent pas à autoriser une promotion.

Sur six profils équipés d’Armure et Libération pilotés par la politique modulaire, graines 951800 à 951809, hold gagne 24/60 contre 31/60. Un profil progresse, trois reculent et deux restent stables. La possession des deux puces ne garantit pas leur utilisation dans le même ordre. Rejet de hold. Aucun nul, avertissement ou erreur dans les 805 observations de ce groupe. Pic mesuré de 23,99 %.

Total des comparaisons classées, 12 294 antérieures et 4 773 nouvelles (2 508 + 1 460 + 805), soit 17 067. Les expériences utilisent plusieurs IA, des profils répétés et des configurations différentes. Un taux global ne représenterait pas le Champion en Potager.
