# infra/postgres/init

## 1. Présentation et rôle

Dossier monté sur `/docker-entrypoint-initdb.d` du conteneur `postgres`. L'image officielle exécute son contenu
**une seule fois**, quand le volume `pgdata` est vide. Il ne contient qu'un script générique,
`00_roles_and_schemas.sh`, qui crée les rôles et schémas de tous les services puis lance les fichiers SQL de
[`../sql/`](../sql/README.md).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  ENV[".env : PG_SERVICE_SCHEMAS,<br/>*_DB_PWD"] --> S["00_roles_and_schemas.sh"]
  IMG["image postgres<br/>(premier démarrage)"] -->|exécute| S
  S -->|"psql : rôles, schémas, droits"| DB[("base watchstore")]
  S -->|"psql -f /sql/[0-9]*.sql"| SQL["infra/postgres/sql"]
  SQL --> DB
```

Entrant : l'image `postgres` (`docker/compose/data.yaml`). Sortant : la base (en superutilisateur, via `psql` local)
et les fichiers montés sur `/sql`.

## 3. Structure détaillée

```
infra/postgres/init/
└── 00_roles_and_schemas.sh
```

| Fichier | Rôle |
|---|---|
| `00_roles_and_schemas.sh` | point d'entrée de l'initialisation : rôles `svc_<nom>`, schémas, `backup_ro`, `svc_cdc`, droits par défaut, puis `/sql/[0-9]*.sql` |

## 4. Fonctionnement technique et fonctionnel

1. `REVOKE ALL ON SCHEMA public FROM PUBLIC` et `CREATE EXTENSION IF NOT EXISTS pgcrypto`.
2. Boucle **générique** sur `PG_SERVICE_SCHEMAS` : pour `name`, lit la variable `<NAME>_DB_PWD` (indirection
   bash `${!var}`), sinon s'arrête ; puis `CREATE ROLE svc_<name> LOGIN`, `CREATE SCHEMA <name> AUTHORIZATION
   svc_<name>`, `ALTER ROLE ... SET search_path = <name>`. Les identifiants sont échappés par `format('%I', '%L')`
   et exécutés par `\gexec`.
3. Rôles transverses : `backup_ro` (lecture seule) et `svc_cdc` (`REPLICATION`).
4. Pour chaque schéma : `GRANT USAGE` à `backup_ro` et `ALTER DEFAULT PRIVILEGES FOR ROLE svc_<name>` : toute
   table ou séquence créée ensuite par le service est lisible par `backup_ro`.
5. Exécute `/sql/[0-9]*.sql` (ordre lexical). `demo_explain.sql` et `cron/` ne correspondent pas au motif.

`set -euo pipefail` et `ON_ERROR_STOP=1` : la moindre erreur arrête l'initialisation (le conteneur redémarre alors
avec une base partielle : faire `make reset`).

## 5. Flux de données et interactions

Entrées : variables d'environnement du conteneur (`PG_SERVICE_SCHEMAS`, `ORDERS_DB_PWD`, `INVENTORY_DB_PWD`,
`PAYMENTS_DB_PWD`, `AUTH_DB_PWD`, `ANALYTICS_DB_PWD`, `LOGS_DB_PWD`, `BACKUP_DB_PWD`, `CDC_DB_PWD`, déclarées dans
`docker/compose/data.yaml`). Sortie : objets dans la base, lignes `schéma <nom> et rôle svc_<nom> créés` et
`>> /sql/<fichier>` dans `docker compose logs postgres`.

## 6. Démarrage et exécution

| Variable | Rôle | Défaut |
|---|---|---|
| `PG_SERVICE_SCHEMAS` | liste des schémas à créer | `"orders inventory payments auth analytics logs shop"` |
| `<NOM>_DB_PWD` | mot de passe de `svc_<nom>` | `CHANGE_ME` (remplacé par `make init`) |
| `BACKUP_DB_PWD`, `CDC_DB_PWD` | mots de passe de `backup_ro`, `svc_cdc` | `CHANGE_ME` |

Rejouer : `make reset && make up` (efface toutes les données).

## 7. Exemples pratiques

```bash
docker compose logs postgres | grep -E 'schéma|>>'
# schéma orders et rôle svc_orders créés
# >> /sql/01_orders.sql ...
docker compose exec postgres psql -U postgres -d watchstore -c '\du'
```

## 8. Guide de navigation et de maintenance

- Ajouter un service avec données : son nom dans `PG_SERVICE_SCHEMAS` et `<NOM>_DB_PWD` dans `.env.example`
  (fait par `make new-service`), **et** dans `docker/compose/data.yaml` (environnement du conteneur `postgres`),
  sinon la variable n'arrive pas dans le conteneur.
- Incohérence actuelle : `shop` figure dans `PG_SERVICE_SCHEMAS` (`.env.example`) mais `SHOP_DB_PWD` n'est pas
  transmis au conteneur `postgres` par `docker/compose/data.yaml` : sur un volume vide, l'init s'arrête sur
  « Mot de passe SHOP_DB_PWD absent du .env ». Ajouter `SHOP_DB_PWD: ${SHOP_DB_PWD}` à son environnement.
- Une variable modifiée dans `.env.example` n'est pas recopiée dans un `.env` existant.
- Base déjà initialisée : `../add-schema.sh` (via `make db-add-schema`), sans les droits par défaut de `backup_ro`.
- Un `README.md` dans ce dossier est ignoré par l'image (seuls `*.sh`, `*.sql`, `*.sql.gz`... sont exécutés).

---
Parent : [infra/postgres](../README.md)
