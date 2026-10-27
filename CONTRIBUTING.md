# Contribuer

## Branches

- `main` : version démontrable, mise à jour à chaque jalon (fin de semaine), étiquetée (`v0.1`, `v0.2`...).
- `develop` : intégration continue de l'équipe.
- Branches de travail courtes, une par tâche du planning, nommées avec l'identifiant de la tâche :
  `feat/T17-orders-saga`, `fix/T24-low-stock-doublons`, `docs/T15-adr-postgres`.

## Commits (Conventional Commits, portée = dossier)

```
feat(orders): compensation de la Saga si le paiement est refusé
fix(catalog): conflit de version renvoyé en VERSION_CONFLICT
feat(contracts)!: orders v2
chore(infra): ajout de Loki
```

## Pull requests

Vers `develop`. Une PR = une tâche du planning (identifiant dans le titre). Relue par le responsable du
dossier (CODEOWNERS). Fusion seulement si la CI est verte et si la définition de fini de la tâche est remplie.

## Définition de fini (pour toute tâche)

- Le code respecte le contrat et les conventions du README.
- Des tests couvrent le cas nominal et au moins un cas d'erreur.
- Le service démarre avec `docker compose up` et répond sur `/healthz`.
- La documentation touchée est à jour (README du dossier, ADR si un choix a été fait).
- La démonstration prévue dans le planning a été faite devant au moins un autre membre.

## Rituels

Point quotidien de 15 minutes (fait hier, fait aujourd'hui, ce qui bloque). Revue le vendredi :
démonstration du jalon de la semaine, mise à jour du planning, fusion `develop` vers `main`.
Chaque semaine, chacun présente à un autre membre une partie qu'il n'a pas codée : le jury
attend que tout le monde sache expliquer l'ensemble du projet.
