# Historique des performances

|Étape|Mesure|Décision|
|---|---|---|
|Historique Potager avant intervention|298 V, 176 D, 3 N|Référence historique, versions multiples|
|Six Experts avec l’équipement initial|5 V, 1 D|Examiner la première frappe|
|Six Experts avec Armure|6 V|Conserver la puce pour validation|
|Vérification sur 24 profils|384 V sur 480 contre 255|Écarter a4 à 378|
|Contrôle de l’assemblage|123 V sur 240 dans les deux cas|Garder les contrôles d’opérations|
|Finale locale|372 V, 108 D contre 255 V, 225 D|Déployer le couple IA et équipement|
|Experts ULTIMATE|6 V|Essai réel|
|Potager ULTIMATE|1 V, 1 D|Arrêt et diagnostic poison|
|Priorité de cible|70 V sur 270 contre 65|Rejet|
|Approche et repli sous poison|80 V sur 270 contre 57|Conserver le Challenger hors production|
|Experts Challenger|6 V|Aucune régression sur cette graine|

## Deuxième cycle

|Étape|Mesure|Décision|
|---|---|---|
|Attente et tir abrité sans filtre|79 V sur 288 contre 50, 5/6 Expert|Écarter, régression sur Betalpha|
|Plan limité au poison en ligne|85 V sur 270 contre 56, 6/6 Expert|Garder sous contrôle généraliste|
|Profils non vus|208 V sur 240 dans chaque groupe|Associer cdc72318 après vérification sur le serveur|

## Troisième cycle

|Étape|Mesure|Décision|
|---|---|---|
|Potager avec cdc72318|9 victoires et 4 défaites, meilleure série de 5|Interrompre après la perte des protections|
|Ouverture défensive|156/240 contre 148/240, p = 0,0352|Seuil de 0,025 non atteint|
|Capital et équipement au niveau 95|Meilleur résultat 17/40, identique à la référence|Conserver les cinq points|
|Réaction à Libération|44/60 contre 35/60 sur un profil|Rejet après transfert, 24/60 contre 31/60|
|Experts au niveau 95|6/6 sur 951701|Conserver le Champion|
# 2026-12-17

- Campagne historique final : 346 victoires contre 197 pour la base.
  Elle compare aussi deux équipements et utilise release(), pas build("select").
  Elle ne valide donc pas le gain de l'ouverture installée.
- Validation officielle : 1 victoire puis 1 défaite ; arrêt automatique
  conservé après le résultat négatif.

