# streaming/common : briques partagées des jobs Flink

## 1. Présentation et rôle

Module Maven `streaming-common` (paquet `com.watchstore.streaming.common`). Il regroupe tout ce que les sept jobs
ont en commun, pour qu'un job ne contienne que **sa** logique métier :

- lecture d'un topic Kafka en `read_committed`, avec offsets dans les checkpoints ;
- désérialisation de l'enveloppe d'événement commune et envoi des messages illisibles en **DLQ** ;
- watermarks sur l'heure métier (`event_time`) ;
- sinks **exactly-once** : Kafka transactionnel et PostgreSQL idempotent (schéma `analytics`) ;
- modèle d'alerte à identifiant déterministe et sink des alertes (PostgreSQL + `watchstore.alerts.v1`).

Il n'a pas de point d'entrée : c'est une bibliothèque embarquée dans le jar des jobs.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  K[["Kafka<br/>payments · inventory · clickstream"]] -->|"KafkaSource read_committed"| P["common/<br/>Pipelines.events"]
  P --> POD["ParseOrDeadLetter"]
  POD -->|"EventEnvelope + watermarks"| J["jobs/<br/>7 jobs"]
  POD -->|"sortie latérale"| DLQ[["&lt;topic&gt;.dlq"]]
  J -->|"Pipelines.postgres"| PG[("PostgreSQL analytics")]
  J -->|"Pipelines.sinkAlerts"| PG
  J -->|"Pipelines.sinkAlerts"| AL[["watchstore.alerts.v1"]]
  P -.->|"environment() : checkpoints"| M[("MinIO<br/>watchstore-checkpoints")]
```

| Sens | Qui / quoi | Protocole |
|---|---|---|
| Entrant (utilisé par) | module `streaming/jobs` (dépendance Maven `streaming-common`) | appel Java |
| Sortant | Kafka (`KAFKA_BOOTSTRAP`) | consommateur et producteur transactionnel |
| Sortant | PostgreSQL, schéma `analytics`, rôle `svc_analytics` | JDBC |
| Sortant | MinIO (indirect) | les checkpoints sont configurés par `FLINK_PROPERTIES` du cluster |

## 3. Structure détaillée

```
common/
├── pom.xml
└── src/main/java/com/watchstore/streaming/common/
    ├── Alert.java
    ├── EventEnvelope.java
    ├── Json.java
    ├── ParseOrDeadLetter.java
    ├── Pipelines.java
    └── README.md
```

| Fichier | Rôle |
|---|---|
| `pom.xml` | Module `streaming-common`, parent `streaming` ; Flink streaming (provided), connecteurs Kafka, base, JDBC, pilote PostgreSQL, Jackson + jsr310. **Configuration de build.** |
| `src/main/java/com/watchstore/streaming/common/` | Le code (cinq classes). Dossiers intermédiaires `src/main/java/com/watchstore/streaming/` vides. Détail : [README du paquet](src/main/java/com/watchstore/streaming/common/README.md). |
| `Pipelines.java` | Fabrique d'environnement (checkpoints), de source, de sinks Kafka et JDBC, sink des alertes, lecture de variables. |
| `ParseOrDeadLetter.java` | Enveloppe valide ou DLQ, jamais d'échec du job. |
| `EventEnvelope.java` | Enveloppe commune des événements. |
| `Alert.java` | Alerte à identifiant SHA-1 déterministe. |
| `Json.java` | `ObjectMapper` partagé. |
| `target/` | **Généré** par Maven (non suivi). |

## 4. Fonctionnement technique et fonctionnel

- **`Pipelines.environment(ms)`** : `enableCheckpointing(ms, EXACTLY_ONCE)` et pause minimale `ms / 2`.
  Le backend RocksDB, `state.checkpoints.dir = s3://watchstore-checkpoints/flink` et `RETAIN_ON_CANCELLATION`
  viennent du cluster (`FLINK_PROPERTIES`), pas du code.
- **`Pipelines.events(env, topic, groupe, retard[, offsets])`** : `KafkaSource<String>` avec
  `isolation.level=read_committed`, `commit.offsets.on.checkpoint=true`, départ par défaut aux offsets validés du
  groupe (sinon `EARLIEST`) ; variante `OffsetsInitializer.earliest()` pour reconstruire un état par relecture
  (taux de rupture). Puis `ParseOrDeadLetter`, DLQ vers `<topic>.dlq` (préfixe transactionnel `<groupe>-dlq`),
  et `WatermarkStrategy.forBoundedOutOfOrderness(retard)` + `withIdleness(1 min)` sur `event_time`.
