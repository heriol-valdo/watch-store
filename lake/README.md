# Lakehouse (Python / PySpark + Delta Lake sur MinIO)

| Job | Quand | Rôle |
|---|---|---|
| `jobs/raw_ingest.py` | en continu (conteneur lake-ingest, micro-lot d'une minute) | Kafka > raw |
| `jobs/extract_reference.py` | cron 00:30 | PostgreSQL et MongoDB > dim_warehouses, dim_products (règles `dim_products`) |
| `jobs/staging.py <orders\|inventory\|payments\|shipments>` | cron 00:45 à 01:00 | raw > staging, qualité, quarantaine, pseudonymisation de `customer_id` |
| `jobs/curated.py` | cron 01:10 | staging > curated : fact_orders, fact_order_lines, fact_stock_snapshots, fact_shipments (MERGE idempotent), dim_date |
| `jobs/consumption.py` | cron 01:40 | curated > consumption (remplissage, ventes) |
| `jobs/maintenance.py` | cron 03:30 | OPTIMIZE et VACUUM |
| `jobs/catalog_refresh.py` | cron 04:00 | catalogue de données (`conf/catalog.yaml`) > `docs/lake/out/catalog.html` |
| `jobs/time_travel_demo.py` | soutenance | historique et retour à une version |

Zones et règles de passage : `docs/lake/zones.md`. Planning : `infra/cron/ofelia.ini` (heure locale, `TZ` du `.env`).
Les jobs batch traitent la journée de la veille (`--date`) et poussent une métrique de succès vers la
Pushgateway ; sans le profil `obs`, ils réussissent quand même (avertissement dans le log).
