# Analyse des défaites

## Duel officiel 56002901 — après la correction d'ouverture

Le niveau 99 avait 1 054 PV, 480 force et 110 résistance. Il a joué en premier,
mais TAGADA a porté les premiers coups au tour 3. Elle a subi 1 280 dégâts
et en a infligé 660. Au tour 7, les deux tirs retirent 287 PV, mais la cible
récupère immédiatement 174 PV. Le bulbe n'a jamais été invoqué. Les soins
adverses et la différence de puissance expliquent une partie de l'écart ;
le rapport seul ne prouve pas qu'une invocation aurait suffi.
Pic d'opérations : 3,85 %, aucune erreur.

Sur 507 résultats historiques, 503 rapports récupérés. Quatre refus HTTP 409 liés à des trophées secrets ont été respectés. Pour le Potager, 175 défaites, 296 victoires et 2 nuls sont analysables. Une entité neutre de carte est exclue du calcul des deux protagonistes.

|Signal|Défaites sur 175|Victoires sur 296|
|---|---:|---:|
|Premiers dégâts subis par le poireau|112|116|
|Poison subi|47|47|
|Adversaire de niveau supérieur|115|156|
|Adversaire avec au moins 25 % de PV de plus|65|73|
|Adversaire avec au moins 150 de résistance|36|58|
|Au moins 200 PV de soins adverses|51|85|
|Fréquence adverse supérieure|26|40|

Les signaux se recoupent. Le premier impact et la fréquence décrivent deux phénomènes différents. Les gros soins seuls distinguent peu les deux groupes. Aucun événement 1002 attribué au poireau dans les 175 défaites analysées. Les rapports ne permettent pas de reconstituer chaque décision ou les options non jouées.

## Défaite du deuxième duel réel

L’adversaire avait 387 PV, 300 magie, 18 PT et 6 PM. Au troisième tour, 133 dégâts ont touché une invocation. L’adversaire a enchaîné deux tirs, puis réappliqué du poison. Les pertes de PV périodiques de 263, 263, 219 et 219 totalisent 964. Les impacts directs ont fait zéro dégât. Le poireau adverse a reçu 264 dégâts directs. Une meilleure priorité de cible est une hypothèse testable. Sa portée effective au troisième tour ne peut être déduite des seules actions réalisées.

Le simulateur initial valorise les protections mais les dégâts périodiques les contournent. Le laboratoire spécialisé conserve les statistiques adverses et donne davantage de poids aux attaques empoisonnées dans une IA de substitution. Il ne reproduit pas le code privé. Les variantes 1 à 4 testent successivement une priorité renforcée au combattant principal, l’exclusion des cibles invoquées, la suppression de deux protections, puis celle de l’invocation initiale. Sur neuf profils et douze graines, la référence gagne 25/108, les variantes 30, 30, 24 et 25. Sur le profil et la graine du duel perdu, la variante 1 gagne et la référence perd.

La validation de la variante 1 donne 70/270 contre 65/270, avec 5 profils en progrès, 1 en recul et 3 à égalité. Le seuil de promotion n’est pas franchi.

Le module expérimental Exposure énumère les cases atteignables par un spécialiste magie et vérifie portée, alignement et visibilité depuis ces cases. Il pénalise le risque pendant l’approche (5), ajoute le repositionnement après les actions (6), autorise un délai dans certaines approches (7) ou combine les deux (8). Les modes 5 à 8 incluent la priorité de cible de 1. Ils gagnent respectivement 23, 30, 23 et 30 fois sur 90 contre 16 pour la référence. La variante 6 est la plus simple des deux premières ex æquo. Sa prédiction dépend des cases occupées actuellement et ignore les futurs bonus de mobilité.

En validation sur 270 nouvelles paires, 80 victoires et 190 défaites pour le Challenger 6 contre 57 victoires et 213 défaites pour le Champion. Aucun nul. Le gain de 8,52 points est inégalement réparti, avec 6 profils en progrès, 2 en recul, 1 inchangé et p = 0,1445. Sur le premier profil, la marge est de 6/30 contre 5/30. Le risque persiste. Priorité au prochain cycle, tester de nouveaux profils indépendants et la conservation des PM pour sortir de la zone de riposte. Ne pas relancer la série sur la seule foi de la moyenne.

## Reprise et régression sur Betalpha

Sur la carte 100512, le plan d’attente généralisé prend l’initiative mais perd le duel. L’adversaire combine du poison à tir libre, 223 PV de soins et des déplacements après attaque. La planification destinée à une menace en ligne n’est pas adaptée à cette géométrie. Le même test avec la référence retrouve la victoire. La classification ajoutée dans Matchup désactive cette approche pour Betalpha et retrouve les mêmes valeurs de poison et de soins que la référence. Cette observation est spécifique à cette carte.

