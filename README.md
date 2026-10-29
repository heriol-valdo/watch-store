# WatchStore

Plateforme data de bout en bout pour un horloger en ligne : projet final du Bloc 1 du
Mastère Spécialisé Data & Generative AI Engineering (sujet « Market »).
Microservices polyglottes dans un monorepo, lancés par **un seul Docker Compose**.

| Brique | Langage | Où |
|---|---|---|
| Commandes (Saga), Stock, Paiement, Dashboard, Auth, Logs | Python (FastAPI) | `services/` |
| Catalogue (GraphQL sur MongoDB) | PHP (Symfony, FrankenPHP) | `services/catalog` |
| Temps réel : KPI, rupture, fraude, panier abandonné, entrepôts | Java (Flink) | `streaming/` |
| Lakehouse raw > staging > curated > consumption | Python (PySpark, Delta) | `lake/` |
| Front à 5 onglets | TypeScript (SolidJS) | `frontend/` |
| Bases et stockage | | PostgreSQL, MongoDB, Redis, MinIO (Silo) |
| Transport | | Kafka, Debezium, Traefik |
| Logs et observabilité | | Fluent Bit, Loki, Prometheus, Grafana, OpenTelemetry, Jaeger |
| Administration | | pgAdmin, Mongo Express, Swagger UI |

## Démarrer

Prérequis : Docker avec **Compose v2.20 ou plus récent**, `make`, `openssl`.
Windows : WSL 2 ou Git Bash. Mémoire : environ 4 Go pour `make up`, 16 Go conseillés pour `make up-all`
(sous Docker Desktop, allouer environ 10 Go à la VM Docker : Settings > Resources > Memory).

```bash
make init       # crée .env avec des secrets aléatoires + clés JWT (une seule fois)
make up         # socle : bases, outils d'admin, gateway, logs, 7 services, front, données de démo
make urls       # adresses utiles
```

Puis, couche par couche :

```bash
make up-stream  # + Kafka, Debezium, Flink : alertes temps réel
make up-obs     # + Prometheus, Grafana, Jaeger
make up-all     # tout, y compris le lake PySpark et son cron
make demo       # trafic simulé par les vraies API (34 vraies montres, 160 clients fictifs réalistes)
```

Dans l'application, l'admin dispose aussi de **Flux & orchestration** (la chaîne en direct), **Outils** (toutes les
consoles en un clic) et **Comptes & accès** (comptes, rôles, permissions). Les alertes critiques sont sonores.

Connexion à l'application (`http://localhost:8080`) : `admin@watchstore.local`, `analyst@watchstore.local`,
`logistics@watchstore.local` ou `catalog_manager@watchstore.local`, mot de passe = `DEMO_PASSWORD` du `.env`.
Les comptes et le catalogue d'exemple sont créés automatiquement au démarrage (conteneurs `seed-auth`, `seed-catalog`).

| Interface | Adresse | Profil |
|---|---|---|
| Application (front + API `/v1`) | http://localhost:8080 | socle |
| Contrats OpenAPI (Swagger) | http://localhost:8083 | socle |
| pgAdmin | http://localhost:5050 | socle |
| Mongo Express | http://localhost:8081 | socle |
| Console MinIO (Silo) | http://localhost:9001 | socle |
| Traefik | http://localhost:8085 | socle |
| Grafana (tableaux « Santé » et « Indicateurs par rôle ») | http://localhost:3000 | obs |
| Prometheus | http://localhost:9090 | obs |
| Jaeger | http://localhost:16686 | obs |
| Flink | http://localhost:8084 | stream |

Tous les ports sont liés à `127.0.0.1` : rien n'est exposé sur le réseau. Ce sont les valeurs par défaut de
`.env.example` : si un port est déjà pris sur votre machine, changez la variable `*_PORT` correspondante dans
`.env` (par exemple `GRAFANA_PORT=3001`), puis relancez ; `make urls` affiche les adresses réelles.

## Comment ça marche

1. Le navigateur charge le front SolidJS et appelle l'API à la même adresse (`:8080`). Traefik envoie chaque
   préfixe `/v1/...` vers son service, limite le débit et fait vérifier le jeton par Auth (ForwardAuth) ;
   le service revérifie le JWT RS256 avec la clé publique et contrôle le rôle (401, 403).
2. `POST /v1/orders` déclenche la **Saga** orchestrée par Orders : prix au Catalogue (GraphQL), commande
   `pending`, réservation du stock, paiement, puis confirmation de la réservation, ou libération si le paiement
   est refusé. Clés d'idempotence, retries et disjoncteurs protègent chaque appel.
3. Chaque écriture métier ajoute un événement dans la table `outbox` de son schéma, dans la même transaction.
   **Debezium** lit le WAL de PostgreSQL (et le change stream MongoDB du catalogue) et publie dans **Kafka**
   (`watchstore.<domaine>.v1`).
4. **Flink** (5 jobs Java) calcule les KPI à la minute et détecte rupture de stock, pic de refus de paiement,
   panier abandonné et saturation d'entrepôt ; il écrit dans le schéma PostgreSQL `analytics` (écriture
   idempotente, checkpoints dans MinIO). Les KPI arrivent avec environ 10 minutes de retard : c'est la
   tolérance accordée aux événements tardifs.
