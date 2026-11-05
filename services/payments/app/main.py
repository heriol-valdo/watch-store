"""Service Paiement (Python / FastAPI). Contrat : contracts/openapi/payments.v1.yaml.

Deux prestataires :
- simulation (par défaut) : refus si montant > PAYMENT_LIMIT_CENTS, ou si la carte se termine par 0000 (démo) ;
- Stripe en mode test, si STRIPE_SECRET_KEY (sk_test_...) est défini ET que la boutique envoie un payment method
  Stripe (pm_...) : PaymentIntent confirmé côté serveur, avec la même Idempotency-Key (jamais deux débits).

Entrées : POST /v1/payments (Idempotency-Key pay-<order_id> posée par la Saga d'Orders ; corps order_id, amount_cents,
  method, card_last4?, customer_id?, card_fingerprint?, stripe_payment_method?), GET /v1/payments?order_id=
  (réconciliation d'Orders) et GET /v1/payments/{id} ; rôles admin ou service_account avec le scope payments:charge.
Sorties : 201 captured, 402 refused (+ refusal_reason, ex. CARD_DECLINED_TEST, AMOUNT_OVER_LIMIT, INSUFFICIENT_FUNDS,
  AUTHENTICATION_REQUIRED), 200 sur rejeu d'un paiement capturé, 503 PAYMENT_PROVIDER_UNAVAILABLE si Stripe est
  injoignable ; champ provider (simulation | stripe) ; table payments.payments (customer_id, card_fingerprint,
  provider, provider_ref) et outbox payment_captured / payment_refused publiée par Debezium dans watchstore.payments.v1.
L'événement porte le client, l'empreinte de la carte et le montant : c'est ce que lit la détection de fraude
(streaming, FraudDetectionJob), en plus des jobs KPI, pic de refus et pic de commandes.
Règles : corps de POST validé contre ChargeRequest (généré du contrat) : champ manquant ou invalide -> 422
  VALIDATION_FAILED au format {code, message, trace_id} ; un seul paiement par Idempotency-Key (INSERT ... ON CONFLICT
  (idem_key) DO NOTHING : une requête concurrente reçoit le résultat déjà enregistré, 200 ou 402) ; card_last4, idem_key,
  empreinte et provider_ref ne sont jamais renvoyés.
"""
from contextlib import asynccontextmanager
from uuid import UUID

import asyncpg
import httpx
from fastapi import Header, Response
from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from watchstore_common.app_factory import BaseServiceSettings, create_app
from watchstore_common.errors import ApiError
from watchstore_common.events import write_outbox
from watchstore_common.security import require_role

from .contract_models import ChargeRequest

# Colonnes exposées (contrat, schéma Payment) : ni idem_key, ni card_last4, ni empreinte
PAYMENT_COLS = "payment_id, order_id, amount_cents, currency, method, status, refusal_reason, provider, created_at"
STRIPE_API = "https://api.stripe.com/v1"


class Settings(BaseServiceSettings):
    service_name: str = "payments"
    payment_limit_cents: int = 500000
    stripe_secret_key: str = ""


settings = Settings()
app = create_app(settings, title="WatchStore Payments API")


@asynccontextmanager
async def lifespan(_):
    app.state.pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=5)
    app.state.stripe = httpx.AsyncClient(base_url=STRIPE_API, timeout=httpx.Timeout(8.0, connect=3.0),
                                         auth=(settings.stripe_secret_key, "")) if settings.stripe_secret_key else None
    yield
    if app.state.stripe:
        await app.state.stripe.aclose()
    await app.state.pool.close()

app.router.lifespan_context = lifespan


def decide(amount_cents: int, card_last4: str | None) -> str | None:
    """Règle pure de la simulation, testée unitairement. Renvoie la raison du refus, ou None si accepté."""
    if card_last4 == "0000":
        return "CARD_DECLINED_TEST"
    if amount_cents > settings.payment_limit_cents:
        return "AMOUNT_OVER_LIMIT"
    return None


def stripe_outcome(status_code: int, body: dict) -> tuple[str | None, str | None, str | None]:
    """Réponse Stripe -> (raison du refus ou None, id du PaymentIntent, empreinte de la carte). Pure, testée."""
    if status_code >= 400:
        err = body.get("error", {})
        pi = err.get("payment_intent") or {}
        reason = (err.get("decline_code") or err.get("code") or "STRIPE_ERROR").upper()
        return reason, pi.get("id"), _fingerprint(pi)
    if body.get("status") == "succeeded":
        return None, body.get("id"), _fingerprint(body)
    # requires_action (3-D Secure) : pas d'interface pour l'authentifier depuis le serveur, on refuse proprement
    return "AUTHENTICATION_REQUIRED" if body.get("status") == "requires_action" else body.get("status", "UNKNOWN").upper(), body.get("id"), _fingerprint(body)


