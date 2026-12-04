# docker/images/ : images Docker construites par le projet

## 1. Présentation et rôle

Une image par **langage**, pas par service : un nouveau service Python ou PHP réutilise l'image
de son langage en passant `SERVICE_DIR` dans son `compose.yaml`. Contexte de build = racine du dépôt
(pour pouvoir copier `libs/`, `contracts/`, `streaming/`, `data/lakehouse/`...). S'ajoutent l'image de la boutique en ligne
(`ui/storefront/`, deuxième front Node + Nginx) et deux images d'outillage : Swagger UI (fusion des contrats) et la
sauvegarde.

| Image | Utilisée par | Particularité |
|---|---|---|
| `python/` | auth, orders, inventory, payments, dashboard, logs, shop (+ seed-auth) | `requirements.txt` du service, bibliothèque commune installée si présente |
| `php/` | catalog | FrankenPHP, `composer install` si `composer.json` existe |
| `ui/console/` | frontend (console) | page d'attente tant que `package.json` n'existe pas |
| `ui/storefront/` | storefront (boutique) | Nginx sur son propre port, relaie `/api` vers shop, CSP limitée à Stripe.js et Google Fonts |
| `flink/` | jobmanager, taskmanager, soumission | démarre sans job tant que `streaming/pom.xml` n'existe pas |
| `spark/` | lake-ingest, lake-batch | PySpark + Delta + connecteurs |
| `swagger/` | swagger-ui | ajoute une documentation unique « Toutes les API » fusionnée depuis `contracts/` |
| `backup/` | backup (`make backup-check`) | outils PostgreSQL de la même version que le serveur, mongodump, client MinIO |

Les images de la pile qui ne sont **pas** construites ici (PostgreSQL, MongoDB, Kafka, Debezium, Traefik,
Grafana...) sont des images publiques épinglées dans `.env.example`. Le générateur de trafic a son propre
Dockerfile dans `tools/traffic-generator/`.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  subgraph SRC["Sources copiées dans les images"]
    LIBS["libs/python, libs/php"]
    CON["contracts/"]
    SV["services/&lt;nom&gt;"]
    ST["streaming/"]
    LK["data/lakehouse/"]
    FE["ui/console/"]
    SF["ui/storefront/"]
    TB["tools/backup"]
    SW["gateway/swagger/merge_contracts.py"]
  end
  LIBS --> PY["python/"]
  SV --> PY
  CON --> PY
  LIBS --> PHP["php/"]
  SV --> PHP
  CON --> PHP
  FE --> FRONT["ui/console/"]
  SF --> SFI["ui/storefront/"]
  CON --> FRONT
  ST --> FL["flink/"]
  LK --> SP["spark/"]
  CON --> SWG["swagger/"]
  SW --> SWG
  TB --> BK["backup/"]
  PY --> C1["services/*/compose.yaml<br/>tools.yaml (seed-auth)"]
  PHP --> C2["services/catalog-service/compose.yaml"]
  FRONT --> C3["ui/console/compose.yaml"]
  SFI --> C8["ui/storefront/compose.yaml"]
  FL --> C4["data/kafka/compose.yaml"]
  SP --> C5["data/lakehouse/compose.yaml"]
  SWG --> C6["gateway/compose.yaml"]
  BK --> C7["tools/compose.yaml"]
```

Entrant : les fichiers Compose (clé `build: { context: ., dockerfile: docker/images/<x>/Dockerfile }`) et
`scripts/templates/compose.template.yaml` (nouveaux services). Sortant : uniquement des copies de fichiers du
dépôt ; à l'exécution, rien n'est lu depuis ce dossier.

## 3. Structure détaillée

```
docker/images/
├── README.md
├── backup/      Dockerfile
├── flink/       Dockerfile, submit-jobs.sh
├── ui/console/    Dockerfile, nginx.conf, placeholder.html
├── php/         Dockerfile
├── python/      Dockerfile
├── spark/       Dockerfile, run-job.sh
├── ui/storefront/  Dockerfile, default.conf.template
└── swagger/     Dockerfile
```

| Sous-dossier / fichier | Rôle | Tag produit |
|---|---|---|
| `backup/Dockerfile` | Base `postgres:${POSTGRES_VERSION}` + `mongodb-tools` + `minio-client`, lance `tools/backup/backup_restore.sh` | `watchstore/backup:dev` |
| `flink/Dockerfile` | Compile `streaming/` (Maven) puis image Flink avec le jar et le plugin S3 | `watchstore/flink:dev` |
| `flink/submit-jobs.sh` | Soumission idempotente des jobs de `FLINK_JOBS` (point d'entrée de `flink-submit`) | |
| `ui/console/Dockerfile` | `npm run build` du front (types générés depuis `contracts/`), service par Nginx | `watchstore/frontend:dev` |
| `ui/console/nginx.conf` | Gabarit Nginx : application monopage, `/tools.json` (ports des consoles) | |
| `ui/console/placeholder.html` | Page d'attente servie tant que le front n'existe pas | |
| `php/Dockerfile` | FrankenPHP + extensions + Composer, pour tout service PHP | `watchstore/<service>:dev` (catalog : `watchstore/catalog:dev`) |
| `python/Dockerfile` | Python slim + lib commune + `requirements.txt` + `uvicorn` | `watchstore/<service>:dev` |
| `spark/Dockerfile` | Image Spark officielle + delta-spark + `data/lakehouse/` | `watchstore/lake:dev` |
| `spark/run-job.sh` | `spark-submit` d'un job de `data/lakehouse/jobs/` | |
| `ui/storefront/Dockerfile` | `npm run build` de la boutique (sans `contracts/`, sans page d'attente), service par Nginx | `watchstore/storefront:dev` |
| `ui/storefront/default.conf.template` | Gabarit Nginx (envsubst : `MINIO_PUBLIC_ORIGIN`) : application monopage, relais `/api/` → `shop:8000`, CSP et en-têtes de sécurité | |
| `swagger/Dockerfile` | Fusionne les contrats (`merge_contracts.py`) puis Swagger UI | `watchstore/swagger-ui:dev` |

## 4. Fonctionnement technique et fonctionnel

- **Arguments de build** passés par Compose depuis `.env` : `PYTHON_VERSION`, `PHP_FRANKENPHP_VERSION`,
  `NODE_VERSION`, `NGINX_VERSION`, `FLINK_VERSION`, `SPARK_IMAGE`, `SWAGGER_UI_VERSION`, `POSTGRES_VERSION`,
  et `SERVICE_DIR` (chemin du service) pour les images Python et PHP. Chaque Dockerfile a une valeur par
  défaut identique à `.env.example`.
- **Démarrage dès le premier jour** : les images tolèrent un code absent (front sans `package.json`, Flink sans
  `pom.xml`, lake sans `raw_ingest.py`) pour que la pile démarre avant que chaque brique soit écrite.
- **Conventions communes** des services (images Python et PHP) : port 8000, `HEALTHCHECK` sur `/healthz`,
  contrats copiés dans `/contracts` en lecture.
- **Multi-étapes** : `flink`, `frontend`, `storefront` et `swagger` compilent dans une première étape et ne gardent que le
  résultat ; les images finales ne contiennent ni Maven, ni Node, ni les sources Java.

## 5. Flux de données et interactions

```mermaid
sequenceDiagram
  participant M as make up / docker compose build
  participant C as compose (build.context = racine)
  participant D as Dockerfile docker/images/x
  participant R as Conteneur
  M->>C: build des services ayant une clé build
  C->>D: arguments (versions .env, SERVICE_DIR)
  D->>D: COPY libs/, contracts/, code (racine du dépôt)
  D-->>C: image watchstore/x:dev
  C->>R: démarrage (variables .env, volumes infra/ en lecture seule)
  R-->>C: HEALTHCHECK /healthz (Python, PHP, front)
