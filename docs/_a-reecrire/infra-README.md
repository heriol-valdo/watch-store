# infra : configuration des composants partagés

## 1. Présentation et rôle

`infra/` contient **la configuration** de chaque composant d'infrastructure de WatchStore : bases de données,
transport d'événements, gateway, chaîne de logs, observabilité, planification. Il n'y a **aucun code métier** ici
et aucune déclaration de conteneur : les conteneurs sont déclarés dans `docker/compose/*.yaml`, qui montent ces
dossiers (presque toujours en lecture seule) à l'endroit où chaque image les attend.

Un dossier = un composant. On y trouve trois sortes de fichiers :

- des **fichiers de configuration** lus au démarrage (`traefik.yml`, `prometheus.yml`, `loki.yml`, `fluent-bit.conf`...) ;
- des **scripts d'initialisation** exécutés une fois, sur un volume vide (`postgres/init`, `mongo/init`) ou par un
  conteneur ponctuel (`kafka-init`, `connect-init`, `minio-init`) ;
- des **données de référence** (catalogue d'exemple MongoDB, entrepôts et stock initial PostgreSQL, tableaux Grafana).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  subgraph GW["Gateway (socle)"]
    TR["traefik<br/>gateway/traefik"]
    SW["swagger-ui<br/>gateway/swagger"]
  end
  subgraph DATA["Données (socle)"]
    PG[("postgres<br/>data/databases/postgres")]
    MG[("mongo<br/>data/databases/mongo")]
    MI[("minio (Silo)<br/>data/databases/minio")]
    PGA["pgadmin<br/>data/databases/pgadmin"]
  end
  subgraph TRANS["Transport (profil stream)"]
    KC["kafka-connect / Debezium<br/>data/kafka/connect"]
    K[["kafka<br/>data/kafka/topics"]]
  end
  subgraph LOGS["Logs (socle)"]
    FB["fluent-bit<br/>observability/fluent-bit"]
    LO[("loki<br/>observability/loki")]
  end
  subgraph OBS["Observabilité (profil obs)"]
    PR["prometheus<br/>observability/prometheus"]
    GR["grafana<br/>observability/grafana"]
    OT["otel-collector<br/>observability/otel"]
    JA["jaeger"]
  end
  CR["cron (Ofelia, profil lake)<br/>data/cron"]
  SVC["services /v1<br/>(services/*)"]

  Browser["Navigateur"] -->|HTTP :8080| TR
  TR -->|HTTP, ForwardAuth| SVC
  SVC -->|SQL| PG
  SVC -->|MongoDB| MG
  SVC -->|S3| MI
  PG -->|WAL logique, outbox| KC
  MG -->|change stream| KC
  KC -->|événements| K
  K -->|audit.v1| SVC
  SVC -. stdout, pilote fluentd .-> FB
  FB -->|push HTTP| LO
  FB -->|audit| K
  PR -->|scrape /metrics| SVC
  GR --> PR & LO & PG
  SVC -->|OTLP| OT --> JA
  TR -->|OTLP| OT
  CR -->|docker exec| PG
  PGA --> PG
```

Dépendances entrantes : tous les conteneurs du dépôt lisent un fichier d'`infra/` (via `docker/compose/*.yaml`),
`make db-add-schema` exécute `data/databases/postgres/add-schema.sh`, l'image Swagger copie `gateway/swagger/merge_contracts.py`
à la construction. Dépendances sortantes : aucune, à part les variables du `.env` et les secrets de `secrets/`.

## 3. Structure détaillée

```
infra/
├── cron/            ofelia.ini : jobs nocturnes (lake PySpark, maintenance PostgreSQL)
├── fluent-bit/      fluent-bit.conf, parsers.conf, normalize.lua : collecte, normalisation, masquage des logs
├── grafana/
│   ├── dashboards/          2 tableaux JSON (Santé des services, Indicateurs par rôle)
│   └── provisioning/
│       ├── dashboards/      dashboards.yml : fournisseur de tableaux
│       └── datasources/     datasources.yml : Prometheus, Loki, Jaeger, PostgreSQL analytics
├── kafka/           topics.txt + create-topics.sh : déclaration et création des topics
├── kafka-connect/   register.sh + connectors/*.json : connecteurs Debezium
├── loki/            loki.yml : stockage et rétention des logs
├── minio/           init.sh : création des buckets
├── mongo/
│   ├── init/        utilisateurs, collection products, validateur et index
│   └── seed/        34 montres d'exemple + mise à jour du compteur
├── otel/            collector.yml : traces OTLP vers Jaeger
├── pgadmin/         servers.json : serveur PostgreSQL pré-déclaré
├── postgres/
│   ├── init/        00_roles_and_schemas.sh : rôles svc_<nom>, schémas, puis sql/
│   ├── sql/         tables de chaque service (dont shop), publication CDC, audit, maintenance
│   │   └── cron/    SQL des jobs nocturnes (non exécuté à l'init)
│   ├── migrations/  évolutions d'une base déjà initialisée
│   └── add-schema.sh
├── prometheus/      prometheus.yml (découverte Docker) + rules.yml (alertes)
├── swagger/         fusion des contrats + point d'entrée Swagger UI
└── traefik/         traefik.yml (statique) + dynamic.yml (middlewares)
```

### Tableau des composants

Images et versions : `.env.example`, section « Versions des images ». Ports hôte : valeurs par défaut de
`.env.example`, toujours liés à `127.0.0.1` (`BIND_ADDRESS`). « socle » = aucun profil (démarré par `make up`).

| Composant (conteneur) | Image | Fichier compose | Profil | Port(s) hôte | Montage de la configuration |
|---|---|---|---|---|---|
| `postgres` | `postgres:16-alpine` | `data/databases/compose.yaml` | socle | 5432 (`POSTGRES_PORT`) | `data/databases/postgres/init` → `/docker-entrypoint-initdb.d:ro`, `data/databases/postgres/sql` → `/sql:ro` |
| `mongo` | `mongo:7.0` | `data.yaml` | socle | 27017 (`MONGO_PORT`) | `data/databases/mongo/init` → `/docker-entrypoint-initdb.d:ro`, `data/databases/mongo/seed` → `/seed:ro` |
| `redis` | `redis:7-alpine` | `data.yaml` | socle | aucun | aucune (pas de dossier `infra/`) |
| `minio` (Silo) | `pgsty/silo:latest` | `data.yaml` | socle | 9000 API, 9001 console | aucune |
| `minio-init` (ponctuel) | `pgsty/mc:latest` | `data.yaml` | socle | aucun | `data/databases/minio/init.sh` → `/init.sh:ro` |
| `pgadmin` | `dpage/pgadmin4:8.12` | `data.yaml` | socle | 5050 (`PGADMIN_PORT`) | `data/databases/pgadmin/servers.json` → `/pgadmin4/servers.json:ro` |
| `mongo-express` | `mongo-express:1.0.2` | `data.yaml` | socle | 8081 | aucune |
| `traefik` | `traefik:v3.6` | `gateway/compose.yaml` | socle | 8080 (`GATEWAY_PORT`), 8085 (`TRAEFIK_DASHBOARD_PORT`) | `gateway/traefik` → `/etc/traefik:ro` + socket Docker |
| `swagger-ui` | `watchstore/swagger-ui:dev` (construite, base `swaggerapi/swagger-ui:v5.17.14`) | `gateway.yaml` | socle | 8083 (`SWAGGER_PORT`) | `gateway/swagger/contracts-entrypoint.sh` → `/contracts-entrypoint.sh:ro` ; `merge_contracts.py` copié au build |
| `fluent-bit` | `fluent/fluent-bit:3.1.9` | `observability/logging.compose.yaml` | socle | 24224 (`FLUENT_BIT_PORT`) | `observability/fluent-bit` → `/fluent-bit/etc:ro` |
| `loki` | `grafana/loki:3.2.0` | `logging.yaml` | socle | aucun | `observability/loki/loki.yml` → `/etc/loki/loki.yml:ro` |
| `kafka` | `apache/kafka:3.8.0` | `data/kafka/compose.yaml` | stream | 29092 (`KAFKA_EXTERNAL_PORT`) | aucune |
| `kafka-init` (ponctuel) | `apache/kafka:3.8.0` | `streaming.yaml` | stream | aucun | `data/kafka/topics` → `/kafka:ro` |
| `kafka-connect` (Debezium) | `quay.io/debezium/connect:2.7` | `streaming.yaml` | stream | aucun | `secrets/connect.properties` → `/run/secrets/connect.properties:ro` |
| `connect-init` (ponctuel) | `curlimages/curl:8.10.1` | `streaming.yaml` | stream | aucun | `data/kafka/connect` → `/kc:ro` |
| `cron` (Ofelia) | `mcuadros/ofelia:0.3.13` | `data/lakehouse/compose.yaml` | lake | aucun | `data/cron/ofelia.ini` → `/etc/ofelia.ini:ro` + socket Docker |
| `prometheus` | `prom/prometheus:v2.54.1` | `observability/compose.yaml` | obs | 9090 (`PROMETHEUS_PORT`) | `observability/prometheus` → `/etc/prometheus:ro` + socket Docker |
| `pushgateway` | `prom/pushgateway:v1.10.0` | `observability.yaml` | obs | aucun | aucune |
| `kafka-exporter` | `danielqsj/kafka-exporter:v1.8.0` | `observability.yaml` | obs | aucun | aucune |
| `grafana` | `grafana/grafana:11.2.2` | `observability.yaml` | obs | 3000 (`GRAFANA_PORT`) | `observability/grafana/provisioning` → `/etc/grafana/provisioning:ro`, `observability/grafana/dashboards` → `/var/lib/grafana/dashboards:ro` |
| `otel-collector` | `otel/opentelemetry-collector-contrib:0.111.0` | `observability.yaml` | obs | aucun | `observability/otel/collector.yml` → `/etc/otel/collector.yml:ro` |
| `jaeger` | `jaegertracing/all-in-one:1.62.0` | `observability.yaml` | obs | 16686 (`JAEGER_PORT`) | aucune |

Les données de démonstration utilisent aussi `infra/` : `seed-catalog` (`tools/compose.yaml`) monte
`data/databases/mongo/seed` sur `/seed`.

### Fichiers par dossier

| Dossier | Fichiers | Rôle |
|---|---|---|
| [cron](cron/README.md) | `ofelia.ini` | 11 jobs nocturnes (`job-exec`) dans `postgres` et `lake-batch` |
| [fluent-bit](fluent-bit/README.md) | `fluent-bit.conf`, `parsers.conf`, `normalize.lua` | collecte, parseurs, format commun, masquage, routage audit |
| [grafana](grafana/README.md) | `provisioning/**/*.yml`, `dashboards/*.json` | sources de données et tableaux provisionnés |
| [kafka](kafka/README.md) | `topics.txt`, `create-topics.sh` | 12 topics déclarés, création idempotente |
| [kafka-connect](kafka-connect/README.md) | `register.sh`, `connectors/*.json` | 2 connecteurs Debezium (outbox PostgreSQL, catalogue MongoDB) |
| [loki](loki/README.md) | `loki.yml` | stockage des logs, rétention `LOKI_RETENTION` |
| [minio](minio/README.md) | `init.sh` | 4 buckets, versionnage des sauvegardes |
| [mongo](mongo/README.md) | `init/*.js`, `seed/*` | utilisateurs, validateur, index, catalogue d'exemple |
| [otel](otel/README.md) | `collector.yml` | traces OTLP vers Jaeger |
| [pgadmin](pgadmin/README.md) | `servers.json` | serveur « WatchStore » pré-déclaré |
| [postgres](postgres/README.md) | `init/`, `sql/`, `migrations/`, `add-schema.sh` | rôles, schémas, tables, outbox, CDC, audit, maintenance |
| [prometheus](prometheus/README.md) | `prometheus.yml`, `rules.yml` | découverte des cibles, règles et alertes |
| [swagger](swagger/README.md) | `merge_contracts.py`, `contracts-entrypoint.sh` | documentation « Toutes les API » |
| [traefik](traefik/README.md) | `traefik.yml`, `dynamic.yml` | gateway, middlewares JWT et limitation de débit |

## 4. Fonctionnement technique et fonctionnel

Les grands mécanismes portés par la configuration d'`infra/` :

| Mécanisme | Où | Résumé |
|---|---|---|
| Un schéma et un rôle par service | `postgres/init/00_roles_and_schemas.sh` | `svc_<nom>` possède le schéma `<nom>` et seulement lui ; liste dans `PG_SERVICE_SCHEMAS` |
| Outbox transactionnelle + CDC | `postgres/sql/01..03`, `08_publication_cdc.sql`, `kafka-connect/connectors/postgres-outbox.json` | l'événement est écrit dans la même transaction que la donnée ; Debezium lit le WAL et publie `watchstore.<domaine>.v1` |
| Change stream du catalogue | `mongo/init/00_replica_and_users.js`, `kafka-connect/connectors/mongo-catalog.json` | replica set `rs0`, utilisateur `svc_cdc`, topic compacté `watchstore.catalog.v1` |
| Topics déclarés | `kafka/topics.txt` | création automatique désactivée sur le broker ; DLQ par topic lu par Flink |
| Gateway et JWT | `traefik/dynamic.yml` | chaîne `api-chain` = `rate-limit` + `jwt-auth` (ForwardAuth vers Auth) |
| Logs centralisés et masqués | `fluent-bit/*` | format commun, masquage email/JWT/carte, audit copié vers Kafka |
| Journal d'audit infalsifiable | `postgres/sql/09_audit.sql` | `svc_logs` n'a que `SELECT` et `INSERT` ; chaîne de hachage |
| Découverte des métriques | `prometheus/prometheus.yml` | label `prometheus.scrape=true` sur un conteneur = collecté |
| Maintenance planifiée | `cron/ofelia.ini`, `postgres/sql/10_maintenance.sql`, `postgres/sql/cron/` | partitions mensuelles, purge des outbox, jobs du lake |

## 5. Flux de données et interactions

```mermaid
flowchart TB
  subgraph Données
    W["Écriture métier (service)"] --> T[("table + outbox<br/>même transaction")]
  end
  T -->|"WAL (wal_level=logical)<br/>publication watchstore_outbox"| D["Debezium<br/>postgres-outbox.json"]
  M[("catalog.products")] -->|change stream| D2["Debezium<br/>mongo-catalog.json"]
  D -->|"EventRouter<br/>watchstore.orders|inventory|payments|shipments.v1"| K[["Kafka (topics.txt)"]]
  D2 -->|watchstore.catalog.v1| K
  K --> F["Flink → schéma analytics"]
  K --> L["lake raw (MinIO)"]
  subgraph Logs
    C["stdout des conteneurs"] -->|"fluentd :24224"| FB["Fluent Bit"]
    FB -->|tous| LO[("Loki")]
    FB -->|category=audit| KA[["watchstore.audit.v1"]]
    KA --> LG["service Logs → audit.events"]
  end
  subgraph Observabilité
    P["Prometheus"] -->|"5 s"| X["/metrics des conteneurs"]
    G["Grafana"] --> P & LO
    G -->|backup_ro| A[("analytics")]
  end
```

Les détails pas à pas (Saga, outbox, topics, jobs Flink, lake) sont dans [docs/FLUX.md](../docs/FLUX.md).

## 6. Démarrage et exécution

| Commande | Composants d'`infra/` démarrés |
|---|---|
| `make up` | postgres, mongo, redis, minio (+ minio-init), pgadmin, mongo-express, traefik, swagger-ui, fluent-bit, loki |
| `make up-stream` | + kafka, kafka-init, kafka-connect, connect-init (et Flink) |
| `make up-lake` | + stream + cron (et lake-ingest, lake-batch) |
| `make up-obs` | + prometheus, pushgateway, kafka-exporter, grafana, otel-collector, jaeger |
| `make up-all` | tout |
| `make reset` | efface les volumes : les scripts `postgres/init` et `mongo/init` seront rejoués au prochain démarrage |

Variables principales (toutes dans `.env.example`) :

| Variable | Rôle | Défaut |
|---|---|---|
| `COMPOSE_PROJECT_NAME` | préfixe des conteneurs (`watchstore-postgres-1`), filtré par Prometheus et Ofelia | `watchstore` |
| `BIND_ADDRESS` | adresse d'écoute des ports publiés | `127.0.0.1` |
| `TZ` | fuseau des conteneurs postgres, cron, lake | `Europe/Paris` |
| `PG_SERVICE_SCHEMAS` | schémas et rôles créés à l'init PostgreSQL | `"orders inventory payments auth analytics logs shop"` |
| `<NOM>_DB_PWD`, `BACKUP_DB_PWD`, `CDC_DB_PWD` | mots de passe des rôles PostgreSQL | `CHANGE_ME` (remplacé par `make init`) |
| `MONGO_CATALOG_PWD`, `MONGO_CDC_PWD`, `MONGO_BACKUP_PWD` | utilisateurs MongoDB | `CHANGE_ME` |
| `MINIO_BUCKETS` | buckets créés par `minio-init` | `"watchstore-lake watchstore-checkpoints watchstore-media watchstore-backups"` |
| `LOKI_RETENTION` | rétention des logs | `168h` |
| `*_PORT` | ports publiés (voir tableau section 3) | voir `.env.example` |

Toujours valider après une modification : `make config`.

## 7. Exemples pratiques

```bash
# Quels conteneurs d'infrastructure tournent ?
docker compose ps postgres mongo minio traefik fluent-bit loki

# Rôles et schémas PostgreSQL
docker compose exec postgres psql -U postgres -d watchstore -c '\dn+'

# Topics Kafka (profil stream)
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --list

# État des connecteurs Debezium
docker compose exec kafka-connect curl -s 'localhost:8083/connectors?expand=status'

# Cibles collectées par Prometheus (profil obs)
curl -s http://localhost:9090/api/v1/targets | python3 -m json.tool | grep '"service"'
```

« Quel fichier ouvrir pour… »

| Besoin | Fichier |
|---|---|
| Ajouter une table à un service | `postgres/sql/0X_<service>.sql` (+ une migration pour les bases existantes) |
| Ajouter un topic | `kafka/topics.txt` |
| Publier les événements d'un nouveau schéma | `postgres/sql/08_publication_cdc.sql` + `kafka-connect/connectors/postgres-outbox.json` |
| Changer le débit autorisé à la gateway | `traefik/dynamic.yml` |
| Nouvelle alerte Prometheus | `prometheus/rules.yml` |
| Nouveau tableau Grafana | `grafana/dashboards/*.json` |
| Masquer une nouvelle donnée sensible dans les logs | `fluent-bit/normalize.lua` |
| Planifier un job | `cron/ofelia.ini` |

## 8. Guide de navigation et de maintenance

- **Scripts d'initialisation** (`postgres/init`, `postgres/sql`, `mongo/init`) : exécutés uniquement sur un volume
  **vide**. Après modification : `make reset` puis `make up` (efface les données), ou écrire une migration dans
  `postgres/migrations/`.
- **Fichiers de configuration montés** : la plupart sont lus au démarrage ; après modification,
  `docker compose restart <conteneur>` (ex. `traefik` relit `dynamic.yml` seul ; Prometheus et Loki demandent un
  redémarrage).
- **Les README de ces dossiers sont aussi montés** dans les conteneurs ; ils sont ignorés car chaque outil ne lit
  que ses extensions (`*.sh`, `*.sql`, `*.js`, `*.json`, `*.yml`...). Ne pas donner à un fichier de documentation une
  extension lue par l'outil du dossier.
- **Logs** : `docker compose logs <conteneur>` ou `make logs s=<conteneur>` ; dans Grafana (profil obs), Explore >
  Loki, `{service="<conteneur>"}`. Fluent Bit et Loki n'envoient pas leurs propres logs à Fluent Bit (pas de boucle) :
  `docker compose logs fluent-bit loki`.
- **Pièges** : les noms de conteneurs `watchstore-*-1` sont écrits en dur dans `cron/ofelia.ini` et le projet
  `watchstore` dans `prometheus/prometheus.yml` : changer `COMPOSE_PROJECT_NAME` casse le cron et la découverte.
- Propriétaires par dossier : `.github/CODEOWNERS`.

---
Parent : [README racine](../README.md) · Sous-dossiers : [cron](cron/README.md) · [fluent-bit](fluent-bit/README.md) ·
[grafana](grafana/README.md) · [kafka](kafka/README.md) · [kafka-connect](kafka-connect/README.md) · [loki](loki/README.md) ·
[minio](minio/README.md) · [mongo](mongo/README.md) · [otel](otel/README.md) · [pgadmin](pgadmin/README.md) ·
[postgres](postgres/README.md) · [prometheus](prometheus/README.md) · [swagger](swagger/README.md) · [traefik](traefik/README.md)
