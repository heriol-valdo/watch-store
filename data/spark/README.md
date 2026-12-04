# data/spark/ : image PySpark + Delta Lake du lakehouse

## 1. Présentation et rôle

Image des conteneurs du profil `lake` (`data/lakehouse/compose.yaml`) : `lake-ingest` (ingestion continue des
topics Kafka vers la zone raw) et `lake-batch` (conteneur au repos dans lequel le cron Ofelia et `make lake-job`
lancent les jobs batch : staging, curated, consumption, maintenance, catalogue de données). Elle part de l'image
officielle Apache Spark (les images Bitnami gratuites ne sont plus publiées).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  LAKE["data/lakehouse/ (jobs, conf)"] --> IMG["data/spark/Dockerfile"]
  RJ["run-job.sh"] --> IMG
  IMG --> ING["lake-ingest"]
  IMG --> BAT["lake-batch"]
  CRON["cron (Ofelia)"] -->|"docker exec ./run-job.sh"| BAT
  MK["make lake-job / restore-lake"] -->|"exec"| BAT
  K[["Kafka"]] --> ING
  ING -->|"Delta raw"| MN[("MinIO watchstore-lake")]
  BAT -->|"Delta staging, curated, consumption"| MN
  BAT -->|"JDBC backup_ro / Mongo backup"| DB[("PostgreSQL, MongoDB")]
  BAT -->|"métriques"| PGW["pushgateway"]
```

## 3. Structure détaillée

```
data/spark/
├── README.md
├── Dockerfile
└── run-job.sh
```

| Fichier | Rôle |
|---|---|
| `Dockerfile` | Base `${SPARK_IMAGE}` ; `pip3 install --no-deps delta-spark==3.2.0 pyyaml prometheus-client` (avec repli `--break-system-packages` ; `--no-deps` évite un second pyspark de plus de 300 Mo : celui de l'image suffit) ; `/tmp/.ivy2` monté sur le volume `ivycache` par compose ; `data/lakehouse/` copié dans `/opt/lake` ; `run-job.sh` ; dossiers `/opt/lake/out` et `/tmp/.ivy2` appartenant à `spark` ; variable `SPARK_PACKAGES` ; utilisateur `spark`, `ENTRYPOINT []` |
| `run-job.sh` | `./run-job.sh <fichier de data/lakehouse/jobs> [arguments]` : `exec spark-submit --conf spark.jars.ivy=/tmp/.ivy2 --packages "$SPARK_PACKAGES" jobs/<fichier> ...` |

## 4. Fonctionnement technique et fonctionnel

- `SPARK_PACKAGES` : `io.delta:delta-spark_2.12:3.2.0`, `org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.2`,
  `org.apache.hadoop:hadoop-aws:3.3.4` (S3A vers MinIO), `org.postgresql:postgresql:42.7.4`,
  `org.mongodb.spark:mongo-spark-connector_2.12:10.4.0`. Ils sont téléchargés par `spark-submit` au premier
  lancement, puis gardés dans `/tmp/.ivy2` tant que le conteneur vit.
- `ENTRYPOINT []` : la commande vient de Compose (`lake-ingest` : `./run-job.sh raw_ingest.py` si le fichier
  existe, sinon attente ; `lake-batch` : `sleep infinity`).
- Les variables (`MINIO_ENDPOINT`, `MINIO_LAKE_KEY`, `MINIO_LAKE_SECRET`, `KAFKA_BOOTSTRAP`, `PII_HASH_SECRET`,
  `BACKUP_DB_PWD`, `MONGO_BACKUP_URI`, `TZ`) viennent de l'ancre `x-lake` de `lake.yaml`.

## 5. Flux de données et interactions

Kafka → `lake-ingest` (`raw_ingest.py`) → `s3a://watchstore-lake/raw/...` ; chaque nuit, Ofelia lance dans
`lake-batch` `extract_reference.py`, `staging.py <entité>`, `curated.py`, `consumption.py`, `maintenance.py`,
`catalog_refresh.py` (planning dans `data/cron/ofelia.ini`). La page HTML du catalogue est écrite dans
`/opt/lake/out`, monté sur `docs/lake/out`.

## 6. Démarrage et exécution

| Variable | Rôle | Défaut |
|---|---|---|
| `SPARK_IMAGE` (build) | image Spark officielle | `spark:3.5.2-python3` |
| `SPARK_PACKAGES` (image) | dépendances JVM | voir ci-dessus |

```bash
make up-lake                                         # profils stream + lake
make lake-job j="staging.py orders --date 2026-11-02"
make restore-lake VERSION=12                         # time_travel_demo.py
```

## 7. Exemples pratiques

```bash
docker compose --profile stream --profile lake exec lake-batch ./run-job.sh curated.py
make logs s=lake-ingest            # « data/lakehouse/jobs/raw_ingest.py absent : en attente » si le job n'existe pas
```

## 8. Guide de navigation et de maintenance

- Nouveau job : un fichier dans `data/lakehouse/jobs/`, puis reconstruire l'image (le code est **copié**, pas monté)
  et ajouter sa ligne dans `data/cron/ofelia.ini` s'il est planifié.
- Nouveau connecteur JVM : `SPARK_PACKAGES` ; nouvelle bibliothèque Python : ligne `pip3 install`.
- Piège : le premier job demande un accès Internet (résolution Maven des paquets) ; derrière un proxy, il échoue
  avec une erreur Ivy. Logs : `make logs s=lake-batch`, `docker compose logs cron`.

---
Liens : [README parent (docker/images)](../README.md) · [data/lakehouse/](../../../lake/README.md) · [data/cron](../../../infra/cron/README.md)
