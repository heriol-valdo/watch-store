"""Boutique en ligne (site marchand) : API publique du navigateur, servie sous /api par le front storefront.

Le navigateur ne détient aucun jeton de la plateforme : ce service appelle les API internes avec le compte
technique svc-web (orders:create, fraud:read), dont la clé reste côté serveur.

- Catalogue : lecture GraphQL (produits actifs seulement), disponibilité lue au Stock.
- Commande : invité (e-mail seul) ou client connecté ; le client est retrouvé ou créé par son e-mail, donc un
  compte créé plus tard retrouve tout l'historique. La Saga de Commandes fait prix, réservation et paiement.
- Paiement jamais rejoué : la clé d'idempotence vient du navigateur (une par tentative de paiement) ; un double
  clic ou un rechargement renvoie la même commande, sans second débit (Commandes et Paiement la respectent).
- Fraude : avant de payer, l'état du client est lu au Dashboard (alertes du job Flink FraudDetectionJob) ;
  un client bloqué est refusé sans appel à la Saga. Limite de débit par adresse IP et par e-mail en plus.
- Comptes clients facultatifs, séparés des comptes de la console : mot de passe scrypt, session en cookie HttpOnly.

Entrées : requêtes HTTP du navigateur sous /api (relayées par Nginx du conteneur storefront, en-tête X-Real-IP) :
  GET /api/config, GET /api/products, GET /api/products/{id}, POST /api/checkout, GET /api/orders/lookup,
  POST /api/account/register|login|logout, GET /api/account/me, GET /api/account/orders ; cookie ws_session.
Sorties : JSON ; erreurs {code, message, trace_id} via ApiError (401, 402 PAYMENT_REFUSED, 403 PAYMENT_BLOCKED, 404, 409,
429, 502, 503 DEPENDENCY_UNAVAILABLE).
Appels sortants (ResilientClient : retry, disjoncteur, bulkhead ; jeton svc-web obtenu auprès d'Auth /v1/auth/token) :
  Catalog POST /v1/catalog/graphql (products, productsByIds), Inventory GET /v1/inventory/{id},
  Orders GET/POST /v1/customers, POST /v1/orders (Idempotency-Key web-<checkout_id>), GET /v1/orders, GET /v1/orders/{id},
  Dashboard GET /v1/fraud/customers/{id}.
Données propres : PostgreSQL schéma shop (rôle svc_shop) : tables accounts et sessions (data/databases/postgres/sql/11_shop.sql).
Aucun événement Kafka produit ; la limite de débit (deque en mémoire, clés inactives depuis 10 min purgées chaque minute)
est propre à chaque réplica. Suivi et historique : toutes les commandes du client (pages de 100 d'Orders suivies par
next_cursor, 5 000 au plus). Contrat : contracts/openapi/shop.v1.yaml (modèles générés app/contract_models.py, non importés).
"""
import hashlib
import hmac
import logging
import secrets
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

import asyncpg
from fastapi import Cookie, Request, Response
from pydantic import BaseModel, EmailStr, Field
from watchstore_common.app_factory import BaseServiceSettings, create_app
from watchstore_common.errors import ApiError
from watchstore_common.logs import log
from watchstore_common.resilience import ResilientClient
from watchstore_common.service_token import ServiceTokenProvider

logger = logging.getLogger("shop")
COOKIE = "ws_session"


class Settings(BaseServiceSettings):
    service_name: str = "shop"
    auth_url: str = "http://auth:8000"
    orders_url: str = "http://orders:8000"
    catalog_url: str = "http://catalog:8000"
    inventory_url: str = "http://inventory:8000"
    dashboard_url: str = "http://dashboard:8000"
    svc_client_id: str = "svc-web"
    svc_api_key: str = ""
    stripe_publishable_key: str = ""     # pk_test_... ; vide = paiement simulé
    session_days: int = 30
    cookie_secure: bool = False          # True derrière HTTPS
    checkout_per_ip_per_10min: int = 20
    checkout_per_email_per_10min: int = 8


settings = Settings()
app = create_app(settings, title="WatchStore Shop API")


@asynccontextmanager
async def lifespan(_):
    tokens = ServiceTokenProvider(settings.auth_url, settings.svc_client_id, settings.svc_api_key)
    common = dict(connect_timeout=0.5, read_timeout=8.0, max_retries=1, failure_threshold=5, reset_timeout_s=15.0,
                  max_concurrency=40, token_provider=tokens)
    app.state.pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=5)
    app.state.orders = ResilientClient("orders", settings.orders_url, **common)
    app.state.catalog = ResilientClient("catalog", settings.catalog_url, **common)
    app.state.inventory = ResilientClient("inventory", settings.inventory_url, **common)
    app.state.dashboard = ResilientClient("dashboard", settings.dashboard_url, **common)
    yield
    await app.state.pool.close()

