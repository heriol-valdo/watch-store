# Service payments (Python / FastAPI)

Paiement simulé : refus au-dessus de PAYMENT_LIMIT_CENTS ou avec une carte finissant par 0000.

| | |
|---|---|
| Contrat | `contracts/openapi/payments.v1.yaml` |
| Données | PostgreSQL, schéma `payments` (rôle dédié) |
| Modèles | `app/contract_models.py`, généré par `make gen` (ne pas modifier) |
| Transverse | `libs/python/watchstore_common` (sécurité, logs, télémétrie, résilience, outbox) |

```bash
pip install -e ../../libs/python/watchstore_common pytest pytest-asyncio
JWT_PUBLIC_KEY_PATH=/dev/null pytest -q
```
