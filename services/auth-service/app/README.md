# services/auth-service/app : code du service Auth

## 1. Présentation et rôle

Paquet Python `app`, chargé par uvicorn (`app.main:app`, port 8000) dans l'image `docker/images/python`.
Il contient toute la logique d'Auth : routes HTTP, émission des JWT RS256, hachage des secrets, limitation des
tentatives de connexion, accès au schéma PostgreSQL `auth` et script de données de démonstration.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  T["Traefik / services"] -->|"HTTP"| MAIN["main.py"]
  MAIN --> CFG["config.py"]
  MAIN --> TOK["tokens.py"]
  MAIN --> PWD["passwords.py"]
  MAIN --> RL["ratelimit.py"] -->|"Redis"| R[("Redis")]
  MAIN --> ST["store.py"] -->|"SQL"| PG[("PostgreSQL auth")]
  SEED["seed.py"] --> PWD
  SEED -->|"SQL"| PG
  MAIN --> LIB["watchstore_common<br/>app_factory, security, errors, logs"]
```

Entrant : requêtes HTTP (Traefik, ForwardAuth, appels directs d'orders et de catalog). Sortant : PostgreSQL (asyncpg),
Redis, logs JSON sur stdout, clé privée lue sur disque.

## 3. Structure détaillée

```
app/
├── __init__.py
├── main.py
├── config.py
├── store.py
├── tokens.py
├── passwords.py
├── ratelimit.py
├── seed.py
└── contract_models.py
```

| Fichier | Rôle |
|---|---|
| `__init__.py` | Marque le paquet ; docstring seulement. |
| `main.py` | **Point d'entrée** : `create_app`, lifespan (pool asyncpg, `TokenIssuer`, `LoginRateLimiter`), toutes les routes `/v1/auth/*` et `/v1/admin/*`. |
| `config.py` | `Settings` (pydantic-settings) : Redis, clé privée, `kid`, durées, seuils de tentatives. |
| `store.py` | `UserStore` : seul module qui écrit du SQL (tables sans préfixe, `search_path = auth`). |
| `tokens.py` | `TokenIssuer.issue()` (JWT RS256) et `new_refresh_token()`. |
| `passwords.py` | `hash_secret`, `verify_secret` (bcrypt coût 12, `$2y$` accepté), `fingerprint` (SHA-256). |
| `ratelimit.py` | `LoginRateLimiter` : compteur Redis à fenêtre fixe. |
| `seed.py` | Script `python -m app.seed` lancé par le conteneur `seed-auth` : comptes de démonstration et comptes techniques. |
| `contract_models.py` | **Généré** depuis `contracts/openapi/auth.v1.yaml` ; non importé par le code ; vérifié par la CI. Ne pas modifier. |

## 4. Fonctionnement technique et fonctionnel

- `main.py` crée l'application avec `watchstore_common.app_factory.create_app` : logs JSON, `/healthz`, `/metrics`,
  traces, format d'erreur `{code, message, trace_id}` et vérificateur JWT (clé publique).
- Le **lifespan** ouvre le pool PostgreSQL (1 à 10 connexions), lit la clé privée et ouvre Redis.
- `_with_refresh()` émet le couple jeton d'accès + refresh token (empreinte stockée via `store_refresh`).
- Règles métier dans `main.py` : mot de passe ≥ 12 caractères, rôles dans `ROLES`, `SELF_LOCKOUT` (409),
  message 401 identique que l'email existe ou non.
- Règles dans `store.py` : `consume_refresh` révoque en un seul `UPDATE ... RETURNING` (usage unique, pas de course) ;
  désactivation et changement de mot de passe révoquent les sessions ; suppression en transaction.
- `seed.py` est idempotent : `ON CONFLICT DO NOTHING` pour les comptes humains, `DO UPDATE` pour les clés et scopes des
  comptes techniques (une nouvelle clé dans `.env` est prise en compte au prochain `make seed`).

## 5. Flux de données et interactions

1. `POST /v1/auth/login` > `ratelimit.allow("email|ip")` > `store.find_active_by_email` > `passwords.verify_secret` >
   `store.touch_login` > `tokens.issue` + `store.store_refresh` > JSON.
2. `POST /v1/auth/refresh` > `passwords.fingerprint` > `store.consume_refresh` > `store.roles` > nouveau couple.
3. `GET /v1/auth/verify` > `watchstore_common.security.current_principal` > en-têtes `X-User-Sub`, `X-User-Roles`.
4. Routes admin > `require_role("admin")` > `store.*` > `log(..., category="audit")`.

## 6. Démarrage et exécution

Le code n'est jamais lancé seul : `docker compose up -d --build auth` (voir `../compose.yaml` pour les variables).
En local, depuis `services/auth-service` : `uvicorn app.main:app --port 8000` exige `DATABASE_URL`, `REDIS_URL`,
`JWT_PRIVATE_KEY_PATH` et `JWT_PUBLIC_KEY_PATH` valides. Script de seed :
`DATABASE_URL=... DEMO_PASSWORD=... SVC_ORDERS_API_KEY=... SVC_CATALOG_API_KEY=... SVC_WEB_API_KEY=... python -m app.seed`.

| Variable | Rôle | Défaut (`config.py`) |
|---|---|---|
| `REDIS_URL` | Compteur de tentatives | `redis://redis:6379/0` |
| `JWT_PRIVATE_KEY_PATH` | Clé privée | `/run/secrets/jwt_private.pem` |
| `JWT_ACCESS_TTL_SECONDS` | Durée du jeton | `900` |
| `REFRESH_TTL_SECONDS` | Durée du refresh token | `86400` |
| `LOGIN_MAX_ATTEMPTS` / `LOGIN_WINDOW_SECONDS` | Limitation | `5` / `60` |

## 7. Exemples pratiques

```python
from app.tokens import TokenIssuer
t = TokenIssuer(open("secrets/jwt_private.pem").read(), "watchstore-key-1", 900).issue("u-1", ["analyst"])
# {'access_token': 'eyJ...', 'token_type': 'Bearer', 'expires_in': 900}
```

| Pour… | Ouvrir |
|---|---|
| Ajouter une route | `main.py` (après le contrat) |
| Modifier une requête SQL | `store.py` |
| Changer le coût bcrypt | `passwords.py` (`COST`) |
| Changer la clé de limitation | `main.py` (`login`) et `ratelimit.py` |

## 8. Guide de navigation et de maintenance

- Toute nouvelle action sensible doit appeler `log(logger, niveau, "nom_stable", category="audit", user_sub=...)`
  pour entrer au journal d'audit.
- Ne jamais renvoyer `password_hash` ni `api_key_hash` : `store.py` sélectionne explicitement les colonnes.
- Après modification : `make restart s=auth` puis `docker compose logs -f auth`.
- `contract_models.py` se régénère avec la commande datamodel-codegen de la CI, jamais à la main.

---
Liens : [README parent (services/auth-service)](../README.md)
