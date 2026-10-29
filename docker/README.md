# Docker : comment la pile est organisée

## Principe

`compose.yaml` (racine) ne déclare aucun service : il **inclut** des fichiers plus petits.
Chaque microservice possède son propre `compose.yaml`, rangé dans son dossier.
Toutes les variables viennent d'un seul fichier : `.env` (créé par `make init` depuis `.env.example`).

```
compose.yaml                      inclusions uniquement
.env.example                      toutes les variables, par section (versionné, sans secret)
docker/
├── compose/                      composants partagés, un fichier par domaine
│   ├── data.yaml                 PostgreSQL, MongoDB, Redis, MinIO (Silo), pgAdmin, Mongo Express (toujours)
│   ├── gateway.yaml              Traefik, Swagger UI                         (toujours)
│   ├── logging.yaml              Fluent Bit, Loki                            (toujours)
│   ├── streaming.yaml            Kafka, Debezium, Flink                      (profil stream)
│   ├── lake.yaml                 PySpark, cron                               (profil lake)
│   ├── observability.yaml        Prometheus, Grafana, OpenTelemetry, Jaeger  (profil obs)
│   └── tools.yaml                données de démo (toujours), générateur de trafic (profil demo)
├── images/                       une image par LANGAGE (python, php, frontend, flink, spark)
└── templates/                    modèles utilisés par `make new-service`
services/<nom>/compose.yaml       un fichier par microservice
frontend/compose.yaml
infra/<composant>/                configuration de chaque composant (montée en lecture seule)
scripts/                          init-env.sh, new-service.sh
secrets/                          clés JWT et secrets générés (ignorés par git)
```

## Démarrer

| Commande | Ce qui démarre |
|---|---|
| `make init` | Rien : crée `.env` avec des secrets aléatoires et les clés JWT (une seule fois) |
| `make config` | Rien : valide toute la configuration |
| `make up` | Socle : bases, outils d'admin, gateway, logs, 7 services, front, données de démo |
| `make up-stream` | Socle + Kafka, Debezium, Flink |
| `make up-lake` | Socle + streaming + lake et cron |
| `make up-obs` | Socle + Prometheus, Grafana, traces |
| `make up-all` | Tout |
| `make down` / `make reset` | Arrête / arrête et efface les données |

Les 7 services contiennent leur vrai code. Un service créé par `make new-service` démarre avec un code
de départ qui répond déjà sur `/healthz` et `/metrics` et écrit ses logs au format commun.

## Ajouter un service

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
| Topic Kafka | une ligne dans `infra/kafka/topics.txt` |

## Choix d'images à connaître

| Composant | Image | Pourquoi |
|---|---|---|
| Stockage objet | `pgsty/silo` et `pgsty/mc` | `minio/minio` n'est plus publié sur Docker Hub ; Silo est un fork compatible (mêmes variables, ports et API S3) |
| Spark | `spark:3.5.2-python3` (officielle) | les images Bitnami gratuites ne sont plus publiées |
| PostgreSQL | `postgres:16-alpine` | légère ; `wal_level=logical` pour Debezium |

Toutes les versions sont dans `.env.example`, section « Versions des images ».

## Règles

1. Une variable nouvelle va dans `.env.example` (avec `CHANGE_ME` si c'est un secret), jamais en dur dans un compose.
2. Les versions d'images sont épinglées dans `.env.example`, section « Versions ».
3. Tous les services écoutent sur le port 8000 et exposent `/healthz` et `/metrics`.
4. Un composant n'a des ports publiés sur la machine que s'il faut y accéder depuis le navigateur ou un outil local.
5. Pas de secret dans une image ni dans un compose : `.env`, ou un fichier de `secrets/` monté en lecture seule.

## Environnement

Docker avec Compose v2.20 ou plus récent (pour `include`) ; `make` et `openssl`.
Sous Windows : WSL 2 ou Git Bash. Compter 16 Go de RAM pour `make up-all` ; `make up` seul est bien plus léger.
