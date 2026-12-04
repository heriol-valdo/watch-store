# Paquet `com.watchstore.streaming.jobs` (sources)

## 1. Présentation et rôle

Les sept jobs Flink de WatchStore, une classe par job, chacune avec sa méthode `main` (point d'entrée passé à
`flink run -c`). Chaque classe ne contient que la logique métier ; la plomberie (Kafka, DLQ, watermarks,
sinks) vient de `com.watchstore.streaming.common.Pipelines`.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  SUB["flink-submit<br/>submit-jobs.sh"] -->|"flink run -c"| J["*Job.main"]
  J -->|"Pipelines.events"| K[["Kafka payments / inventory / clickstream"]]
  J -->|"Pipelines.postgres / sinkAlerts"| PG[("analytics.kpi_windows<br/>alerts · warehouse_fill")]
  J -->|"sinkAlerts"| AL[["watchstore.alerts.v1"]]
  T["src/test"] -.->|"harnais"| J
```

## 3. Structure détaillée

```
jobs/
├── AbandonedCartJob.java
├── FraudDetectionJob.java
├── KpiRealtimeJob.java
├── LowStockAlertJob.java
├── OrderPeakJob.java
├── PaymentFailureSpikeJob.java
├── WarehouseFillJob.java
└── README.md
```

| Fichier | Nom Flink | Classes internes | Rôle |
|---|---|---|---|
| `KpiRealtimeJob.java` | `watchstore-kpi-realtime` | `Kpi` (record), `Totals`, `ToKpis`, `StockoutTracker` | KPI 1 min + taux de rupture |
| `LowStockAlertJob.java` | `watchstore-low-stock-alert` | `LowStockDetector` | alerte `low_stock` |
| `PaymentFailureSpikeJob.java` | `watchstore-payment-failure-spike` | `Count`, `Detect` | alerte `payment_failure_spike` |
| `OrderPeakJob.java` | `watchstore-order-peak` | `MinuteCount` (record), `Count`, `ToMinute`, `PeakDetector` | alerte `order_peak` |
| `AbandonedCartJob.java` | `watchstore-abandoned-cart` | `Detect` | alerte `abandoned_cart` |
| `WarehouseFillJob.java` | `watchstore-warehouse-fill` | `Fill` (record), `FillTracker`, `ALERTS` (sortie latérale) | `warehouse_fill` + `warehouse_saturation` |
| `FraudDetectionJob.java` | `watchstore-fraud-detection` | `Stats`, `Velocity`, `VelocityRules`, `AbnormalAmount` | alertes `fraud_repeated_refusals`, `fraud_multiple_cards`, `fraud_order_burst`, `fraud_abnormal_amount` (par client) |

## 4. Fonctionnement technique et fonctionnel

- **`KpiRealtimeJob`** : `Totals` accumule `[payés, CA, refus]` sur une fenêtre fixe d'1 min (`windowAll`), `ToKpis`
  émet trois `Kpi`. `StockoutTracker` (clé `"all"`) garde par couple `produit|entrepôt` `[heure, disponible]`
  et deux compteurs ; ignore un événement plus ancien que l'état retenu ; un timer de fin de minute publie
  `stockout_rate` arrondi à 4 décimales. Upsert `kpi_windows`, `batch_id = 0`.
- **`LowStockAlertJob`** : clé `produit|entrepôt` ; si `available <= reorder_threshold` et pas encore alerté → alerte
  (`critical` si 0) ; si `available > reorder_threshold` → réarmement. État TTL 7 jours.
- **`PaymentFailureSpikeJob`** : fenêtres glissantes 5 min / 1 min ; alerte si refus ≥ `MIN_FAILURES` et ratio ≥ `MIN_RATIO`.
- **`OrderPeakJob`** : `payment_captured` par minute, puis `PeakDetector` (clé `"orders"`) : `recent` = somme des
  `WINDOW_MIN` dernières minutes, `expected` = somme des `BASELINE_MIN` précédentes × `WINDOW_MIN / BASELINE_MIN` ;
  alerte si `recent >= MIN_ORDERS` et `recent >= FACTOR × expected`, une par pic ; préchauffage tant que la première
  minute vue est postérieure au début de la référence ; état élagué au-delà de la référence.
- **`AbandonedCartJob`** : session de 30 min par `session_id` ; panier = Σ `price_cents × max(1, quantity)` des
  `add_to_cart` − ceux des `remove_from_cart` ; alerte si pas de `checkout_started` et panier ≥ `MIN_CART_CENTS`.
- **`WarehouseFillJob`** : clé `warehouse_id` ; `on_hand` par produit, `capacity_units` ; timer de fin de minute →
  `Fill` (pourcentage à 2 décimales, statut `saturation_proche` si ≥ seuil) ; alerte au **passage** du seuil.
- **`FraudDetectionJob`** : paiements portant un `customer_id` (la Saga d'Orders le transmet pour toute commande : boutique, console,
  générateur de trafic), clé `customer_id`. Branche
  « vitesse » : fenêtre **glissante** `ALERT_FRAUD_WINDOW_MIN` (10 min, pas d'1 min), `Velocity` compte tentatives,
  refus et empreintes de carte distinctes (`card_fingerprint`), `VelocityRules` émet `fraud_repeated_refusals`
  (refus ≥ 3), `fraud_multiple_cards` (cartes ≥ 3), `fraud_order_burst` (tentatives ≥ 6), toutes `critical` ;
  l'identifiant d'alerte est lié au **premier événement** de la rafale, donc les fenêtres glissantes qui se
  recouvrent ne dupliquent pas l'alerte. Branche « montant » : `AbnormalAmount` (état `ValueState`) garde par client
  `[paiements acceptés, somme]` et émet `fraud_abnormal_amount` (`warning`) si montant ≥ 400 000 centimes, ou
  (à partir de 3 paiements acceptés) > 5 × panier moyen. Les alertes critiques bloquent le client à la caisse
  (Dashboard `/v1/fraud/customers/{id}`, lu par `services/shop-service`).

## 5. Flux de données et interactions

Entrées : enveloppes `EventEnvelope` des topics `watchstore.payments.v1` (`payment_captured`, `payment_refused`,
`amount_cents`, et pour la fraude `customer_id`, `card_fingerprint`), `watchstore.inventory.v1` (`available`, `reorder_threshold`, `on_hand`, `capacity_units`,
`product_id`, `warehouse_id`) et `watchstore.clickstream.v1` (`session_id`, `price_cents`, `quantity`).
Sorties : `analytics.kpi_windows`, `analytics.alerts`, `analytics.warehouse_fill`, `watchstore.alerts.v1`.

## 6. Démarrage et exécution

`cd streaming && mvn -B verify`, puis `make up-stream` (soumission automatique). Seuils : variables `ALERT_*`
(défauts dans les constantes `static final` des classes, déclarées dans `.env.example`, passées par `x-flink-env`). Voir [../../../../../../../README.md](../../../../../../../README.md).

## 7. Exemples pratiques

```bash
# Vérifier qu'un job tourne et voir ses checkpoints
curl -s http://localhost:8084/jobs/overview | jq '.jobs[] | select(.name=="watchstore-order-peak")'
# Déclencher une alerte low_stock
make demo-rupture
```

## 8. Guide de navigation et de maintenance

- Changer un seuil par défaut : constante en tête de la classe (et `.env.example`, `streaming/alert_rules.yaml`, `docs/streaming/jobs.md`).
- Nouveau type d'alerte : l'ajouter aussi au `CHECK` de `analytics.alerts` (`data/databases/postgres/sql/05_analytics.sql` + une
  migration, comme `data/databases/postgres/migrations/2026-11-03_shop_fraude.sql` pour les `fraud_*`), sinon le sink JDBC échoue.
- `FraudDetectionJob` : règles dans des classes internes `static` (`Velocity`, `VelocityRules`, `AbnormalAmount`),
  testées par `FraudDetectionTest`.
- Changer une fenêtre ou une tolérance : le `main` du job.
- Toute classe d'opérateur testée doit rester accessible au paquet de test (même paquet, `static`).

---

Liens : [README parent (streaming/jobs)](../../../../../../../README.md) · [tests](../../../../../../test/java/com/watchstore/streaming/jobs/README.md)
