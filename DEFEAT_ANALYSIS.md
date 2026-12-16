# Analyse des défaites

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
