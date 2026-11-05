"""Service Logs (Python / FastAPI) : point d'accès unique aux logs de TOUT le système (ADR-020).

Collecte : Fluent Bit lit la sortie de chaque conteneur (Python, PHP, Java, bases, Kafka...),
normalise au format commun et masque les données sensibles, puis écrit dans Loki.
Ce service : recherche filtrée et sûre, vue par trace (une requête suivie à travers les langages),
statistiques d'erreurs, journal d'audit chaîné. Réservé au rôle admin.
Contrat : contracts/openapi/logs.v1.yaml.

Entrées : GET /v1/logs/search, /v1/logs/trace/{trace_id}, /v1/logs/stats, /v1/logs/services, /v1/audit, /v1/audit/verify.
Sorties : lignes Loki masquées (masking.py), statistiques, entrées d'audit, résultat de vérification de la chaîne.
Interagit avec : Loki (HTTP, /loki/api/v1/query_range, /query, /label/service/values), PostgreSQL (audit.events, rôle
svc_logs), Kafka (tâche de fond consumer.run lancée dans le lifespan). Règles : période de 24 h au plus (422 INVALID_RANGE),
500 lignes au plus, filtres validés un par un (422 INVALID_FILTER), Loki injoignable ou en erreur (search, trace, stats,
services) > 502 LOG_BACKEND_ERROR. jaeger_url (vue par trace) part de JAEGER_URL (compose : http://localhost:${JAEGER_PORT}).
"""
import asyncio
import json
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx
from fastapi import Query
from watchstore_common.app_factory import create_app
from watchstore_common.errors import ApiError
from watchstore_common.security import require_role

from . import consumer, logql
from .audit_chain import verify
from .config import Settings
from .masking import mask

settings = Settings()
app = create_app(settings, title="WatchStore Logs API")
ADMIN = require_role("admin")


@asynccontextmanager
async def lifespan(_):
    app.state.pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=5)
    app.state.loki = httpx.AsyncClient(base_url=settings.loki_url, timeout=5.0)
    task = asyncio.create_task(consumer.run(app.state.pool, settings.kafka_bootstrap, settings.audit_topic))
    yield
    task.cancel()
    await app.state.loki.aclose()
    await app.state.pool.close()

app.router.lifespan_context = lifespan


def _range(start: datetime | None, end: datetime | None) -> tuple[int, int]:
    end = end or datetime.now(UTC)
    start = start or end - timedelta(hours=1)
    if end - start > timedelta(hours=settings.max_range_hours) or start >= end:
        raise ApiError(422, "INVALID_RANGE", f"Période invalide ou supérieure à {settings.max_range_hours} h")
    return int(start.timestamp() * 1e9), int(end.timestamp() * 1e9)


async def _loki(path: str, params: dict | None = None) -> dict:
    """Appel à Loki : panne réseau ou code différent de 200 > 502 LOG_BACKEND_ERROR (format d'erreur commun)."""
    try:
        r = await app.state.loki.get(path, params=params)
    except httpx.HTTPError:
        r = None
    if r is None or r.status_code != 200:
        raise ApiError(502, "LOG_BACKEND_ERROR", "Le stockage des logs ne répond pas correctement")
    return r.json()


async def _query(q: str, start: int, end: int, limit: int) -> list[dict]:
    body = await _loki("/loki/api/v1/query_range", {"query": q, "start": start, "end": end,
                                                    "limit": min(limit, settings.max_lines), "direction": "backward"})
    out = []
    for stream in body["data"]["result"]:
        for ts, line in stream["values"]:
            out.append({"ts": datetime.fromtimestamp(int(ts) / 1e9, UTC).isoformat(), **stream["stream"], "line": mask(line)})
    return sorted(out, key=lambda e: e["ts"], reverse=True)


@app.get("/v1/logs/search", dependencies=[ADMIN])
async def search(service: list[str] | None = Query(None), level: list[str] | None = Query(None), language: str | None = None,
                 category: str | None = None, trace_id: str | None = None, text: str | None = None,
                 start: datetime | None = None, end: datetime | None = None, limit: int = 200):
    try:
        q = logql.build(logql.LogFilter(service, level, language, category, trace_id, text))
    except logql.InvalidFilter as e:
        raise ApiError(422, "INVALID_FILTER", str(e)) from None
    s, e = _range(start, end)
    t0 = time.monotonic()
    lines = await _query(q, s, e, limit)
    return {"query": q, "count": len(lines), "took_ms": int((time.monotonic() - t0) * 1000), "lines": lines}


@app.get("/v1/logs/trace/{trace_id}", dependencies=[ADMIN])
async def by_trace(trace_id: str):
    """Tous les logs d'une même requête, tous services et tous langages confondus, dans l'ordre."""
    try:
        q = logql.build(logql.LogFilter(trace_id=trace_id))
    except logql.InvalidFilter as e:
        raise ApiError(422, "INVALID_FILTER", str(e)) from None
    end = datetime.now(UTC)                      # une seule lecture de l'horloge : sinon la période dépasse 24 h (422)
    s, e = _range(end - timedelta(hours=settings.max_range_hours), end)
    lines = sorted(await _query(q, s, e, settings.max_lines), key=lambda x: x["ts"])
    return {"trace_id": trace_id, "services": sorted({x.get("service", "?") for x in lines}), "lines": lines,
            "jaeger_url": f"{settings.jaeger_url.rstrip('/')}/trace/{trace_id}"}


@app.get("/v1/logs/stats", dependencies=[ADMIN])
async def stats(window_minutes: int = 15):
    """Nombre de lignes par service et par niveau sur la fenêtre (erreurs en tête)."""
    w = max(1, min(window_minutes, 1440))
    body = await _loki("/loki/api/v1/query", {"query": f'sum by (service, level) (count_over_time({{project="watchstore"}}[{w}m]))'})
    rows = [{**x["metric"], "count": int(float(x["value"][1]))} for x in body["data"]["result"]]
    rank = {"critical": 0, "error": 1, "warning": 2}
    return sorted(rows, key=lambda x: (rank.get(x.get("level"), 9), -x["count"]))


@app.get("/v1/logs/services", dependencies=[ADMIN])
async def services():
    return (await _loki("/loki/api/v1/label/service/values")).get("data", [])


@app.get("/v1/audit", dependencies=[ADMIN])
async def audit(action: str | None = None, user_sub: str | None = None, limit: int = 100):
    rows = await app.state.pool.fetch(
        "SELECT id, occurred_at, service, language, action, user_sub, http_code, method, path, reason, trace_id FROM audit.events "
        "WHERE ($1::text IS NULL OR action = $1) AND ($2::text IS NULL OR user_sub = $2) ORDER BY id DESC LIMIT $3",
        action, user_sub, min(limit, 500))
    return [dict(r) for r in rows]


@app.get("/v1/audit/verify", dependencies=[ADMIN])
async def audit_verify():
    """Recalcule toute la chaîne : preuve qu'aucune entrée n'a été modifiée ou supprimée."""
    rows = await app.state.pool.fetch(
        "SELECT id, occurred_at, service, language, action, user_sub, http_code, method, path, reason, trace_id, details, prev_hash, hash "
        "FROM audit.events ORDER BY id")
    return verify([{**dict(r), "occurred_at": r["occurred_at"].isoformat() if r["occurred_at"] else None,
                    "details": _json(r["details"])} for r in rows])


def _json(v):
    return json.loads(v) if isinstance(v, str) else v
