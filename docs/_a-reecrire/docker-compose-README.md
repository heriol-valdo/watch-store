# docker/compose/ : composants partagés de la pile Docker Compose

## 1. Présentation et rôle

Ce dossier contient les fichiers Compose des **composants partagés** : bases de données, gateway, collecte des
logs, transport d'événements, temps réel, lake, observabilité et outils. Aucun microservice métier n'est
déclaré ici : chaque service a son propre `compose.yaml` dans `services/<nom>/` (et les deux fronts dans
`ui/console/compose.yaml`, console derrière Traefik, et `ui/storefront/compose.yaml`, boutique en ligne sur
`STOREFRONT_PORT` dont le Nginx relaie `/api` vers `services/shop-service`).

Les sept fichiers sont **inclus** par `docker-compose.yml` à la racine (directive `include`, Compose v2.20 ou plus
récent), avec `project_directory: .` (tous les chemins relatifs partent de la racine du dépôt) et
`env_file: .env` (une seule source de variables). Un fichier = un domaine ; un domaine optionnel = un **profil**.

| Fichier | Domaine | Profil | Services |
|---|---|---|---|
| `data.yaml` | Stockage | aucun (socle) | `postgres`, `mongo`, `redis`, `minio`, `minio-init`, `pgadmin`, `mongo-express` |
| `gateway.yaml` | Entrée et contrats | aucun (socle) | `traefik`, `swagger-ui` |
| `logging.yaml` | Logs | aucun (socle) | `fluent-bit`, `loki` |
| `streaming.yaml` | Événements et temps réel | `stream` | `kafka`, `kafka-init`, `kafka-connect`, `connect-init`, `flink-jobmanager`, `flink-taskmanager`, `flink-submit` |
| `lake.yaml` | Lakehouse | `lake` (exige `stream`) | `lake-ingest`, `lake-batch`, `cron` |
| `observability.yaml` | Métriques et traces | `obs` | `prometheus`, `pushgateway`, `kafka-exporter`, `grafana`, `otel-collector`, `jaeger` |
| `tools.yaml` | Démo, trafic, sauvegarde | aucun / `demo` / `backup` | `seed-auth`, `seed-catalog` (socle), `traffic-generator` (`demo`), `backup` (`backup`) |

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  ROOT["docker-compose.yml (racine)<br/>include + env_file .env"] --> DATA["data.yaml"]
  ROOT --> GW["gateway.yaml"]
  ROOT --> LOG["logging.yaml"]
  ROOT --> STR["streaming.yaml<br/>profil stream"]
  ROOT --> LAKE["lake.yaml<br/>profil lake"]
  ROOT --> OBS["observability.yaml<br/>profil obs"]
  ROOT --> TOOLS["tools.yaml<br/>socle, demo, backup"]
  ROOT --> SVC["services/*/compose.yaml<br/>ui/console/compose.yaml<br/>ui/storefront/compose.yaml"]
  ENV[".env (make init)"] -.->|"variables"| ROOT
  INFRA["infra/&lt;composant&gt;/<br/>montés en lecture seule"] -.->|"volumes :ro"| DATA
  INFRA -.-> GW
  INFRA -.-> LOG
  INFRA -.-> STR
  INFRA -.-> OBS
  IMG["docker/images/*<br/>Dockerfile"] -.->|"build"| GW
  IMG -.-> STR
  IMG -.-> LAKE
  IMG -.-> TOOLS
  MK["Makefile<br/>make up, up-stream..."] --> ROOT
