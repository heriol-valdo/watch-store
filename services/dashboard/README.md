# Service dashboard (Python / FastAPI)

Lecture seule des résultats calculés par Flink (schéma analytics) et flux SSE des alertes.

| | |
|---|---|
| Contrat | `contracts/openapi/dashboard.v1.yaml` |
| Données | PostgreSQL, schéma `analytics` (rôle dédié) |
| Modèles | `app/contract_models.py`, généré par `make gen` (ne pas modifier) |
| Transverse | `libs/python/watchstore_common` (sécurité, logs, télémétrie, résilience, outbox) |

```bash
pip install -e ../../libs/python/watchstore_common pytest pytest-asyncio
JWT_PUBLIC_KEY_PATH=/dev/null pytest -q
```
