# docker/images/flink/ : cluster Flink avec les jobs temps réel WatchStore

## 1. Présentation et rôle

Image utilisée par les trois conteneurs Flink du profil `stream` (`docker/compose/streaming.yaml`) :
`flink-jobmanager` (coordination, interface sur `FLINK_UI_PORT` 8084), `flink-taskmanager` (exécution,
8 slots) et `flink-submit` (soumission des jobs toutes les 60 s). Elle contient le jar compilé depuis
`streaming/` (7 jobs Java : KPI, rupture, pic de refus de paiement, panier abandonné, remplissage des
entrepôts, pic de commandes, fraude par client) et le plugin S3 pour écrire les checkpoints dans MinIO.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  SRC["streaming/ (Maven : common + jobs)"] -->|"mvn package"| IMG["docker/images/flink/Dockerfile"]
  SH["submit-jobs.sh"] --> IMG
  IMG --> JM["flink-jobmanager :8081"]
  IMG --> TM["flink-taskmanager"]
  IMG --> SUB["flink-submit"]
  SUB -->|"flink run -d"| JM
  JM --> TM
  K[["Kafka watchstore.*.v1"]] --> TM
  TM -->|"JDBC"| PG[("PostgreSQL analytics")]
  TM -->|"alerts.v1, *.dlq"| K
  TM -->|"checkpoints s3://"| MN[("MinIO")]
  PR["Prometheus"] -->|":9249"| TM
```

## 3. Structure détaillée

```
docker/images/flink/
├── README.md
├── Dockerfile
└── submit-jobs.sh
```

| Fichier | Rôle |
|---|---|
| `Dockerfile` | Étape `maven:3.9-eclipse-temurin-17` : `mvn -q -B package -DskipTests` puis copie de `jobs/target/watchstore-streaming.jar` (jar « shadé ») ; étape `flink:${FLINK_VERSION}` : plugin `flink-s3-fs-presto` activé, jar dans `/opt/flink/usrlib/`, script dans `/opt/flink/submit-jobs.sh` |
| `submit-jobs.sh` | Point d'entrée de `flink-submit` : attend le JobManager, liste les jobs en cours, soumet chaque classe de `FLINK_JOBS` absente |

## 4. Fonctionnement technique et fonctionnel

- Sans `streaming/pom.xml`, aucun jar n'est produit : le cluster démarre vide et `submit-jobs.sh` affiche
  « Aucun jar ».
- Seul le jar shadé est copié : `original-*.jar` (sans dépendances) serait pris en premier par `ls | head -1`.
- **Nom des jobs** : `submit-jobs.sh` déduit le nom attendu de la classe : `KpiRealtimeJob` →
  `watchstore-kpi-realtime`. Ce nom doit être celui passé à `env.execute(...)` dans la classe Java, sinon le job
  est resoumis toutes les 60 s.
- **Idempotence** : un job déjà listé par `flink list -r` n'est pas relancé. Comme il n'y a pas de haute
  disponibilité, un JobManager redémarré perd ses jobs ; la boucle de `flink-submit` les renvoie, et ils repartent
  des offsets Kafka validés.
- **Configuration** (pas dans l'image) : variable `FLINK_PROPERTIES` de `streaming.yaml` (RocksDB, checkpoints
  `s3://watchstore-checkpoints/flink`, accès MinIO, reporter Prometheus port 9249), `ANALYTICS_JDBC_URL`,
  `ANALYTICS_DB_PWD`, `KAFKA_BOOTSTRAP`.

## 5. Flux de données et interactions

`flink-submit` → `flink run -d -m flink-jobmanager:8081 -c <classe> <jar>` → le JobManager distribue au
TaskManager → lecture Kafka (`read_committed`), écriture PostgreSQL `analytics` (upsert idempotent) et Kafka
`watchstore.alerts.v1` (transactionnel) → checkpoints dans MinIO.

## 6. Démarrage et exécution

| Variable | Rôle | Défaut |
|---|---|---|
| `FLINK_VERSION` (build) | image Flink | `1.19.1-java17` |
| `FLINK_JOBS` | classes à soumettre (espaces) | les 7 jobs de `streaming.yaml` |
| `FLINK_UI_PORT` | interface web | `8084` |

```bash
make up-stream                                   # construit l'image et démarre le cluster
docker compose --profile stream build flink-jobmanager flink-taskmanager flink-submit
```

## 7. Exemples pratiques

```bash
docker compose --profile stream exec flink-jobmanager /opt/flink/bin/flink list -r   # jobs RUNNING
make logs s=flink-submit                    # « watchstore-kpi-realtime déjà en cours » ...
make chaos-flink && make check-counts       # reprise depuis le checkpoint, écart attendu 0
```

## 8. Guide de navigation et de maintenance

- Ajouter un job : écrire la classe dans `streaming/jobs/`, nommer `env.execute("watchstore-<nom>")` selon la
  règle ci-dessus, ajouter la classe à `FLINK_JOBS` dans `docker/compose/streaming.yaml`, reconstruire.
- Logs : `make logs s=flink-taskmanager` (erreurs des jobs), `make logs s=flink-submit` (soumission).
- Piège : modifier `streaming/` exige de reconstruire les **trois** conteneurs (même image `watchstore/flink:dev`).

---
Liens : [README parent (docker/images)](../README.md) · [streaming/](../../../streaming/README.md) · [docker/compose](../../compose/README.md)
