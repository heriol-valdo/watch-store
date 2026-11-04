# tools/backup/ : sauvegarde et restauration vérifiée

## 1. Présentation et rôle

Ce dossier contient le script qui prouve que les données **peuvent être sauvegardées et restaurées** (livrable du
volet 1). Un seul appel, `make backup-check`, fait trois choses :

1. sauvegarde les schémas PostgreSQL `orders`, `inventory`, `payments`, `auth` (un fichier `pg_dump` au format custom
   par schéma) et la base MongoDB `catalog` (`mongodump`, archive gzip) ;
2. copie la sauvegarde dans le bucket MinIO `watchstore-backups` (versionné par `infra/minio/init.sh`) ;
3. restaure les dumps PostgreSQL dans une base jetable `restore_check`, compare les comptages table par table avec la
   base réelle, puis supprime la base jetable.

Le script ne tourne pas sur la machine : il est le point d'entrée de l'image `docker/images/backup`, lancée en
conteneur ponctuel (service `backup`, profil `backup`, `docker/compose/tools.yaml`).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  MK["make backup-check"] -->|"docker compose --profile backup run --rm --build backup"| B["conteneur backup<br/>backup_restore.sh"]
  B -->|"pg_dump (rôle backup_ro)"| PG[("PostgreSQL<br/>orders, inventory, payments, auth")]
  B -->|"mongodump (utilisateur backup)"| MG[("MongoDB<br/>base catalog")]
  B -->|"mc cp (S3)"| MI[("MinIO<br/>watchstore-backups")]
  B -->|"createdb / pg_restore / psql (POSTGRES_USER)"| RC[("PostgreSQL<br/>base jetable restore_check")]
```

| Sens | Avec | Protocole | Détail |
|---|---|---|---|
| Entrant | `Makefile` (cible `backup-check`) | `docker compose run` | Seul déclencheur ; aucun cron ne le lance (`infra/cron/ofelia.ini` ne contient pas de sauvegarde) |
| Sortant | `postgres:5432` | SQL | `pg_dump` avec `backup_ro` (lecture seule, droits posés par `infra/postgres/init/00_roles_and_schemas.sh`) ; restauration et comptages avec le superutilisateur `POSTGRES_USER` |
| Sortant | `mongo:27017` | protocole MongoDB | Utilisateur `backup` (rôle `backup`, `infra/mongo/init/00_replica_and_users.js`), replica set `rs0` |
| Sortant | `minio:9000` | S3 | Alias `minio`, copie récursive vers `watchstore-backups/<horodatage>/` |

## 3. Structure détaillée

```
tools/backup/
├── README.md
└── backup_restore.sh
```

| Fichier | Rôle |
|---|---|
| `backup_restore.sh` | Script complet (sauvegarde, copie, restauration, comparaison). Copié dans l'image par `docker/images/backup/Dockerfile` sous `/usr/local/bin/backup_restore.sh`, qui en fait l'`ENTRYPOINT`. **Point d'entrée.** |

Fichiers liés hors du dossier : `docker/images/backup/Dockerfile` (image : base `postgres:${POSTGRES_VERSION}` Alpine
+ `mongodb-tools` + `minio-client`), service `backup` de `docker/compose/tools.yaml`, cible `backup-check` du `Makefile`.

## 4. Fonctionnement technique et fonctionnel

| Étape | Commande | Détail |
|---|---|---|
| Préparation | `STAMP=$(date +%Y%m%d_%H%M%S)` | Dossier `/backups/<STAMP>/` dans le conteneur |
| Dump PostgreSQL | `pg_dump -n <schéma> -Fc` | Boucle sur `orders inventory payments auth`, utilisateur `backup_ro`, mot de passe `BACKUP_DB_PWD` |
| Dump MongoDB | `mongodump --db=catalog --archive --gzip` | Fichier `catalog.archive` |
| Copie | `mc cp --recursive` | Vers `minio/watchstore-backups/<STAMP>/` ; `mc` ou `mcli` selon ce que l'image fournit |
| Base jetable | `dropdb --if-exists` puis `createdb restore_check` | Le `dropdb` initial nettoie un essai interrompu |
| Restauration | `pg_restore --no-owner` | Les 4 dumps dans `restore_check` |
| Comparaison | `SELECT count(*)` | Tables `orders.orders`, `orders.order_lines`, `orders.customers`, `inventory.stock_levels`, `inventory.reservations`, `payments.payments`, `auth.users` ; arrêt au premier écart (`ÉCHEC ...`, code retour 1) |
| Nettoyage | `dropdb restore_check` | Puis `Sauvegarde <STAMP> restaurée et vérifiée` |

Règles :

- `set -euo pipefail` : toute commande en échec arrête le script avec un code non nul.
- L'archive MongoDB est sauvegardée et copiée mais **pas restaurée** : seul PostgreSQL est vérifié par comptage.
- Les schémas `analytics`, `logs` / `audit` ne sont pas sauvegardés (données recalculables ou hors périmètre de la
  preuve).
- Le dossier `/backups` est dans le conteneur, supprimé par `--rm` : la copie durable est celle de MinIO.

## 5. Flux de données et interactions

```mermaid
sequenceDiagram
  autonumber
  participant B as backup_restore.sh
  participant PG as PostgreSQL
  participant MG as MongoDB
  participant MI as MinIO
  B->>PG: pg_dump -n orders, inventory, payments, auth (backup_ro)
  B->>MG: mongodump --db=catalog (backup)
  B->>MI: mc cp /backups/STAMP vers watchstore-backups/STAMP/
  B->>PG: createdb restore_check puis pg_restore x4
  loop 7 tables
    B->>PG: count(*) base watchstore
    B->>PG: count(*) base restore_check
  end
  B->>PG: dropdb restore_check
