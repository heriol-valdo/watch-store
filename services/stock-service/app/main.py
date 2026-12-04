"""Service Stock (Python / FastAPI). Contrat : contracts/openapi/inventory.v1.yaml.
Réservation tout ou rien, release et confirm idempotents, outbox dans la même transaction.
Tâche de fond : les réservations actives dépassant expires_at sont libérées (statut expired, ADR-012).

Entrées : HTTP via Traefik (/v1/inventory, /v1/warehouses, /v1/reservations) ou appels directs de svc-orders (réservations)
  et svc-catalog (GET/PUT /v1/inventory/{id}) ; JWT revérifié par require_role (scopes inventory:reserve, inventory:init).
Sorties : JSON (réservations, niveaux de stock, entrepôts avec fill_pct) ; lignes des tables inventory.stock_levels,
  reservations, reservation_lines, stock_movements ; outbox stock_reserved, stock_released, stock_shipped,
  stock_changed (clé warehouse_id) publiée par Debezium dans watchstore.inventory.v1 (lu par Flink et le lake).
Règles : un entrepôt par ligne (celui qui a le plus de disponible), fonction SQL reserve_line() qui refuse si
  on_hand - reserved < quantité ; Idempotency-Key unique par réservation (reservations.idem_key) : deux requêtes
  simultanées avec la même clé donnent une seule réservation, la seconde reçoit 200 et la réservation existante.
Lectures de stock (vue stock_available) : product_id, warehouse_id, on_hand, reserved, available, reorder_threshold,
  version (schéma StockLevel du contrat).
"""
import logging
from contextlib import asynccontextmanager

import asyncpg
from fastapi import Header, Response
from watchstore_common.app_factory import BaseServiceSettings, create_app
from watchstore_common.errors import ApiError
from watchstore_common.events import write_outbox
from watchstore_common.logs import log
from watchstore_common.periodic import start_periodic, stop_periodic
from watchstore_common.security import require_role

from .contract_models import Warehouse  # noqa: F401  (modèles générés depuis le contrat)


class Settings(BaseServiceSettings):
    service_name: str = "inventory"
    # Libération des réservations expirées : intervalle en secondes (0 = désactivée), taille d'un lot
    reservation_sweep_interval_s: float = 60.0
    reservation_sweep_batch_size: int = 100


logger = logging.getLogger("inventory")
IDEM_CONSTRAINT = "reservations_idem_key_key"   # UNIQUE (idem_key), data/databases/postgres/sql/02_inventory.sql
settings = Settings()
app = create_app(settings, title="WatchStore Inventory API")


@asynccontextmanager
async def lifespan(_):
    app.state.pool = await asyncpg.create_pool(settings.database_url, min_size=2, max_size=10)
    sweeper = start_periodic("reservations_expire", settings.reservation_sweep_interval_s, expire_reservations, logger)
    yield
    await stop_periodic(sweeper)
    await app.state.pool.close()

app.router.lifespan_context = lifespan


async def outbox(conn, warehouse_id: str, event_type: str, product_id: str, extra: dict):
    """Chaque événement de stock porte l'état complet de la ligne et la capacité de l'entrepôt :
    Flink n'a jamais besoin d'interroger la base (alerte de rupture, taux de remplissage)."""
    snap = await conn.fetchrow(
        "SELECT s.on_hand, s.reserved, s.on_hand - s.reserved AS available, s.reorder_threshold, w.capacity_units "
        "FROM stock_levels s JOIN warehouses w USING (warehouse_id) WHERE s.product_id = $1 AND s.warehouse_id = $2",
        product_id, warehouse_id)
    await write_outbox(conn, warehouse_id, event_type, "inventory-service",
                       {"product_id": product_id, "warehouse_id": warehouse_id, **dict(snap), **extra})


