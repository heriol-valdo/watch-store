"""Service Commandes (Python / FastAPI). Contrat : contracts/openapi/orders.v1.yaml.

Rôle : point d'entrée HTTP (app.main:app, port 8000) ; routes POST/GET /v1/orders, GET /v1/orders/{id},
  PATCH /v1/orders/{id}/status, POST /v1/customers, GET /v1/customers?email= (recherche d'un client par e-mail),
  GET /v1/order-lines/exists. GET /v1/orders accepte customer_id (historique complet d'un client, sans borne de 30 jours)
  et cursor (pagination par clé created_at + order_id ; next_cursor opaque, null sur la dernière page, 422 INVALID_CURSOR).
Entrées : requêtes routées par Traefik, ou appels directs de svc-catalog et de la boutique (services/shop-service, compte svc-web) ; JWT RS256 revérifié ici par require_role
  (rôle + scope des comptes techniques) ; en-tête Idempotency-Key (8 à 64 caractères) obligatoire sur POST /v1/orders.
Sorties : réponses JSON du contrat (Order, OrderSummary, erreurs {code, message, trace_id}) ; en-tête
  Idempotent-Replayed: true quand la réponse est un rejeu figé.
Interactions : PostgreSQL schéma orders (pool asyncpg, via repository.py) ; Saga (saga.py) vers catalog, inventory et
  payments par ResilientClient avec le jeton du compte svc-orders (ServiceTokenProvider -> Auth) ; tâche de fond
  orders_reconcile (watchstore_common.periodic, ADR-012).
Règles : changement manuel de statut réservé à admin et logistics, annulation avec motif obligatoire (422 REASON_REQUIRED),
  journal d'audit (category=audit) pour chaque changement accepté ou refusé.
"""
import base64
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

import asyncpg
from fastapi import Header, Query
from fastapi.responses import JSONResponse
from watchstore_common.app_factory import create_app
from watchstore_common.errors import ApiError
from watchstore_common.logs import log
from watchstore_common.periodic import start_periodic, stop_periodic
from watchstore_common.resilience import ResilientClient
from watchstore_common.security import Principal, require_role
from watchstore_common.service_token import ServiceTokenProvider

from . import repository as repo
from .config import Settings
from .contract_models import CreateOrderRequest, StatusChangeRequest
from .saga import OrderSaga

logger = logging.getLogger("orders")
settings = Settings()
app = create_app(settings, title="WatchStore Orders API")


@asynccontextmanager
async def lifespan(_):
    tokens = ServiceTokenProvider(settings.auth_url, settings.svc_client_id, settings.svc_api_key)
    common = dict(connect_timeout=settings.connect_timeout_s, read_timeout=settings.read_timeout_s,
                  max_retries=settings.max_retries, failure_threshold=settings.breaker_failure_threshold,
                  reset_timeout_s=settings.breaker_reset_timeout_s, max_concurrency=settings.bulkhead_max_concurrency,
                  token_provider=tokens)
    app.state.pool = await asyncpg.create_pool(settings.database_url, min_size=2, max_size=10)
    app.state.saga = OrderSaga(app.state.pool,
                               ResilientClient("catalog", settings.catalog_url, **common),
                               ResilientClient("inventory", settings.inventory_url, **common),
                               ResilientClient("payments", settings.payments_url, **common))
    # Réconciliation (ADR-012) : reprend les commandes restées pending
    reconciler = start_periodic("orders_reconcile", settings.reconcile_interval_s,
                                lambda: app.state.saga.reconcile_pending(settings.reconcile_pending_after_s, settings.reconcile_batch_size),
                                logger)
    yield
    await stop_periodic(reconciler)
    await app.state.pool.close()

app.router.lifespan_context = lifespan


@app.post("/v1/orders", status_code=201, dependencies=[require_role("admin", "service_account", scope="orders:create")])
async def create_order(body: CreateOrderRequest, idempotency_key: str = Header(..., min_length=8, max_length=64)):
    # Rejeu : code et corps de la première réponse (figés en base), même pour 402, 409 ou 503
    result = await app.state.saga.run(idempotency_key, body)
    return JSONResponse(result.body, status_code=result.http_status,
                        headers={"Idempotent-Replayed": "true"} if result.replayed else None)


@app.post("/v1/customers", status_code=201, dependencies=[require_role("admin", "service_account", scope="orders:create")])
async def create_customer(body: dict):
    try:
        cid = await app.state.pool.fetchval(
            "INSERT INTO customers (email, first_name, last_name, phone, country_code) VALUES ($1,$2,$3,$4,COALESCE($5,'FR')) RETURNING customer_id",
            body["email"].lower(), body["first_name"], body["last_name"], body.get("phone"), body.get("country_code"))
    except asyncpg.UniqueViolationError:
        raise ApiError(409, "EMAIL_TAKEN", "Email déjà utilisé") from None
    return {"customer_id": str(cid)}


