# Bilan d’optimisation de TAGADA

La version déployée est TAGADA_ULTIMATE_cdc72318, LeekScript 4. SHA-256 du code relu sur le serveur et du fichier autonome `cdc72318249d4f328bb2073133dcce32f1f63d2f57f8856a1aeb1c7720e65f1f`. L’équipement utilise Armure. Le retour immédiat à c807e37f ne demande aucun changement de puces. L’ancienne IA modulaire est également conservée.

Cette version choisit les cases de tir et de repli selon le danger de deux attaques de poison en ligne. Sur 270 duels spécialisés, elle obtient 85 victoires contre 56 pour la référence avec Armure. Sur 240 contrôles généralistes, les deux versions gagnent 208 fois. Les programmes adverses des duels locaux sont des substituts. La version installée gagne les six duels Expert sur 100512 au niveau 94 et les six sur 951701 au niveau 95. Les essais défensifs ultérieurs n’ont pas franchi le seuil de promotion.

Sur les 13 duels apparus dans l’historique depuis le déploiement, neuf sont gagnés et quatre perdus, sans nul. Dix ont été lancés par la boucle (huit victoires) et trois ont eu lieu en dehors de celle-ci (une victoire). La meilleure série de cette reprise est de cinq victoires. La série active est à zéro. Le niveau 95 a été atteint en Potager. L’objectif de 150 victoires consécutives n’est pas atteint. Aucun achat ni réallocation de capital. La résistance au poison par accumulation, la première riposte après une ouverture adverse rapide et les soins massifs restent à tester sur de nouveaux programmes.

Voir [simulations](BENCHMARK_RESULTS.md), [résultats réels](POTAGER_RESULTS.md), [Experts](EXPERT_RESULTS.md), [explication des défaites](DEFEAT_ANALYSIS.md) et [état de reprise](RESUME_MISSION.md). Les captures privées et identifiants sont exclus de Git.

Les 80 tests automatisés passent. Le laboratoire compte 17 067 duels comparatifs, dont 4 773 pendant la reprise. La variante hold gagne neuf duels de plus sur 60 contre le scénario Libération mais sept de moins sur 60 face à six autres configurations. Elle est rejetée. Le Potager reste en pause après la dernière défaite.
