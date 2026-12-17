# Tests privés Leek Wars

Niveau 97, graine 970028, six Experts dans l'ordre ci-dessous, aucune erreur.
Code équipé et relu : TAGADA_28_c32e4152, 6/6, pics en pourcentage :
3,93626 ; 4,29494 ; 4,18806 ; 4,11124 ; 4,09774 ; 4,26996.
Variante anti-armure f5376fad non équipée : 6/6, pic 4,30242 %.
Essais privés sur une seule graine, sans effet sur le talent.

Duel officiel contre /expert au niveau 94, 64 tours maximum. Les résultats suivent l’ordre Domingo, Betalpha, Tisma, Guj, Hachess et Rex.

|IA et équipement|Graine|Résultats|Victoires|
|---|---:|---|---:|
|Référence avec Tranquillisant|941617|D V V V V V|5/6|
|Référence avec Armure|941617|V V V V V V|6/6|
|ULTIMATE avec Armure|949029|V V V V V V|6/6|

Total de 17 victoires, 1 défaite, aucun nul. La seule défaite comporte 159 dégâts de poison, 822 autres dégâts subis et 276 PV de soins adverses. Les résultats identiques des deux dernières séries ne permettent pas d’isoler un effet du code. Une carte gagnée par Expert pour la version installée ne suffit pas à prévoir un taux de victoire de 100 %.

Le Challenger 6 a aussi gagné ses six duels sur 949029. Le cumul des quatre séries atteint 23 victoires sur 24, avec une seule défaite et aucun nul. Cette quatrième série réutilise la même graine pour contrôler les régressions.

## Reprise sur la graine 100512

Trois séries privées de six duels au niveau 94. Le Champion c807e37f et la version ciblée cdc72318 gagnent chacun les six. La version ce98e366 gagne cinq fois et perd face à Betalpha. Sur ce duel, elle subit 758 dégâts de poison, et Betalpha récupère 223 PV. La référence et la version ciblée subissent 584 dégâts périodiques et laissent Betalpha récupérer 133 PV. Aucun événement d’erreur d’IA attribué à notre poireau dans les 18 rapports.

Ce test permet de constater une régression et de contrôler sa correction sur une même carte. Il ne prouve pas l’invincibilité du Champion. Les sept séries cumulées donnent 40 victoires en 42 duels, toutes versions confondues.

La variante d’ouverture combinée e8cae53c gagne 6/6 sur 100512. Cette carte est déjà connue et le résultat n’est pas une validation indépendante. Total des huit séries, 46 victoires sur 48. Cette variante reste séparée du Champion.

## Contrôle au niveau 95

Graine 951701, nouvelle pour ces tests. TAGADA_ULTIMATE_cdc72318 gagne contre Domingo, Betalpha, Tisma, Guj, Hachess et Rex. Les six rapports indiquent le niveau 95 pour les deux camps et aucun événement 1002. Sur les deux séries de cette version, 12 victoires sur 12. Cumul des neuf séries toutes versions confondues, 52/54. Chaque bot n’a été testé qu’une fois au niveau 95.
