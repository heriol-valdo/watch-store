"""Point de départ du service __NAME__ : à remplacer par le vrai code.

Il respecte déjà les conventions du dépôt, pour que la pile démarre dès le premier jour :
/healthz, /metrics, et logs JSON au format contracts/logs/ sur la sortie standard.

Copié par make new-service (scripts/new-service.sh) depuis scripts/templates/python/app/main.py ; lancé par l'image
docker/images/python (uvicorn app.main:app, port 8000). Entrées : SERVICE_NAME, LOG_LEVEL. Sorties : GET /healthz
(HEALTHCHECK de l'image), GET /metrics (Prometheus, label prometheus.scrape du compose.yaml), log « service_started ».
Volontairement autonome (n'importe pas watchstore_common) : pour le vrai code, passer à
watchstore_common.app_factory.create_app (JWT, erreurs {code, message, trace_id}, traces), comme les autres services.
"""
import json
import logging
import os
import sys
from datetime import UTC, datetime

from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

SERVICE = os.getenv("SERVICE_NAME", "__NAME__")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps({"ts": datetime.now(UTC).isoformat(), "level": record.levelname.lower(), "service": SERVICE,
                           "language": "python", "category": "app", "msg": record.getMessage()}, ensure_ascii=False)


handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(JsonFormatter())
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), handlers=[handler], force=True)
logger = logging.getLogger(SERVICE)

app = FastAPI(title=f"WatchStore {SERVICE}")
Instrumentator(excluded_handlers=["/healthz", "/metrics"]).instrument(app).expose(app, include_in_schema=False)


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict:
    return {"status": "ok", "service": SERVICE}


logger.info("service_started")
