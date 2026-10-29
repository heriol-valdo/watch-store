# Service inventory (Python / FastAPI)

Entrepôts, quantités, réservations tout ou rien, compensation (release) et confirmation.

| | |
|---|---|
| Contrat | `contracts/openapi/inventory.v1.yaml` |
| Données | PostgreSQL, schéma `inventory` (rôle dédié) |
| Modèles | `app/contract_models.py`, généré par `make gen` (ne pas modifier) |
| Transverse | `libs/python/watchstore_common` (sécurité, logs, télémétrie, résilience, outbox) |

```bash
pip install -e ../../libs/python/watchstore_common pytest pytest-asyncio
JWT_PUBLIC_KEY_PATH=/dev/null pytest -q
```
