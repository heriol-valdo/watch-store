# Temps réel (Java 17 / Apache Flink 1.19)

Projet Maven multi-modules : `common/` (enveloppe d'événement, DLQ, sources et sinks exactly-once)
et `jobs/` (une classe par job). Détail des jobs : [`docs/streaming/jobs.md`](../docs/streaming/jobs.md).
Choix : [ADR-008](../docs/adr/adr-008.md) (Flink en Java pour le temps réel, Spark pour le lake) et
[ADR-009](../docs/adr/adr-009.md) (exactly-once de bout en bout).

```bash
mvn -B verify                                  # tests (harnais d'opérateur Flink)
docker compose --profile stream up -d          # cluster + soumission automatique des jobs
```

## 1. Présentation et rôle

`streaming/` est le **volet temps réel** de WatchStore. Il lit les événements métier publiés dans Kafka
(outbox des services relayée par Debezium, clickstream du générateur de trafic), calcule des indicateurs à la
minute et détecte des situations à signaler, puis écrit les résultats dans le schéma PostgreSQL `analytics`
que le service Dashboard expose au front.

**Sept jobs** Flink indépendants, compilés dans un seul jar (`watchstore-streaming.jar`) :

| Job | Ce qu'il produit | Onglet du front |
|---|---|---|
| `KpiRealtimeJob` | KPI à la minute : commandes payées, chiffre d'affaires, échecs de paiement, taux de rupture | Vue d'ensemble |
| `LowStockAlertJob` | alerte `low_stock` (rupture proche, cas d'usage principal de la démo) | Vue d'ensemble |
| `PaymentFailureSpikeJob` | alerte `payment_failure_spike` (pic de refus de paiement) | Vue d'ensemble |
| `OrderPeakJob` | alerte `order_peak` (pic de commandes) | Vue d'ensemble |
| `AbandonedCartJob` | alerte `abandoned_cart` (panier abandonné significatif) | Vue d'ensemble |
| `WarehouseFillJob` | taux de remplissage par entrepôt et alerte `warehouse_saturation` | Logistique |
| `FraudDetectionJob` | alertes de fraude **par client** (`fraud_repeated_refusals`, `fraud_multiple_cards`, `fraud_order_burst`, `fraud_abnormal_amount`) ; une alerte critique bloque le client à la caisse de la boutique | Vue d'ensemble (alertes) ; boutique (blocage) |

> Il y a **7 jobs** depuis l'ajout de `OrderPeakJob` puis de `FraudDetectionJob` (voir `FLINK_JOBS` dans
> `data/kafka/compose.yaml`), dont **six jobs d'alerte** (tous sauf `KpiRealtimeJob`). Les ADR et le planning,
> documents historiques, citent encore 5 ou 6 jobs.

Le dossier ne contient aucune configuration d'infrastructure : le cluster (JobManager, TaskManager, soumission)
est décrit dans `data/kafka/compose.yaml` et l'image dans `docker/images/flink/`.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  subgraph Sources
    OB["Outbox PostgreSQL<br/>orders, inventory, payments"] -->|"Debezium (CDC)"| K
    GEN["tools/traffic-generator<br/>(clickstream)"] -->|"Kafka producer"| K
  end
  K[["Kafka<br/>payments.v1 · inventory.v1 · clickstream.v1"]] -->|"read_committed"| F
  subgraph F["streaming/ : cluster Flink"]
    C["common/<br/>Pipelines, ParseOrDeadLetter"] --- J["jobs/<br/>7 jobs"]
  end
  F -->|"JDBC upsert"| A[("PostgreSQL<br/>schéma analytics")]
  F -->|"transactionnel"| AL[["Kafka<br/>watchstore.alerts.v1"]]
  F -->|"messages illisibles"| DLQ[["Kafka<br/>&lt;topic&gt;.dlq"]]
  F <-->|"checkpoints S3"| M[("MinIO<br/>watchstore-checkpoints/flink")]
  A -->|"SQL"| D["data/dashboard-api"]
  D -->|"REST + SSE"| FR["frontend"]
  D -->|"GET /v1/fraud/customers/{id}"| SH["services/shop-service<br/>(blocage à la caisse)"]
  AL -->|"raw_ingest.py"| L[("data/lakehouse/ zone raw")]
```

| Sens | Avec qui | Protocole | Détail |
|---|---|---|---|
| Entrant | Kafka | Kafka (`read_committed`) | `watchstore.payments.v1`, `watchstore.inventory.v1`, `watchstore.clickstream.v1` |
| Sortant | PostgreSQL `analytics` | JDBC (rôle `svc_analytics`) | `kpi_windows`, `alerts`, `warehouse_fill` (schéma : `data/databases/postgres/sql/05_analytics.sql`) |
| Sortant | Kafka | producteur transactionnel | `watchstore.alerts.v1`, `watchstore.<topic>.dlq` |
| Sortant | MinIO | S3 (plugin `s3-fs-presto`) | checkpoints `s3://watchstore-checkpoints/flink`, savepoints `.../flink-savepoints` |
| Lu par | `data/dashboard-api` | SQL | `/v1/dashboard/summary`, `/orders-hourly`, `/alerts`, `/alerts/stream` (SSE), `/v1/logistics/warehouses/fill-rate`, `/v1/fraud/customers/{id}` (alertes `fraud_*`, lue par la boutique) |
| Lu par | `data/lakehouse/jobs/raw_ingest.py` | Kafka | archive `watchstore.alerts.v1` dans la zone raw |
| Lu par | `tools/traffic-generator/compare_counts.py` | SQL | preuve exactly-once (`make check-counts`) |
| Supervisé par | Prometheus | HTTP `:9249` | reporter Prometheus de Flink (label `prometheus.scrape`) |

## 3. Structure détaillée

```
streaming/
├── pom.xml                  POM parent : versions, modules common et jobs, plugins
├── alert_rules.yaml         seuils des alertes (référence des défauts, non lu par le code)
├── common/                  module streaming-common (briques partagées)
│   ├── pom.xml
│   └── src/main/java/com/watchstore/streaming/common/
│       ├── Alert.java  EventEnvelope.java  Json.java  ParseOrDeadLetter.java  Pipelines.java
└── jobs/                    module streaming-jobs (jar watchstore-streaming.jar)
    ├── pom.xml
    ├── src/main/java/com/watchstore/streaming/jobs/
    │   ├── KpiRealtimeJob.java  LowStockAlertJob.java  PaymentFailureSpikeJob.java  OrderPeakJob.java
    │   └── AbandonedCartJob.java  WarehouseFillJob.java  FraudDetectionJob.java
    └── src/test/java/com/watchstore/streaming/jobs/
        └── EarlyUpdatesTest.java  FraudDetectionTest.java  LowStockDetectorTest.java  OrderPeakDetectorTest.java  StockoutTrackerTest.java
```

| Fichier / dossier | Rôle |
|---|---|
| `pom.xml` | POM parent (`packaging pom`) : Java 17, Flink 1.19.1, connecteurs Kafka et JDBC `3.2.0-1.19`, BOM Jackson 2.17.2, PostgreSQL 42.7.4, JUnit 5.10.3 ; Flink `provided`, connecteurs embarqués. **Point d'entrée du build.** |
| `alert_rules.yaml` | Référence documentaire des seuils et de leurs variables `ALERT_*` : mêmes valeurs que les défauts du code et que `.env.example`. Aucun code ne le lit (un seul mécanisme de configuration : les variables). |
| `common/` | Module `streaming-common` : enveloppe, DLQ, sources/sinks, alertes. Voir [common/README.md](common/README.md). |
| `jobs/` | Module des sept jobs (une classe `main` par job) et de leurs tests. Voir [jobs/README.md](jobs/README.md). |
| `*/target/` | **Généré** par Maven (ignoré par git) ; `jobs/target/watchstore-streaming.jar` est le livrable. |

## 4. Fonctionnement technique et fonctionnel

### Les 7 jobs

| Job (nom Flink) | Topic consommé (groupe) | Fenêtre / état | Retard toléré (watermark) | Checkpoint | Table / topic écrits |
|---|---|---|---|---|---|
| `KpiRealtimeJob` (`watchstore-kpi-realtime`) | `payments.v1` (`flink-kpi`) | fenêtre fixe 1 min, temps métier, tout le flux | **10 min** | 10 s | `analytics.kpi_windows` : `orders_count`, `revenue_cents`, `payment_failures` |
| idem, 2e source | `inventory.v1` (`flink-kpi-stockout`, relu depuis le début) | état par couple produit × entrepôt, timer de fin de minute | 2 min | 10 s | `analytics.kpi_windows` : `stockout_rate` |
| `LowStockAlertJob` (`watchstore-low-stock-alert`) | `inventory.v1` (`flink-low-stock`) | état « déjà alerté » par produit\|entrepôt, TTL 7 j | 2 min | 10 s | `analytics.alerts` + `alerts.v1` |
| `PaymentFailureSpikeJob` (`watchstore-payment-failure-spike`) | `payments.v1` (`flink-payment-spike`) | fenêtre glissante 5 min, pas 1 min | 2 min | **5 s** | `analytics.alerts` + `alerts.v1` |
| `OrderPeakJob` (`watchstore-order-peak`) | `payments.v1` (`flink-order-peak`) | fenêtre fixe 1 min puis historique 35 min (5 récentes contre 30 de référence) | 2 min | 10 s | `analytics.alerts` + `alerts.v1` |
| `AbandonedCartJob` (`watchstore-abandoned-cart`) | `clickstream.v1` (`flink-abandoned-cart`) | fenêtre de session, 30 min d'inactivité, clé `session_id` | 5 min | **30 s** | `analytics.alerts` + `alerts.v1` |
| `WarehouseFillJob` (`watchstore-warehouse-fill`) | `inventory.v1` (`flink-warehouse-fill`) | état `on_hand` par produit, clé entrepôt, timer de fin de minute | 2 min | 10 s | `analytics.warehouse_fill` + alerte `warehouse_saturation` |
| `FraudDetectionJob` (`watchstore-fraud-detection`) | `payments.v1` (`flink-fraud`), événements avec `customer_id` | clé `customer_id` : fenêtre glissante 10 min, pas 1 min + état « paiements acceptés, somme » par client | 2 min | **5 s** | `analytics.alerts` + `alerts.v1` (`subject_id` = `customer_id`) |

`watchstore.orders.v1`, `shipments.v1`, `catalog.v1` et `audit.v1` ne sont lus par **aucun** job Flink
(uniquement par le lake ou le service Logs).

### Règles d'alerte

| Type | Gravité | Sujet | Règle | Variables (défaut) |
|---|---|---|---|---|
| `low_stock` | `warning`, `critical` si `available = 0` | `product_id` | `available <= reorder_threshold`, une alerte par passage sous le seuil | aucune (seuil propre à chaque produit) |
| `payment_failure_spike` | `critical` | `payments` | ≥ 5 refus **et** ≥ 30 % de refus sur 5 min | `ALERT_PAYMENT_MIN_FAILURES` (5), `ALERT_PAYMENT_MIN_RATIO` (0.3) |
| `order_peak` | `warning` | `orders` | 5 dernières min ≥ 3 × moyenne des 30 précédentes ramenée à 5 min **et** ≥ 20 commandes | `ALERT_ORDER_PEAK_WINDOW_MIN` (5), `..._BASELINE_MIN` (30), `..._FACTOR` (3), `..._MIN_ORDERS` (20) |
| `abandoned_cart` | `info` | `session_id` | ajout au panier, pas de `checkout_started`, panier ≥ 100 € | `ALERT_CART_MIN_CENTS` (10000) |
| `warehouse_saturation` | `warning` | `warehouse_id` | remplissage ≥ 90 % (au passage du seuil) | `ALERT_WAREHOUSE_PCT` (90) |
| `fraud_repeated_refusals` | `critical` | `customer_id` | ≥ 3 paiements refusés sur 10 min glissantes | `ALERT_FRAUD_WINDOW_MIN` (10), `ALERT_FRAUD_MAX_REFUSALS` (3) |
| `fraud_multiple_cards` | `critical` | `customer_id` | ≥ 3 empreintes de carte (`card_fingerprint`) différentes sur 10 min | `ALERT_FRAUD_MAX_CARDS` (3) |
| `fraud_order_burst` | `critical` | `customer_id` | ≥ 6 tentatives de paiement sur 10 min (robot) | `ALERT_FRAUD_MAX_ATTEMPTS` (6) |
| `fraud_abnormal_amount` | `warning` | `customer_id` | montant ≥ 4 000 €, ou (après 3 paiements acceptés) > 5 × panier moyen du client | `ALERT_FRAUD_AMOUNT_CEILING_CENTS` (400000), `ALERT_FRAUD_AMOUNT_FACTOR` (5) |

Une alerte `fraud_*` **critique** de moins de 30 min (`FRAUD_BLOCK_MINUTES`, service Dashboard) bloque le client :
la boutique refuse alors le paiement sans lancer la Saga.

### Fenêtres et watermarks

- Tous les jobs travaillent en **temps métier** (`event_time` de l'enveloppe), jamais en heure d'arrivée.
- Watermark = plus grande heure métier vue − retard toléré (`forBoundedOutOfOrderness`), avec
  `withIdleness(1 min)` pour qu'une partition muette ne bloque pas les autres.
- Les KPI (`KpiRealtimeJob`) n'attendent pas la clôture : le déclencheur `EarlyUpdates` écrit le total de la
  minute au plus tard 10 s après chaque paiement, puis le total définitif à la clôture (10 min de tolérance),
  par upsert. Un événement plus en retard que la tolérance est ignoré par les fenêtres (pas de sortie latérale).
- Ordres de grandeur : rupture quasi immédiate (pas de fenêtre) ; pic de refus ≈ 2 min après la fin de fenêtre ;
  remplissage ≈ 3 min après la minute mesurée ; panier abandonné ≈ 35 min après le dernier clic.

### Exactly-once de bout en bout (ADR-009)

1. **Source** : offsets Kafka stockés dans le checkpoint, lecture `read_committed`.
2. **Checkpoints** `EXACTLY_ONCE` toutes les 5 à 30 s selon le job, backend **RocksDB**, stockés dans **MinIO**
   (`s3://watchstore-checkpoints/flink`), **conservés à l'annulation** (`RETAIN_ON_CANCELLATION`), redémarrage
   `exponential-delay` (tout cela dans `FLINK_PROPERTIES`, `data/kafka/compose.yaml`).
3. **Sink PostgreSQL** : le `JdbcSink` est « au moins une fois », mais chaque écriture est **idempotente** :
   `ON CONFLICT (window_start, metric) DO UPDATE` (KPI), `ON CONFLICT (warehouse_id, window_start) DO UPDATE`
   (remplissage), `ON CONFLICT (alert_id) DO NOTHING` (alertes, identifiant SHA-1 déterministe).
4. **Sink Kafka** (alertes, DLQ) : producteur **transactionnel** à commit en deux phases, aligné sur les checkpoints.
5. **Messages illisibles** : sortie latérale vers `<topic>.dlq`, le job continue.

Reprise : panne de TaskManager → Flink reprend seul depuis le dernier checkpoint (`make chaos-flink`, puis
`make check-counts` : écart attendu 0). Perte du JobManager (pas de haute disponibilité) → `flink-submit`
resoumet le job **sans** checkpoint : il repart des offsets validés de son groupe avec un état vide, sauf la
source du taux de rupture qui relit `inventory.v1` depuis le début.

## 5. Flux de données et interactions

```mermaid
sequenceDiagram
  participant SVC as Service (inventory)
  participant DBZ as Debezium
  participant K as Kafka inventory.v1
  participant FL as LowStockAlertJob
  participant PG as analytics.alerts
  participant KA as Kafka alerts.v1
  participant DB as Dashboard
  participant UI as Front
  SVC->>SVC: UPDATE stock + INSERT outbox (même transaction)
  DBZ->>K: événement stock_reserved (état complet de la ligne)
  K->>FL: lecture read_committed
  FL->>FL: ParseOrDeadLetter, watermark, clé produit|entrepôt
  FL->>PG: INSERT ... ON CONFLICT (alert_id) DO NOTHING
  FL->>KA: message transactionnel (visible au checkpoint)
  DB->>PG: SELECT alerts WHERE detected_at > dernier vu
  DB-->>UI: Server-Sent Events /v1/dashboard/alerts/stream
```

Étapes communes à tous les jobs (`Pipelines.events`) : source Kafka → `ParseOrDeadLetter` (enveloppe ou DLQ)
→ horodatage et watermarks → logique du job (fenêtre ou `KeyedProcessFunction`) → sink(s).

## 6. Démarrage et exécution

Prérequis : Docker Compose v2.20+, `make`, `.env` créé par `make init`. Pour compiler hors conteneur : JDK 17 et Maven 3.9.

| Commande | Effet |
|---|---|
| `cd streaming && mvn -B verify` | compile les deux modules et lance les tests unitaires (CI : job `java`) |
| `cd streaming && mvn -B package -DskipTests` | produit `jobs/target/watchstore-streaming.jar` |
| `make up-stream` | socle + Kafka, Debezium, Flink ; l'image Flink compile le jar (`docker/images/flink/Dockerfile`) |
| `docker compose --profile stream up -d --build flink-jobmanager flink-taskmanager flink-submit` | reconstruire et relancer Flink après une modification du code |
| `make chaos-flink` puis `make check-counts` | démonstration de reprise sans perte |
| `make demo-rupture` / `make demo-refus` | déclencher `low_stock` / des refus de paiement |

`flink-submit` tourne en continu : toutes les 60 s il exécute `submit-jobs.sh`, qui soumet chaque classe de
`FLINK_JOBS` dont le job (nom `watchstore-<classe en kebab-case sans « Job »>`) n'est pas `RUNNING`.

| Variable | Rôle | Défaut |
|---|---|---|
| `KAFKA_BOOTSTRAP` | brokers Kafka (sources et sinks) | `kafka:9092` (`.env.example` et code) |
| `ANALYTICS_JDBC_URL` | URL JDBC du schéma `analytics` | compose : `jdbc:postgresql://postgres:5432/${POSTGRES_DB}?currentSchema=analytics` ; code : base `watchstore` |
| `ANALYTICS_DB_PWD` | mot de passe du rôle `svc_analytics` (utilisateur codé en dur) | `CHANGE_ME` (`.env.example`), généré par `make init` |
| `FLINK_JOBS` | classes à soumettre (séparées par des espaces) | les 7 classes, `data/kafka/compose.yaml` |
| `FLINK_PROPERTIES` | configuration du cluster : 8 slots, RocksDB, checkpoints S3, MinIO, reporter Prometheus `:9249` | `data/kafka/compose.yaml` |
| `FLINK_VERSION` | image de base Flink | `1.19.1-java17` |
| `FLINK_UI_PORT` | port local de l'interface Flink | `8084` |
| `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` | identifiants S3 des checkpoints | `watchstore` / `CHANGE_ME` |
| `ALERT_*` | seuils des alertes (voir section 4) | déclarées dans `.env.example` (valeurs = défauts du code), passées par `x-flink-env` ; vide ou absente = défaut du code |

Dépendances : `kafka-init` (topics de `data/kafka/topics/topics.txt`) et `minio-init` (bucket `watchstore-checkpoints`)
doivent avoir réussi ; PostgreSQL doit avoir créé le schéma `analytics` ; Debezium (`kafka-connect`) alimente les topics.

## 7. Exemples pratiques

```bash
# État des jobs (7 attendus en RUNNING)
curl -s http://localhost:8084/jobs/overview | jq -r '.jobs[] | "\(.name) \(.state)"'
# watchstore-low-stock-alert RUNNING
# watchstore-kpi-realtime RUNNING ...

# Dernières minutes calculées
docker compose exec postgres psql -U postgres -d watchstore -c \
  "SELECT window_start, metric, value FROM analytics.kpi_windows ORDER BY window_start DESC, metric LIMIT 8;"

# Dernières alertes
docker compose exec postgres psql -U postgres -d watchstore -c \
  "SELECT alert_type, severity, subject_id, message, detected_at FROM analytics.alerts ORDER BY detected_at DESC LIMIT 5;"

# Alertes de fraude par client (subject_id = customer_id)
docker compose exec postgres psql -U postgres -d watchstore -c \
  "SELECT alert_type, severity, subject_id, message FROM analytics.alerts WHERE alert_type LIKE 'fraud\_%' ORDER BY detected_at DESC LIMIT 5;"

# Alertes publiées dans Kafka (lecture transactionnelle)
docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 \
  --topic watchstore.alerts.v1 --isolation-level read_committed --from-beginning --max-messages 3
# {"alertId":"3f1c…","alertType":"low_stock","severity":"warning","subjectId":"WS-000001",…}

# Résumé exposé par le Dashboard (jeton obtenu sur /v1/auth/login)
TOKEN=$(curl -s -X POST http://localhost:8080/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"analyst@watchstore.local","password":"<DEMO_PASSWORD>"}' | jq -r .access_token)
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8080/v1/dashboard/summary
# {"orders_count":…, "revenue_cents":…, "payment_failures":…, "stockout_rate":0.0405, "data_freshness_seconds":…}
```

| Pour… | Ouvrir |
|---|---|
| changer une tolérance de retard, un checkpoint, un topic | le `main` du job dans `jobs/src/main/java/.../jobs/` |
| changer la source Kafka, la DLQ, le sink JDBC ou Kafka | `common/src/main/java/.../common/Pipelines.java` |
| changer le backend d'état, le stockage des checkpoints, les slots | `FLINK_PROPERTIES` dans `data/kafka/compose.yaml` |
| ajouter un job à la soumission | `FLINK_JOBS` dans `data/kafka/compose.yaml` |
| modifier les tables écrites | `data/databases/postgres/sql/05_analytics.sql` (et les `CHECK` sur `metric`, `alert_type`) |

## 8. Guide de navigation et de maintenance

- **Ajouter un job** : créer la classe dans `jobs/src/main/java/com/watchstore/streaming/jobs/` en réutilisant
  `Pipelines.environment/events/sinkAlerts`, nommer l'exécution `env.execute("watchstore-<nom-kebab>")` (sinon
  `submit-jobs.sh` le resoumet en boucle), l'ajouter à `FLINK_JOBS`, ajouter le type d'alerte au `CHECK` de
  `analytics.alerts`, documenter le seuil dans `alert_rules.yaml` et `docs/streaming/jobs.md`. Prévoir un slot
  (8 slots pour 7 jobs aujourd'hui).
- **Ajouter un topic lu** : le déclarer dans `data/kafka/topics/topics.txt` (et son `.dlq`, sinon la DLQ échoue :
  `KAFKA_AUTO_CREATE_TOPICS_ENABLE=false`).
- **Logs** : `docker compose logs -f flink-jobmanager flink-taskmanager flink-submit`, ou Grafana / Loki
  (`{service="flink-taskmanager"}`). Interface Flink : http://localhost:8084 (exceptions, checkpoints, backpressure).
- **Erreurs fréquentes** :
  - KPI vides ou en retard : normal pendant ~11 min, ou watermark figé faute de trafic (`make demo`).
  - Job qui redémarre en boucle : souvent PostgreSQL (`ANALYTICS_DB_PWD`) ou un topic manquant ; lire l'exception
    dans l'interface Flink.
  - `NoSuchMethodError` Jackson : versions mélangées, d'où le BOM Jackson dans le POM parent.
  - Aucune alerte `order_peak` : préchauffage de 35 min après un démarrage sans état.
  - Changer un seuil : modifier la variable `ALERT_*` dans `.env` puis recréer les conteneurs Flink
    (`make up-stream`) ; `alert_rules.yaml` n'est qu'une référence et n'a pas d'effet à lui seul.
- **Pièges** : changer la logique d'un opérateur à état peut rendre un checkpoint incompatible (repartir sans
  état) ; le taux de rupture ne compte que les couples ayant émis au moins un événement dans la rétention Kafka (30 j).

---

Liens : [README racine](../README.md) · [common/](common/README.md) · [jobs/](jobs/README.md) ·
[docs/streaming/jobs.md](../docs/streaming/jobs.md) · [docs/FLUX.md, section 9](../docs/FLUX.md#9-flink--le-temps-réel)
