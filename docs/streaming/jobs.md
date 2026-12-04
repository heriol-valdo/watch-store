# Jobs temps réel (Java / Apache Flink)

Code : `streaming/jobs/src/main/java/com/watchstore/streaming/jobs/`. Un jar (`streaming/jobs/target/watchstore-streaming.jar`),
une classe par job. Interface Flink : http://localhost:8084.

Soumission : `docker/images/flink/submit-jobs.sh`, lancé par le conteneur `flink-submit`. Ce conteneur tourne
**en continu** : toutes les 60 s, il resoumet chaque classe de `FLINK_JOBS` (`data/kafka/compose.yaml`)
dont le job n'est pas en cours (nom `watchstore-<classe en kebab-case sans « Job »>`). Ajouter un job = ajouter sa
classe à `FLINK_JOBS`.

| Job (classe) | Entrée | Fenêtre / état | Retard accepté | Checkpoint | Sortie | Onglet |
|---|---|---|---|---|---|---|
| KpiRealtimeJob | payments.v1 | fenêtre fixe 1 min (temps métier) | 10 min | 10 s | analytics.kpi_windows (upsert) | Vue d'ensemble |
| KpiRealtimeJob (taux de rupture) | inventory.v1 | dernier disponible par (produit, entrepôt), valeur publiée à chaque fin de minute où le stock a bougé | 2 min | 10 s | analytics.kpi_windows (`stockout_rate`) | Vue d'ensemble |
| LowStockAlertJob | inventory.v1 | état « déjà alerté » par (produit, entrepôt), TTL 7 j | 2 min | 10 s | analytics.alerts + alerts.v1 | Vue d'ensemble |
| PaymentFailureSpikeJob | payments.v1 | fenêtre glissante 5 min, pas 1 min | 2 min | 5 s | analytics.alerts + alerts.v1 | Vue d'ensemble |
| OrderPeakJob | payments.v1 | comptage par minute, puis 5 dernières min contre les 30 min précédentes | 2 min | 10 s | analytics.alerts + alerts.v1 | Vue d'ensemble |
| AbandonedCartJob | clickstream.v1 | fenêtre de session, 30 min d'inactivité | 5 min | 30 s | analytics.alerts + alerts.v1 | Vue d'ensemble |
| WarehouseFillJob | inventory.v1 | état unités par produit, timer par minute | 2 min | 10 s | analytics.warehouse_fill + alerte > 90 % | Logistique |
| FraudDetectionJob | payments.v1 (événements portant un `customer_id`) | par client : fenêtre glissante 10 min, pas 1 min + état « paiements acceptés, somme » | 2 min | 5 s | analytics.alerts (`subject_id` = `customer_id`) + alerts.v1 | Vue d'ensemble ; boutique (blocage à la caisse) |

## KPI : `analytics.kpi_windows`

Toutes les lignes viennent de `KpiRealtimeJob`, par un seul sink JDBC idempotent
(`ON CONFLICT (window_start, metric) DO UPDATE`).

| Métrique | Calcul | Lu par l'API |
|---|---|---|
| `orders_count` | nombre de `payment_captured` dans la minute | somme depuis minuit |
| `revenue_cents` | somme des `amount_cents` capturés dans la minute | somme depuis minuit |
| `payment_failures` | nombre de `payment_refused` dans la minute | somme depuis minuit |
| `stockout_rate` | couples produit × entrepôt dont `available <= 0` / couples connus, entre 0 et 1 (4 décimales) | dernière valeur |

- `avg_basket_cents` est autorisée par la table mais **n'est pas écrite par Flink** : l'API Dashboard la
  calcule (CA / commandes) à partir des sommes ci-dessus.
- `batch_id` est **réservé** (vestige du numéro de micro-batch Spark de la première conception) : Flink écrit
  toujours 0. Ce n'est pas lui qui garantit l'idempotence, c'est la clé `(window_start, metric)`.

### Taux de rupture (`stockout_rate`)

Chaque événement de `inventory.v1` (`stock_reserved`, `stock_released`, `stock_shipped`, `stock_changed`)
porte l'état complet de la ligne, dont `available` (= `on_hand - reserved`). Un opérateur unique (clé constante :
74 couples au seed, volume faible) garde par couple le disponible le plus récent en temps métier et deux
compteurs (couples connus, couples à 0). Un événement plus ancien que celui déjà retenu pour son couple est ignoré.
Un timer en temps métier publie la valeur à la fin de chaque minute où au moins un événement de stock est arrivé ;
sans mouvement, rien n'est écrit et l'API garde la dernière valeur, qui reste exacte.

