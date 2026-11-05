# streaming/jobs : les sept jobs Flink

## 1. Présentation et rôle

Module Maven `streaming-jobs` (paquet `com.watchstore.streaming.jobs`) : une classe `main` par job, un seul jar
`target/watchstore-streaming.jar` (« shadé », dépendances incluses) soumis au cluster avec `flink run -c <classe>`.

| Job | Fonction |
|---|---|
| `KpiRealtimeJob` | KPI à la minute (`orders_count`, `revenue_cents`, `payment_failures`) et taux de rupture (`stockout_rate`) |
| `LowStockAlertJob` | alerte rupture proche (`low_stock`) |
| `PaymentFailureSpikeJob` | alerte pic de refus de paiement (`payment_failure_spike`) |
| `OrderPeakJob` | alerte pic de commandes (`order_peak`) |
| `AbandonedCartJob` | alerte panier abandonné (`abandoned_cart`) |
| `WarehouseFillJob` | taux de remplissage des entrepôts et alerte `warehouse_saturation` |
| `FraudDetectionJob` | détection de fraude par client : `fraud_repeated_refusals`, `fraud_multiple_cards`, `fraud_order_burst` (critiques), `fraud_abnormal_amount` (warning) |

Les tests unitaires (`src/test`) vérifient les opérateurs à état sans Kafka ni PostgreSQL.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  P[["payments.v1"]] --> KPI["KpiRealtimeJob"]
  P --> PFS["PaymentFailureSpikeJob"]
  P --> OP["OrderPeakJob"]
  P --> FD["FraudDetectionJob"]
  I[["inventory.v1"]] --> KPI
  I --> LS["LowStockAlertJob"]
  I --> WF["WarehouseFillJob"]
  C[["clickstream.v1"]] --> AC["AbandonedCartJob"]
  KPI --> KW[("analytics.kpi_windows")]
  WF --> WFT[("analytics.warehouse_fill")]
  LS & PFS & OP & AC & WF & FD --> AL[("analytics.alerts")]
  LS & PFS & OP & AC & WF & FD --> AK[["alerts.v1"]]
  CO["streaming/common"] -.-> KPI & LS & PFS & OP & AC & WF & FD
```

Entrant : `docker/images/flink/Dockerfile` (compilation), `submit-jobs.sh` via `flink-submit` (soumission).
Sortant : `streaming-common`, Kafka, PostgreSQL `analytics`. Lu ensuite par `services/dashboard` (et, pour les
alertes `fraud_*`, par la boutique `services/shop` via la route Dashboard `/v1/fraud/customers/{id}`).

## 3. Structure détaillée

```
jobs/
├── pom.xml
├── src/main/java/com/watchstore/streaming/jobs/
│   ├── AbandonedCartJob.java  FraudDetectionJob.java  KpiRealtimeJob.java
│   ├── LowStockAlertJob.java  OrderPeakJob.java  PaymentFailureSpikeJob.java  WarehouseFillJob.java
│   └── README.md
└── src/test/java/com/watchstore/streaming/jobs/
    ├── FraudDetectionTest.java  LowStockDetectorTest.java  OrderPeakDetectorTest.java  StockoutTrackerTest.java
    └── README.md
