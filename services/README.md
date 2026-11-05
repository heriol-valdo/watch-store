# services : les 8 microservices de WatchStore

## 1. Présentation et rôle

Ce dossier contient un sous-dossier par microservice. Chaque service possède son code, son `compose.yaml` (inclus par
`compose.yaml` à la racine), ses dépendances et ses tests, ainsi que ses **données privées** (un schéma PostgreSQL et un
rôle `svc_<nom>`, ou une base MongoDB). Règle du monorepo : un service n'importe jamais le code d'un autre ; il appelle
son API ou lit ses événements. Le code transverse (JWT, logs, résilience, outbox) est dans [`libs/`](../libs/README.md).

| Service | Langage | Routes Traefik (port interne 8000) | Données | Topics Kafka produits (via Debezium) | Rôle |
|---|---|---|---|---|---|
| [orders](orders/README.md) | Python / FastAPI | `/v1/orders`, `/v1/order-lines`, `/v1/customers` | PostgreSQL schéma `orders` (+ `outbox`) | `watchstore.orders.v1`, `watchstore.shipments.v1` | Commandes, clients, orchestration de la Saga |
| [inventory](inventory/README.md) | Python / FastAPI | `/v1/inventory`, `/v1/warehouses`, `/v1/reservations` | PostgreSQL schéma `inventory` (+ `outbox`) | `watchstore.inventory.v1` | Entrepôts, stock, réservations tout ou rien |
| [payments](payments/README.md) | Python / FastAPI | `/v1/payments` | PostgreSQL schéma `payments` (+ `outbox`) | `watchstore.payments.v1` | Paiement simulé ou Stripe (mode test) |
| [catalog](catalog/README.md) | PHP / Symfony (FrankenPHP) | `/v1/catalog` (GraphQL `POST /v1/catalog/graphql`) | MongoDB `catalog.products`, images MinIO, Redis | `watchstore.catalog.v1` (change stream MongoDB) | Catalogue des montres |
| [auth](auth/README.md) | Python / FastAPI | `/v1/auth` (sans jeton, rate-limit), `/v1/admin` | PostgreSQL schéma `auth`, Redis | aucun (audit via les logs) | Connexion, JWT RS256, comptes techniques, ForwardAuth |
| [dashboard](dashboard/README.md) | Python / FastAPI | `/v1/dashboard`, `/v1/logistics`, `/v1/platform` (+ `/v1/fraud`, interne, sans route Traefik) | PostgreSQL schéma `analytics` (lecture ; écrit par Flink) | aucun | KPI, alertes SSE, santé, écran Flux, état de fraude d'un client |
| [logs](logs/README.md) | Python / FastAPI | `/v1/logs`, `/v1/audit` | Loki, PostgreSQL schéma `audit` (SELECT, INSERT) | aucun ; **consomme** `watchstore.audit.v1` | Recherche de logs, journal d'audit chaîné |
| [shop](shop/README.md) | Python / FastAPI | **aucune** : `/api/...` relayé par le Nginx de [`storefront`](../storefront/README.md) (`:8090`) | PostgreSQL schéma `shop` (`accounts`, `sessions`) | aucun | API de la boutique en ligne : catalogue, comptes clients, commande, anti-fraude |

Toutes les routes sauf `/v1/auth` passent par le middleware `api-chain` (limitation de débit puis ForwardAuth vers Auth).
Le service shop est à part : il n'est pas derrière Traefik, ses clients sont des visiteurs (cookie de session, pas de
JWT) et il appelle les autres services avec le compte technique `svc-web` (scopes `orders:create`, `fraud:read`).
Le schéma PostgreSQL `logs` est créé par l'initialisation générique (`PG_SERVICE_SCHEMAS`) mais le code n'utilise que `audit`.

## 2. Positionnement dans l'architecture

### Appels synchrones (HTTP)

