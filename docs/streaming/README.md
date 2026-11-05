# docs/streaming/ : documentation des jobs temps réel

## 1. Présentation et rôle

Ce dossier documente les **traitements temps réel** de WatchStore : les sept jobs Apache Flink (Java 17, Flink 1.19)
qui lisent les topics Kafka et produisent les KPI à la minute et les alertes (rupture de stock, pic de refus de
paiement, pic de commandes, panier abandonné, saturation d'entrepôt, fraude par client de la boutique). Il précise pour chaque job son entrée, sa
fenêtre ou son état, sa tolérance de retard, son intervalle de checkpoint, sa sortie et l'onglet du front qui l'affiche,
ainsi que les garanties (exactly-once, DLQ, reprise après panne).

Le code est dans `streaming/` ; ce dossier explique le comportement attendu.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  J["docs/streaming/jobs.md"] -->|"décrit"| FL["streaming/jobs<br/>+ streaming/common"]
  K[["Kafka<br/>payments.v1, inventory.v1,<br/>clickstream.v1"]] --> FL
  FL -->|"upsert JDBC"| AN[("PostgreSQL analytics<br/>kpi_windows, alerts,<br/>warehouse_fill")]
  FL -->|"sink transactionnel"| AL[["watchstore.alerts.v1<br/>+ *.dlq"]]
  AN --> DASH["services/dashboard<br/>(SSE vers le front,<br/>blocage fraude pour la boutique)"]
  AL -->|"archivage"| LAKE[("lake raw<br/>raw_ingest.py")]
  FL -->|"checkpoints"| MINIO[("MinIO<br/>watchstore-checkpoints")]
```

- **Entrant** : cité par `docs/FLUX.md` (section 9), `streaming/README.md`, ADR-008 et ADR-009.
- **Sortant** : renvoie vers `streaming/`, `streaming/alert_rules.yaml`, `docker/compose/streaming.yaml`
  (`FLINK_JOBS`), `docker/images/flink/submit-jobs.sh`.

## 3. Structure détaillée

```
docs/streaming/
├── README.md
└── jobs.md
```

| Fichier | Rôle | Quand le lire |
|---|---|---|
| `jobs.md` | Tableau des 7 jobs (`KpiRealtimeJob`, `LowStockAlertJob`, `PaymentFailureSpikeJob`, `OrderPeakJob`, `AbandonedCartJob`, `WarehouseFillJob`, `FraudDetectionJob`), KPI de `analytics.kpi_windows` (dont `stockout_rate`), alertes de `analytics.alerts` et `watchstore.alerts.v1`, détail du pic de commandes et de la fraude par client, consommateurs du topic d'alertes (archivage lake), garanties et reprise | Avant de modifier un job ou un seuil ; pour expliquer un KPI absent ou en retard |

## 4. Fonctionnement technique et fonctionnel

Résumé (détail dans `jobs.md` et `docs/FLUX.md`, section 9) :

| Job | Entrée | Fenêtre / état | Retard toléré | Sortie |
|---|---|---|---|---|
| `KpiRealtimeJob` | `payments.v1` (+ `inventory.v1` pour `stockout_rate`) | fenêtre fixe 1 min en temps métier | 10 min | `analytics.kpi_windows` |
| `LowStockAlertJob` | `inventory.v1` | état « déjà alerté » par (produit, entrepôt), TTL 7 j | 2 min | `analytics.alerts` + `alerts.v1` |
| `PaymentFailureSpikeJob` | `payments.v1` | glissante 5 min, pas 1 min (≥ 5 refus et ≥ 30 %) | 2 min | idem |
| `OrderPeakJob` | `payments.v1` | 5 dernières min contre la moyenne des 30 précédentes (× 3, ≥ 20) | 2 min | idem |
| `AbandonedCartJob` | `clickstream.v1` | session de 30 min d'inactivité, panier ≥ 100 € | 5 min | idem |
| `WarehouseFillJob` | `inventory.v1` | unités par produit, minuteur par minute, alerte > 90 % | 2 min | `analytics.warehouse_fill` + alerte |

Garanties : checkpoints `EXACTLY_ONCE` (RocksDB, MinIO), sink Kafka transactionnel, sink PostgreSQL idempotent
(`ON CONFLICT`), identifiant d'alerte déterministe, messages illisibles en `<topic>.dlq`.

## 5. Flux de données et interactions

```mermaid
sequenceDiagram
  participant P as Payments (outbox)
  participant K as Kafka payments.v1
  participant F as KpiRealtimeJob
  participant A as analytics.kpi_windows
  participant D as Dashboard
  P->>K: payment_captured (via Debezium)
  K->>F: enveloppe (event_time)
  F->>F: fenêtre [14:00, 14:01[ fermée quand le watermark dépasse 14:01 (+10 min de tolérance)
  F->>A: upsert (window_start, metric)
  D->>A: GET /v1/dashboard/summary
```

## 6. Démarrage et exécution

Profil `stream` : `make up-stream`. Interface Flink : http://localhost:8084 (7 jobs `RUNNING`).

| Variable | Rôle | Défaut |
|---|---|---|
| `FLINK_UI_PORT` | Port de l'interface Flink | `8084` |
| `FLINK_VERSION` | Image Flink | `1.19.1-java17` |
| `ALERT_PAYMENT_MIN_FAILURES`, `ALERT_PAYMENT_MIN_RATIO`, `ALERT_CART_MIN_CENTS`, `ALERT_WAREHOUSE_PCT`, `ALERT_ORDER_PEAK_*`, `ALERT_FRAUD_*` | Seuils des alertes, déclarés dans `.env.example` et passés aux conteneurs Flink par `x-flink-env` (`docker/compose/streaming.yaml`) ; recréer les conteneurs Flink après modification | valeurs de `.env.example` = défauts codés dans chaque job = `streaming/alert_rules.yaml` ; vide ou absente = défaut du code |

## 7. Exemples pratiques

```bash
make demo-rupture     # rafale de ventes sur WS-000001 : alerte LowStockAlertJob en direct
make demo-refus       # paiements refusés : PaymentFailureSpikeJob après ~2 min
make chaos-flink && make check-counts   # reprise sans perte : écart attendu 0
docker compose exec postgres psql -U postgres -d watchstore \
  -c "SELECT metric, max(window_start), sum(value) FROM analytics.kpi_windows GROUP BY 1"
```

## 8. Guide de navigation et de maintenance

- **Nouveau job** : classe dans `streaming/jobs/`, ajout à `FLINK_JOBS` (`docker/compose/streaming.yaml`), ligne dans
  le tableau de `jobs.md` et dans `docs/FLUX.md`.
- **Nouveau seuil** : code du job (`Pipelines.env("ALERT_...", défaut)`), variable dans `.env.example` et dans
  `x-flink-env`, puis `streaming/alert_rules.yaml` (référence documentaire des défauts, non lue par le code) et `jobs.md`.
- **Logs** : `docker compose logs flink-taskmanager`, `docker compose logs flink-submit` ; métriques Flink dans
  Prometheus (port 9249).
- **Piège** : la section « Qui consomme `watchstore.alerts.v1` ? » de `jobs.md` indique que `raw_ingest.py` ne lit pas
  ce topic ; le code actuel (`TOPICS` de `lake/jobs/raw_ingest.py`) l'inclut bien (archivage en zone raw). Le code fait foi.

---
Liens : [README parent](../README.md)
