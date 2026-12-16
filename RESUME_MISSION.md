# Reprise de TAGADA ULTIMATE

Branche `codex/ultimate-svg-94`. Base récupérée `3bfc95e` au-dessus de `72e778f`. Pour connaître le commit du présent fichier, exécuter `git log -1 --format=%H -- RESUME_MISSION.md`. Quatre commits locaux à synchroniser. Au premier essai, la lecture publique était possible mais GitHub CLI ne voyait aucune session.

Le Champion relu sur le serveur est `TAGADA_ULTIMATE_c807e37f`. Niveau 94, 21 combats disponibles au début de la reprise. La précédente campagne a produit 12 294 duels locaux, 372/480 en finale, 6/6 contre les Experts et 1/2 au Potager. Les tests de la version de départ étaient au vert (70).

Le dernier duel perdu contre le poison a déclenché l’arrêt. Tester la géométrie des cases de tir et de repli sur de nouvelles graines, vérifier les régressions et les Experts, puis reprendre les combats avec arrêt sur défaite ou changement de niveau. Les scripts et journaux privés sont conservés dans le dossier parent du clone de travail. Ne pas publier ces journaux. Aucun achat ni dépense de capital.

## Expériences de reprise

Le laboratoire de déplacement est dans `src/tools/spacing.py`. La variante both (ce98e366) a perdu face à Betalpha sur 100512 alors que le Champion gagnait. La variante select (cdc72318) classe les adversaires avant de modifier les priorités. Les contrôles portent sur les campagnes 100301, 100401, 100701 et 100801. Les fichiers privés `.cache/spacing-*.jsonl` conservent les observations. Le fichier `tests/ultimate/unseen.json` contient 24 profils dédupliqués par caractéristiques et équipement.

Le Challenger select a gagné 85/270 contre 56/270 en validation spécialisée, sans recul par profil, puis 6/6 contre les Experts sur 100512. Le filtre de promotion est passé pour cette spécialité. La dernière vérification de non-régression est la campagne 100801. Le script de Potager enregistre maintenant les relectures privées et contrôle les journaux d’opérations. Les données brutes restent dans `.cache/garden/`.