```

## 6. Démarrage et exécution

```bash
make build s=orders                   # reconstruit l'image d'un service
make restart s=orders                 # reconstruit et relance (sans ses dépendances)
docker compose --profile stream build flink-jobmanager
docker compose build swagger-ui       # après modification d'un contrat
```

| Variable (.env) | Rôle | Défaut |
|---|---|---|
| `PYTHON_VERSION` | base des images Python et de l'étape de fusion Swagger | `3.12` |
| `PHP_FRANKENPHP_VERSION` | base FrankenPHP | `1-php8.3` |
| `NODE_VERSION` / `NGINX_VERSION` | build et service des deux fronts (console et boutique) | `22` / `1.27-alpine` |
| `FLINK_VERSION` | image Flink | `1.19.1-java17` |
| `SPARK_IMAGE` | image Spark officielle | `spark:3.5.2-python3` |
| `SWAGGER_UI_VERSION` | Swagger UI | `v5.17.14` |
| `POSTGRES_VERSION` | base de l'image de sauvegarde (variante `-alpine` obligatoire) | `16-alpine` |

Sous Docker Desktop Linux, si `pecl.php.net` ne se résout pas pendant le build PHP : builder
`watchstore-dns` (détecté par le `Makefile`, procédure dans `docs/FLUX.md`, section 15).

## 7. Exemples pratiques

```bash
# Nouveau service Python : aucune image à écrire, le compose généré passe SERVICE_DIR
make new-service NAME=search LANG=python ROUTE=/v1/search
grep -A4 'build:' services/search/compose.yaml     # dockerfile: services/<service>/Dockerfile

# Inspecter ce qui a été copié dans une image
docker run --rm --entrypoint ls watchstore/lake:dev /opt/lake/jobs
docker run --rm --entrypoint ls watchstore/flink:dev /opt/flink/usrlib   # watchstore-streaming.jar
```

| Pour... | Ouvrir |
|---|---|
| ajouter une extension PHP | `php/Dockerfile` (`install-php-extensions`) |
| ajouter un paquet système aux services Python | `python/Dockerfile` (`apt-get install`) |
| ajouter un connecteur JVM au lake | `spark/Dockerfile` (`SPARK_PACKAGES`) |
| changer la soumission des jobs Flink | `flink/submit-jobs.sh` |
| changer le routage Nginx du front | `ui/console/nginx.conf` (console), `ui/storefront/default.conf.template` (boutique, relais `/api`, CSP) |

## 8. Guide de navigation et de maintenance

- Dépendances d'un service : son `requirements.txt` ou `composer.json`, jamais l'image commune.
- Nouveau langage : créer `docker/images/<langage>/Dockerfile` (port 8000, `/healthz`, `/metrics`, logs JSON
  sur la sortie standard) et un modèle dans `scripts/templates/<langage>/`.
- Versions : toujours épinglées dans `.env.example`, section « Versions des images ».
- Logs de build : `docker compose build <service> --progress=plain`.
- Pièges : le contexte de build est la racine ; un `COPY` doit donc citer le chemin complet
  (`docker/images/flink/submit-jobs.sh`). Le cache de couche Python dépend de `requirements.txt` : modifier
  `app/` ne réinstalle pas les dépendances.

---
Liens : [README parent (docker/)](../README.md) · [backup](backup/README.md) · [flink](flink/README.md) · [frontend](ui/console/README.md) · [php](php/README.md) · [python](python/README.md) · [spark](spark/README.md) · [storefront](ui/storefront/README.md) · [swagger](swagger/README.md) · [docker/compose](../compose/README.md)
