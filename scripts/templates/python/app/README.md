# app : code du service __NAME__

> Modèle copié par `make new-service` depuis `scripts/templates/python/app/` ; les marqueurs de nom sont remplacés.

## 1. Présentation et rôle

Paquet Python `app`, chargé par uvicorn (`app.main:app`, port 8000) dans l'image commune `docker/images/python`, qui
copie ce dossier dans `/srv/app`. Au départ, il ne contient que le strict nécessaire pour que le service soit sain,
observable et journalisé : `/healthz`, `/metrics` et des logs JSON.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  IMG["docker/images/python<br/>CMD uvicorn app.main:app"] --> MAIN["main.py"]
  MAIN -->|"GET /healthz"| HC["HEALTHCHECK de l'image"]
  MAIN -->|"GET /metrics"| P["Prometheus"]
  MAIN -->|"stdout JSON"| FB["Fluent Bit"]
```

## 3. Structure détaillée

```
app/
├── README.md
├── __init__.py
└── main.py
```

| Fichier | Rôle |
|---|---|
| `__init__.py` | Marque le paquet ; docstring seulement. |
| `main.py` | **Point d'entrée** : formateur de logs JSON, application FastAPI, instrumentation Prometheus, route `/healthz`, log `service_started`. |

## 4. Fonctionnement technique et fonctionnel

- `JsonFormatter` écrit `{ts, level, service, language: "python", category: "app", msg}` : sous-ensemble du format
  `contracts/logs/log_record.schema.json` (sans `trace_id` ni champs libres).
- `logging.basicConfig(..., force=True)` remplace les handlers existants ; niveau lu dans `LOG_LEVEL`.
- `Instrumentator(excluded_handlers=["/healthz", "/metrics"])` publie `http_requests_total` et
  `http_request_duration_seconds` sur `/metrics`.
- `/healthz` renvoie `{"status": "ok", "service": SERVICE}` ; `SERVICE` vient de `SERVICE_NAME`.

## 5. Flux de données et interactions

Démarrage : import de `main.py` > configuration des logs > création de l'application > log `service_started`.
Requête : uvicorn > FastAPI > instrumentation > route (`/healthz`) ou 404.

## 6. Démarrage et exécution

```bash
docker compose up -d --build __NAME__
# en local, depuis le dossier du service :
pip install -r requirements.txt && uvicorn app.main:app --port 8000
```

| Variable | Rôle | Défaut |
|---|---|---|
| `SERVICE_NAME` | Nom du service | `__NAME__` |
| `LOG_LEVEL` | Niveau de log | `INFO` |

## 7. Exemples pratiques

```bash
curl -s localhost:8000/healthz      # {"status":"ok","service":"__NAME__"}
curl -s localhost:8000/metrics | grep http_requests_total
```

Remplacement recommandé du code de départ :

```python
from watchstore_common.app_factory import BaseServiceSettings, create_app
from watchstore_common.security import require_role

class Settings(BaseServiceSettings):
    service_name: str = "__NAME__"

app = create_app(Settings(), title="WatchStore __NAME__ API")   # /healthz, /metrics, logs, traces, JWT
```

## 8. Guide de navigation et de maintenance

- En passant à `create_app`, supprimer le formateur et l'instrumentation locaux (sinon `/metrics` et `/healthz` sont
  déclarés deux fois).
- Ajouter `config.py` (variables), `store.py` ou `repository.py` (SQL), comme dans `services/auth-service/app` ou `services/orders-service/app`.
- Logs : `docker compose logs -f __NAME__`.

---
Liens : [README parent](../README.md)
