# docker/ : comment la pile est organisée

## 1. Présentation et rôle

Ce dossier rassemble tout ce qui sert à **construire et lancer** la pile WatchStore avec Docker Compose :
les fichiers Compose des composants partagés (`compose/`), les images construites par le projet
(`images/`) et les modèles de nouveaux services (`templates/`).

Principe : `docker-compose.yml` (racine) ne déclare aucun service, il **inclut** des fichiers plus petits.
Chaque microservice possède son propre `compose.yaml`, rangé dans son dossier.
Toutes les variables viennent d'un seul fichier : `.env` (créé par `make init` depuis `.env.example`).

Fonctionnalités portées par ce dossier : démarrage par couches (profils `stream`, `lake`, `obs`, `demo`,
`backup`), images par langage réutilisées par tous les services, ajout d'un service en une commande
(`make new-service`), collecte automatique des logs (pilote `fluentd`) et des métriques (label
`prometheus.scrape`).

## 2. Positionnement dans l'architecture

```mermaid
flowchart TB
  MK["Makefile<br/>make init, up, up-*, demo..."] --> ROOT["docker-compose.yml (racine)<br/>include uniquement"]
  ENV[".env (make init depuis .env.example)"] -.-> ROOT
  ROOT --> CMP["docker/compose/*.yaml<br/>composants partagés"]
  ROOT --> SVC["services/&lt;nom&gt;/compose.yaml<br/>ui/console/compose.yaml<br/>ui/storefront/compose.yaml"]
  CMP -->|"build"| IMG["docker/images/&lt;langage&gt;"]
  SVC -->|"build (SERVICE_DIR)"| IMG
  NS["scripts/new-service.sh"] -->|"copie"| TPL["scripts/templates/"]
  TPL --> SVC
  INFRA["infra/&lt;composant&gt;/"] -.->|"montés en lecture seule"| CMP
  SEC["secrets/"] -.->|"clés JWT, connect.properties"| SVC
  SEC -.-> CMP
```

- **Entrant** : le `Makefile`, la CI (`docker compose ... config`, `make up` dans le job e2e), le hook
  pre-commit `compose-config`, `scripts/new-service.sh` (lit `scripts/templates/`).
- **Sortant** : configuration de `infra/`, code des services, `libs/`, `contracts/`, `streaming/`, `data/lakehouse/`,
  `ui/console/`, `ui/storefront/` (copiés dans les images), `secrets/` (montés).
- **Protocoles** : aucun par lui-même ; il câble les conteneurs sur le réseau par défaut `watchstore_default`
  et publie quelques ports sur `127.0.0.1`.

## 3. Structure détaillée

```
compose.yaml                      inclusions uniquement
.env.example                      toutes les variables, par section (versionné, sans secret)
docker/
├── README.md
├── compose/                      composants partagés, un fichier par domaine
│   ├── data.yaml                 PostgreSQL, MongoDB, Redis, MinIO (Silo), pgAdmin, Mongo Express (toujours)
│   ├── gateway.yaml              Traefik, Swagger UI                         (toujours)
│   ├── logging.yaml              Fluent Bit, Loki                            (toujours)
│   ├── streaming.yaml            Kafka, Debezium, Flink                      (profil stream)
│   ├── lake.yaml                 PySpark, cron                               (profil lake)
│   ├── observability.yaml        Prometheus, Grafana, OpenTelemetry, Jaeger  (profil obs)
│   └── tools.yaml                données de démo (toujours), générateur de trafic (profil demo), sauvegarde (profil backup)
├── images/                       une image par LANGAGE (python, php, frontend, flink, spark) + storefront, swagger, backup
│   ├── backup/  flink/  ui/console/  php/  python/  spark/  ui/storefront/  swagger/
└── templates/                    modèles utilisés par `make new-service`
    ├── compose.template.yaml
    ├── python/  php/
services/<nom>/compose.yaml       un fichier par microservice (dont services/shop-service, API de la boutique)
ui/console/compose.yaml             console d'exploitation (derrière Traefik, port GATEWAY_PORT)
ui/storefront/compose.yaml           boutique en ligne (Nginx, port STOREFRONT_PORT, /api relayé vers shop)
infra/<composant>/                configuration de chaque composant (montée en lecture seule)
scripts/                          init-env.sh, new-service.sh
secrets/                          clés JWT et secrets générés (ignorés par git)
```

