"""Données de démonstration du service Auth (make seed). Idempotent.
Mots de passe et clés lus dans l'environnement (.env), jamais dans le dépôt. Stockés hachés (bcrypt)."""
import asyncio
import os

import asyncpg

from .passwords import hash_secret

SERVICE_CLIENTS = {   # scopes : docs/security/rbac_matrix.md
    "svc-orders": ("SVC_ORDERS_API_KEY", ["catalog:read", "inventory:reserve", "payments:charge"]),
    "svc-catalog": ("SVC_CATALOG_API_KEY", ["inventory:init", "orders:exists"]),
    "svc-web": ("SVC_WEB_API_KEY", ["orders:create", "fraud:read"]),   # site marchand (boutique) et générateur de trafic
}


async def main() -> None:
    conn = await asyncpg.connect(os.environ["DATABASE_URL"])
    demo = os.environ["DEMO_PASSWORD"]
    for role in ("admin", "catalog_manager", "analyst", "logistics"):
        email = f"{role}@watchstore.local"
        await conn.execute("INSERT INTO users (email, display_name, password_hash) VALUES ($1, $2, $3) ON CONFLICT (email) DO NOTHING",
                           email, role.replace("_", " ").title(), hash_secret(demo))
        await conn.execute("INSERT INTO user_roles (user_id, role_id) SELECT u.user_id, r.role_id FROM users u, roles r "
                           "WHERE u.email = $1 AND r.name = $2 ON CONFLICT DO NOTHING", email, role)
        print(f"utilisateur {email} ({role})")
    for client_id, (env, scopes) in SERVICE_CLIENTS.items():
        await conn.execute("INSERT INTO service_clients (client_id, api_key_hash, allowed_scopes) VALUES ($1, $2, $3) "
                           "ON CONFLICT (client_id) DO UPDATE SET api_key_hash = EXCLUDED.api_key_hash, allowed_scopes = EXCLUDED.allowed_scopes",
                           client_id, hash_secret(os.environ[env]), scopes)
        print(f"compte technique {client_id}")
    await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
