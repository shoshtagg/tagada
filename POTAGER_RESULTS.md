# Potager solo

Au départ, la route GET history/get-leek-history fournit 507 résultats, dont 477 du Potager solo, avec 298 victoires, 176 défaites et 3 nuls. La meilleure série dans cette fenêtre est de 11. Les 30 autres duels comptent 10 victoires et 20 défaites. Ces statistiques historiques mélangent plusieurs versions.

|Ordre de session|Niveau adverse|Talent adverse|Tours|Issue|Talent après|Pic journalisé|
|---|---:|---:|---:|---|---:|---:|
|1|96|531|7|Victoire|518|193 041|
|2|100|534|6|Défaite|504|291 212|

Les adversaires ont été tirés uniformément dans la liste officielle à chaque duel. Avec ULTIMATE, 1 victoire sur 2, 1 défaite, 0 nul. Meilleure série 1, série active 0. Les douze traces de fin de tour plafonnent à 5,82 % de 5 millions d’opérations. Aucune erreur d’IA observée dans ces deux rapports. Arrêt après le second duel pour analyser le poison. Les 509 entrées ont été revérifiées après la série.

## Reprise avec cdc72318

La boucle a lancé les six premiers duels de ce tableau et s’est arrêtée à la défaite. Trois autres duels sont apparus dans l’historique pendant l’interruption. Leurs journaux confirment la même version. Ils sont inclus dans le total et identifiés séparément.

|Ordre|Origine|Niveau adverse|Issue|Poison subi|Soins adverses|Pic du budget|
|---|---|---:|---|---:|---:|---:|
|1|Boucle|98|V|0|162|4,50 %|
|2|Boucle|95|V|549|0|5,43 %|
|3|Boucle|95|V|0|557|6,80 %|
|4|Boucle|93|V|117|93|5,63 %|
|5|Boucle|93|V|0|103|5,21 %|
|6|Boucle|97|D|0|45|4,49 %|
|7|Historique supplémentaire|95|D|926|51|4,86 %|
|8|Historique supplémentaire|95|V|880|40|5,41 %|
|9|Historique supplémentaire|95|D|0|71|5,30 %|

Sur cette fenêtre, la boucle obtient 5/6 et la version totalise 6/9, sans nul. Meilleure série 5, série active 0. Le talent passe de 504 à 564 puis à 547. Aucun incident d’exécution dans les neuf journaux. Le quota restant à la dernière relecture était de 12 combats.

Après analyse de ces trois défaites, le Champion conservé gagne contre un niveau 100 ayant récupéré 1 080 PV et un niveau 96 ayant récupéré 307 PV. Les pics respectifs sont de 4,77 % et 5,30 %. Le deuxième duel fait passer svg au niveau 95. L’état a été archivé et les cinq points de capital ont été laissés en réserve.

Au niveau 95, victoire contre un niveau 96 (461 PV récupérés par l’adversaire, 22 dégâts de poison subis, pic de 6,00 %) puis défaite contre un niveau 98 (1 016 dégâts directs, pic de 5,11 %). Arrêt pour analyser la réduction des bonus défensifs. La relecture confirme les 13 duels depuis le déploiement, sans incident d’IA détecté.

|Périmètre cdc72318|Victoires|Défaites|Nuls|Meilleure série|
|---|---:|---:|---:|---:|
|Lancements de la boucle|8|2|0|5|
|Autres duels de l’historique|1|2|0|1|
|Total de la version|9|4|0|5|

Série active 0. Niveau 95, talent 576, 8 combats en réserve à la dernière lecture. Ces résultats ne sont pas un échantillon suffisant pour prédire la prochaine série.
# Session officielle du 17 décembre 2026

- Chemin serveur : `TAGADA_ULTIMATE_cdc72318`, contenu SHA-256 préfixé par `0e4c7574`.
- Deux combats après correction : 1 victoire contre un niveau 97, puis 1
  défaite contre un niveau 99 ; la boucle s'est arrêtée à la première défaite.
- Victoire : 803 dégâts reçus, 1 428 directs sur l'adversaire, premier impact donné, pic d'opérations 4,49 %.
- Défaite : 1 280 dégâts reçus, 660 directs sur l'adversaire, premier impact donné, pic d'opérations
  3,85 %, aucune erreur d'exécution.
- État après session : talent 576, niveau 96, 23 combats disponibles.

