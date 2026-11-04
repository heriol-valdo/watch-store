# infra/postgres/migrations

## 1. Présentation et rôle

Les fichiers de [`../sql/`](../sql/README.md) ne s'exécutent qu'à la création de la base. Ce dossier contient les
évolutions à appliquer **à une base déjà initialisée**, sans effacer les données. Chaque migration est idempotente
(rejouable sans erreur) et reproduit ce que contient déjà `sql/` pour une base neuve. Rien ne les exécute
automatiquement : elles sont lancées à la main, en superutilisateur.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  DEV["développeur"] -->|"docker compose exec -T postgres psql < fichier"| PG[("base existante")]
  SQL["sql/ (base neuve)"] -. même contenu .- MIG["migrations/ (base existante)"]
  PG --> O["services/orders (idempotence)"]
  PG --> CR["cron (partitions, purge)"]
  PG --> BK["make backup-check (backup_ro)"]
```

## 3. Structure détaillée

```
infra/postgres/migrations/
├── 2026-10-29_maintenance.sql
└── 2026-10-29_orders_idempotency.sql
```

| Fichier | Équivalent pour une base neuve | Effet |
|---|---|---|
| `2026-10-29_maintenance.sql` | `sql/10_maintenance.sql` + droits sur les séquences de `init/00_roles_and_schemas.sh` | crée ou remplace `orders.create_future_partitions` et les trois `purge_outbox` ; `GRANT SELECT ON ALL SEQUENCES` des schémas orders, inventory, payments, auth à `backup_ro` (sinon `pg_dump` échoue) |
| `2026-10-29_orders_idempotency.sql` | colonne et index de `sql/01_orders.sql` | `idempotency_keys.response_body jsonb`, index `idx_idem_order` ; fige le corps des réponses des commandes déjà finalisées (forme de `repository.load_order`) ou un corps d'erreur générique (409 / 503) |

## 4. Fonctionnement technique et fonctionnel

- Convention de nommage : `AAAA-MM-JJ_<sujet>.sql` ; l'ordre chronologique est l'ordre d'application.
- Idempotence : `CREATE OR REPLACE FUNCTION`, `ADD COLUMN IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`, `UPDATE`
  limités aux lignes où `response_body IS NULL`.
- Propriété : `SET ROLE svc_<nom>` avant de créer, pour que les objets appartiennent au service comme à l'init.
- Il n'y a pas de table de suivi des migrations appliquées.

## 5. Flux de données et interactions

Entrée : la base en place. Sorties : fonctions appelées par `infra/cron/ofelia.ini`, colonne lue et écrite par
`services/orders/app/repository.py` (rejeu d'un `POST /v1/orders` avec la même clé d'idempotence), droits utilisés
par `tools/backup/backup_restore.sh`.

## 6. Démarrage et exécution

```bash
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < infra/postgres/migrations/2026-10-29_maintenance.sql
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < infra/postgres/migrations/2026-10-29_orders_idempotency.sql
```

Prérequis : conteneur `postgres` démarré. Inutile après un `make reset` (la base neuve a déjà tout).

## 7. Exemples pratiques

```bash
# Vérifier que la migration d'idempotence est passée
docker compose exec postgres psql -U postgres -d watchstore -c '\d orders.idempotency_keys'
# ... response_body | jsonb ...

# Vérifier les fonctions de maintenance
docker compose exec postgres psql -U postgres -d watchstore -c '\df orders.*'
```

## 8. Guide de navigation et de maintenance

- Toute modification d'un fichier de `sql/` sur une base qui existe ailleurs doit avoir sa migration ici, avec le
  même contenu, idempotente.
- Rejouer une migration déjà appliquée ne doit rien casser : tester deux fois de suite.
- Logs : la sortie de `psql` s'affiche dans le terminal ; erreurs fréquentes : `role "svc_x" does not exist`
  (schéma pas encore créé : `make db-add-schema`).

---
Parent : [infra/postgres](../README.md)
