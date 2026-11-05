"""Service Dashboard (Python / FastAPI). Lit ce que Flink a calculé (schéma analytics) : il n'écrit rien.
Contrat : contracts/openapi/dashboard.v1.yaml.

Entrées : GET /v1/dashboard/{summary, orders-hourly, alerts, alerts/stream} (admin, catalog_manager, analyst, logistics),
/v1/logistics/warehouses/fill-rate (admin, analyst, logistics), /v1/platform/{health, pipeline} (admin),
/v1/fraud/customers/{customer_id} (admin, ou service_account avec le scope fraud:read : la boutique, compte svc-web).
Lit : analytics.kpi_windows, analytics.alerts, analytics.warehouse_fill (rôle svc_analytics, search_path analytics) ;
Prometheus (up, service:error_ratio:5m, débits HTTP, offsets et retard Kafka, métriques batch du lake) ; API REST de
Kafka Connect (/connectors?expand=status) et de Flink (/jobs/overview, /jobs/{id}/checkpoints) ; infra/cron/ofelia.ini.
Sorties : JSON, et Server-Sent Events (event: alert) pour les nouvelles alertes, table interrogée chaque seconde.
Règles : client bloqué (blocked) s'il a au moins une alerte fraud_* critique de moins de FRAUD_BLOCK_MINUTES (30) minutes,
jusqu'à blocked_until = dernière alerte critique + FRAUD_BLOCK_MINUTES ; panier moyen = CA / commandes calculé ici ;
comparaison avec hier à heure égale ; 503 si Prometheus est absent (health) ; une source muette de l'écran Flux est listée dans « unavailable » au lieu de faire échouer la réponse.
"""
import asyncio
import json
from contextlib import asynccontextmanager
from datetime import timedelta

import asyncpg
import httpx
from fastapi.responses import StreamingResponse
from watchstore_common.app_factory import BaseServiceSettings, create_app
from watchstore_common.errors import ApiError
from watchstore_common.security import require_role


class Settings(BaseServiceSettings):
    service_name: str = "dashboard"
    prometheus_url: str = "http://prometheus:9090"
    kafka_connect_url: str = "http://kafka-connect:8083"
    flink_url: str = "http://flink-jobmanager:8081"
    ofelia_config: str = "/config/ofelia.ini"
    # Un client visé par une alerte de fraude critique est bloqué ce nombre de minutes (lu par la boutique)
    fraud_block_minutes: int = 30


settings = Settings()
app = create_app(settings, title="WatchStore Dashboard API")
ALL_READERS = ("admin", "catalog_manager", "analyst", "logistics")


@asynccontextmanager
async def lifespan(_):
    app.state.pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=5)
    yield
    await app.state.pool.close()

app.router.lifespan_context = lifespan


async def _totals(start_sql: str, end_sql: str) -> tuple[dict, object]:
    """Sommes des KPI Flink entre deux bornes SQL (expressions sur now()), et heure du dernier calcul."""
    rows = await app.state.pool.fetch(
        "SELECT metric, SUM(value) AS v, MAX(computed_at) AS last FROM kpi_windows "
        f"WHERE window_start >= {start_sql} AND window_start < {end_sql} "
        "AND metric IN ('orders_count','revenue_cents','payment_failures') GROUP BY metric")
    m = {r["metric"]: int(r["v"]) for r in rows}
    orders, revenue = m.get("orders_count", 0), m.get("revenue_cents", 0)
    return ({"orders_count": orders, "revenue_cents": revenue, "avg_basket_cents": revenue // orders if orders else 0,
             "payment_failures": m.get("payment_failures", 0)},
            max((r["last"] for r in rows), default=None))


@app.get("/v1/dashboard/summary", dependencies=[require_role(*ALL_READERS)])
async def summary():
    today, last = await _totals("date_trunc('day', now())", "now()")
    # Comparaison à période égale : hier, de minuit à la même heure qu'aujourd'hui
    previous, _ = await _totals("date_trunc('day', now()) - interval '1 day'", "now() - interval '1 day'")
    stockout = await app.state.pool.fetchval(
        "SELECT value FROM kpi_windows WHERE metric = 'stockout_rate' ORDER BY window_start DESC LIMIT 1")
    freshness = await app.state.pool.fetchval("SELECT EXTRACT(EPOCH FROM now() - $1)::int", last) if last else None
    return {**today, "stockout_rate": float(stockout or 0), "data_freshness_seconds": freshness, "previous": previous}


