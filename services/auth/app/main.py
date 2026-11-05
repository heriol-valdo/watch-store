"""Service Auth (Python / FastAPI), point d'entrée HTTP. Contrat : contracts/openapi/auth.v1.yaml (ADR-013).

Entrées : /v1/auth/* (login, token, refresh : publiques via Traefik, middleware rate-limit seulement ; verify appelé par
Traefik ForwardAuth ; me) et /v1/admin/* (rôle admin, middleware api-chain).
Sorties : JWT RS256 (tokens.py), refresh token opaque à usage unique, en-têtes X-User-Sub / X-User-Roles pour Traefik.
Interagit avec : PostgreSQL schéma auth (store.py, rôle svc_auth), Redis (ratelimit.py), clé privée /run/secrets/jwt_private.pem.
Règles : 5 tentatives de connexion par minute et par email + IP du client (429 ; IP réelle lue dans X-Forwarded-For posé
par Traefik, grâce à FORWARDED_ALLOW_IPS dans compose.yaml) ; même message d'erreur que le compte existe ou non ;
mot de passe de 12 caractères minimum ; garde-fou SELF_LOCKOUT (409) : un admin ne peut ni retirer son rôle admin,
ni désactiver ni supprimer son propre compte.
Chaque événement de sécurité est journalisé avec category="audit" : le collecteur de logs
l'envoie dans le journal d'audit infalsifiable du service Logs (ADR-020)."""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg
import redis.asyncio as aioredis
from fastapi import Depends, Request, Response
from watchstore_common.app_factory import create_app
from watchstore_common.errors import ApiError
from watchstore_common.logs import log
from watchstore_common.security import Principal, current_principal, require_role

from .config import Settings
from .passwords import fingerprint, hash_secret, verify_secret
from .ratelimit import LoginRateLimiter
from .store import UserStore
from .tokens import TokenIssuer, new_refresh_token

settings = Settings()
app = create_app(settings, title="WatchStore Auth API")
logger = logging.getLogger("auth")
ROLES = {"admin", "catalog_manager", "analyst", "logistics", "service_account"}


@asynccontextmanager
async def lifespan(_):
    pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=10)
    app.state.store = UserStore(pool)
    app.state.issuer = TokenIssuer(Path(settings.jwt_private_key_path).read_text(), settings.jwt_key_id, settings.jwt_access_ttl_seconds)
    app.state.limiter = LoginRateLimiter(aioredis.from_url(settings.redis_url), settings.login_max_attempts, settings.login_window_seconds)
    yield
    await pool.close()

app.router.lifespan_context = lifespan


async def _with_refresh(user_id, roles: list[str]) -> dict:
    token = new_refresh_token()
    await app.state.store.store_refresh(user_id, fingerprint(token), settings.refresh_ttl_seconds)
    return {**app.state.issuer.issue(str(user_id), roles), "refresh_token": token}


@app.post("/v1/auth/login")
async def login(body: dict, request: Request):
    email = str(body.get("email", "")).lower()
    if not await app.state.limiter.allow(f"{email}|{request.client.host if request.client else '-'}"):
        log(logger, logging.WARNING, "login_rate_limited", category="audit", user_sub=email)
        raise ApiError(429, "TOO_MANY_ATTEMPTS", "Trop de tentatives, réessayez plus tard")
    user = await app.state.store.find_active_by_email(email)
    # Même message que l'email existe ou non : on ne révèle pas quels comptes existent.
    if user is None or not verify_secret(str(body.get("password", "")), user["password_hash"]):
        await app.state.store.log_denial(email or None, 401, "POST", "/v1/auth/login", "bad_credentials")
        log(logger, logging.WARNING, "login_failed", category="audit", user_sub=email or None, http_code=401)
        raise ApiError(401, "UNAUTHENTICATED", "Identifiants invalides")
    await app.state.store.touch_login(user["user_id"])
    log(logger, logging.INFO, "login_succeeded", category="audit", user_sub=str(user["user_id"]))
    return await _with_refresh(user["user_id"], user["roles"])


@app.post("/v1/auth/token")
async def service_token(body: dict):
    client = await app.state.store.find_service_client(str(body.get("client_id", "")))
    if client is None or not verify_secret(str(body.get("api_key", "")), client["api_key_hash"]):
        log(logger, logging.WARNING, "service_token_refused", category="audit", user_sub=body.get("client_id"), http_code=401)
        raise ApiError(401, "UNAUTHENTICATED", "Client inconnu ou clé invalide")
    return app.state.issuer.issue(f"svc:{body['client_id']}", ["service_account"], list(client["allowed_scopes"]))


@app.post("/v1/auth/refresh")
async def refresh(body: dict):
    user_id = await app.state.store.consume_refresh(fingerprint(str(body.get("refresh_token", ""))))
    if user_id is None:
        raise ApiError(401, "UNAUTHENTICATED", "Refresh token invalide, expiré ou révoqué")
    return await _with_refresh(user_id, await app.state.store.roles(user_id))


@app.get("/v1/auth/verify")
async def verify(principal: Principal = Depends(current_principal)):
    """Appelé par Traefik (ForwardAuth). Un refus 401 est journalisé par la bibliothèque commune."""
    return Response(status_code=200, headers={"X-User-Sub": principal.sub, "X-User-Roles": ",".join(sorted(principal.roles))})


