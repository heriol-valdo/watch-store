# Service orders (Python / FastAPI)

Orchestrateur de la Saga commande > stock > paiement. Crée et lit les commandes et les clients.

| | |
|---|---|
| Contrat | `contracts/openapi/orders.v1.yaml` |
| Données | PostgreSQL, schéma `orders` (rôle dédié) |
| Modèles | `app/contract_models.py`, généré par `make gen` (ne pas modifier) |
| Transverse | `libs/python/watchstore_common` (sécurité, logs, télémétrie, résilience, outbox) |

```bash
pip install -e ../../libs/python/watchstore_common pytest pytest-asyncio
JWT_PUBLIC_KEY_PATH=/dev/null pytest -q
```
