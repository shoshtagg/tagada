# Architecture de duel

Le fichier `tagadargb/auto` détermine l’ordre des modules. Board construit le graphe des cases accessibles. Kit lit coûts, portées et effets. State photographie les combattants, leurs possibilités de déplacement et les dégâts différés. Sim évalue les effets sur la survie et la capacité offensive des deux camps. Plan classe les actions, puis vérifie où elles sont légales. Field estime la riposte et choisit la position finale. Bulbs contrôle les invocations. Brain répète la recherche après chaque action réussie.

La génération de la version autonome dans `src/tools/ultimate.py` concatène ces modules et ajoute deux contrôles à 70 % du budget, avant une nouvelle tentative et avant le repositionnement. Un calcul déjà lancé peut franchir ce seuil. La mesure de fin de tour ne couvre pas un tour interrompu avant le journal.

## Choix de recherche

Le précédent essai de recherche en faisceau rapporté dans `tagadargb/TODO.md` donne 302 victoires et 296 défaites en 600 combats, pour un coût multiplié par 2,5. Les anciens documents décrivent aussi MCTS. Aucun nouvel essai comparatif de MCTS, minimax ou optimisation bayésienne ne fonde cette livraison. La recherche locale fait varier le poids des tirs, les délais de relance, le danger et la priorité des invocations. Elle teste aussi une approche qui peut temporiser, et une estimation du coût de changement d’arme une seule fois par série.

## Sélection

Les cartes sont appariées entre versions. Le score d’entraînement compte les victoires. La vérification compare les gains par adversaire avec un test des signes unilatéral, sans les égalités, au seuil de 2,5 %. Le filtre exige au moins 240 paires, 3 points de gain et des diagnostics complets, sans erreur, avertissement ni pic à 90 % ou plus. Le résultat reste conditionnel aux adversaires simulés. Le jeu réel est contrôlé séparément. Les deux contrôles d’opérations sont une précaution d’exécution, sans gain de victoires attribué.

## Recherche de cases de tir

`src/tools/spacing.py` produit les versions du deuxième cycle. Pour une action retenue, la variante safe conserve la première case légale comme solution de repli. Elle cherche ensuite une case hors de la zone d’attaque du lance-flammes, en utilisant les positions que l’ennemi peut atteindre avec ses PM. Elle interrompt cette recherche à 53 % du budget. Le calcul du danger possède sa propre limite à 62 %. La variante wait admet la position actuelle pendant l’approche et impose de progresser tous les quatre tours. Les deux règles sont réunies dans both. La variante bait ignore aussi certaines actions visant les invocations.

La version select garde le comportement du Champion sauf lorsqu’un adversaire principal possède au moins 150 de magie, plus de magie que de force et assez de PT pour deux utilisations d’une arme à poison à lancement linéaire. Le classement lit les effets et les coûts dans Kit. L’évaluation détaillée de l’exposition reste spécifique au lance-flammes. Les changements de position futurs sont des hypothèses et le repli n’est pas garanti.
