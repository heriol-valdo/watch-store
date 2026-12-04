# services/payment-service/app : code du service Paiement

## 1. Présentation et rôle

Paquet Python `app` du service payments, copié dans l'image et servi par `uvicorn app.main:app` (port
8000). `main.py` contient la règle de décision simulée, l'appel à Stripe en mode test (facultatif),
l'encaissement idempotent et les lectures. Interlocuteurs : PostgreSQL (schéma `payments`) et, seulement si
`STRIPE_SECRET_KEY` est défini, l'API Stripe (`https://api.stripe.com/v1`).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  O["orders (Saga, réconciliation)"] -->|HTTP| MAIN["main.py"]
  MAIN --> DEC["decide()<br/>règle pure (simulation)"]
  MAIN --> CS["charge_stripe()"] -->|"HTTPS httpx<br/>POST /payment_intents"| ST["Stripe (mode test)"]
  CS --> SO["stripe_outcome()<br/>règle pure"]
  MAIN -->|"SQL asyncpg"| PG[("payments.payments<br/>+ outbox")]
  CM["contract_models.py (généré)"] -.-> MAIN
  LIB["watchstore_common<br/>app_factory, security, events, errors"] -.-> MAIN
  PG -->|Debezium| K[["watchstore.payments.v1"]]
```

## 3. Structure détaillée

```
app/
├── __init__.py          paquet (docstring seule)
├── contract_models.py   GÉNÉRÉ, ne pas modifier
└── main.py              POINT D'ENTRÉE
```

| Fichier | Rôle |
|---|---|
| `__init__.py` | Marque le paquet ; aucune logique. |
| `contract_models.py` | **Généré** depuis `contracts/openapi/payments.v1.yaml` (`ChargeRequest`, `Payment`, `Provider`, `Method`, `Status`, `Error`) ; comparé par la CI. `main.py` importe `ChargeRequest`. |
| `main.py` | **Point d'entrée** : `PAYMENT_COLS`, `STRIPE_API`, `Settings` (`payment_limit_cents`, `stripe_secret_key`), `lifespan` (pool 1 à 5 + client `httpx` Stripe si clé), `decide`, `stripe_outcome`, `_fingerprint`, `charge_stripe`, `validate_charge`, `charge`, `payments_of_order`, `get_payment`. |

## 4. Fonctionnement technique et fonctionnel

| Élément | Responsabilité |
|---|---|
| `decide(amount_cents, card_last4)` | `"CARD_DECLINED_TEST"` si carte `0000`, sinon `"AMOUNT_OVER_LIMIT"` si montant > seuil, sinon `None`. |
| `stripe_outcome(status_code, body)` | Réponse Stripe → `(raison ou None, id du PaymentIntent, empreinte)` : erreur → `decline_code`/`code` en majuscules ; `succeeded` → accepté ; `requires_action` → `AUTHENTICATION_REQUIRED`. |
| `_fingerprint(pi)` | Empreinte `latest_charge.payment_method_details.card.fingerprint` (None si la charge n'est pas développée). |
| `charge_stripe(body, idempotency_key)` | `POST /payment_intents` (montant, devise en minuscules, `payment_method`, `confirm=true`, paiements sans redirection, `metadata[order_id]`, `expand[]=latest_charge`) avec la même `Idempotency-Key` ; erreur réseau → `ApiError 503 PAYMENT_PROVIDER_UNAVAILABLE`. |
| `validate_charge(body)` | Corps validé contre `ChargeRequest` (contrat) : champ manquant ou invalide → `ApiError 422 VALIDATION_FAILED` (« Champ order_id manquant »), avant tout accès à la base ou à Stripe. |
| `charge` | `validate_charge` ; rejeu par `idem_key` (200 ou 402) ; choix du prestataire (`stripe` si client Stripe et `stripe_payment_method`, sinon `simulation`) ; transaction `INSERT payments ... ON CONFLICT (idem_key) DO NOTHING` (si conflit : renvoie le paiement existant) + `write_outbox(payment_captured | payment_refused)` avec `customer_id`, `card_fingerprint`, `method`, `provider` ; 201 ou 402. |
| `payments_of_order` | Paiements d'une commande (`order_id` UUID obligatoire). |
| `get_payment` | Un paiement ou 404 `NOT_FOUND`. |
| `PAYMENT_COLS` | Liste blanche des colonnes renvoyées (dont `provider` ; ni `idem_key`, ni `card_last4`, ni `customer_id`, `card_fingerprint`, `provider_ref`). |

## 5. Flux de données et interactions

JSON de la Saga → `charge` → `decide` (simulation) ou `charge_stripe` + `stripe_outcome` (Stripe) → transaction
(`payments`, `outbox`) → réponse `{payment_id, order_id, status, refusal_reason, provider}`. L'outbox part dans Kafka
via Debezium (enveloppe `source="payments-service"`, clé `order_id`) et alimente les KPI Flink et la détection de
fraude par client (`FraudDetectionJob`, qui lit `customer_id`, `card_fingerprint` et `amount_cents`).

## 6. Démarrage et exécution

Lancé par `make up` / `make restart s=payments`. Hors Docker :
`cd services/payment-service && DATABASE_URL=... JWT_PUBLIC_KEY_PATH=... PAYMENT_LIMIT_CENTS=500000 uvicorn app.main:app --port 8000`
(ajouter `STRIPE_SECRET_KEY=sk_test_...` pour activer Stripe).
Variables : voir [../README.md](../README.md), section 6.

## 7. Exemples pratiques

```python
from app.main import decide
decide(1000, "0000")      # 'CARD_DECLINED_TEST'
decide(10**9, "4242")     # 'AMOUNT_OVER_LIMIT'
decide(24900, "4242")     # None -> captured

from app.main import stripe_outcome
stripe_outcome(200, {"id": "pi_3", "status": "requires_action"})   # ('AUTHENTICATION_REQUIRED', 'pi_3', None)
```

| Pour... | Modifier |
|---|---|
| ajouter une carte de test | `decide` + `tests/test_rules.py` |
| exposer un nouveau champ | `PAYMENT_COLS` + contrat |
| traiter un nouveau statut Stripe | `stripe_outcome` + `tests/test_rules.py` |
| ajouter un champ à l'événement (lu par Flink) | `write_outbox` dans `charge` + `streaming/jobs` |

## 8. Guide de navigation et de maintenance

- `decide` et `stripe_outcome` restent des fonctions pures : les tester sans base ni réseau.
- L'appel Stripe est hors transaction : ne pas le déplacer dans la transaction (connexion tenue pendant l'appel).
- Toute écriture passe par une transaction qui écrit aussi l'outbox.
- Ne pas éditer `contract_models.py` (régénérer avec `datamodel-codegen`, commande dans la CI).
- Logs : `make logs s=payments`.

---

Liens : [README parent (services/payment-service)](../README.md) · [tests](../tests/README.md)
