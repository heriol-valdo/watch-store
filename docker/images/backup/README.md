# docker/images/backup/ : outils de sauvegarde et de restauration vérifiée

## 1. Présentation et rôle

Image du conteneur ponctuel `backup` (profil `backup`, `docker/compose/tools.yaml`), lancé par
`make backup-check`. Elle exécute `tools/backup/backup_restore.sh` : sauvegarde PostgreSQL et MongoDB, copie
dans MinIO, restauration dans une base jetable et comparaison des comptages (livrable du volet 1).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  MK["make backup-check"] -->|"docker compose --profile backup run --rm --build"| B["conteneur backup"]
  B -->|"pg_dump (backup_ro)"| PG[("PostgreSQL")]
  B -->|"mongodump (backup)"| MG[("MongoDB catalog")]
  B -->|"mc cp"| MN[("MinIO watchstore-backups")]
  B -->|"createdb, pg_restore, count(*)"| RC[("base restore_check")]
```

## 3. Structure détaillée

```
docker/images/backup/
├── README.md
└── Dockerfile
```

| Fichier | Rôle |
|---|---|
| `Dockerfile` | Base `postgres:${POSTGRES_VERSION}` (outils de la même version que le serveur) ; `apk add bash mongodb-tools minio-client` ; lien `mc` vers `mcli` ; copie `tools/backup/backup_restore.sh` dans `/usr/local/bin` ; crée `/backups` ; `ENTRYPOINT` = le script |

## 4. Fonctionnement technique et fonctionnel

- Partir de l'image PostgreSQL garantit que `pg_dump`/`pg_restore` ont la version du serveur.
  `POSTGRES_VERSION` doit être une variante `-alpine` (les paquets sont installés avec `apk`).
- Le paquet Alpine `minio-client` fournit `mcli` ; le lien `mc` permet au script d'appeler l'un ou l'autre.
- Le script : `pg_dump -Fc` des schémas `orders inventory payments auth` (rôle `backup_ro`), `mongodump` de la
  base `catalog`, copie vers `minio/watchstore-backups/<horodatage>/`, restauration dans `restore_check`,
  comparaison de `count(*)` sur 7 tables, suppression de la base jetable.

## 5. Flux de données et interactions

Entrées : PostgreSQL et MongoDB (réseau Docker), variables `POSTGRES_*`, `BACKUP_DB_PWD`, `MONGO_BACKUP_PWD`,
`MINIO_ROOT_*`. Sorties : bucket `watchstore-backups`, lignes `OK <table> : n lignes` ou `ÉCHEC ...` (code 1).

## 6. Démarrage et exécution

| Variable | Rôle | Défaut |
|---|---|---|
| `POSTGRES_VERSION` (build) | base de l'image | `16-alpine` |
| `BACKUP_DB_PWD`, `MONGO_BACKUP_PWD` | comptes de lecture | générés par `make init` |
| `POSTGRES_USER`, `POSTGRES_PASSWORD` | restauration et comptages | `postgres` / généré |

Dépend de `postgres` et `mongo` (healthy) et de `minio-init` (terminé).

## 7. Exemples pratiques

```bash
make backup-check
# OK orders.orders : 412 lignes ... puis « Sauvegarde 20261104_101500 restaurée et vérifiée »
```

## 8. Guide de navigation et de maintenance

- Ajouter un schéma ou une table vérifiée : `tools/backup/backup_restore.sh` (pas ce Dockerfile).
- Logs : sortie directe de `make backup-check` (conteneur `--rm`). Les fichiers restent dans MinIO
  (console `http://localhost:9001`, bucket `watchstore-backups`).

---
Liens : [README parent (docker/images)](../README.md) · [tools/backup](../../../tools/backup/README.md)