@app.post("/v1/reservations", status_code=201, dependencies=[require_role("admin", "service_account", scope="inventory:reserve")])
async def reserve(body: dict, response: Response, idempotency_key: str = Header(...)):
    async with app.state.pool.acquire() as conn:
        existing = await conn.fetchrow("SELECT reservation_id, status FROM reservations WHERE idem_key = $1", idempotency_key)
        if existing:
            response.status_code = 200
            return {"reservation_id": str(existing["reservation_id"]), "status": existing["status"]}
        try:
            async with conn.transaction():
                resa = await conn.fetchval("INSERT INTO reservations (order_id, idem_key) VALUES ($1, $2) RETURNING reservation_id",
                                           body["order_id"], idempotency_key)
                for line in body["lines"]:
                    # Entrepôt choisi : celui qui a le plus de disponible (règle simple, à documenter)
                    wh = await conn.fetchval(
                        "SELECT warehouse_id FROM stock_available WHERE product_id = $1 AND available >= $2 "
                        "ORDER BY available DESC LIMIT 1", line["product_id"], line["quantity"])
                    if wh is None:
                        raise ApiError(409, "INSUFFICIENT_STOCK", line["product_id"])
                    await conn.execute("SELECT reserve_line($1, $2, $3)", line["product_id"], wh, line["quantity"])
                    await conn.execute("INSERT INTO reservation_lines VALUES ($1, $2, $3, $4)", resa, line["product_id"], wh, line["quantity"])
                    await outbox(conn, wh, "stock_reserved", line["product_id"], {"quantity": line["quantity"]})
        except asyncpg.RaiseError:
            raise ApiError(409, "INSUFFICIENT_STOCK", "Stock insuffisant") from None
        except asyncpg.UniqueViolationError as exc:
            if exc.constraint_name != IDEM_CONSTRAINT:
                raise
            # Requête concurrente avec la même clé : l'INSERT a attendu son commit puis échoué ; sa transaction est
            # annulée (rien n'est réservé deux fois) et on rejoue la réservation enregistrée, comme un rejeu ordinaire.
            existing = await conn.fetchrow("SELECT reservation_id, status FROM reservations WHERE idem_key = $1", idempotency_key)
            response.status_code = 200
            return {"reservation_id": str(existing["reservation_id"]), "status": existing["status"]}
    return {"reservation_id": str(resa), "status": "active"}


async def _close(reservation_id: str, to_status: str, event: str, extra: dict | None = None):
    """to_status : released (compensation), expired (TTL dépassé, stock rendu comme une libération) ou confirmed."""
    gives_back = to_status in ("released", "expired")
    async with app.state.pool.acquire() as conn, conn.transaction():
        status = await conn.fetchval("SELECT status FROM reservations WHERE reservation_id = $1 FOR UPDATE", reservation_id)
        if status is None:
            raise ApiError(404, "NOT_FOUND", "Réservation inconnue")
        if status != "active":          # idempotent : déjà libérée, expirée ou confirmée
            return {"reservation_id": str(reservation_id), "status": status}
        lines = await conn.fetch("SELECT product_id, warehouse_id, quantity FROM reservation_lines WHERE reservation_id = $1", reservation_id)
        for ln in lines:
            if gives_back:
                await conn.execute("UPDATE stock_levels SET reserved = reserved - $3, updated_at = now() WHERE product_id=$1 AND warehouse_id=$2", *ln.values())
            else:   # confirmed : la montre sort du stock
                await conn.execute("UPDATE stock_levels SET reserved = reserved - $3, on_hand = on_hand - $3, updated_at = now() "
                                   "WHERE product_id=$1 AND warehouse_id=$2", *ln.values())
            await conn.execute("INSERT INTO stock_movements (product_id, warehouse_id, delta, reason, ref_id) VALUES ($1,$2,$3,$4,$5)",
                               ln["product_id"], ln["warehouse_id"], ln["quantity"] if gives_back else -ln["quantity"],
                               "release" if gives_back else "shipment", str(reservation_id))
            await outbox(conn, ln["warehouse_id"], event, ln["product_id"], {"quantity": ln["quantity"], **(extra or {})})
        await conn.execute("UPDATE reservations SET status = $2 WHERE reservation_id = $1", reservation_id, to_status)
    return {"reservation_id": str(reservation_id), "status": to_status}