5. Le service **Dashboard** lit `analytics` et pousse les nouvelles alertes au front en Server-Sent Events.
6. En parallèle, **PySpark** recopie les topics en continu dans la zone raw du lake (Delta sur MinIO) ; des
   jobs nocturnes planifiés par Ofelia alimentent staging, curated et consumption.
7. Tous les logs passent par **Fluent Bit** vers Loki ; les événements de sécurité vont aussi dans Kafka puis
   dans le journal d'audit chaîné du service Logs. Prometheus, Jaeger et Grafana complètent l'observabilité.

```mermaid
flowchart LR
  B["Navigateur"] --> T["Traefik :8080<br/>routage + JWT"]
  T --> S["Services /v1<br/>orders, inventory, payments,<br/>catalog, auth, dashboard, logs"]
  S --> DB[("PostgreSQL + outbox<br/>MongoDB")]
  DB -->|"Debezium"| K[["Kafka"]]
  K --> F["Flink"]
  F --> A[("PostgreSQL<br/>analytics")]
  A --> D["Dashboard"]
  D -->|"SSE"| B
  K --> L[("Lake Delta<br/>sur MinIO")]
```

Le détail de chaque étape (fichiers, topics, fenêtres, planning des jobs, limites connues) et le dépannage
sont dans **[docs/FLUX.md](docs/FLUX.md)**.

## Organisation

```
compose.yaml          inclut docker/compose/*.yaml et services/*/compose.yaml (aucun service ici)
.env.example          toutes les variables du projet (versions, ports, secrets à CHANGE_ME)
Makefile              make init · up · up-all · demo · chaos-* · new-service · test
docker/
  compose/            data · gateway · logging · streaming · lake · observability · tools
  images/             une image par langage : python · php · frontend · flink · spark
  templates/          modèles de service pour make new-service
contracts/            OpenAPI · GraphQL · événements · logs · gabarits du catalogue (source de vérité)
services/<nom>/       code + compose.yaml du service
libs/                 bibliothèque commune Python et PHP (transverse, rien de métier)
streaming/  lake/  frontend/
infra/<composant>/    configuration de chaque composant (PostgreSQL, Mongo, Kafka, Traefik, Grafana...)
tools/                générateur de trafic, scripts de panne, sauvegarde
tests/e2e/            parcours complets
docs/                 ADR, schémas, sécurité, logs, lake, streaming
scripts/              init-env.sh · new-service.sh
secrets/              clés générées (ignorées par git)
```

Détails Docker et ajout d'un service : [docker/README.md](docker/README.md).

## Ajouter un service

```bash
make new-service NAME=search LANG=python ROUTE=/v1/search     # dossier, compose, schéma PostgreSQL
docker compose up -d --build search
```

Le nouveau service a automatiquement sa route publique protégée par jeton, la collecte de ses métriques
et de ses logs, et sa documentation dans Swagger dès que son contrat est déposé.

## Démonstrations de soutenance

| Commande | Preuve demandée par le sujet |
|---|---|
| `make demo-rupture` | Alerte de rupture qui apparaît en direct dans la Vue d'ensemble |
| `make demo-refus` | Paiement refusé : la Saga rend le stock |
| `make chaos-stock` | Circuit breaker ouvert, service « dégradé » dans Grafana |
| `make chaos-flink` puis `make check-counts` | Reprise sans perte après panne volontaire |
| `make restore-lake VERSION=n` | Retour à une version précédente du lake |
| `make test-e2e` | 401 sans jeton, 403 avec un mauvais rôle, 201 avec le bon |

Ces cibles demandent que le profil `stream` tourne (`make up-stream`).

## Vérifié et à vérifier

Vérifié hors pile : configuration Docker Compose valide (tous profils), lint Python, tests unitaires,
contrats valides, front compilé contre les contrats.

Vérifié sur la pile démarrée (Docker Desktop, VM de 10 Go) : images construites, socle et profils `stream`,
`obs`, `lake` et `demo` lancés ensemble. Fonctionnent de bout en bout : prise de commande par la gateway,
Saga (paiement accepté et refusé, stock rendu), publication outbox par Debezium (CDC) vers Kafka, jobs Flink
et alertes affichées à l'écran.

À vérifier : les jobs batch du lake lancés par le cron (planning corrigé le 29/10, premier passage nocturne
à observer : `docker compose logs cron`), les tables curated `fact_order_lines`, `fact_shipments`, `dim_date`,
les tâches PostgreSQL planifiées (partitions, purge outbox), `make backup-check`, les alertes
`LogPipelineStalled` et `BatchJobNotSucceeded` (page `/alerts` de Prometheus ; pas d'Alertmanager).

## Règles du monorepo

1. Un service n'importe jamais le code d'un autre : il appelle son API ou lit ses événements.
2. Les contrats d'abord : on modifie `contracts/`, puis le code.
3. Une variable nouvelle va dans `.env.example`, jamais en dur dans un compose ; aucun secret dans le dépôt.
4. Mêmes conventions partout : port 8000, `/healthz`, `/metrics`, logs JSON au format `contracts/logs/`.
5. Chaque service a ses données privées (son schéma PostgreSQL et son rôle `svc_<nom>`).

Voir [CONTRIBUTING.md](CONTRIBUTING.md) pour les branches, les commits et la définition de fini.