app.router.lifespan_context = lifespan


# ---------------------------------------------------------------- catalogue

PRODUCT_FIELDS = """productId name brand collectionName category gender description tags
  price { cents currency } currentPrice { cents currency }
  images { role alt url(width: 1200) }
  attributes { __typename
    ... on AutomaticAttributes { calibre reserveMarcheH etancheiteM diametreMm materiauBoitier verre }
    ... on QuartzAttributes { typePile etancheiteM diametreMm materiauBoitier verre bracelet }
    ... on SmartAttributes { autonomieJours os capteurs compatibilite etancheiteAtm ecran }
    ... on StrapAttributes { largeurMm matiere boucle couleur } }"""
LIST_QUERY = f"""query($filter: ProductFilter, $sort: ProductSort) {{
  products(filter: $filter, sort: $sort, first: 100) {{ totalCount edges {{ node {{ {PRODUCT_FIELDS} }} }} }} }}"""
ONE_QUERY = f"""query($ids: [ID!]!) {{ productsByIds(productIds: $ids) {{ status {PRODUCT_FIELDS} }} }}"""
SORTS = {"nouveautes": "NEWEST", "prix-croissant": "PRICE_ASC", "prix-decroissant": "PRICE_DESC", "nom": "NAME_ASC"}


async def gql(query: str, variables: dict) -> dict:
    r = await app.state.catalog.request("POST", "/v1/catalog/graphql", idempotent=True, json={"query": query, "variables": variables})
    body = r.json()
    if r.status_code != 200 or body.get("errors"):
        log(logger, logging.WARNING, "catalog_error", status=r.status_code, errors=str(body.get("errors"))[:300])
        raise ApiError(502, "CATALOG_ERROR", "Le catalogue est momentanément indisponible")
    return body["data"]


async def available(product_id: str) -> int:
    r = await app.state.inventory.request("GET", f"/v1/inventory/{product_id}", idempotent=True)
    return sum(max(0, row.get("available", 0)) for row in r.json()) if r.status_code == 200 else 0


@app.get("/api/config")
async def config():
    return {"stripe_publishable_key": settings.stripe_publishable_key or None,
            "payment_provider": "stripe" if settings.stripe_publishable_key else "simulation"}


@app.get("/api/products")
async def products(category: str | None = None, search: str | None = None, sort: str = "nouveautes"):
    flt: dict = {"status": "ACTIVE"}
    if category:
        flt["category"] = category.upper()
    if search and search.strip():
        flt["search"] = search.strip()[:80]
    data = await gql(LIST_QUERY, {"filter": flt, "sort": SORTS.get(sort, "NEWEST")})
    return {"items": [e["node"] for e in data["products"]["edges"]], "total": data["products"]["totalCount"]}


@app.get("/api/products/{product_id}")
async def product(product_id: str):
    data = await gql(ONE_QUERY, {"ids": [product_id]})
    p = next((x for x in data["productsByIds"] if x and x.get("status") == "ACTIVE"), None)
    if p is None:
        raise ApiError(404, "NOT_FOUND", "Cette montre n'est plus disponible")
    p["available"] = await available(product_id)
    return p


# ---------------------------------------------------------------- comptes clients (facultatifs)

