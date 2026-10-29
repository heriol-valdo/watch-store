# Service auth (Python / FastAPI)

Connexion par email et mot de passe (bcrypt), JWT RS256 de 15 minutes, refresh token à usage unique,
jetons courts des comptes techniques (`service_account` + scopes), administration des rôles (ADR-013).
Seul ce service possède la clé privée ; les autres services (Python et PHP) vérifient avec la clé publique.

| Route | Accès |
|---|---|
| `POST /v1/auth/login`, `/token`, `/refresh` | publiques, limitées en fréquence (gateway + Redis par email et IP) |
| `GET /v1/auth/verify` | appelée par Traefik (ForwardAuth) avant chaque requête protégée |
| `GET /v1/auth/me` | utilisateur connecté |
| `POST /v1/admin/users`, `/v1/admin/roles` | admin uniquement |

Chaque connexion, échec, refus et action d'administration est journalisé avec `category="audit"` :
il arrive automatiquement dans le journal d'audit chaîné du service Logs.

```bash
pip install -e ../../libs/python/watchstore_common bcrypt redis pytest pytest-asyncio
pytest -q                     # le jeton émis est accepté par la bibliothèque commune ; bcrypt ; limitation
python -m app.seed            # comptes de démo et comptes techniques (make seed)
```