@app.get("/v1/customers", dependencies=[require_role("admin", "service_account", scope="orders:create")])
async def find_customer(email: str):
    """Recherche par e-mail : la boutique rattache les commandes d'un invité ou d'un compte au même client."""
    row = await app.state.pool.fetchrow(
        "SELECT customer_id, email, first_name, last_name, country_code, created_at FROM customers WHERE email = $1", email.strip().lower())
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Client inconnu")
    return dict(row)


def encode_cursor(created_at: datetime, order_id: UUID) -> str:
    """Curseur opaque = position de la dernière ligne lue (created_at, order_id), en base64 URL."""
    return base64.urlsafe_b64encode(f"{created_at.isoformat()}|{order_id}".encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        created_at, order_id = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode().split("|")
        return datetime.fromisoformat(created_at), UUID(order_id)
    except (ValueError, UnicodeDecodeError):
        raise ApiError(422, "INVALID_CURSOR", "Curseur de pagination illisible : reprendre sans cursor") from None


@app.get("/v1/orders", dependencies=[require_role("admin", "analyst", "logistics", "service_account")])
async def list_orders(status: str | None = None, limit: int = 20, from_: datetime | None = Query(None, alias="from"),
                      customer_id: UUID | None = None, cursor: str | None = None):
    # from (contrat) : borne basse de created_at ; sans elle, les 30 derniers jours (tout l'historique pour un client).
    # Pagination par clé (created_at, order_id) : stable même si des commandes arrivent entre deux pages.
    limit = max(1, min(limit, 100))
    after_at, after_id = decode_cursor(cursor) if cursor else (None, None)
    rows = await app.state.pool.fetch(
        "SELECT o.order_id, o.order_ref, c.first_name || ' ' || c.last_name AS customer_name, o.status, "
        "o.total_cents, o.currency, o.created_at FROM orders o JOIN customers c USING (customer_id) "
        "WHERE ($1::order_status IS NULL OR o.status = $1::order_status) AND ($4::uuid IS NULL OR o.customer_id = $4) "
        "AND o.created_at >= COALESCE($3::timestamptz, CASE WHEN $4::uuid IS NULL THEN now() - interval '30 days' ELSE '-infinity' END) "
        "AND ($5::timestamptz IS NULL OR (o.created_at, o.order_id) < ($5::timestamptz, $6::uuid)) "
        "ORDER BY o.created_at DESC, o.order_id DESC LIMIT $2",
        status, limit + 1, from_, customer_id, after_at, after_id)   # une ligne de plus : y a-t-il une page suivante ?
    items = [dict(r) for r in rows[:limit]]
    more = len(rows) > limit
    return {"items": items, "next_cursor": encode_cursor(items[-1]["created_at"], items[-1]["order_id"]) if more else None}


@app.get("/v1/orders/{order_id}", dependencies=[require_role("admin", "analyst", "logistics", "service_account")])
async def get_order(order_id: UUID):
    return await _load(order_id)


@app.patch("/v1/orders/{order_id}/status")
async def change_status(order_id: UUID, body: StatusChangeRequest, p: Principal = require_role("admin", "logistics")):
    to_status, reason = body.to_status.value, (body.reason or "").strip()
    if to_status == "cancelled" and not reason:
        raise ApiError(422, "REASON_REQUIRED", "Une annulation exige un motif (reason)")
    async with app.state.pool.acquire() as conn:
        try:
            prev = await repo.change_status(conn, order_id, to_status, reason or f"manual_{to_status}", p.sub)
        except ApiError as e:
            if e.code == "INVALID_STATUS_TRANSITION":
                log(logger, logging.WARNING, "order_status_change_refused", category="audit", order_id=str(order_id),
                    to_status=to_status, user_sub=p.sub)
            raise
    log(logger, logging.INFO, "order_status_changed", category="audit", order_id=str(order_id), from_status=prev,
        to_status=to_status, reason=reason or None, user_sub=p.sub)
    return await _load(order_id)


@app.get("/v1/order-lines/exists", dependencies=[require_role("admin", "service_account", scope="orders:exists")])
async def product_was_ordered(product_id: str):
    found = await app.state.pool.fetchval("SELECT EXISTS (SELECT 1 FROM order_lines WHERE product_id = $1)", product_id)
    return {"ordered": found}


async def _load(order_id: UUID):
    order = await repo.load_order(app.state.pool, order_id)
    if order is None:
        raise ApiError(404, "NOT_FOUND", "Commande inconnue")
    return order