Cette source lit `inventory.v1` **depuis le début de la rétention** (30 j) lors d'une nouvelle soumission du job
(groupe `flink-kpi-stockout`) : le taux dépend de l'état de tous les couples, pas seulement des événements récents,
l'état est donc reconstruit par relecture. Les minutes déjà écrites sont réécrites (upsert). Une reprise sur
checkpoint, elle, repart des offsets du checkpoint.

Limite : le dénominateur ne compte que les couples ayant émis **au moins un événement** dans la rétention Kafka.
Le stock initial (`data/databases/postgres/sql/07_seed_reference.sql`) est inséré sans événement : un couple jamais
mouvementé n'est pas compté tant qu'il ne bouge pas.

## Alertes : `analytics.alerts` et `watchstore.alerts.v1`

Toutes les alertes passent par `Pipelines.sinkAlerts` : PostgreSQL (`ON CONFLICT (alert_id) DO NOTHING`) et Kafka
(transactionnel). `alert_id` = SHA-1 du type, du sujet et de l'élément déclencheur : un rejeu ne crée pas de doublon.
Seuils : variables `ALERT_*` lues par chaque job au chargement de sa classe (`Pipelines.env`, vide ou absente = défaut
du code). Elles sont déclarées dans `.env.example` avec les défauts du code et passées aux conteneurs Flink
(`flink-jobmanager`, `flink-taskmanager`, `flink-submit`) par `x-flink-env` de `data/kafka/compose.yaml`.
Changer un seuil : modifier `.env`, puis recréer les conteneurs Flink (`make up-stream`). `streaming/alert_rules.yaml`
est la référence documentaire de ces défauts : il n'est pas lu par le code et doit rester identique au code.

| Type | Job | Gravité | Sujet | Règle | Variables (défaut) |
|---|---|---|---|---|---|
| `low_stock` | LowStockAlertJob | `warning`, `critical` si disponible 0 | product_id | `available <= reorder_threshold`, une alerte par passage sous le seuil | — |
| `payment_failure_spike` | PaymentFailureSpikeJob | `critical` | `payments` | ≥ 5 refus et ≥ 30 % de refus sur 5 min | `ALERT_PAYMENT_MIN_FAILURES` (5), `ALERT_PAYMENT_MIN_RATIO` (0.3) |
| `order_peak` | OrderPeakJob | `warning` | `orders` | voir ci-dessous | `ALERT_ORDER_PEAK_WINDOW_MIN` (5), `ALERT_ORDER_PEAK_BASELINE_MIN` (30), `ALERT_ORDER_PEAK_FACTOR` (3), `ALERT_ORDER_PEAK_MIN_ORDERS` (20) |
| `abandoned_cart` | AbandonedCartJob | `info` | session_id | ajout au panier sans `checkout_started`, panier ≥ 100 € | `ALERT_CART_MIN_CENTS` (10000) |
| `warehouse_saturation` | WarehouseFillJob | `warning` | warehouse_id | remplissage ≥ 90 % | `ALERT_WAREHOUSE_PCT` (90) |
| `fraud_repeated_refusals` | FraudDetectionJob | `critical` | customer_id | ≥ 3 paiements refusés sur 10 min glissantes | `ALERT_FRAUD_WINDOW_MIN` (10), `ALERT_FRAUD_MAX_REFUSALS` (3) |
| `fraud_multiple_cards` | FraudDetectionJob | `critical` | customer_id | ≥ 3 empreintes de carte (`card_fingerprint`) différentes sur la fenêtre | `ALERT_FRAUD_MAX_CARDS` (3) |
| `fraud_order_burst` | FraudDetectionJob | `critical` | customer_id | ≥ 6 tentatives de paiement sur la fenêtre (robot) | `ALERT_FRAUD_MAX_ATTEMPTS` (6) |
| `fraud_abnormal_amount` | FraudDetectionJob | `warning` | customer_id | montant ≥ 4 000 €, ou (après 3 paiements acceptés) > 5 × le panier moyen du client | `ALERT_FRAUD_AMOUNT_CEILING_CENTS` (400000), `ALERT_FRAUD_AMOUNT_FACTOR` (5) |

### Pic de commandes (`order_peak`)