@app.get("/v1/dashboard/orders-hourly", dependencies=[require_role(*ALL_READERS)])
async def hourly(day_offset: int = 0):
    """Une ligne par heure ayant des données ; day_offset = 0 aujourd'hui, 1 hier (jusqu'à 30)."""
    rows = await app.state.pool.fetch(
        "SELECT date_trunc('hour', window_start) AS hour, "
        "COALESCE(SUM(value) FILTER (WHERE metric = 'orders_count'), 0)::int AS orders, "
        "COALESCE(SUM(value) FILTER (WHERE metric = 'revenue_cents'), 0)::bigint AS revenue_cents, "
        "COALESCE(SUM(value) FILTER (WHERE metric = 'payment_failures'), 0)::int AS payment_failures "
        "FROM kpi_windows WHERE metric IN ('orders_count','revenue_cents','payment_failures') "
        "AND window_start >= date_trunc('day', now()) - make_interval(days => $1) "
        "AND window_start < date_trunc('day', now()) - make_interval(days => $1) + interval '1 day' "
        "GROUP BY 1 ORDER BY 1", max(0, min(day_offset, 30)))
    return [dict(r) for r in rows]


@app.get("/v1/fraud/customers/{customer_id}", dependencies=[require_role("admin", "service_account", scope="fraud:read")])
async def fraud_status(customer_id: str):
    """État de fraude d'un client (alertes fraud_* du job Flink FraudDetectionJob, sujet = customer_id).
    blocked = au moins une alerte critique récente : la boutique refuse alors le paiement sans appeler la Saga."""
    rows = await app.state.pool.fetch(
        "SELECT alert_type, severity, message, detected_at FROM alerts WHERE subject_id = $1 AND alert_type LIKE 'fraud\_%' "
        "AND detected_at > now() - make_interval(mins => $2) ORDER BY detected_at DESC LIMIT 20",
        customer_id, settings.fraud_block_minutes)
    critical = [r for r in rows if r["severity"] == "critical"]
    until = (critical[0]["detected_at"] + timedelta(minutes=settings.fraud_block_minutes)) if critical else None
    return {"customer_id": customer_id, "blocked": bool(critical), "blocked_until": until, "alerts": [dict(r) for r in rows]}


@app.get("/v1/dashboard/alerts", dependencies=[require_role(*ALL_READERS)])
async def alerts(limit: int = 50):
    return [dict(r) for r in await app.state.pool.fetch("SELECT * FROM alerts ORDER BY detected_at DESC LIMIT $1", min(limit, 200))]


@app.get("/v1/dashboard/alerts/stream", dependencies=[require_role(*ALL_READERS)])
async def alerts_stream():
    """Server-Sent Events : le front SolidJS reçoit les nouvelles alertes sans recharger la page."""
    async def gen():
        last = await app.state.pool.fetchval("SELECT COALESCE(MAX(detected_at), now()) FROM alerts")
        while True:
            rows = await app.state.pool.fetch("SELECT * FROM alerts WHERE detected_at > $1 ORDER BY detected_at", last)
            for r in rows:
                last = r["detected_at"]
                yield f"event: alert\ndata: {json.dumps(dict(r), default=str)}\n\n"
            yield ": keep-alive\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/v1/logistics/warehouses/fill-rate", dependencies=[require_role("admin", "analyst", "logistics")])
async def fill_rate():
    rows = await app.state.pool.fetch(
        "SELECT DISTINCT ON (warehouse_id) * FROM warehouse_fill ORDER BY warehouse_id, window_start DESC")
    return [dict(r) for r in rows]


@app.get("/v1/platform/health", dependencies=[require_role("admin")])
async def health():
    try:
        async with httpx.AsyncClient(timeout=2) as c:
            up = (await c.get(f"{settings.prometheus_url}/api/v1/query", params={"query": "up"})).json()["data"]["result"]
            err = (await c.get(f"{settings.prometheus_url}/api/v1/query", params={"query": "service:error_ratio:5m"})).json()["data"]["result"]
    except httpx.HTTPError:   # profil obs arrêté : réponse explicite plutôt qu'une 500
        raise ApiError(503, "DEPENDENCY_UNAVAILABLE", "Prometheus indisponible (profil obs)") from None
    errors = {e["metric"].get("instance"): float(e["value"][1]) for e in err}
    # service et language viennent des labels Docker (relabel_configs de Prometheus)
    return sorted(({"target": r["metric"]["instance"], "job": r["metric"]["job"],
                    "service": r["metric"].get("service", r["metric"]["instance"]), "language": r["metric"].get("language"),
                    "status": "ok" if r["value"][1] == "1" and errors.get(r["metric"]["instance"], 0) <= 0.01 else "degraded"}
                   for r in up), key=lambda h: h["service"])


# --- Écran « Flux » : instantané de toute la chaîne (API > outbox > Debezium > Kafka > Flink / lake) ---

def _schedule(spec: str) -> str:
    """« 0 15 1 * * * » (format Ofelia, avec secondes) > « tous les jours à 01:15 »."""
    p = spec.split()
    if len(p) == 6 and p[3:] == ["*", "*", "*"] and p[1].isdigit() and p[2].isdigit():
        return f"tous les jours à {int(p[2]):02d}:{int(p[1]):02d}"
    return spec


