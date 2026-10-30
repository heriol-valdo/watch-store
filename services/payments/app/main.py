"""Service Paiement simulé (Python / FastAPI). Contrat : contracts/openapi/payments.v1.yaml.
Refus si montant > PAYMENT_LIMIT_CENTS, ou si la carte se termine par 0000 (déclencheur de démo)."""
from contextlib import asynccontextmanager
from uuid import UUID

import asyncpg
from fastapi import Header, Response
from fastapi.encoders import jsonable_encoder
from watchstore_common.app_factory import BaseServiceSettings, create_app
from watchstore_common.errors import ApiError
from watchstore_common.events import write_outbox
from watchstore_common.security import require_role

# Colonnes exposées (contrat, schéma Payment) : ni idem_key ni card_last4
PAYMENT_COLS = "payment_id, order_id, amount_cents, currency, method, status, refusal_reason, created_at"


class Settings(BaseServiceSettings):
    service_name: str = "payments"
    payment_limit_cents: int = 500000


settings = Settings()
app = create_app(settings, title="WatchStore Payments API")


@asynccontextmanager
async def lifespan(_):
    app.state.pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=5)
    yield
    await app.state.pool.close()

app.router.lifespan_context = lifespan


def decide(amount_cents: int, card_last4: str | None) -> str | None:
    """Règle pure, testée unitairement. Renvoie la raison du refus, ou None si accepté."""
    if card_last4 == "0000":
        return "CARD_DECLINED_TEST"
    if amount_cents > settings.payment_limit_cents:
        return "AMOUNT_OVER_LIMIT"
    return None


@app.post("/v1/payments", status_code=201, dependencies=[require_role("admin", "service_account", scope="payments:charge")])
async def charge(body: dict, response: Response, idempotency_key: str = Header(...)):
    async with app.state.pool.acquire() as conn:
        prev = await conn.fetchrow(f"SELECT {PAYMENT_COLS} FROM payments WHERE idem_key = $1", idempotency_key)
        if prev:
            response.status_code = 200 if prev["status"] != "refused" else 402
            return jsonable_encoder(dict(prev))
        reason = decide(body["amount_cents"], body.get("card_last4"))
        status = "refused" if reason else "captured"
        async with conn.transaction():
            pay = await conn.fetchrow(
                "INSERT INTO payments (order_id, idem_key, amount_cents, method, status, refusal_reason, card_last4) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7) RETURNING payment_id, created_at",
                body["order_id"], idempotency_key, body["amount_cents"], body["method"], status, reason, body.get("card_last4"))
            await write_outbox(conn, body["order_id"], "payment_refused" if reason else "payment_captured", "payments-service",
                               {"order_id": body["order_id"], "amount_cents": body["amount_cents"], "reason": reason})
    response.status_code = 402 if reason else 201
    return {"payment_id": str(pay["payment_id"]), "order_id": body["order_id"], "status": status, "refusal_reason": reason}


# Lecture : même scope que l'encaissement (svc-orders n'a que payments:charge, cf. docs/security/rbac_matrix.md)
@app.get("/v1/payments", dependencies=[require_role("admin", "service_account", scope="payments:charge")])
async def payments_of_order(order_id: UUID):
    rows = await app.state.pool.fetch(f"SELECT {PAYMENT_COLS} FROM payments WHERE order_id = $1 ORDER BY created_at", order_id)
    return {"items": jsonable_encoder([dict(r) for r in rows])}


@app.get("/v1/payments/{payment_id}", dependencies=[require_role("admin", "service_account", scope="payments:charge")])
async def get_payment(payment_id: UUID):
    row = await app.state.pool.fetchrow(f"SELECT {PAYMENT_COLS} FROM payments WHERE payment_id = $1", payment_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Paiement inconnu")
    return jsonable_encoder(dict(row))
