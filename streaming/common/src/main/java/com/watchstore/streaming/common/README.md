# Paquet `com.watchstore.streaming.common`

## 1. Présentation et rôle

Code source du module `streaming-common` : cinq classes utilisées par tous les jobs Flink de
`streaming/jobs`. Elles encapsulent l'accès à Kafka, la gestion des messages illisibles, les sinks
exactly-once et le modèle d'alerte. Vue d'ensemble du module : [../../../../../../../README.md](../../../../../../../README.md).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  J["jobs/*Job.java"] --> PL["Pipelines"]
  J --> AL["Alert"]
  J --> EE["EventEnvelope"]
  PL --> POD["ParseOrDeadLetter"]
  POD --> JS["Json"]
  POD --> EE
  PL --> JS
  PL --> AL
  PL -->|"Kafka"| K[["Kafka"]]
  PL -->|"JDBC"| PG[("analytics")]
```

Entrant : les classes de `com.watchstore.streaming.jobs` (et leurs tests). Sortant : Kafka, PostgreSQL `analytics`.

## 3. Structure détaillée

```
common/
├── Alert.java
├── EventEnvelope.java
├── Json.java
├── ParseOrDeadLetter.java
├── Pipelines.java
└── README.md
```

| Fichier | Rôle | Éléments principaux |
|---|---|---|
| `Pipelines.java` | Briques des jobs : environnement, source, sinks | `environment`, `events` (2 variantes), `kafkaSink`, `postgres`, `sinkAlerts`, `env` |
| `ParseOrDeadLetter.java` | `ProcessFunction<String, EventEnvelope>` : parse ou DLQ | `DLQ` (`OutputTag<String>`), `processElement` |
| `EventEnvelope.java` | Enveloppe d'événement (`@JsonIgnoreProperties(ignoreUnknown = true)`) | `eventId`, `eventType`, `eventTime`, `payload`, `text()`, `number()`, `eventTimeMillis()` |
| `Alert.java` | Alerte sérialisable (POJO Flink, champs publics) | `of(...)`, `sha1(...)` |
| `Json.java` | `ObjectMapper` unique | `MAPPER` (JavaTimeModule, dates ISO-8601) |

## 4. Fonctionnement technique et fonctionnel

- **Enveloppe** : `text(champ)` renvoie `null` si le champ manque ; `number(champ)` renvoie `0` : un champ absent
  ne fait pas échouer un job (c'est pourquoi les jobs filtrent d'abord sur `payload.has(...)`).
- **DLQ** : toute exception de lecture (JSON invalide, champ obligatoire manquant) devient un message
  `{"reason", "raw"}` sur la sortie latérale `dlq`, envoyé par `Pipelines` dans `<topic>.dlq`.
- **Watermarks** : `forBoundedOutOfOrderness(retard)` + `withIdleness(1 min)`, horodatage = `event_time`.
- **Idempotence** : `Alert.alertId` = SHA-1 hexadécimal de `type|sujet|déclencheur` ; même entrée = même identifiant,
  donc `ON CONFLICT (alert_id) DO NOTHING` absorbe les rejeux.
- **Transactions Kafka** : `EXACTLY_ONCE`, préfixe d'identifiant transactionnel unique par job et par sink
  (`<groupe>-dlq`, `<job>-alerts`), délai de transaction 15 min.

## 5. Flux de données et interactions

`KafkaSource` (texte) → `ParseOrDeadLetter` (`Json.MAPPER.readValue` → `EventEnvelope`) → watermarks → logique
du job → `Pipelines.postgres` (SQL fourni par le job) ou `Pipelines.sinkAlerts` (`analytics.alerts` + `alerts.v1`).

## 6. Démarrage et exécution

Bibliothèque sans `main`. `cd streaming && mvn -B verify`. Variables lues : `KAFKA_BOOTSTRAP` (défaut
`kafka:9092`), `ANALYTICS_JDBC_URL` (défaut `jdbc:postgresql://postgres:5432/watchstore?currentSchema=analytics`),
`ANALYTICS_DB_PWD` (défaut vide). L'utilisateur JDBC `svc_analytics` est codé en dur.

## 7. Exemples pratiques

```java
EventEnvelope e = Json.MAPPER.readValue(raw, EventEnvelope.class);
long dispo = e.number("available");          // 0 si absent
String produit = e.text("product_id");       // null si absent
Alert a = Alert.of("low_stock", "warning", produit, e.eventId, "…", e.eventTime);  // a.alertId stable
```

Quel fichier ouvrir pour… changer la DLQ : `ParseOrDeadLetter.java` ; la source ou un sink : `Pipelines.java` ;
le format JSON des alertes : `Alert.java` / `Json.java`.

## 8. Guide de navigation et de maintenance

- Toute modification ici touche les sept jobs : relancer `mvn -B verify` et reconstruire l'image Flink.
- Changer la formule de `alertId` recrée des doublons pour les alertes déjà écrites (identifiants différents).
- Changer les noms de champs d'`EventEnvelope` casse la lecture : ils suivent le contrat `contracts/events/`.

---

Liens : [README parent (streaming/common)](../../../../../../../README.md) · [streaming/](../../../../../../../../README.md)