```

| Fichier / dossier | Rôle |
|---|---|
| `pom.xml` | Module `streaming-jobs` : dépend de `streaming-common`, `flink-clients`, tests JUnit 5 + test-jars Flink ; `maven-shade-plugin` (`finalName` `watchstore-streaming`). **Configuration de build.** |
| `src/main/java/.../jobs/` | Les sept jobs, **points d'entrée** (méthodes `main`). Détail : [README](src/main/java/com/watchstore/streaming/jobs/README.md). |
| `src/test/java/.../jobs/` | Quatre classes de tests d'opérateurs. Détail : [README](src/test/java/com/watchstore/streaming/jobs/README.md). |
| `target/watchstore-streaming.jar` | **Généré** : le livrable copié dans `/opt/flink/usrlib/`. |

## 4. Fonctionnement technique et fonctionnel

| Job | Topic (groupe) | Opérateur | Retard | Checkpoint | Sortie |
|---|---|---|---|---|---|
| `KpiRealtimeJob` | `payments.v1` (`flink-kpi`) + `inventory.v1` (`flink-kpi-stockout`, depuis le début) | `windowAll` fixe 1 min + `StockoutTracker` | 10 min / 2 min | 10 s | `kpi_windows` (upsert `window_start, metric`) |
| `LowStockAlertJob` | `inventory.v1` (`flink-low-stock`) | `LowStockDetector`, état TTL 7 j | 2 min | 10 s | alertes |
| `PaymentFailureSpikeJob` | `payments.v1` (`flink-payment-spike`) | `windowAll` glissante 5 min / 1 min | 2 min | 5 s | alertes |
| `OrderPeakJob` | `payments.v1` (`flink-order-peak`) | `windowAll` 1 min + `PeakDetector` | 2 min | 10 s | alertes |
| `AbandonedCartJob` | `clickstream.v1` (`flink-abandoned-cart`) | session 30 min par `session_id` | 5 min | 30 s | alertes |
| `WarehouseFillJob` | `inventory.v1` (`flink-warehouse-fill`) | `FillTracker` par entrepôt, timer par minute | 2 min | 10 s | `warehouse_fill` (upsert) + alertes |
| `FraudDetectionJob` | `payments.v1` (`flink-fraud`), seuls les événements avec `customer_id` | par `customer_id` : fenêtre glissante 10 min / 1 min (`Velocity` + `VelocityRules`) et `AbnormalAmount` (état par client) | 2 min | 5 s | alertes (`subject_id` = `customer_id`) |

Remarques :
- les jobs à `windowAll` ou à clé constante (`"all"`, `"orders"`) tournent sur une seule sous-tâche : volumes de démo ;
- `PaymentFailureSpikeJob` peut émettre jusqu'à cinq alertes pour un même pic soutenu (une par fenêtre glissante,
  identifiant lié au début de fenêtre) ;
- `FraudDetectionJob` est partitionné par `customer_id` ; ses alertes critiques bloquent le client à la caisse
  pendant `FRAUD_BLOCK_MINUTES` (30 min, Dashboard) ;
- le nom passé à `env.execute` (`watchstore-<nom>`) est celui que `submit-jobs.sh` recherche pour ne pas resoumettre.

## 5. Flux de données et interactions

Exemple `KpiRealtimeJob` : `payment_captured` / `payment_refused` → fenêtre `[14:00, 14:01[` → calculée quand le
watermark dépasse 14:01 (paiement daté ≥ 14:11 lu) → trois lignes `kpi_windows` → Dashboard `/v1/dashboard/summary`.
Détail de chaque flux : [docs/streaming/jobs.md](../../docs/streaming/jobs.md).

## 6. Démarrage et exécution

```bash
cd streaming && mvn -B verify                 # compile common + jobs, lance les tests unitaires (4 classes)
cd streaming && mvn -B package -DskipTests    # jar : jobs/target/watchstore-streaming.jar
make up-stream                                # image Flink reconstruite, jobs soumis par flink-submit
```

| Variable | Job | Défaut |
|---|---|---|
| `ALERT_PAYMENT_MIN_FAILURES` / `ALERT_PAYMENT_MIN_RATIO` | PaymentFailureSpikeJob | `5` / `0.3` |
| `ALERT_ORDER_PEAK_WINDOW_MIN` / `_BASELINE_MIN` / `_FACTOR` / `_MIN_ORDERS` | OrderPeakJob | `5` / `30` / `3` / `20` |
| `ALERT_CART_MIN_CENTS` | AbandonedCartJob | `10000` |
| `ALERT_WAREHOUSE_PCT` | WarehouseFillJob | `90` |
| `ALERT_FRAUD_WINDOW_MIN` / `_MAX_REFUSALS` / `_MAX_CARDS` / `_MAX_ATTEMPTS` | FraudDetectionJob | `10` / `3` / `3` / `6` |
| `ALERT_FRAUD_AMOUNT_CEILING_CENTS` / `ALERT_FRAUD_AMOUNT_FACTOR` | FraudDetectionJob | `400000` / `5` |
| `KAFKA_BOOTSTRAP`, `ANALYTICS_JDBC_URL`, `ANALYTICS_DB_PWD` | tous (via `Pipelines`) | voir [common/README.md](../common/README.md) |

Les `ALERT_*` sont lues au chargement de la classe. Elles sont déclarées dans `.env.example` (mêmes valeurs que
les défauts du code et que `streaming/alert_rules.yaml`) et passées aux conteneurs Flink par `x-flink-env`
(`docker/compose/streaming.yaml`) ; vide ou absente = défaut du code. Prise en compte : recréer les conteneurs Flink.

## 7. Exemples pratiques

```bash
# Soumettre un seul job à la main (depuis le conteneur de soumission)
docker compose exec flink-jobmanager /opt/flink/bin/flink run -d -m flink-jobmanager:8081 \
  -c com.watchstore.streaming.jobs.OrderPeakJob /opt/flink/usrlib/watchstore-streaming.jar

# Remplissage des entrepôts écrit par WarehouseFillJob
docker compose exec postgres psql -U postgres -d watchstore -c \
  "SELECT DISTINCT ON (warehouse_id) warehouse_id, window_start, fill_pct, status FROM analytics.warehouse_fill ORDER BY warehouse_id, window_start DESC;"
```

```sql
-- Alertes de fraude d'un client (subject_id = customer_id)
SELECT alert_type, severity, message, detected_at FROM analytics.alerts
 WHERE alert_type LIKE 'fraud\_%' ORDER BY detected_at DESC LIMIT 10;
```

Quel fichier ouvrir pour… la tolérance de retard des KPI : `KpiRealtimeJob.java` (`Duration.ofMinutes(10)`) ;
la règle de pic : `OrderPeakJob.PeakDetector` ; le calcul du panier : `AbandonedCartJob.Detect` ; les règles de
fraude : `FraudDetectionJob.VelocityRules` et `FraudDetectionJob.AbnormalAmount`.

## 8. Guide de navigation et de maintenance

- Nouveau job : nouvelle classe ici, `FLINK_JOBS` dans `docker/compose/streaming.yaml`, type d'alerte dans le
  `CHECK` de `analytics.alerts`, test avec `KeyedOneInputStreamOperatorTestHarness` dans `src/test`.
- Rendre les opérateurs testables : classes internes `static` (et `public` si utilisées hors paquet).
- Logs : `docker compose logs -f flink-taskmanager flink-submit` ; interface http://localhost:8084.
- Piège : modifier l'état d'un opérateur (`MapStateDescriptor`, types) rend la restauration d'un checkpoint
  existant impossible ; repartir sans état (le job relira depuis les offsets validés).

---

Liens : [README parent (streaming/)](../README.md) · [sources des jobs](src/main/java/com/watchstore/streaming/jobs/README.md) ·
[tests](src/test/java/com/watchstore/streaming/jobs/README.md)
