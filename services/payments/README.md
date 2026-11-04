# Service payments (Python / FastAPI)

Paiement simulé : refus au-dessus de PAYMENT_LIMIT_CENTS ou avec une carte finissant par 0000.

| | |
|---|---|
| Contrat | `contracts/openapi/payments.v1.yaml` |
| Données | PostgreSQL, schéma `payments` (rôle dédié `svc_payments`, DDL `infra/postgres/sql/03_payments.sql`) |
| Modèles | `app/contract_models.py`, généré depuis le contrat (ne pas modifier, la CI le compare) |
| Transverse | `libs/python/watchstore_common` (sécurité, logs, télémétrie, résilience, outbox) |
| Image | `docker/images/python/Dockerfile`, `watchstore/payments:dev` |

```bash
pip install -e ../../libs/python/watchstore_common pytest pytest-asyncio
JWT_PUBLIC_KEY_PATH=/dev/null pytest -q
```

---

## 1. Présentation et rôle

Payments est le service **Paiement**, volontairement **simulé** (aucun prestataire réel). Il :

- encaisse une commande (`POST /v1/payments`) appelé par la Saga d'Orders, de façon **idempotente** (une
  `Idempotency-Key` = un seul paiement) ;
- décide accepté / refusé par une règle déterministe (`decide`) : carte de test `0000` →
  `CARD_DECLINED_TEST`, montant > `PAYMENT_LIMIT_CENTS` → `AMOUNT_OVER_LIMIT`, sinon `captured` ;
- expose la lecture d'un paiement et des paiements d'une commande (utilisés par la réconciliation d'Orders) ;
- écrit `payment_captured` ou `payment_refused` dans `payments.outbox`, publiés dans
  `watchstore.payments.v1` : c'est la source des KPI temps réel (chiffre d'affaires, commandes payées, refus).

Les refus provoquent côté Orders la **compensation** de la Saga (libération du stock).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  O["orders (svc-orders)<br/>Saga + réconciliation"] -->|"POST /v1/payments<br/>GET /v1/payments?order_id= (direct :8000)"| P["payments<br/>(FastAPI)"]
  ADM["admin"] -->|"via Traefik :8080<br/>/v1/payments"| P
  P -->|"SQL asyncpg"| PG[("PostgreSQL<br/>schéma payments + outbox")]
  PG -->|"WAL, Debezium"| K[["Kafka<br/>watchstore.payments.v1"]]
  K --> F["Flink : KpiRealtimeJob,<br/>PaymentFailureSpikeJob, OrderPeakJob"]
  K --> L["Lake PySpark"]
  P -.->|"logs, /metrics, OTLP"| OBS["Fluent Bit, Prometheus, OTel"]
```

| Sens | Qui / quoi | Protocole | Détail |
|---|---|---|---|
| Entrant | orders (`svc-orders`, scope `payments:charge`) | HTTP direct `http://payments:8000` | encaissement, lecture |
| Entrant | `admin` | HTTP via Traefik (`PathPrefix(/v1/payments)`, `api-chain`) | lecture et encaissement manuel |
| Sortant | PostgreSQL | SQL (pool 1 à 5) | schéma `payments` |
| Sortant (indirect) | Kafka | CDC Debezium | `watchstore.payments.v1`, clé = `order_id` |

Payments n'appelle aucun autre service.

## 3. Structure détaillée

```
services/payments/
├── README.md
├── compose.yaml          conteneur payments
├── pyproject.toml        métadonnées Python, extras dev, réglages pytest
├── requirements.txt      dépendances d'exécution (uvicorn)
├── app/
│   ├── __init__.py
│   ├── contract_models.py  GÉNÉRÉ depuis contracts/openapi/payments.v1.yaml
│   └── main.py             POINT D'ENTRÉE : règle de décision et routes
└── tests/
    ├── test_read_api.py    routes de lecture et contrôle d'accès
    └── test_rules.py       règle decide()
```