- **`Pipelines.kafkaSink(topic, préfixe)`** : `KafkaSink` `EXACTLY_ONCE`, `transaction.timeout.ms=900000`
  (15 min, sous le maximum du broker).
- **`Pipelines.postgres(sql, binder)`** : `JdbcSink` (lots de 200 ou 1 s, 3 essais). Au moins une fois par
  nature : l'exactly-once du résultat repose sur le `ON CONFLICT` du SQL fourni par le job.
- **`Pipelines.sinkAlerts(alertes, job)`** : `INSERT INTO alerts ... ON CONFLICT (alert_id) DO NOTHING` +
  sérialisation JSON vers `watchstore.alerts.v1` (préfixe `<job>-alerts`).
- **`Alert.of(type, gravité, sujet, déclencheur, message, heure)`** : `alertId = SHA-1(type|sujet|déclencheur)`.
- **`ParseOrDeadLetter`** : exige `event_id`, `event_time` et `payload` ; sinon `{"reason":…, "raw":…}` en DLQ.

## 5. Flux de données et interactions

1. Le message Kafka (texte JSON) arrive par `KafkaSource` (seules les transactions validées sont visibles).
2. `ParseOrDeadLetter` le transforme en `EventEnvelope` (via `Json.MAPPER`) ou l'envoie en DLQ.
3. Les horodatages et watermarks sont posés à partir de `event_time`.
4. Le job applique sa logique et produit des `Kpi`, `Fill` ou `Alert`.
5. `Pipelines.postgres` / `sinkAlerts` écrivent dans `analytics` et Kafka ; les transactions Kafka sont validées
   à chaque checkpoint réussi.

## 6. Démarrage et exécution

Pas d'exécution autonome. Compilation : `cd streaming && mvn -B verify` (compile `common` puis `jobs`).

| Variable | Rôle | Défaut |
|---|---|---|
| `KAFKA_BOOTSTRAP` | brokers Kafka | `kafka:9092` |
| `ANALYTICS_JDBC_URL` | URL JDBC du schéma `analytics` | `jdbc:postgresql://postgres:5432/watchstore?currentSchema=analytics` |
| `ANALYTICS_DB_PWD` | mot de passe du rôle `svc_analytics` | vide dans le code ; `CHANGE_ME` dans `.env.example` |

Ces variables sont fournies aux conteneurs Flink par `x-flink-env` (`data/kafka/compose.yaml`).

## 7. Exemples pratiques

```java
// Dans un nouveau job : lire inventory.v1 avec 2 min de retard toléré, checkpoint 10 s
StreamExecutionEnvironment env = Pipelines.environment(10_000);
DataStream<EventEnvelope> stock = Pipelines.events(env, "watchstore.inventory.v1", "flink-mon-job", Duration.ofMinutes(2));
DataStream<Alert> alerts = stock.filter(e -> e.number("available") < 0)
    .map(e -> Alert.of("low_stock", "critical", e.text("product_id"), e.eventId, "stock négatif", e.eventTime));
Pipelines.sinkAlerts(alerts, "mon-job");
env.execute("watchstore-mon");
```

```bash
# Inspecter la DLQ d'un topic
docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 \
  --topic watchstore.payments.v1.dlq --isolation-level read_committed --from-beginning --max-messages 5
# {"reason":"champ obligatoire manquant (event_id, event_time ou payload)","raw":"…"}
```

## 8. Guide de navigation et de maintenance

- Changer la garantie de livraison, les propriétés Kafka ou la taille des lots JDBC : `Pipelines.java`.
- Ajouter un champ à l'enveloppe : `contracts/events/event_envelope.schema.json` d'abord, puis `EventEnvelope.java`.
- Un nouveau type d'alerte doit aussi être ajouté au `CHECK` de `analytics.alerts` (`data/databases/postgres/sql/05_analytics.sql`),
  sinon l'insertion échoue et le job redémarre.
- Les messages Kafka d'alerte sont en camelCase (`alertId`, `alertType`…), car `Alert` n'a pas d'annotations
  `@JsonProperty` : à garder en tête pour un futur consommateur.
- Logs : `docker compose logs flink-taskmanager` ; une exception JDBC ou Kafka apparaît dans l'interface Flink (http://localhost:8084).

---

Liens : [README parent (streaming/)](../README.md) · [paquet common](src/main/java/com/watchstore/streaming/common/README.md)
