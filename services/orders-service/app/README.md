# services/orders-service/app : code du service Commandes

## 1. Présentation et rôle

Paquet Python `app` du service orders, copié dans l'image (`COPY ${SERVICE_DIR}/app ./app`) et servi par
`uvicorn app.main:app` sur le port 8000. Il contient les routes HTTP, la Saga orchestrée de création de
commande, la réconciliation des commandes `pending` et tout l'accès SQL au schéma `orders` (avec l'outbox).
Il communique avec Auth (jeton technique), Catalog (GraphQL), Inventory et Payments (HTTP), et PostgreSQL.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  TR["Traefik / catalog"] -->|HTTP| MAIN["main.py<br/>routes + lifespan"]
  MAIN --> CFG["config.py<br/>Settings"]
  MAIN --> CM["contract_models.py<br/>(généré)"]
  MAIN --> SAGA["saga.py<br/>OrderSaga"]
  MAIN --> REPO["repository.py"]
  SAGA --> REPO
  SAGA -->|"ResilientClient HTTP"| EXT["catalog GraphQL<br/>inventory<br/>payments"]
  MAIN -->|"ServiceTokenProvider"| AUTH["auth"]
  REPO -->|"SQL asyncpg"| PG[("PostgreSQL<br/>schéma orders + outbox")]
  LIB["libs/python/watchstore_common"] -.-> MAIN & SAGA & REPO
```

Dépendances entrantes : requêtes HTTP (Traefik, appel direct de `svc-catalog`), tests de `../tests/`.
Dépendances sortantes : `watchstore_common` (app_factory, security, resilience, service_token, events,
periodic, logs, errors), PostgreSQL (SQL), catalog / inventory / payments / auth (HTTP).

## 3. Structure détaillée

```
app/
├── __init__.py          paquet (docstring seule)
├── config.py            Settings
├── contract_models.py   GÉNÉRÉ, ne pas modifier
├── main.py              POINT D'ENTRÉE FastAPI
├── repository.py        SQL + outbox
└── saga.py              Saga + réconciliation
```

| Fichier | Rôle |
|---|---|
| `__init__.py` | Marque le paquet ; aucune logique. |
| `config.py` | `Settings(BaseServiceSettings)` : URL des services, compte `svc-orders`, réglages de résilience (ADR-012) et de réconciliation, lus dans l'environnement. |
| `contract_models.py` | **Généré** par `datamodel-codegen` depuis `contracts/openapi/orders.v1.yaml` ; comparé par la CI. Utilisés ici : `CreateOrderRequest`, `StatusChangeRequest`. |
| `main.py` | **Point d'entrée** : `create_app`, `lifespan` (pool asyncpg 2 à 10, trois `ResilientClient`, `OrderSaga`, tâche `orders_reconcile`), routes `/v1/orders` (liste filtrable par `customer_id`, paginée par curseur : `encode_cursor` / `decode_cursor`), `/v1/customers` (`POST` création, `GET ?email=` recherche, `find_customer`), `/v1/order-lines/exists`, `PATCH .../status`. |
| `saga.py` | `OrderSaga.run` (étapes 1 à 5), `reconcile_pending` / `reconcile`, helpers `_reserve`, `_priced_lines`, `_compensate`, `_finish`, `_replay`, `_result` ; `SagaResult` ; `_unexpected` (4xx imprévu → 502), `_expect`, `json_loads`. |
| `repository.py` | `create_pending_order`, `transition`, `save_response`, `attach_ids`, `change_status`, `load_order`, `find_by_idempotency_key`, `order_lines`, `stale_pending_orders`, `check_transition` + `MANUAL_TRANSITIONS`, `IdempotencyConflict`. |

## 4. Fonctionnement technique et fonctionnel

- **main.py** reçoit et valide (modèles du contrat), contrôle les rôles (`require_role`, scope pour les
  comptes techniques), délègue la création de commande à `app.state.saga.run` et rend la réponse figée
  (`JSONResponse` avec le code d'origine, en-tête `Idempotent-Replayed` sur un rejeu).
- **saga.py** enchaîne : prix (GraphQL `productsByIds`) → commande `pending` → réservation
  (`resa-<order_id>`) → paiement (`pay-<order_id>`, avec `customer_id` et le bloc `payment` sans ses champs vides :
  empreinte de carte et payment method Stripe éventuels, venus de la boutique) → confirmation (`paid`, 201) ou libération
  (`payment_failed`, 402). Échec de confirmation après paiement : réponse 202, la réconciliation finalise.
  La réconciliation est protégée par le verrou consultatif `RECONCILE_LOCK = 0x57410001`.
- **repository.py** garantit l'atomicité : chaque changement d'état écrit statut + historique + outbox (+
  réponse figée) dans **une** transaction ; `transition(only_from=("pending",))` empêche une double
  finalisation ; `change_status` applique la machine à états manuelle et ajoute `shipment_created`
  (topic `watchstore.shipments.v1`) à l'expédition.

Détail complet (diagramme de séquence, idempotence, retries, disjoncteurs, outbox) : [../README.md](../README.md), section 4.

## 5. Flux de données et interactions

```mermaid
sequenceDiagram
  participant M as main.create_order
  participant S as saga.OrderSaga
  participant R as repository
  participant X as catalog / inventory / payments
  M->>S: run(idem_key, CreateOrderRequest)
  S->>R: find_by_idempotency_key (rejeu ?)
  S->>X: productsByIds
  S->>R: create_pending_order (outbox order_created)
  S->>X: reservations, payments, confirm | release
  S->>R: transition (statut + outbox + save_response)
  S-->>M: SagaResult(code, corps, replayed)