async def expire_reservations() -> int:
    """Un passage de la tâche de fond. Chaque réservation est libérée dans sa propre transaction ; _close revérifie
    le statut sous verrou, donc un confirm concurrent ou un autre réplica ne provoque jamais de double libération."""
    rows = await app.state.pool.fetch(
        "SELECT reservation_id, order_id FROM reservations WHERE status = 'active' AND expires_at < now() "
        "ORDER BY expires_at LIMIT $1", settings.reservation_sweep_batch_size)   # index idx_resa_expiring
    expired = 0
    for r in rows:
        try:
            res = await _close(r["reservation_id"], "expired", "stock_released", {"reason": "expired", "order_id": str(r["order_id"])})
        except Exception as exc:  # noqa: BLE001  (une réservation en échec n'empêche pas les suivantes)
            log(logger, logging.WARNING, "reservation_expire_failed", reservation_id=str(r["reservation_id"]), error=type(exc).__name__)
            continue
        if res["status"] == "expired":
            expired += 1
            log(logger, logging.INFO, "reservation_expired", reservation_id=str(r["reservation_id"]), order_id=str(r["order_id"]))
    if expired:
        log(logger, logging.INFO, "reservations_expired", count=expired)
    return expired


@app.post("/v1/reservations/{reservation_id}/release", dependencies=[require_role("admin", "service_account", scope="inventory:reserve")])
async def release(reservation_id: str):
    return await _close(reservation_id, "released", "stock_released")


@app.post("/v1/reservations/{reservation_id}/confirm", dependencies=[require_role("admin", "service_account", scope="inventory:reserve")])
async def confirm(reservation_id: str):
    return await _close(reservation_id, "confirmed", "stock_shipped")


@app.get("/v1/warehouses", dependencies=[require_role("admin", "analyst", "logistics")])
async def warehouses():
    rows = await app.state.pool.fetch(
        "SELECT w.*, COALESCE(SUM(s.on_hand),0)::int AS units_on_hand, "
        "ROUND(100.0 * COALESCE(SUM(s.on_hand),0) / w.capacity_units, 2) AS fill_pct "
        "FROM warehouses w LEFT JOIN stock_levels s USING (warehouse_id) GROUP BY w.warehouse_id")
    return [{**dict(r), "status": "saturation_proche" if r["fill_pct"] >= r["alert_threshold_pct"] else "normal"} for r in rows]


@app.get("/v1/inventory/low-stock", dependencies=[require_role("admin", "catalog_manager", "analyst", "logistics")])
async def low_stock():
    return [dict(r) for r in await app.state.pool.fetch("SELECT * FROM stock_available WHERE available <= reorder_threshold ORDER BY available")]


@app.get("/v1/inventory/{product_id}", dependencies=[require_role("admin", "catalog_manager", "analyst", "logistics", "service_account")])
async def product_stock(product_id: str):
    return [dict(r) for r in await app.state.pool.fetch("SELECT * FROM stock_available WHERE product_id = $1", product_id)]


@app.put("/v1/inventory/{product_id}", dependencies=[require_role("admin", "logistics", "service_account", scope="inventory:init")])
async def set_stock(product_id: str, body: dict):
    async with app.state.pool.acquire() as conn, conn.transaction():
        for lvl in body["levels"]:
            await conn.execute(
                "INSERT INTO stock_levels (product_id, warehouse_id, on_hand, reorder_threshold) VALUES ($1,$2,$3,COALESCE($4,2)) "
                "ON CONFLICT (product_id, warehouse_id) DO UPDATE SET on_hand = EXCLUDED.on_hand, "
                "reorder_threshold = COALESCE($4, stock_levels.reorder_threshold), updated_at = now(), version = stock_levels.version + 1",
                product_id, lvl["warehouse_id"], lvl["on_hand"], lvl.get("reorder_threshold"))
            await outbox(conn, lvl["warehouse_id"], "stock_changed", product_id, {"reason": body["reason"]})
    return {"product_id": product_id, "updated": len(body["levels"])}