En contrôle spécialisé, le déplacement ciblé obtient 85 victoires sur 270 contre 56. Il ne gagne toujours que 31,48 % sur ce panneau volontairement défavorable. Le premier profil, issu de la dernière défaite au Potager, est à égalité sur ces trente graines. Le résultat ne démontre donc pas une correction complète du cas initial.

## Trois défaites de cdc72318

Le numéro suit le tableau de reprise du Potager.

**Duel 6.** Le niveau 97 a 1 120 PV, 13 PT et 170 fréquence. Il ouvre avec des bonus de PT et PM. Notre premier tour consomme 6 PT pour le bulbe et 6 pour Solidification, sans poser Armure. L’adversaire enchaîne quatre Étincelles pour 218 dégâts. Notre riposte inflige 434 dégâts et récupère 28 PV. L’adversaire finit le combat par trois attaques de 303, 246 et 136 points. Les 685 derniers dégâts épuisent exactement les 685 PV restants. La défaite se reproduit sur la graine originale avec l’IA adverse de substitution. Le plan combiné protège davantage et cherche une case abritée. Il gagne 7 fois sur les 12 cartes de ce profil contre 2 pour la référence, mais perd encore la carte d’origine.

**Duel 7.** L’adversaire combine 305 résistance et 240 magie. La première attaque contre lui ne perce pas la protection. Les réapplications successives de poison infligent 926 dégâts, auxquels s’ajoutent 168 dégâts directs. Le poison termine le combat au tour 10. Sur le même profil, le duel 8 montre que jouer en premier et survivre à 880 dégâts de poison est possible. La variante Vaccin anticipé perd la carte d’origine et ne gagne que 1/12 dans le test local contre 2/12 pour la référence. Elle est rejetée.

**Duel 9.** Le niveau 95 a 200 résistance. Il commence devant nous malgré une fréquence inférieure. L’attaque du deuxième tour endommage le bulbe de 129 PV et le poireau de seulement 72 PV. La riposte adverse inflige successivement 393, 375 et 244 dégâts. Les soins tardifs ne suffisent pas. L’IA de substitution perd les douze cartes contre chacune de nos quatre versions, y compris sur la graine réelle. La reproduction de cette défaite échoue donc. Le prochain essai doit reproduire la pression des attaques à distance et les protections du début de combat avant de conclure sur une correction.

**Nouvelle reproduction du duel 9.** Le programme local pressure.leek remplace la politique témoin. Il lance Motivation et une invocation au premier tour, puis prépare mobilité et protections au deuxième tour avant de privilégier Flash et Stalactite. Il reproduit la défaite du Champion sur la graine du rapport. Les positions et toutes les décisions ne sont pas identiques. Les variantes reserve, combo, counter et tempo inversent cette défaite. Sur douze cartes, elles gagnent chacune 12/12 contre 11/12 pour le Champion. Ce gain d’une seule victoire ne suffit pas pour conclure.

Une première ébauche de l’adversaire de test comportait une erreur de syntaxe. Le duel correspondant, avec erreurs côté adversaire, est invalide et exclu du classement. Un essai diagnostique après correction a confirmé la défaite avant la série appariée.

## Défaite du niveau 95 face au niveau 98

L’adversaire commence avec 1 003 PV, 292 force et 100 résistance. Il cumule Armure et Bouclier pour 90 de protection, puis utilise Libération au deuxième tour. Les événements 304 et 306 confirment que notre Armure passe de 94 à 56, et le bonus de force de 82 à 49. Stalactite retire ensuite 195 PV. L’adversaire inflige 343 puis 391 dégâts aux tours 3 et 4. Avec les 878 PV de départ et 96 PV récupérés, il reste 45 PV au début du cinquième tour. Le bulbe réinvoqué soigne 35 PV, puis le dernier tir atteint aussi svg pour 87 dégâts. Les 522 dégâts directs infligés par svg ne suffisent pas à éliminer l’adversaire. Économiser l’invocation au dernier tour ne garantit donc pas la victoire. L’exposition et la perte des protections ont commencé plus tôt.

Le programme dispel.leek reproduit la défaite sur la graine du rapport. Sur quinze cartes, le Champion gagne 7 fois. Réserver les PT d’invocation à faible vie donne le même résultat. La variante hold, qui pénalise les cases exposées et tient compte des protections adverses, gagne 10 fois avec ou sans cette réserve. Les quatre politiques perdent sur la carte initiale. Les variantes kite, delay et break gagnent sur cette carte, mais n’obtiennent respectivement que 8, 9 et 8 victoires sur quinze.

Sur 60 autres cartes, hold transforme dix défaites en victoires et perd une carte auparavant gagnée. Delay transforme dix défaites en victoires mais en perd onze. Le bon résultat de delay sur la carte initiale aurait donc conduit à un mauvais choix. Le scénario reprend les caractéristiques et une séquence de décisions adverse plausible. L’IA réelle reste inconnue.
