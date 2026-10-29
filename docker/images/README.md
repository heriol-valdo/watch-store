# docker/images

Une image par **langage**, pas par service : un nouveau service Python ou PHP réutilise l'image
de son langage en passant `SERVICE_DIR` dans son `compose.yaml`. Contexte de build = racine du dépôt.

| Image | Utilisée par | Particularité |
|---|---|---|
| `python/` | auth, orders, inventory, payments, dashboard, logs | `requirements.txt` du service, bibliothèque commune installée si présente |
| `php/` | catalog | FrankenPHP, `composer install` si `composer.json` existe |
| `frontend/` | frontend | page d'attente tant que `package.json` n'existe pas |
| `flink/` | jobmanager, taskmanager, soumission | démarre sans job tant que `streaming/pom.xml` n'existe pas |
| `spark/` | lake-ingest, lake-batch | PySpark + Delta + connecteurs |