```mermaid
flowchart LR
  B["Navigateur / console"] --> T["Traefik :8080"]
  GEN["Générateur de trafic<br/>(svc-web)"] --> T
  CL["Navigateur / boutique"] -->|"/api via Nginx storefront :8090"| SHOP["shop"]
  SHOP -->|"POST /v1/auth/token (svc-web)"| AUTH
  SHOP -->|"GraphQL products, productsByIds"| CAT
  SHOP -->|"GET /v1/inventory/{id}"| INV
  SHOP -->|"/v1/customers, /v1/orders"| ORD
  SHOP -->|"GET /v1/fraud/customers/{id}"| DASH
  T -.->|"ForwardAuth /v1/auth/verify"| AUTH["auth"]
  T --> ORD["orders"]
  T --> INV["inventory"]
  T --> PAY["payments"]
  T --> CAT["catalog"]
  T --> DASH["dashboard"]
  T --> LOGS["logs"]
  T --> AUTH
  ORD -->|"GraphQL productsByIds"| CAT
  ORD -->|"POST /v1/reservations, release, confirm"| INV
  ORD -->|"POST /v1/payments"| PAY
  CAT -->|"GET / PUT /v1/inventory/{id}"| INV
  CAT -->|"GET /v1/order-lines/exists"| ORD
  ORD -->|"POST /v1/auth/token (svc-orders)"| AUTH
  CAT -->|"POST /v1/auth/token (svc-catalog)"| AUTH
  DASH -->|"API REST"| OBS["Prometheus, Kafka Connect, Flink"]
  LOGS -->|"LogQL"| LOKI[("Loki")]
```

Les appels internes vont directement à `http://<service>:8000` (variables `*_URL` de `.env.example`), sans Traefik,
avec le jeton d'un compte technique. Côté Python : `watchstore_common.resilience` (retry, disjoncteur, bulkhead) ;
côté PHP : `WatchStore\Common\ResilientClient` (disjoncteur Ganesha sur Redis).

### Flux d'événements (asynchrones)

```mermaid
flowchart LR
  ORD["orders"] -->|"outbox (même transaction)"| PG[("PostgreSQL")]
  INV["inventory"] -->|"outbox"| PG
  PAY["payments"] -->|"outbox"| PG
  CAT["catalog"] --> MG[("MongoDB")]
  PG -->|"WAL logique"| DBZ["Debezium"]
  MG -->|"change stream"| DBZ
  DBZ --> K[["Kafka<br/>orders, shipments, inventory,<br/>payments, catalog .v1"]]
  K --> FL["Flink<br/>(dont FraudDetectionJob)"] -->|"JDBC"| AN[("analytics")] --> DASH["dashboard"]
  DASH -->|"état de fraude"| SHOP["shop"]
  K --> LAKE["lake raw (PySpark)"]
  ALL["tous les services<br/>(logs category=audit)"] --> FB["Fluent Bit"] -->|"watchstore.audit.v1"| K2[["Kafka"]] --> LOGS["logs"]
```

| Protocole | Utilisé par |
|---|---|
| HTTP REST + JWT | tous les services Python, console, générateur ; shop (comme appelant, jeton `svc-web`) |
| HTTP REST + cookie de session | shop (appelé par la boutique `storefront`) |
| GraphQL | catalog (appelé par la console, par orders et par shop) |
| SQL (asyncpg) | orders, inventory, payments, auth, dashboard, logs, shop |
| HTTPS vers Stripe | payments (mode test, si `STRIPE_SECRET_KEY` est défini) |
| MongoDB, Redis, S3 (MinIO) | catalog ; Redis aussi pour auth |
| Kafka | logs (consommateur) ; les autres publient indirectement par l'outbox et Debezium |
| SSE | dashboard (`/v1/dashboard/alerts/stream`) |

## 3. Structure détaillée

```
services/
├── README.md          ce fichier
├── auth/              Python : identité, JWT, comptes techniques
├── catalog/           PHP : catalogue GraphQL sur MongoDB
├── dashboard/         Python : lecture d'analytics, SSE, santé
├── inventory/         Python : stock et réservations
├── logs/              Python : recherche Loki, audit chaîné
├── orders/            Python : commandes et Saga
├── payments/          Python : paiement simulé ou Stripe (mode test)
└── shop/              Python : API de la boutique en ligne (storefront)
```

