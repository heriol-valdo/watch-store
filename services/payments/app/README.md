# services/payments/app : code du service Paiement

## 1. Présentation et rôle

Paquet Python `app` du service payments, copié dans l'image et servi par `uvicorn app.main:app` (port
8000). `main.py` contient la règle de décision simulée, l'encaissement idempotent et les lectures. Seul
interlocuteur : PostgreSQL (schéma `payments`).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  O["orders (Saga, réconciliation)"] -->|HTTP| MAIN["main.py"]
  MAIN --> DEC["decide()<br/>règle pure"]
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
| `contract_models.py` | **Généré** depuis `contracts/openapi/payments.v1.yaml` (`Payment`, `Method`, `Status`, `Error`) ; non importé par `main.py`, mais comparé par la CI. |
| `main.py` | **Point d'entrée** : `PAYMENT_COLS`, `Settings` (`payment_limit_cents`), `lifespan` (pool 1 à 5), `decide`, `charge`, `payments_of_order`, `get_payment`. |

## 4. Fonctionnement technique et fonctionnel

| Élément | Responsabilité |
|---|---|
| `decide(amount_cents, card_last4)` | `"CARD_DECLINED_TEST"` si carte `0000`, sinon `"AMOUNT_OVER_LIMIT"` si montant > seuil, sinon `None`. |
| `charge` | Rejeu par `idem_key` (200 ou 402) ; sinon décision, transaction `INSERT payments` + `write_outbox(payment_captured | payment_refused)` ; 201 ou 402. |
| `payments_of_order` | Paiements d'une commande (`order_id` UUID obligatoire). |
| `get_payment` | Un paiement ou 404 `NOT_FOUND`. |
| `PAYMENT_COLS` | Liste blanche des colonnes renvoyées (ni `idem_key` ni `card_last4`). |

## 5. Flux de données et interactions

JSON de la Saga → `charge` → `decide` → transaction (`payments`, `outbox`) → réponse
`{payment_id, order_id, status, refusal_reason}`. L'outbox part dans Kafka via Debezium (enveloppe
`source="payments-service"`, clé `order_id`) et alimente les KPI Flink.

## 6. Démarrage et exécution

Lancé par `make up` / `make restart s=payments`. Hors Docker :
`cd services/payments && DATABASE_URL=... JWT_PUBLIC_KEY_PATH=... PAYMENT_LIMIT_CENTS=500000 uvicorn app.main:app --port 8000`.
Variables : voir [../README.md](../README.md), section 6.

## 7. Exemples pratiques

```python
from app.main import decide
decide(1000, "0000")      # 'CARD_DECLINED_TEST'
decide(10**9, "4242")     # 'AMOUNT_OVER_LIMIT'
decide(24900, "4242")     # None -> captured
```

| Pour... | Modifier |
|---|---|
| ajouter une carte de test | `decide` + `tests/test_rules.py` |
| exposer un nouveau champ | `PAYMENT_COLS` + contrat |

## 8. Guide de navigation et de maintenance

- `decide` reste une fonction pure : la tester sans base.
- Toute écriture passe par une transaction qui écrit aussi l'outbox.
- Ne pas éditer `contract_models.py` (régénérer avec `datamodel-codegen`, commande dans la CI).
- Logs : `make logs s=payments`.

---

Liens : [README parent (services/payments)](../README.md) · [tests](../tests/README.md)
