# Journal du 16 décembre 2026

- Conservation de la référence modulaire 72e778f et des modifications non validées dans leur arbre d’origine.
- Restauration du duel de test portable et correction du chemin des scénarios.
- Ajout des campagnes appariées, des contrôles de budget, des résultats anonymisés et de la génération du fichier autonome.
- Déploiement de la version c807e37f avec Armure. Maintien de l’ancienne IA sur le serveur.
- Ajout du laboratoire poison, du module expérimental Exposure, du contrôle d’état et de la boucle Potager avec arrêt sur incident. Version 85a1b143 compilée et testée séparément.

## Reprise

- Validation et association de TAGADA_ULTIMATE_cdc72318. L’ancienne c807e37f reste disponible pour restauration immédiate, sans changement de puces.
- 2 508 duels comparatifs supplémentaires, 18 duels Expert et contrôle de 76 tests. Les anciennes commandes de benchmark gardent la version initiale pour reproduire les résultats.
- Sauvegarde privée des rapports de Potager et arrêt sur absence de journal, erreur ou consommation excessive.

## Passage au niveau 95

- Ajout des scénarios pressure et dispel, des essais de capital et du contrôle des observations appariées. La boucle s’arrête lorsque le capital change et accepte une réserve existante.
- Les 1 460 duels d’ouverture et les 805 duels de niveau 95 sont séparés des premiers tests de déplacement. Contrôle Expert sur une deuxième graine avec la version déployée.
# 2026-12-17 — ouverture sous pression

- Ajout de `FEATURE_OPENING_PRESSURE` : les armes sont favorisées au premier
  tour quand une cible est atteignable.
- Ajout de `FEATURE_LATE_OPENING_SUMMON` : le bulbe ne précède plus le premier
  tir ; il reste un repli si aucune action utile n'a pu être jouée.
- Synchronisation des générateurs de variantes et validation Leek Wars : IA
  distante valide, 2 177 lignes.