Structure commune d'un service Python :

| Fichier / dossier | Rôle |
|---|---|
| `compose.yaml` | **Démarrage** : image du langage (`docker/images/python`), variables, labels Traefik et Prometheus, pilote de logs `fluentd` |
| `requirements.txt` | Dépendances installées dans l'image (après `libs/python`) |
| `pyproject.toml` | Développement local et configuration pytest |
| `app/main.py` | **Point d'entrée** (`uvicorn app.main:app`) |
| `app/contract_models.py` | **Généré** depuis `contracts/openapi/<nom>.v1.yaml` (absent pour dashboard et shop) ; vérifié par la CI |
| `tests/` | Tests unitaires (absents pour shop, qui n'a pas non plus de `pyproject.toml`) |

Le service PHP `catalog` suit la structure Symfony (`src/`, `config/`, `public/`, `composer.json`) : voir son README.

## 4. Fonctionnement technique et fonctionnel

- **Saga orchestrée** par orders : prix (catalog) > commande `pending` > réservation (inventory) > paiement (payments) >
  confirmation ou libération de la réservation. Idempotence à trois niveaux (`idempotency_keys`, `resa-<id>`, `pay-<id>`).
- **Outbox** : orders, inventory et payments écrivent l'événement dans leur table `outbox` dans la même transaction
  (`watchstore_common.events.write_outbox`) ; Debezium publie dans `watchstore.<aggregate_type>.v1`.
- **Sécurité** : Traefik délègue la vérification du jeton à Auth ; chaque service revérifie le JWT RS256 avec la clé
  publique puis contrôle le rôle (`require_role`, directive GraphQL `@auth`).
- **Conventions** : port 8000, `/healthz`, `/metrics`, logs JSON au format `contracts/logs/`, erreurs `{code, message, trace_id}`.
- **Boutique** (shop) : façade des visiteurs ; le client Orders est retrouvé ou créé par e-mail, l'état de fraude est lu
  au Dashboard avant la Saga (403 si le client est bloqué), la clé d'idempotence `web-<checkout_id>` vient du navigateur.
- **Paiement** : simulation (refus au-delà de `PAYMENT_LIMIT_CENTS` ou carte finissant par 0000) ou Stripe en mode
  test ; l'événement de paiement porte `customer_id` et l'empreinte de la carte, lus par `FraudDetectionJob`.

Détail complet : [docs/FLUX.md](../docs/FLUX.md) (sections 4 à 13).

## 5. Flux de données et interactions

```mermaid
sequenceDiagram
  participant B as Boutique (storefront)
  participant S as shop
  participant D as dashboard
  participant C as Client (shop, console, générateur)
  participant O as orders
  participant CA as catalog
  participant I as inventory
  participant P as payments
  B->>S: POST /api/checkout (checkout_id)
  S->>O: GET/POST /v1/customers (par e-mail)
  S->>D: GET /v1/fraud/customers/{id} (403 si bloqué)
  C->>O: POST /v1/orders + Idempotency-Key
  O->>CA: productsByIds (GraphQL)
  O->>O: commande pending + outbox order_created
  O->>I: POST /v1/reservations
  O->>P: POST /v1/payments
  alt capturé
    O->>I: confirm
    O-->>C: 201 (paid)
  else refusé
    O->>I: release
    O-->>C: 402 (payment_failed)
  end
```

## 6. Démarrage et exécution

```bash
make init && make up                 # les 8 services + socle (dont la boutique storefront sur :8090)
make up-stream                       # + Kafka, Debezium, Flink : événements, KPI, alertes, audit
docker compose up -d --build <svc>   # reconstruire un service (ou make restart s=<svc>)
make test                            # tests unitaires auth, orders, payments, logs + contrats
make test-e2e                        # parcours complets sur la pile lancée
```

| Variable (`.env.example`) | Rôle | Défaut |
|---|---|---|
| `PG_SERVICE_SCHEMAS` | Schémas et rôles créés à l'initialisation | `"orders inventory payments auth analytics logs shop"` |
| `<NOM>_DB_PWD` | Mot de passe du rôle `svc_<nom>` | `CHANGE_ME` |
| `AUTH_URL`, `ORDERS_URL`, `INVENTORY_URL`, `PAYMENTS_URL`, `CATALOG_URL`, `DASHBOARD_URL`, `LOGS_URL` | Adresses internes | `http://<service>:8000` |
| `SVC_ORDERS_API_KEY`, `SVC_CATALOG_API_KEY`, `SVC_WEB_API_KEY` | Clés des comptes techniques (`SVC_WEB_API_KEY` : shop et générateur) | `CHANGE_ME` |
| `STRIPE_SECRET_KEY` (payments), `STRIPE_PUBLISHABLE_KEY` (shop) | Clés Stripe de test ; vides = paiement simulé | vides |
| `KAFKA_BOOTSTRAP`, `OTLP_ENDPOINT` | Broker, collecteur de traces | `kafka:9092`, `otel-collector:4317` |
| `LOG_LEVEL`, `TZ`, `PYTHON_VERSION` | Communs | `INFO`, `Europe/Paris`, `3.12` |

## 7. Exemples pratiques

```bash
make urls                                            # adresses
docker compose ps orders inventory payments catalog auth dashboard logs shop
curl -s localhost:8080/v1/orders                     # 401 : jeton absent (ForwardAuth)
curl -s localhost:8090/api/config                    # shop, via le Nginx de la boutique (sans jeton)
make new-service NAME=search LANG=python ROUTE=/v1/search   # nouveau service depuis docker/templates
```

| Pour… | Ouvrir |
|---|---|
| Comprendre la Saga | `orders/app/saga.py` |
| Changer une règle de paiement | `payments/app/main.py` |
| Changer la réservation de stock | `inventory/app/main.py` |
| Changer le schéma GraphQL | `contracts/graphql/catalog.v1.graphql`, puis `catalog/src/` |
| Changer le contenu du jeton | `auth/app/tokens.py` |
| Changer le parcours d'achat de la boutique | `shop/app/main.py` (et `storefront/src/pages/Checkout.tsx`) |
| Changer les droits du compte `svc-web` | `auth/app/seed.py` (`SERVICE_CLIENTS`) |

## 8. Guide de navigation et de maintenance

- **Ajouter un service** : `make new-service` (modèles `docker/templates/<langage>`), puis contrat
  `contracts/openapi/<nom>.v1.yaml`, droits dans `docs/security/rbac_matrix.md`.
- **Ajouter une route** : contrat d'abord, puis code ; régénérer `app/contract_models.py` avec la commande de la CI.
- **Ajouter un événement** : `write_outbox(...)` dans la transaction métier ; nouveau topic = une ligne dans
  `infra/kafka/topics.txt` (création automatique désactivée).
- **Logs** : `make logs s=<svc>`, Grafana/Loki `{service="<svc>"}`, ou `GET /v1/logs/search?service=<svc>` (admin).
- **Pièges** : un service démarré sans `make init` n'a pas de clé publique ; sans le profil `stream`, aucun événement
  ne quitte les tables `outbox` et le journal d'audit reste vide (et la boutique ne bloque aucun client : pas
  d'alerte de fraude) ; `SHOP_DB_PWD` n'est pas transmis au conteneur `postgres` (`docker/compose/data.yaml`) : sur une base neuve,
  `infra/postgres/init/00_roles_and_schemas.sh` s'arrête en erreur (« Mot de passe SHOP_DB_PWD absent du .env »).

---
Liens : [README parent](../README.md) · [auth](auth/README.md) · [catalog](catalog/README.md) · [dashboard](dashboard/README.md) ·
[inventory](inventory/README.md) · [logs](logs/README.md) · [orders](orders/README.md) · [payments](payments/README.md) · [shop](shop/README.md)