| Fichier / dossier | Rôle |
|---|---|
| `compose.yaml` | **Démarrage** : image `watchstore/payments:dev`, variables (dont `PAYMENT_LIMIT_CENTS`), clé publique JWT, labels Traefik et Prometheus, logs Fluent Bit. |
| `pyproject.toml`, `requirements.txt` | **Config** Python (voir orders, même modèle). |
| `app/main.py` | **Point d'entrée** : `Settings`, `decide`, `charge`, `payments_of_order`, `get_payment`. Voir [app/README.md](app/README.md). |
| `app/contract_models.py` | **Généré** : `Payment`, `Method`, `Status`, `Error` (non importés par `main.py`). |
| `tests/` | Voir [tests/README.md](tests/README.md). |

## 4. Fonctionnement technique et fonctionnel

| Route | Rôles (scope) | Comportement |
|---|---|---|
| `POST /v1/payments` | `admin`, `service_account` (`payments:charge`) | En-tête `Idempotency-Key` obligatoire ; corps `{order_id, amount_cents, method, card_last4?}`. Nouveau : **201** `captured` ou **402** `refused` + `refusal_reason`. Clé déjà vue : paiement existant, **200** (capturé) ou **402** (refusé). |
| `GET /v1/payments?order_id=` | idem | `{"items": [...]}` triés par `created_at` (réconciliation d'Orders). |
| `GET /v1/payments/{payment_id}` | idem | Paiement ; 404 `NOT_FOUND` ; 422 si l'identifiant n'est pas un UUID. |

La lecture exige le même scope que l'encaissement : `svc-orders` n'a que `payments:charge`
(`docs/security/rbac_matrix.md`).

Règles :

- **Décision** (`decide`, fonction pure) : la carte `0000` est testée **avant** le montant ; seuil
  `PAYMENT_LIMIT_CENTS` = 500 000 centimes (5 000 €) par défaut (`.env.example`).
- **Idempotence** : `payments.idem_key` UNIQUE ; Orders envoie `pay-<order_id>` : jamais deux
  encaissements pour une commande, même avec les retries du client résilient.
- **Confidentialité** : `PAYMENT_COLS` exclut `idem_key` et `card_last4` de toutes les réponses ; seuls
  les 4 derniers chiffres sont stockés (`card_last4 char(4)`), jamais le numéro complet.
- **Atomicité** : insertion du paiement et de l'événement outbox dans la même transaction.

Données (schéma `payments`) : `payments` (`status` enum `authorized`, `captured`, `refused`, `refunded` ;
seuls `captured` et `refused` sont produits ; `method` ∈ `card`, `paypal`, `transfer` ; contrainte
`refused ⇒ refusal_reason non nul`), `outbox` (`aggregate_id` = `order_id`).

Événements (`watchstore.payments.v1`) : `payment_captured`, `payment_refused`, payload
`{order_id, amount_cents, reason}` (`reason` nul si capturé).

## 5. Flux de données et interactions

```mermaid
sequenceDiagram
  participant O as Orders (Saga)
  participant P as Payments
  participant DB as PostgreSQL payments
  participant K as Kafka / Flink
  O->>P: POST /v1/payments (Idempotency-Key pay-ORDER_ID)
  P->>DB: SELECT ... WHERE idem_key
  alt déjà vu
    P-->>O: 200 (captured) ou 402 (refused), même paiement
  else nouveau
    P->>P: decide(amount_cents, card_last4)
    P->>DB: TX : INSERT payments + outbox payment_captured | payment_refused
    P-->>O: 201 captured | 402 refused + refusal_reason
  end
  O->>O: confirm (201) ou release + payment_failed (402)
  DB-->>K: Debezium -> watchstore.payments.v1 -> KPI 1 min, pic de refus, pic de commandes
```

## 6. Démarrage et exécution

Prérequis : `make init`, PostgreSQL initialisé (`svc_payments`, `03_payments.sql`). Aucun autre service requis.

```bash
make up
make restart s=payments
make logs s=payments
cd services/payments && JWT_PUBLIC_KEY_PATH=/dev/null pytest -q
make test                       # depuis la racine (payments inclus)
```

| Variable (conteneur) | Rôle | Défaut / source |
|---|---|---|
| `SERVICE_NAME` | nom dans logs et traces | `payments` |
| `LOG_LEVEL`, `TZ` | niveau de log, fuseau | `INFO`, `Europe/Paris` |
| `DATABASE_URL` | connexion PostgreSQL | `postgresql://svc_payments:${PAYMENTS_DB_PWD}@postgres:5432/${POSTGRES_DB}` |
| `JWT_PUBLIC_KEY_PATH` | clé publique RS256 | `/run/secrets/jwt_public.pem` |
| `OTLP_ENDPOINT` | traces | `otel-collector:4317` |
| `AUTH_URL` | posée par le compose (non utilisée par le code) | `http://auth:8000` |
| `PAYMENT_LIMIT_CENTS` | seuil de refus `AMOUNT_OVER_LIMIT` | `500000` (`.env.example` ; défaut du code identique) |

## 7. Exemples pratiques

```bash
# Jeton admin (mot de passe = DEMO_PASSWORD du .env)
TOKEN=$(curl -s -X POST http://localhost:8080/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"admin@watchstore.local","password":"<DEMO_PASSWORD>"}' \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')

curl -s "http://localhost:8080/v1/payments?order_id=<order_id>" -H "Authorization: Bearer $TOKEN"
# {"items":[{"payment_id":"...","order_id":"...","amount_cents":129000,"currency":"EUR","method":"card",
#            "status":"captured","refusal_reason":null,"created_at":"..."}]}
```

| Entrée | Résultat |
|---|---|
| `card_last4: "0000"`, 1 290 € | 402, `CARD_DECLINED_TEST` (`make demo-refus`) |
| `card_last4: "4242"`, 6 000 € | 402, `AMOUNT_OVER_LIMIT` |
| `card_last4: "4242"`, 249 € | 201, `captured` |
| même `Idempotency-Key` rejouée | même paiement, 200 ou 402 |

```sql
SELECT status, refusal_reason, count(*) FROM payments.payments GROUP BY 1, 2;
SELECT event_type, payload->'payload' FROM payments.outbox ORDER BY created_at DESC LIMIT 5;
```

| Pour... | Ouvrir |
|---|---|
| changer la règle de refus | `app/main.py`, `decide` (+ `tests/test_rules.py`) |
| changer le seuil | `PAYMENT_LIMIT_CENTS` dans `.env` puis `make restart s=payments` |
| ajouter une colonne exposée | `PAYMENT_COLS` + contrat |

## 8. Guide de navigation et de maintenance

- Nouvelle route : contrat `contracts/openapi/payments.v1.yaml` → modèles régénérés → `app/main.py`.
- Ne jamais exposer `card_last4` ni `idem_key` (les tests de `test_read_api.py` le vérifient).
- Un remboursement (`refunded`) n'est pas implémenté : les annulations après paiement sont signalées
  `refund_required` par Orders et traitées à la main.
- Logs : `make logs s=payments` ; Loki `{service="payments"}` ; métriques `http_requests_total{status="402"}`.
- Pièges : deux requêtes simultanées avec la même clé → la seconde viole l'unicité de `idem_key` (500,
  non interceptée) ; le retry d'Orders retrouve ensuite le paiement existant. Le corps de `POST` est un
  `dict` non validé par modèle : un champ manquant donne une erreur 500 (`KeyError`) et non 422.

---

Liens : [README racine](../../README.md) · [services/](../README.md) · [app/](app/README.md) · [tests/](tests/README.md) ·
[Saga côté Orders](../orders/README.md)