| Élément | Rôle |
|---|---|
| `compose/` | Un fichier Compose par domaine partagé, inclus par `compose.yaml` ; détail de chaque service, profil, volume et dépendance dans [compose/README.md](compose/README.md) |
| `images/` | Dockerfiles des images construites par le projet (contexte de build = racine) ; voir [images/README.md](images/README.md) |
| `templates/` | Modèle de `compose.yaml` (`compose.template.yaml`, jetons `__NAME__`, `__ROUTE_RULE__`, lignes `# @db`) et code de départ Python et PHP, copiés par `scripts/new-service.sh` |

Points d'entrée : `docker-compose.yml` (racine) et le `Makefile`. Aucun fichier généré dans ce dossier.

## 4. Fonctionnement technique et fonctionnel

### Démarrer

| Commande | Ce qui démarre |
|---|---|
| `make init` | Rien : crée `.env` avec des secrets aléatoires et les clés JWT (une seule fois) |
| `make config` | Rien : valide toute la configuration |
| `make up` | Socle : bases, outils d'admin, gateway, logs, 8 services, console, boutique, données de démo |
| `make up-stream` | Socle + Kafka, Debezium, Flink |
| `make up-lake` | Socle + streaming + lake et cron |
| `make up-obs` | Socle + Prometheus, Grafana, traces |
| `make up-all` | Tout (sauf le générateur `demo` et la sauvegarde `backup`, lancés à la demande) |
| `make stop` / `make down` / `make reset` | Arrête sans supprimer (pause) / supprime les conteneurs (données gardées) / supprime aussi les données |