def hash_password(pwd: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${salt.hex()}${hashlib.scrypt(pwd.encode(), salt=salt, n=2**14, r=8, p=1).hex()}"


def check_password(pwd: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        return hmac.compare_digest(hashlib.scrypt(pwd.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex(), digest)
    except ValueError:
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Register(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=10, max_length=200)]
    first_name: Annotated[str, Field(min_length=1, max_length=80)]
    last_name: Annotated[str, Field(min_length=1, max_length=80)]


class Login(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(max_length=200)]


async def open_session(response: Response, account_id: UUID) -> None:
    token = secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(days=settings.session_days)
    await app.state.pool.execute("INSERT INTO sessions (token_hash, account_id, expires_at) VALUES ($1,$2,$3)", token_hash(token), account_id, expires)
    response.set_cookie(COOKIE, token, max_age=settings.session_days * 86400, httponly=True, samesite="lax", secure=settings.cookie_secure, path="/")


async def current_account(session: str | None) -> asyncpg.Record | None:
    if not session:
        return None
    return await app.state.pool.fetchrow(
        "SELECT a.account_id, a.email, a.first_name, a.last_name, a.created_at FROM sessions s JOIN accounts a USING (account_id) "
        "WHERE s.token_hash = $1 AND s.expires_at > now()", token_hash(session))


def public(acc: asyncpg.Record) -> dict:
    return {"email": acc["email"], "first_name": acc["first_name"], "last_name": acc["last_name"], "created_at": acc["created_at"]}


@app.post("/api/account/register", status_code=201)
async def register(body: Register, request: Request, response: Response):
    limit(request, str(body.email), "register")
    try:
        acc = await app.state.pool.fetchrow(
            "INSERT INTO accounts (email, password_hash, first_name, last_name) VALUES ($1,$2,$3,$4) "
            "RETURNING account_id, email, first_name, last_name, created_at",
            str(body.email).lower(), hash_password(body.password), body.first_name.strip(), body.last_name.strip())
    except asyncpg.UniqueViolationError:
        raise ApiError(409, "EMAIL_TAKEN", "Un compte existe déjà avec cet e-mail : connectez-vous") from None
    await open_session(response, acc["account_id"])
    log(logger, logging.INFO, "account_created")
    return public(acc)


@app.post("/api/account/login")
async def login(body: Login, request: Request, response: Response):
    limit(request, str(body.email), "login")
    acc = await app.state.pool.fetchrow("SELECT * FROM accounts WHERE email = $1", str(body.email).lower())
    if acc is None or not check_password(body.password, acc["password_hash"]):
        raise ApiError(401, "BAD_CREDENTIALS", "E-mail ou mot de passe incorrect")
    await open_session(response, acc["account_id"])
    return public(acc)


@app.post("/api/account/logout", status_code=204)
async def logout(response: Response, ws_session: str | None = Cookie(None)):
    if ws_session:
        await app.state.pool.execute("DELETE FROM sessions WHERE token_hash = $1", token_hash(ws_session))
    response.delete_cookie(COOKIE, path="/")


@app.get("/api/account/me")
async def me(ws_session: str | None = Cookie(None)):
    acc = await current_account(ws_session)
    if acc is None:
        raise ApiError(401, "NOT_SIGNED_IN", "Non connecté")
    return public(acc)


@app.get("/api/account/orders")
async def my_orders(ws_session: str | None = Cookie(None)):
    acc = await current_account(ws_session)
    if acc is None:
        raise ApiError(401, "NOT_SIGNED_IN", "Non connecté")
    cid = await find_customer(acc["email"])
    if cid is None:
        return {"items": []}
    return {"items": [{k: o[k] for k in ("order_id", "order_ref", "status", "total_cents", "currency", "created_at")}
                      async for o in customer_orders(cid)]}


# ---------------------------------------------------------------- commande et paiement

class Line(BaseModel):
    product_id: Annotated[str, Field(pattern=r"^WS-[0-9]{6}$")]
    quantity: Annotated[int, Field(ge=1, le=10)]


class Card(BaseModel):
    method: Literal["card"] = "card"
    card_last4: Annotated[str | None, Field(pattern=r"^[0-9]{4}$")] = None
    card_fingerprint: Annotated[str | None, Field(pattern=r"^[0-9a-f]{64}$")] = None
    stripe_payment_method: Annotated[str | None, Field(pattern=r"^pm_[A-Za-z0-9_]{1,250}$")] = None


class Checkout(BaseModel):
    checkout_id: UUID                                   # une par tentative, générée par le navigateur
    email: EmailStr
    first_name: Annotated[str, Field(min_length=1, max_length=80)]
    last_name: Annotated[str, Field(min_length=1, max_length=80)]
    country_code: Annotated[str, Field(pattern=r"^[A-Z]{2}$")] = "FR"
    phone: Annotated[str | None, Field(max_length=30)] = None
    lines: Annotated[list[Line], Field(min_length=1, max_length=20)]
    payment: Card


WINDOW_S = 600                      # fenêtre glissante de la limite de débit (10 min)
PURGE_EVERY_S = 60                  # balayage des clés inactives au plus une fois par minute
_hits: dict[str, deque] = defaultdict(deque)
_last_purge = 0.0


def _purge(now: float) -> None:
    """Oublie les clés (IP, e-mail) sans tentative depuis WINDOW_S : la mémoire ne garde que le trafic récent."""
    global _last_purge
    if now - _last_purge < PURGE_EVERY_S:
        return
    _last_purge = now
    for key in [k for k, q in _hits.items() if not q or now - q[-1] > WINDOW_S]:
        del _hits[key]


def limit(request: Request, email: str, action: str) -> None:
    """Anti-rafale en mémoire (par réplica) : complète les règles Flink, qui voient l'historique complet."""
    now = time.monotonic()
    _purge(now)
    ip = request.headers.get("x-real-ip") or (request.client.host if request.client else "?")
    for key, cap in ((f"{action}:ip:{ip}", settings.checkout_per_ip_per_10min), (f"{action}:mail:{email.lower()}", settings.checkout_per_email_per_10min)):
        q = _hits[key]
        while q and now - q[0] > WINDOW_S:
            q.popleft()
        if len(q) >= cap:
            log(logger, logging.WARNING, "rate_limited", action=action)
            raise ApiError(429, "TOO_MANY_ATTEMPTS", "Trop de tentatives : réessayez dans quelques minutes", {"Retry-After": "120"})
        q.append(now)


async def find_customer(email: str) -> str | None:
    r = await app.state.orders.request("GET", "/v1/customers", idempotent=True, params={"email": email})
    return r.json()["customer_id"] if r.status_code == 200 else None


MAX_ORDER_PAGES = 50                # garde-fou : 50 pages de 100, soit 5 000 commandes par client au plus


async def customer_orders(cid: str) -> AsyncIterator[dict]:
    """Toutes les commandes d'un client, de la plus récente à la plus ancienne : suit next_cursor d'Orders
    (GET /v1/orders?customer_id=, pages de 100) au lieu de s'arrêter aux 100 dernières."""
    params: dict = {"customer_id": cid, "limit": 100}
    for _ in range(MAX_ORDER_PAGES):
        r = await app.state.orders.request("GET", "/v1/orders", idempotent=True, params=params)
        if r.status_code != 200:
            raise ApiError(502, "ORDER_ERROR", "Historique des commandes momentanément indisponible")
        page = r.json()
        for o in page["items"]:
            yield o
        if not page.get("next_cursor"):
            return
        params = {**params, "cursor": page["next_cursor"]}


async def customer_for(body: Checkout) -> str:
    if cid := await find_customer(str(body.email)):
        return str(cid)
    r = await app.state.orders.request("POST", "/v1/customers", idempotent=False, json={
        "email": str(body.email), "first_name": body.first_name, "last_name": body.last_name,
        "phone": body.phone, "country_code": body.country_code})
    if r.status_code == 409:                                   # créé entre-temps par une requête concurrente
        return str(await find_customer(str(body.email)))
    if r.status_code != 201:
        raise ApiError(502, "CUSTOMER_ERROR", "Impossible d'enregistrer vos coordonnées")
    return r.json()["customer_id"]


@app.post("/api/checkout", status_code=201)
async def checkout(body: Checkout, request: Request, response: Response):
    limit(request, str(body.email), "checkout")
    cid = await customer_for(body)
    fraud = await app.state.dashboard.request("GET", f"/v1/fraud/customers/{cid}", idempotent=True)
    if fraud.status_code == 200 and fraud.json().get("blocked"):
        log(logger, logging.WARNING, "checkout_blocked_fraud", customer_id=cid)
        raise ApiError(403, "PAYMENT_BLOCKED", "Paiement temporairement bloqué pour votre sécurité. Contactez notre service client.")
    r = await app.state.orders.request(
        "POST", "/v1/orders", idempotent=True,            # même clé = même réponse : le retry ne débite jamais deux fois
        headers={"Idempotency-Key": f"web-{body.checkout_id}"},
        json={"customer_id": cid, "lines": [ln.model_dump() for ln in body.lines], "payment": body.payment.model_dump(exclude_none=True)})
    data = r.json()
    if r.status_code in (201, 202):
        response.status_code = r.status_code
        return {"order_id": data["order_id"], "order_ref": data["order_ref"], "status": data["status"], "total_cents": data["total_cents"]}
    if r.status_code == 402:
        raise ApiError(402, "PAYMENT_REFUSED", "Votre paiement a été refusé. Vérifiez votre carte ou essayez-en une autre.")
    if r.status_code == 409:
        code = data.get("code", "CONFLICT")
        msg = {"INSUFFICIENT_STOCK": "Une montre de votre panier n'est plus disponible en quantité suffisante.",
               "PRODUCT_UNAVAILABLE": "Une montre de votre panier n'est plus en vente.",
               "IDEMPOTENCY_IN_PROGRESS": "Votre paiement est déjà en cours de traitement."}.get(code, "Commande impossible pour le moment.")
        raise ApiError(409, code, msg)
    raise ApiError(502, "ORDER_ERROR", "Commande impossible pour le moment, réessayez dans un instant.")


@app.get("/api/orders/lookup")
async def lookup(email: str, ref: str, request: Request):
    """Suivi d'une commande sans compte : l'e-mail ET la référence doivent correspondre."""
    limit(request, email, "lookup")
    cid = await find_customer(email)
    if cid:
        hit = None
        async for o in customer_orders(cid):            # s'arrête dès que la référence est trouvée
            if o["order_ref"].upper() == ref.strip().upper():
                hit = o
                break
        if hit:
            d = (await app.state.orders.request("GET", f"/v1/orders/{hit['order_id']}", idempotent=True)).json()
            return {k: d.get(k) for k in ("order_ref", "status", "total_cents", "currency", "created_at", "lines", "history")}
    raise ApiError(404, "NOT_FOUND", "Aucune commande ne correspond à cet e-mail et cette référence")
