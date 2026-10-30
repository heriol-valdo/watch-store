# infra/cron

Planification des jobs batch : `ofelia.ini`, lu par le conteneur `cron` (Ofelia, profil `lake`).
Heures **locales** (variable `TZ` du `.env`, passée aux conteneurs `cron`, `lake-batch` et `lake-ingest`).

| Heure | Job | Conteneur | Action |
|---|---|---|---|
| 00:10 | `pg-partitions` | postgres | partitions mensuelles de `orders` / `order_lines` (mois courant + 3) |
| 00:30 | `extract-reference` | lake-batch | dim_warehouses, dim_products |
| 00:45 / 00:50 / 00:55 / 01:00 | `staging-orders` / `-inventory` / `-payments` / `-shipments` | lake-batch | raw > staging de la veille |
| 01:10 | `curated` | lake-batch | faits et dim_date de la veille |
| 01:40 | `consumption` | lake-batch | remplissage des entrepôts, ventes du jour |
| 03:30 | `maintenance` | lake-batch | OPTIMIZE et VACUUM Delta |
| 04:00 | `catalog-refresh` | lake-batch | `docs/lake/out/catalog.html` |
| 04:30 | `pg-outbox-purge` | postgres | lignes outbox de plus de 7 jours |

Rien entre 02:00 et 03:00 (changement d'heure). Commandes entre guillemets simples, sans `;`, `#` ni
guillemet double (format gcfg d'Ofelia) ; le SQL des jobs PostgreSQL est dans `infra/postgres/sql/cron/`.
Suivi : `docker compose logs cron`, métriques des jobs du lake dans la Pushgateway (alerte `BatchJobNotSucceeded`).

**Responsable** : P2 (voir `docs/planning/`).