Les 8 services contiennent leur vrai code (shop, créé par `make new-service`, a ensuite été écrit à la main et sa
route Traefik retirée : la boutique l'atteint par son propre Nginx). Un service créé par `make new-service` démarre avec un code
de départ qui répond déjà sur `/healthz` et `/metrics` et écrit ses logs au format commun.

### Ajouter un service

```bash
make new-service NAME=search LANG=python ROUTE=/v1/search          # avec schéma PostgreSQL
make new-service NAME=notifs LANG=php    ROUTE=/v1/notifs DB=nodb  # sans base
make config && docker compose up -d --build search
```

Le script crée `services/<nom>/` depuis le modèle du langage, écrit son `compose.yaml`, ajoute la ligne
d'inclusion dans `compose.yaml`, et, avec une base, déclare le schéma et son mot de passe dans `.env.example`
et `.env`. Si PostgreSQL est déjà initialisé : `make db-add-schema NAME=<nom>`.

Ce que le nouveau service obtient **sans toucher à aucun autre fichier** :

| Besoin | Comment |
|---|---|
| Image | celle de son langage (`docker/images/<langage>`), dépendances dans `requirements.txt` ou `composer.json` |
| Route publique et jeton vérifié | labels Traefik dans son `compose.yaml` (middleware `api-chain`) |
| Métriques collectées | label `prometheus.scrape=true` : Prometheus le découvre seul |
| Logs centralisés | pilote Docker vers Fluent Bit, puis Loki |
| Base de données | schéma et rôle `svc_<nom>` créés par le script d'initialisation générique |
| Documentation de l'API | déposer `contracts/openapi/<nom>.v1.yaml` : Swagger UI l'affiche seul |
| Topic Kafka | une ligne dans `data/kafka/topics/topics.txt` |

### Choix d'images à connaître

| Composant | Image | Pourquoi |
|---|---|---|
| Stockage objet | `pgsty/silo` et `pgsty/mc` | `minio/minio` n'est plus publié sur Docker Hub ; Silo est un fork compatible (mêmes variables, ports et API S3) |
| Spark | `spark:3.5.2-python3` (officielle) | les images Bitnami gratuites ne sont plus publiées |
| PostgreSQL | `postgres:16-alpine` | légère ; `wal_level=logical` pour Debezium |

Toutes les versions sont dans `.env.example`, section « Versions des images ».

## 5. Flux de données et interactions

```mermaid
sequenceDiagram
  participant U as Développeur
  participant M as Makefile
  participant S as scripts/init-env.sh
  participant C as docker compose
  participant D as Démon Docker
  U->>M: make up
  M->>S: make init (si .env absent : secrets, clés JWT)
  M->>C: docker compose up -d --build
  C->>C: lit compose.yaml, inclut docker/compose/*.yaml et services/*/compose.yaml, lit .env
  C->>D: build des images (docker/images/*, contexte racine)
  C->>D: démarrage dans l'ordre des depends_on / healthchecks
  D-->>D: logs de chaque conteneur vers Fluent Bit (localhost:24224)
  M->>U: make urls (adresses avec les ports du .env)
```

## 6. Démarrage et exécution

Docker avec Compose v2.20 ou plus récent (pour `include`) ; `make` et `openssl`.
Sous Windows : WSL 2 ou Git Bash. Mémoire mesurée : environ 1,2 Go pour `make up`, 4,6 Go pour `make up-all`
(6 à 8 Go alloués à la VM Docker Desktop suffisent). `make up*` ne reconstruit que les images absentes :
après un `git pull`, `make build`.

| Variable | Rôle | Défaut (`.env.example`) |
|---|---|---|
| `COMPOSE_PROJECT_NAME` | nom du projet (préfixe des conteneurs, réseaux, volumes) | `watchstore` |
| `COMPOSE_PROFILES` | profils d'un `docker compose up` sans option | vide |
| `BIND_ADDRESS` | adresse des ports publiés | `127.0.0.1` |
| `*_VERSION`, `MINIO_IMAGE`, `SPARK_IMAGE` | versions épinglées | section « Versions des images » |
| `*_PORT` | ports publiés | 8080, 8083, 8085, 5050, 8081, 9000/9001, 5432, 27017, 3000, 9090, 16686, 8084, 29092, 24224, 8090 (`STOREFRONT_PORT`, boutique) |
| `HOST_UID` (facultatif, hors `.env.example`) | uid qui exécute `auth` (lecture de la clé privée JWT) | `1000` |

Dépannage DNS du build PHP sous Docker Desktop Linux : builder `watchstore-dns`, détecté par le `Makefile`.

## 7. Exemples pratiques

```bash
make init && make config            # « configuration valide »
make up                             # socle + adresses
make ps                             # état de tous les conteneurs (tous profils)
make logs s=traefik                 # logs d'un conteneur
make restart s=orders               # après modification du code d'orders
docker compose --profile stream config --services
```

| Pour... | Ouvrir |
|---|---|
| changer un port | `.env` (variable `*_PORT`), jamais un compose |
| modifier un composant partagé | `docker/compose/<domaine>.yaml` |
| modifier la configuration d'un composant | `infra/<composant>/` |
| changer l'image d'un langage | `docker/images/<langage>/Dockerfile` |
| changer ce que reçoit un nouveau service | `scripts/templates/` |

## 8. Guide de navigation et de maintenance

Règles :

1. Une variable nouvelle va dans `.env.example` (avec `CHANGE_ME` si c'est un secret), jamais en dur dans un compose.
2. Les versions d'images sont épinglées dans `.env.example`, section « Versions ».
3. Tous les services écoutent sur le port 8000 et exposent `/healthz` et `/metrics`.
4. Un composant n'a des ports publiés sur la machine que s'il faut y accéder depuis le navigateur ou un outil local.
5. Pas de secret dans une image ni dans un compose : `.env`, ou un fichier de `secrets/` monté en lecture seule.

Logs : `make logs s=<service>`, Grafana (profil `obs`, source Loki) ou l'onglet Observabilité du front (admin).
Erreurs fréquentes : port déjà pris (changer `*_PORT` dans `.env`), mémoire insuffisante (démarrer par couches),
`depends on undefined service` (profil manquant : utiliser les cibles `make`). Voir `docs/FLUX.md`, section 15.

---
Liens : [README racine](../README.md) · [compose/](compose/README.md) · [images/](images/README.md) · [templates/](templates/README.md)