```

- **Entrant** : `compose.yaml` (inclusion), le `Makefile` (`make up*`, `make demo`, `make backup-check`...),
  la CI (`docker compose ... config --quiet`, `make up` du job e2e) et le hook pre-commit `compose-config`.
- **Sortant** : configurations de `infra/<composant>/` (montées en lecture seule), Dockerfiles de
  `docker/images/`, scripts de `tools/`, secrets de `secrets/` (`connect.properties`).
- **Réseau** : aucun réseau n'est déclaré. Tous les conteneurs (fichiers inclus et `services/*/compose.yaml`)
  partagent le réseau par défaut du projet, `watchstore_default` ; ils se joignent par leur nom de service
  (`postgres:5432`, `kafka:9092`, `http://auth:8000`...). Seuls quelques ports sont publiés sur la machine,
  toujours sur `${BIND_ADDRESS}` (127.0.0.1).

## 3. Structure détaillée

```
docker/compose/
├── README.md
├── data.yaml            PostgreSQL, MongoDB, Redis, MinIO (+ init), pgAdmin, Mongo Express
├── gateway.yaml         Traefik, Swagger UI
├── logging.yaml         Fluent Bit, Loki
├── streaming.yaml       Kafka (+ init), Kafka Connect / Debezium (+ init), Flink (JobManager, TaskManager, soumission)
├── lake.yaml            lake-ingest, lake-batch, cron (Ofelia)
├── observability.yaml   Prometheus, Pushgateway, kafka-exporter, Grafana, OpenTelemetry Collector, Jaeger
└── tools.yaml           seed-auth, seed-catalog, traffic-generator, backup
```

| Fichier | Rôle | Configuration montée / image construite |
|---|---|---|
| `data.yaml` | Stockage partagé de tous les services, toujours démarré | `data/databases/postgres/init` et `data/databases/postgres/sql`, `data/databases/mongo/init` et `data/databases/mongo/seed`, `data/databases/minio/init.sh`, `data/databases/pgadmin/servers.json` |
| `gateway.yaml` | Point d'entrée HTTP unique, documentation des contrats | `gateway/traefik/`, `gateway/swagger/contracts-entrypoint.sh`, `contracts/openapi` ; image `gateway/swagger` |
| `logging.yaml` | Collecte des logs de tous les conteneurs et stockage | `observability/fluent-bit/`, `observability/loki/loki.yml` |
| `streaming.yaml` | Kafka, Debezium, Flink (profil `stream`) | `data/kafka/topics/`, `data/kafka/connect/`, `secrets/connect.properties` ; image `docker/images/flink` |
| `lake.yaml` | Lakehouse PySpark + Delta (profil `lake`) | `data/cron/ofelia.ini`, `docs/lake/out` ; image `data/spark` |
| `observability.yaml` | Métriques, tableaux de bord, traces (profil `obs`) | `observability/prometheus/`, `observability/grafana/`, `observability/otel/collector.yml` |
| `tools.yaml` | Données de démo (socle), générateur (`demo`), sauvegarde (`backup`) | `data/databases/mongo/seed` ; images `docker/images/python` (seed-auth), `tools/traffic-generator`, `tools/backup` |

Aucun fichier généré ici. Le point d'entrée est `docker-compose.yml` à la racine ; ces fichiers ne se lancent pas seuls
(`docker compose -f data/databases/compose.yaml up` ne trouverait ni `.env` ni les chemins relatifs).

### Détail par service

| Service | Fichier | Image | Ports publiés (défaut) | depends_on | Healthcheck / cycle de vie | Volumes |
|---|---|---|---|---|---|---|
| `postgres` | data | `postgres:${POSTGRES_VERSION}` | `POSTGRES_PORT` 5432 | | `pg_isready` toutes les 5 s, 20 essais | `pgdata`, init + sql en `:ro` |
| `mongo` | data | `mongo:${MONGO_VERSION}` | `MONGO_PORT` 27017 | | `mongosh` : `rs.status()`, ou `rs.initiate(rs0)` au premier passage | `mongodata`, init + seed en `:ro` |
| `redis` | data | `redis:${REDIS_VERSION}` | aucun | | `redis-cli ping` | aucun (`--save ""`, `--appendonly no`) |
| `minio` | data | `${MINIO_IMAGE}` (Silo) | `MINIO_API_PORT` 9000, `MINIO_CONSOLE_PORT` 9001 | | `mc ready local` (ou `mcli`) | `miniodata` |
| `minio-init` | data | `${MINIO_MC_IMAGE}` | aucun | minio healthy | crée `MINIO_BUCKETS` puis s'arrête | `data/databases/minio/init.sh` |
| `pgadmin` | data | `dpage/pgadmin4` | `PGADMIN_PORT` 5050 | postgres healthy | | `pgadmindata`, `servers.json` |
| `mongo-express` | data | `mongo-express` | `MONGO_EXPRESS_PORT` 8081 | mongo healthy | | |
| `traefik` | gateway | `traefik:${TRAEFIK_VERSION}` | `GATEWAY_PORT` 8080, `TRAEFIK_DASHBOARD_PORT` 8085 | | | socket Docker `:ro`, `gateway/traefik` |
| `swagger-ui` | gateway | `watchstore/swagger-ui:dev` (build) | `SWAGGER_PORT` 8083 | | | `contracts/openapi` `:ro` |
| `fluent-bit` | logging | `fluent/fluent-bit` | `FLUENT_BIT_PORT` 24224 | | | `observability/fluent-bit` |
| `loki` | logging | `grafana/loki` | aucun | | | `lokidata` |
| `kafka` | streaming | `apache/kafka:${KAFKA_VERSION}` | `KAFKA_EXTERNAL_PORT` 29092 | | `kafka-broker-api-versions.sh` toutes les 10 s | `kafkadata` |
| `kafka-init` | streaming | `apache/kafka` | aucun | kafka healthy | crée les topics puis s'arrête | `data/kafka/topics` |
| `kafka-connect` | streaming | `quay.io/debezium/connect` | aucun | kafka, postgres, mongo healthy | | `secrets/connect.properties` |
| `connect-init` | streaming | `curlimages/curl:8.10.1` | aucun | kafka-connect (démarré) | enregistre les connecteurs puis s'arrête | `data/kafka/connect` |
| `flink-jobmanager` | streaming | `watchstore/flink:dev` (build) | `FLINK_UI_PORT` 8084 | | | |
| `flink-taskmanager` | streaming | `watchstore/flink:dev` | aucun | flink-jobmanager | | |
| `flink-submit` | streaming | `watchstore/flink:dev` | aucun | jobmanager et taskmanager démarrés, kafka-init et minio-init terminés avec succès | boucle : soumission toutes les 60 s | |
| `lake-ingest` | lake | `watchstore/lake:dev` (build) | aucun | minio-init et kafka-init terminés avec succès | streaming continu | |
| `lake-batch` | lake | `watchstore/lake:dev` | aucun | | `sleep infinity` | `docs/lake/out` |
| `cron` | lake | `mcuadros/ofelia` | aucun | lake-batch | | socket Docker `:ro`, `ofelia.ini` |
| `prometheus` | observability | `prom/prometheus` | `PROMETHEUS_PORT` 9090 | | `user: root` (lecture du socket) | `promdata`, `observability/prometheus` |
| `pushgateway` | observability | `prom/pushgateway` | aucun | | | |
| `kafka-exporter` | observability | `danielqsj/kafka-exporter` | aucun | | `restart: on-failure` (attend Kafka) | |
| `grafana` | observability | `grafana/grafana` | `GRAFANA_PORT` 3000 | | | `grafanadata`, provisioning et dashboards |
| `otel-collector` | observability | `otel/opentelemetry-collector-contrib` | aucun | | | `collector.yml` |
| `jaeger` | observability | `jaegertracing/all-in-one` | `JAEGER_PORT` 16686 | | | |
| `seed-auth` | tools | `watchstore/auth:dev` | aucun | auth healthy | `python -m app.seed` puis s'arrête | |
| `seed-catalog` | tools | `mongo:${MONGO_VERSION}` | aucun | mongo healthy | `mongoimport` (upsert) + `after_import.js` puis s'arrête | `data/databases/mongo/seed` |
| `traffic-generator` | tools | `watchstore/traffic-generator:dev` | aucun | auth et orders healthy, kafka healthy | `restart: on-failure` | |
| `backup` | tools | `watchstore/backup:dev` | aucun | postgres et mongo healthy, minio-init terminé | conteneur ponctuel (`run --rm`) | |

Volumes nommés : `pgdata`, `mongodata`, `miniodata`, `pgadmindata` (data), `lokidata` (logging),
`kafkadata` (streaming), `promdata`, `grafanadata` (observability). Ils sont préfixés par le nom du projet
(`watchstore_pgdata`...) et effacés par `make reset` (`down -v`).

## 4. Fonctionnement technique et fonctionnel

- **Ancres YAML** répétées en tête de fichier (une ancre ne traverse pas un `include`) :
  - `x-logging` : pilote Docker `fluentd` vers `localhost:${FLUENT_BIT_PORT:-24224}`, `fluentd-async: "true"`
    (un collecteur arrêté ne bloque pas les conteneurs), tag `docker.{{.Name}}`. `fluent-bit` et `loki` ne
    l'utilisent pas (pas de boucle).
  - `x-flink-env` (streaming) : `FLINK_JOBS` (7 classes : LowStockAlert, KpiRealtime, PaymentFailureSpike,
    AbandonedCart, WarehouseFill, OrderPeak, FraudDetection), `ANALYTICS_JDBC_URL`, `FLINK_PROPERTIES` (8 slots, RocksDB,
    checkpoints et savepoints dans `s3://watchstore-checkpoints`, rétention à l'annulation, redémarrage
    `exponential-delay`, reporter Prometheus sur 9249).
  - `x-flink-build` : build commun aux trois conteneurs Flink.
  - `x-lake` (lake) : build, image et variables communes à `lake-ingest` et `lake-batch` (`TZ`, `MINIO_*`,
    `KAFKA_BOOTSTRAP`, `PII_HASH_SECRET`, `BACKUP_DB_PWD`, `MONGO_BACKUP_URI`).
- **Conteneurs « init »** (`minio-init`, `kafka-init`, `connect-init`, `seed-*`) : font un travail idempotent
  puis s'arrêtent. Ceux qui en dépendent attendent `condition: service_completed_successfully`.
- **Healthchecks** : `postgres`, `mongo`, `redis`, `minio`, `kafka` en déclarent un ici ; les services
  Python et PHP héritent de celui de leur image (`/healthz`). Les dépendances `service_healthy` garantissent
  l'ordre de démarrage (par exemple `kafka-connect` attend Kafka, PostgreSQL et MongoDB).
- **Particularités** :
  - PostgreSQL démarre avec `wal_level=logical`, `max_replication_slots=8`, `max_wal_senders=8` (Debezium).
  - MongoDB tourne en replica set `rs0` à un nœud avec un keyFile généré à chaque démarrage et
    `--wiredTigerCacheSizeGB 0.25` (sans ce plafond, il prend la moitié de la RAM de la VM).
  - Redis ne persiste rien : il ne contient que de l'état volatil.
  - Kafka : KRaft, un seul broker, facteur de réplication 1, `KAFKA_AUTO_CREATE_TOPICS_ENABLE=false` ;
    écouteurs `PLAINTEXT://kafka:9092` (réseau Docker) et `EXTERNAL://localhost:29092` (machine).
  - `cron` (Ofelia) pilote d'autres conteneurs par le socket Docker : il exécute les jobs du lake dans
    `watchstore-lake-batch-1` et les tâches SQL dans `watchstore-postgres-1` (noms liés à
    `COMPOSE_PROJECT_NAME=watchstore`).
  - Prometheus découvre les cibles par le label `prometheus.scrape=true` (`prometheus.port`,
    `prometheus.path`) : Traefik (8082), Fluent Bit (2020), Flink (9249), kafka-exporter (9308) et les services.

## 5. Flux de données et interactions

```mermaid
flowchart LR
  NAV["Navigateur"] -->|"HTTP :8080"| TR["traefik"]
  TR --> SVC["services /v1"]
  SVC -->|"SQL"| PG[("postgres")]
  SVC -->|"Mongo"| MG[("mongo")]
  SVC -->|"cache"| RD[("redis")]
  PG -->|"WAL"| KC["kafka-connect"]
  MG -->|"change stream"| KC
  KC --> KF[["kafka"]]
  KF --> FL["flink-taskmanager"]
  FL -->|"JDBC analytics"| PG
  FL -->|"checkpoints S3"| MN[("minio")]
  KF --> LI["lake-ingest"]
  LI -->|"Delta raw"| MN
  CR["cron"] -->|"docker exec"| LB["lake-batch"]
  LB -->|"Delta staging..consumption"| MN
  LB -->|"métriques"| PGW["pushgateway"]
  ALL["tous les conteneurs"] -->|"pilote fluentd :24224"| FB["fluent-bit"]
  FB --> LK[("loki")]
  FB -->|"audit"| KF
  PR["prometheus"] -->|"scrape"| SVC
  PR --> PGW
  GR["grafana"] --> PR
  GR --> LK
```

Ordre de démarrage du socle : `postgres`, `mongo`, `redis`, `minio`, `fluent-bit`, `loki` → services
(`service_healthy` sur leurs bases) → `seed-auth` (attend `auth` healthy) et `seed-catalog` (attend `mongo`) ;
`shop` attend `orders` (démarré) et `postgres` (healthy), puis `storefront` attend `shop` (démarré).
Avec `stream` : `kafka` → `kafka-init` → `flink-submit` ; `kafka-connect` → `connect-init`.

## 6. Démarrage et exécution

Prérequis : Docker avec Compose v2.20 ou plus récent, `make`, `openssl`, un `.env` (créé par `make init`).

| Commande | Profils activés |
|---|---|
| `make up` | socle |
| `make up-stream` | `stream` |
| `make up-lake` | `stream` + `lake` |
| `make up-obs` | `obs` |
| `make up-all` | `stream` + `lake` + `obs` |
| `make demo`, `make check-counts` | `stream` + `demo` (`run --rm traffic-generator`) |
| `make backup-check` | `backup` (`run --rm --build backup`) |
| `make config`, `make stop`, `make down`, `make reset`, `make ps`, `make logs` | tous (`stream lake obs demo backup`) |

Variables principales (toutes dans `.env.example`) :

| Variable | Rôle | Défaut |
|---|---|---|
| `COMPOSE_PROFILES` | profils lancés par un simple `docker compose up` | vide (socle) |
| `BIND_ADDRESS` | adresse d'écoute des ports publiés | `127.0.0.1` |
| `*_VERSION`, `MINIO_IMAGE`, `SPARK_IMAGE` | versions d'images épinglées | voir `.env.example` |
| `GATEWAY_PORT`, `TRAEFIK_DASHBOARD_PORT`, `SWAGGER_PORT` | ports de la gateway et de Swagger | 8080, 8085, 8083 |
| `POSTGRES_PORT`, `MONGO_PORT`, `MINIO_API_PORT`, `MINIO_CONSOLE_PORT` | ports des bases | 5432, 27017, 9000, 9001 |
| `PGADMIN_PORT`, `MONGO_EXPRESS_PORT` | consoles d'administration | 5050, 8081 |
| `FLINK_UI_PORT`, `KAFKA_EXTERNAL_PORT` | interface Flink, Kafka depuis la machine | 8084, 29092 |
| `GRAFANA_PORT`, `PROMETHEUS_PORT`, `JAEGER_PORT` | observabilité | 3000, 9090, 16686 |
| `FLUENT_BIT_PORT` | entrée forward du collecteur (utilisée par le démon Docker) | 24224 |
| `PG_SERVICE_SCHEMAS`, `*_DB_PWD` | schémas PostgreSQL et mots de passe des rôles | `orders inventory payments auth analytics logs shop` |
| `MINIO_BUCKETS` | buckets créés par `minio-init` | `watchstore-lake watchstore-checkpoints watchstore-media watchstore-backups` |
| `KAFKA_BOOTSTRAP` | adresse Kafka interne | `kafka:9092` |
| `LOKI_RETENTION` | durée de conservation des logs | `168h` |
| `TZ` | fuseau (cron, lake, bases) | `Europe/Paris` |

```bash
make config                                              # valide la configuration de tous les profils
docker compose --profile stream config --services        # services d'un profil
docker compose --profile stream --profile lake up -d     # équivalent de make up-lake
make build                                               # reconstruit les images après un git pull (make up ne le fait plus)
```

## 7. Exemples pratiques

```bash
# Lister les services de chaque couche
docker compose config --services                                        # socle : 23 services (dont shop et storefront)
docker compose --profile stream --profile lake --profile obs --profile demo --profile backup config --services

# Recréer les topics après ajout d'une ligne dans data/kafka/topics/topics.txt
docker compose --profile stream run --rm kafka-init

# Réappliquer la configuration des connecteurs Debezium
docker compose --profile stream up connect-init

# Lancer le générateur en tâche de fond avec sa commande par défaut (1 session/s)
docker compose --profile stream --profile demo up -d traffic-generator

# Vérifier l'état des healthchecks
docker compose ps --format 'table {{.Service}}\t{{.Status}}'
```

Quel fichier ouvrir pour...

| Besoin | Fichier |
|---|---|
| changer un réglage de PostgreSQL ou MongoDB | `data.yaml` (commande ou entrypoint) |
| ajouter un job Flink | `streaming.yaml`, variable `FLINK_JOBS` de `x-flink-env` |
| modifier la configuration Flink (slots, checkpoints) | `streaming.yaml`, `FLINK_PROPERTIES` |
| changer la planification du lake | `data/cron/ofelia.ini` (monté par `lake.yaml`) |
| donner une variable aux jobs du lake | `lake.yaml`, ancre `x-lake` |
| ajouter une source à Grafana | `observability/grafana/provisioning` (monté par `observability.yaml`) |
| publier un port | le service concerné, sous la forme `"${BIND_ADDRESS}:${X_PORT}:<port interne>"` + `X_PORT` dans `.env.example` |

## 8. Guide de navigation et de maintenance

- **Ajouter un composant partagé** : l'ajouter au fichier du domaine (ou créer `docker/compose/<domaine>.yaml`
  et une ligne `include` dans `compose.yaml`), recopier l'ancre `x-logging`, mettre sa version dans
  `.env.example` (section « Versions »), sa configuration dans `infra/<composant>/` montée en `:ro`, un profil
  s'il est optionnel. Puis `make config`.
- **Ajouter un microservice** : ne rien modifier ici, utiliser `make new-service` (voir `../README.md`).
- **Logs** : `make logs s=<service>` ou `docker compose logs <service>` ; dans Grafana (profil `obs`), source
  Loki, étiquette `service`. `fluent-bit` et `loki` ne passent pas par Fluent Bit : `docker compose logs fluent-bit`.
- **Pièges** :
  - Un service d'un profil n'est visible qu'avec ce profil : `docker compose logs kafka` sans `--profile stream`
    peut répondre « no such service ». Les cibles `make` passent les profils nécessaires.
  - `lake` sans `stream` échoue : `lake-ingest` dépend de `kafka-init`. Idem pour `demo` (`traffic-generator`
    dépend de `kafka`).
  - Le pilote de logs `fluentd` exige que `fluent-bit` écoute sur la machine : un port 24224 occupé empêche
    tous les conteneurs de démarrer (changer `FLUENT_BIT_PORT`).
  - `cron` vise des noms de conteneurs fixes (`watchstore-...-1`) : changer `COMPOSE_PROJECT_NAME` casse
    la planification.
  - Une variable nouvelle va dans `.env.example`, jamais en dur ici ; pas de secret dans ces fichiers.
  - `make reset` efface tous les volumes nommés : les scripts d'initialisation des bases sont rejoués.
  - `data.yaml` doit transmettre à `postgres` un `<NOM>_DB_PWD` par schéma de `PG_SERVICE_SCHEMAS` (dont
    `SHOP_DB_PWD`) : sinon, sur une base neuve, le script d'initialisation s'arrête (« Mot de passe ... absent du
    .env »). `make new-service` l'ajoute au-dessus du repère `# new-service-pg-env:` ; ne pas supprimer ce repère.

---
Liens : [README parent (docker/)](../README.md) · [docker/images](../images/README.md) · [scripts/templates](../templates/README.md) · [README racine](../../README.md) · [infra/](../../infra/README.md)