@app.get("/v1/auth/me")
async def me(principal: Principal = Depends(current_principal)):
    # Comptes humains : profil complet (en-tête du front) ; comptes techniques : sub et rôles seulement
    user = await app.state.store.get_user(principal.sub) if len(principal.sub) == 36 else None
    return {"sub": principal.sub, "roles": sorted(principal.roles),
            **({k: user[k] for k in ("email", "display_name", "created_at", "last_login_at")} if user else {})}


@app.post("/v1/admin/users", status_code=201)
async def create_user(body: dict, admin: Principal = require_role("admin")):
    if len(str(body.get("password", ""))) < 12:
        raise ApiError(422, "VALIDATION_FAILED", "Mot de passe de 12 caractères minimum")
    if not set(body.get("roles", [])) <= ROLES:
        raise ApiError(422, "VALIDATION_FAILED", "Rôle inconnu")
    uid = await app.state.store.create_user(body["email"].lower(), body["display_name"], hash_secret(body["password"]), body["roles"], admin.sub)
    log(logger, logging.INFO, "admin_user_created", category="audit", user_sub=admin.sub, target=str(uid), roles=body["roles"])
    return {"user_id": str(uid)}


@app.post("/v1/admin/roles")
async def set_role(body: dict, admin: Principal = require_role("admin")):
    if body.get("role") not in ROLES or body.get("action") not in ("grant", "revoke"):
        raise ApiError(422, "VALIDATION_FAILED", "Rôle ou action invalide")
    if body["user_id"] == admin.sub and body["role"] == "admin" and body["action"] == "revoke":
        raise ApiError(409, "SELF_LOCKOUT", "Un administrateur ne peut pas retirer son propre rôle admin")
    await app.state.store.set_role(body["user_id"], body["role"], body["action"] == "grant", admin.sub)
    log(logger, logging.INFO, "admin_role_changed", category="audit", user_sub=admin.sub, target=body["user_id"],
        role=body["role"], action=body["action"])
    return {"user_id": body["user_id"], "roles": await app.state.store.roles(body["user_id"])}


@app.get("/v1/admin/users")
async def list_users(_: Principal = require_role("admin")):
    return await app.state.store.list_users()


@app.patch("/v1/admin/users/{user_id}")
async def update_user(user_id: str, body: dict, admin: Principal = require_role("admin")):
    active, name = body.get("is_active"), body.get("display_name")
    if active is None and not name:
        raise ApiError(422, "VALIDATION_FAILED", "Rien à modifier (is_active ou display_name)")
    if user_id == admin.sub and active is False:
        raise ApiError(409, "SELF_LOCKOUT", "Un administrateur ne peut pas désactiver son propre compte")
    if not await app.state.store.update_user(user_id, active, name):
        raise ApiError(404, "NOT_FOUND", "Utilisateur introuvable")
    log(logger, logging.INFO, "admin_user_updated", category="audit", user_sub=admin.sub, target=user_id, is_active=active, display_name=name)
    return {"user_id": user_id, "is_active": active, "display_name": name}


@app.delete("/v1/admin/users/{user_id}", status_code=204)
async def delete_user(user_id: str, admin: Principal = require_role("admin")):
    if user_id == admin.sub:
        raise ApiError(409, "SELF_LOCKOUT", "Un administrateur ne peut pas supprimer son propre compte")
    user = await app.state.store.get_user(user_id)
    if not user or not await app.state.store.delete_user(user_id):
        raise ApiError(404, "NOT_FOUND", "Utilisateur introuvable")
    log(logger, logging.INFO, "admin_user_deleted", category="audit", user_sub=admin.sub, target=user_id, email=user["email"])
    return Response(status_code=204)


@app.post("/v1/admin/users/{user_id}/password", status_code=204)
async def reset_password(user_id: str, body: dict, admin: Principal = require_role("admin")):
    if len(str(body.get("password", ""))) < 12:
        raise ApiError(422, "VALIDATION_FAILED", "Mot de passe de 12 caractères minimum")
    if not await app.state.store.set_password(user_id, hash_secret(body["password"])):
        raise ApiError(404, "NOT_FOUND", "Utilisateur introuvable")
    log(logger, logging.INFO, "admin_password_reset", category="audit", user_sub=admin.sub, target=user_id)
    return Response(status_code=204)


@app.get("/v1/admin/roles")
async def list_roles(_: Principal = require_role("admin")):
    return await app.state.store.list_roles()


@app.get("/v1/admin/clients")
async def list_clients(_: Principal = require_role("admin")):
    """Comptes techniques (service à service) et leurs scopes ; la clé n'est jamais renvoyée."""
    return await app.state.store.list_clients()


@app.get("/v1/admin/denials")
async def list_denials(limit: int = 50, _: Principal = require_role("admin")):
    """Derniers échecs de connexion (401 bad_credentials de /v1/auth/login), écrits dans auth.access_denials.

    Les refus 401/403 de la vérification des jetons (libs/python security.py, PHP, Traefik) n'y sont pas : ils sont
    journalisés « access_denied » (category=audit) et consultables dans le journal d'audit du service Logs (/v1/audit)."""
    return await app.state.store.list_denials(max(1, min(limit, 200)))