```

## 6. Démarrage et exécution

Prérequis : socle démarré (`make up`) ; `postgres` et `mongo` sains, `minio-init` terminé (conditions `depends_on`
du service `backup`).

| Variable | Rôle | Défaut (`.env.example`) |
|---|---|---|
| `POSTGRES_USER` | Superutilisateur pour créer, restaurer et compter | `postgres` |
| `POSTGRES_PASSWORD` | Son mot de passe | `CHANGE_ME` (aléatoire après `make init`) |
| `POSTGRES_DB` | Base sauvegardée | `watchstore` |
| `BACKUP_DB_PWD` | Mot de passe du rôle `backup_ro` | `CHANGE_ME` |
| `MONGO_BACKUP_PWD` | Mot de passe de l'utilisateur MongoDB `backup` | `CHANGE_ME` |
| `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` | Accès à MinIO | `watchstore` / `CHANGE_ME` |
| `TZ` | Fuseau de l'horodatage du dossier | `Europe/Paris` |

```bash
make backup-check        # = docker compose --profile backup run --rm --build backup
```

## 7. Exemples pratiques

Sortie attendue (comptages variables) :

```
OK orders.orders : 412 lignes
OK orders.order_lines : 498 lignes
OK orders.customers : 161 lignes
OK inventory.stock_levels : 114 lignes
OK inventory.reservations : 412 lignes
OK payments.payments : 405 lignes
OK auth.users : 4 lignes
Sauvegarde 20261104_101500 restaurée et vérifiée
```

Lister les sauvegardes dans MinIO (console http://localhost:9001, ou en ligne de commande) :

```bash
docker compose run --rm --entrypoint sh minio-init -c \
  'mc alias set m http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null; mc ls m/watchstore-backups/'
```

Restaurer à la main un schéma depuis un dump téléchargé : `pg_restore -h localhost -U postgres -d <base> --no-owner orders.dump`.

| Pour… | Ouvrir |
|---|---|
| Changer les schémas ou tables vérifiés | `backup_restore.sh` (boucles `for s in ...` et `for t in ...`) |
| Ajouter un outil à l'image | `docker/images/backup/Dockerfile` |
| Changer les variables passées | service `backup` de `docker/compose/tools.yaml` |

## 8. Guide de navigation et de maintenance

- **Nouveau service avec données** : ajouter son schéma dans la boucle `pg_dump` / `pg_restore` et une table
  significative dans la boucle de comparaison.
- **`ÉCHEC <table>`** : une écriture a eu lieu entre le dump et le comptage (le générateur de trafic tournait) ;
  relancer sans `make demo` en cours.
- **`pg_dump: error: permission denied`** : une table créée après l'initialisation n'a pas reçu le `GRANT SELECT` à
  `backup_ro` (les droits par défaut ne valent que pour les tables créées par `svc_<nom>`).
- **Version de `pg_dump`** : l'image part de la même image PostgreSQL que le serveur ; `POSTGRES_VERSION` doit rester
  une variante `-alpine` (le Dockerfile utilise `apk`).
- Logs : la sortie s'affiche directement dans le terminal de `make backup-check` (conteneur `--rm`) ; elle passe aussi
  par Fluent Bit vers Loki (`service` = nom du conteneur).

---
Liens : [README parent](../README.md) · [image backup](../../docker/images/backup/README.md)