def _fingerprint(pi: dict) -> str | None:
    charge = pi.get("latest_charge")
    return ((charge or {}).get("payment_method_details") or {}).get("card", {}).get("fingerprint") if isinstance(charge, dict) else None


async def charge_stripe(body: dict, idempotency_key: str) -> tuple[str | None, str | None, str | None]:
    form = {"amount": body["amount_cents"], "currency": body.get("currency", "EUR").lower(), "payment_method": body["stripe_payment_method"],
            "confirm": "true", "automatic_payment_methods[enabled]": "true", "automatic_payment_methods[allow_redirects]": "never",
            "metadata[order_id]": body["order_id"], "expand[]": "latest_charge"}
    try:
        r = await app.state.stripe.post("/payment_intents", data=form, headers={"Idempotency-Key": idempotency_key})
    except httpx.HTTPError:
        raise ApiError(503, "PAYMENT_PROVIDER_UNAVAILABLE", "Stripe injoignable, rien n'a été débité", {"Retry-After": "5"}) from None
    return stripe_outcome(r.status_code, r.json())


def validate_charge(body: dict) -> None:
    """Corps de POST /v1/payments contrôlé contre ChargeRequest (contrat) : 422 au format d'erreur commun, jamais une 500."""
    try:
        ChargeRequest.model_validate(body)
    except ValidationError as exc:
        err = exc.errors()[0]
        field = ".".join(str(x) for x in err["loc"]) or "corps"
        what = "manquant" if err["type"] == "missing" else "invalide"
        raise ApiError(422, "VALIDATION_FAILED", f"Champ {field} {what}") from None


@app.post("/v1/payments", status_code=201, dependencies=[require_role("admin", "service_account", scope="payments:charge")])
async def charge(body: dict, response: Response, idempotency_key: str = Header(...)):
    validate_charge(body)
    async with app.state.pool.acquire() as conn:
        prev = await conn.fetchrow(f"SELECT {PAYMENT_COLS} FROM payments WHERE idem_key = $1", idempotency_key)
        if prev:   # idempotence : même clé, même résultat, aucun second appel au prestataire
            response.status_code = 200 if prev["status"] != "refused" else 402
            return jsonable_encoder(dict(prev))
    fingerprint = body.get("card_fingerprint")
    if app.state.stripe and body.get("stripe_payment_method"):
        provider = "stripe"
        reason, provider_ref, stripe_fp = await charge_stripe(body, idempotency_key)
        fingerprint = stripe_fp or fingerprint
    else:
        provider, provider_ref = "simulation", None
        reason = decide(body["amount_cents"], body.get("card_last4"))
    status = "refused" if reason else "captured"
    async with app.state.pool.acquire() as conn, conn.transaction():
        pay = await conn.fetchrow(
            "INSERT INTO payments (order_id, idem_key, amount_cents, method, status, refusal_reason, card_last4, "
            "customer_id, card_fingerprint, provider, provider_ref) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) "
            "ON CONFLICT (idem_key) DO NOTHING RETURNING payment_id, created_at",
            body["order_id"], idempotency_key, body["amount_cents"], body["method"], status, reason, body.get("card_last4"),
            body.get("customer_id"), fingerprint, provider, provider_ref)
        if pay is None:   # requête concurrente avec la même clé : on renvoie le résultat déjà enregistré
            prev = await conn.fetchrow(f"SELECT {PAYMENT_COLS} FROM payments WHERE idem_key = $1", idempotency_key)
            response.status_code = 200 if prev["status"] != "refused" else 402
            return jsonable_encoder(dict(prev))
        await write_outbox(conn, body["order_id"], "payment_refused" if reason else "payment_captured", "payments-service",
                           {"order_id": body["order_id"], "amount_cents": body["amount_cents"], "reason": reason,
                            "customer_id": body.get("customer_id"), "card_fingerprint": fingerprint,
                            "method": body["method"], "provider": provider})
    response.status_code = 402 if reason else 201
    return {"payment_id": str(pay["payment_id"]), "order_id": body["order_id"], "status": status, "refusal_reason": reason, "provider": provider}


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