def _lake_jobs() -> list[dict]:
    import configparser
    ini = configparser.ConfigParser(interpolation=None)   # les commandes contiennent « date +%F »
    ini.read(settings.ofelia_config)
    jobs = []
    for section in ini.sections():
        name = section.split('"')[1] if '"' in section else section
        script = ini[section].get("command", "").split("run-job.sh", 1)[-1].strip().strip('"').split()
        jobs.append({"job": name, "schedule": _schedule(ini[section].get("schedule", "")), "script": script[0] if script else None})
    return jobs


async def _prom(c: httpx.AsyncClient, query: str) -> list[dict]:
    r = await c.get(f"{settings.prometheus_url}/api/v1/query", params={"query": query})
    return r.json()["data"]["result"]


@app.get("/v1/platform/pipeline", dependencies=[require_role("admin")])
async def pipeline():
    """Chaque source est interrogée en parallèle ; une source muette est signalée dans « unavailable » sans faire échouer la réponse."""
    out: dict = {"services": [], "topics": [], "consumers": [], "connectors": [], "flink": [], "lake": _lake_jobs(), "unavailable": []}
    async with httpx.AsyncClient(timeout=3) as c:
        async def prometheus():
            up, rps, err, offsets, rates, lag, batch, rows = await asyncio.gather(
                _prom(c, "up"), _prom(c, "sum by (service) (rate(http_requests_total[1m]))"),
                _prom(c, 'sum by (service) (rate(http_requests_total{status=~"5.."}[5m])) / clamp_min(sum by (service) (rate(http_requests_total[5m])), 1e-9)'),
                _prom(c, "sum by (topic) (kafka_topic_partition_current_offset)"),
                _prom(c, "sum by (topic) (rate(kafka_topic_partition_current_offset[1m]))"),
                _prom(c, "sum by (consumergroup, topic) (kafka_consumergroup_lag)"),
                _prom(c, "watchstore_batch_last_success_timestamp_seconds"), _prom(c, "watchstore_batch_rows"))
            def val(rs: list[dict], key: str) -> dict:
                return {r["metric"].get(key): float(r["value"][1]) for r in rs}
            r_rps, r_err, r_rate = val(rps, "service"), val(err, "service"), val(rates, "topic")
            out["services"] = sorted(({"service": r["metric"].get("service", r["metric"]["instance"]), "language": r["metric"].get("language"),
                                       "up": r["value"][1] == "1", "rps": round(r_rps.get(r["metric"].get("service"), 0), 2),
                                       "error_ratio": round(r_err.get(r["metric"].get("service"), 0), 4)} for r in up), key=lambda s: s["service"])
            out["topics"] = sorted(({"topic": t, "messages": int(v), "per_second": round(r_rate.get(t, 0), 2)}
                                    for t, v in val(offsets, "topic").items() if t and not t.startswith("_")), key=lambda t: t["topic"])
            out["consumers"] = sorted(({"group": r["metric"].get("consumergroup"), "topic": r["metric"].get("topic"), "lag": int(float(r["value"][1]))}
                                       for r in lag), key=lambda x: (x["group"] or "", x["topic"] or ""))
            done = {r["metric"].get("job_name"): float(r["value"][1]) for r in batch}
            counts: dict = {}
            for r in rows:
                counts.setdefault(r["metric"].get("job_name"), {})[r["metric"].get("kind")] = int(float(r["value"][1]))
            for j in out["lake"]:
                key = (j["script"] or "").removesuffix(".py")
                j["last_success"] = done.get(key) or done.get(j["job"])
                j["rows"] = counts.get(key) or counts.get(j["job"]) or {}

        async def connect():
            data = (await c.get(f"{settings.kafka_connect_url}/connectors", params={"expand": "status"})).json()
            out["connectors"] = [{"name": n, "state": v["status"]["connector"]["state"], "tasks": [t["state"] for t in v["status"]["tasks"]],
                                  "type": v["status"].get("type")} for n, v in sorted(data.items())]

        async def flink():
            jobs = (await c.get(f"{settings.flink_url}/jobs/overview")).json()["jobs"]
            async def detail(j):
                cp = (await c.get(f"{settings.flink_url}/jobs/{j['jid']}/checkpoints")).json()
                last = (cp.get("latest") or {}).get("completed") or {}
                return {"name": j["name"].removeprefix("watchstore-"), "state": j["state"], "started": j["start-time"],
                        "checkpoints": cp.get("counts", {}).get("completed", 0), "checkpoint_failures": cp.get("counts", {}).get("failed", 0),
                        "last_checkpoint": last.get("latest_ack_timestamp")}
            out["flink"] = sorted(await asyncio.gather(*(detail(j) for j in jobs if j["state"] != "CANCELED")), key=lambda j: j["name"])

        results = await asyncio.gather(prometheus(), connect(), flink(), return_exceptions=True)
    for name, res in zip(("prometheus (profil obs)", "kafka connect (profil stream)", "flink (profil stream)"), results, strict=True):
        if isinstance(res, Exception):
            out["unavailable"].append(name)
    return out