```

Les données entrent en JSON, sont enrichies par le Catalogue (nom, prix), persistées dans `orders.*`, et
ressortent en JSON (réponse) et en événements `orders.outbox` publiés par Debezium.

## 6. Démarrage et exécution

Ce dossier n'est pas lancé seul : `make up` (ou `make restart s=orders`) construit l'image et démarre
`uvicorn app.main:app`. En local, hors Docker (base et services joignables requis) :
`cd services/orders-service && DATABASE_URL=... JWT_PUBLIC_KEY_PATH=... uvicorn app.main:app --port 8000`.
Variables : voir le tableau de [../README.md](../README.md), section 6 (`DATABASE_URL`,
`JWT_PUBLIC_KEY_PATH`, `*_URL`, `SVC_*`, `RECONCILE_*`).

## 7. Exemples pratiques

| Pour... | Ouvrir |
|---|---|
| changer le code HTTP renvoyé à un refus de paiement | `saga.py`, branche `p.status_code == 402` |
| changer ce qui est transmis à Payments (client, carte) | `saga.py`, étape 4 (`json=` de `POST /v1/payments`) |
| changer la recherche de client de la boutique | `main.py`, `find_customer` |
| ajouter une colonne à la réponse `Order` | contrat, puis `repository.load_order` |
| changer une règle de transition manuelle | `repository.MANUAL_TRANSITIONS` |
| changer la fréquence de réconciliation | variable `ORDERS_RECONCILE_INTERVAL_S` (`config.reconcile_interval_s`) |
| modifier la requête GraphQL envoyée au Catalogue | `saga.PRODUCTS_QUERY` |

```bash
cd services/orders-service && JWT_PUBLIC_KEY_PATH=/dev/null pytest -q tests/test_saga.py -k reconcile
```

## 8. Guide de navigation et de maintenance

- Nouvelle route : contrat → régénérer `contract_models.py` → `main.py` → SQL dans `repository.py`.
- Toute écriture métier passe par `repository.py` et écrit son outbox dans la même transaction.
- Nouvel appel distant : passer par un `ResilientClient` (créé dans `lifespan`) avec `idempotent=True`
  seulement si une clé d'idempotence le rend sûr.
- Logs : `make logs s=orders` ; Loki `{service="orders"} | json | logger="orders.saga"`.
- Pièges : ne pas éditer `contract_models.py` (le régénérer depuis le contrat).
- Un 4xx autre que 409 (Inventory) ou 402 (Payments) pendant `run` est traité par `_unexpected` : commande
  `cancelled` (`inventory_unexpected_response`) ou réservation libérée puis `payment_failed`
  (`payment_unexpected_response`), réponse 502 `UNEXPECTED_RESPONSE` figée pour les rejeux.

---

Liens : [README parent (services/orders-service)](../README.md) · [tests](../tests/README.md)