1. `payment_captured` (même définition que `orders_count`) comptés par fenêtre fixe d'1 min en temps métier.
2. Un détecteur à état (clé unique) garde l'historique par minute (borné à 35 min) et calcule, à chaque minute :
   - `recent` = commandes payées des **5 dernières minutes** (fenêtre glissante, pas d'1 min) ;
   - `attendu` = moyenne des **30 minutes précédentes**, ramenée à 5 min (minutes sans commande = 0).
3. Alerte `warning` si `recent >= 3 × attendu` **et** `recent >= 20` (plancher contre les faux pics à faible
   trafic). Une seule alerte par pic ; réarmement quand la condition redevient fausse.
4. Pas d'alerte pendant le préchauffage (35 min d'historique nécessaires après un démarrage sans état).

Calibrage pour le trafic de démo (~0,5 commande/s, soit ~150 commandes / 5 min) : l'alerte part vers
~450 commandes / 5 min (~1,5 commande/s). Pour la déclencher, lancer un deuxième générateur de trafic à
`--rate` élevé pendant quelques minutes.

Pourquoi un job à part plutôt que dans `PaymentFailureSpikeJob` (même topic) : une règle d'alerte = un job, comme
les autres ; état, checkpoint et redémarrage indépendants (une erreur sur une règle n'arrête pas l'autre) ; groupe de
consommateurs distinct (`flink-order-peak`). Coût : un slot de plus (8 disponibles pour 7 jobs).

### Fraude par client (`fraud_*`)

`FraudDetectionJob` lit les paiements de `payments.v1` qui portent un `customer_id` (la Saga d'Orders le transmet,
avec l'empreinte de carte `card_fingerprint` fournie par la boutique) et les partitionne par client :

1. **Vitesse** : fenêtre glissante de `ALERT_FRAUD_WINDOW_MIN` (10 min, pas d'1 min) ; l'agrégat compte tentatives,
   refus et empreintes de carte distinctes. Les règles `fraud_repeated_refusals`, `fraud_multiple_cards` et
   `fraud_order_burst` (critiques) prennent pour déclencheur le premier paiement de la rafale : les fenêtres
   glissantes successives qui contiennent la même rafale produisent le même `alert_id`, donc une seule alerte.
2. **Montant** : état par client (nombre et somme des paiements acceptés) ; `fraud_abnormal_amount` (warning) au-dessus
   du plafond, ou au-delà de 5 fois le panier moyen dès 3 paiements acceptés.

Une alerte `fraud_*` critique de moins de `FRAUD_BLOCK_MINUTES` (30 min, service Dashboard) bloque le client : la
boutique (`services/shop-service`) lit `GET /v1/fraud/customers/{id}` avant chaque paiement et refuse la commande (403).
Testé par `FraudDetectionTest` (`streaming/jobs/src/test`).

### Qui consomme `watchstore.alerts.v1` ?

Produit par les six jobs d'alerte (sink Kafka transactionnel `EXACTLY_ONCE`, préfixe `<job>-alerts`), rétention 7 j.
Seul consommateur : l'ingestion du lake (`data/lakehouse/jobs/raw_ingest.py`, `alerts` dans `TOPICS`), qui l'**archive** dans la
zone raw (`raw/kafka/watchstore.alerts.v1`, jeu `raw.alerts_events` du catalogue). Le Dashboard, lui, lit les alertes
dans PostgreSQL (`analytics.alerts`, flux SSE `/v1/dashboard/alerts/stream`, état de fraude d'un client). Le topic reste
disponible pour des consommateurs futurs (notification, autres équipes), qui doivent lire en `read_committed`.

## Garanties

Checkpoints toutes les 5 à 30 s selon le job (plus court là où l'adéquation au temps réel est forte),
backend RocksDB, stockés dans `s3://watchstore-checkpoints/flink` et conservés à l'annulation.
Sink Kafka transactionnel (EXACTLY_ONCE), consommateurs en `read_committed`, sink PostgreSQL idempotent.
Un message illisible part dans `<topic>.dlq` (sortie latérale) sans arrêter le job.

Reprise : après une panne de TaskManager, Flink reprend seul depuis le dernier checkpoint (état et offsets).
Après la perte du JobManager (pas de haute disponibilité), `flink-submit` resoumet le job **sans** restaurer de
checkpoint : il repart des offsets validés de son groupe avec un état vide (fenêtres en cours perdues, préchauffage
de `OrderPeakJob`), sauf la source du taux de rupture qui relit `inventory.v1` depuis le début.

Ingestion du lake : `data/lakehouse/jobs/raw_ingest.py` (PySpark), consommateur indépendant des topics métier.
