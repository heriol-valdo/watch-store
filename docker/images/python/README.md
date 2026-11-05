# docker/images/python/ : image commune des services Python (FastAPI)

## 1. Présentation et rôle

Image unique pour **tous** les services Python : `auth`, `orders`, `inventory`, `payments`, `dashboard`, `logs`,
ainsi que le conteneur `seed-auth` (même image que `auth`, commande `python -m app.seed`). Un nouveau service
Python créé par `make new-service LANG=python` l'utilise aussi : il n'écrit pas de Dockerfile, son
`compose.yaml` passe seulement `SERVICE_DIR`.

L'image installe la bibliothèque commune `libs/python/watchstore_common` (JWT, rôles, logs JSON, client HTTP
résilient, enveloppe d'événement, métriques), les dépendances du service, son code `app/` et les contrats.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  LIB["libs/python/*<br/>(pip install)"] --> IMG["docker/images/python/Dockerfile"]
  REQ["services/&lt;nom&gt;/requirements.txt"] --> IMG
  APP["services/&lt;nom&gt;/app/"] --> IMG
  CON["contracts/"] --> IMG
  IMG --> T["watchstore/&lt;nom&gt;:dev"]
  T --> C["conteneur &lt;nom&gt; :8000"]
  TR["Traefik"] -->|"HTTP /v1/..."| C
  C -->|"SQL"| PG[("PostgreSQL schéma &lt;nom&gt;")]
  PR["Prometheus"] -->|"/metrics"| C
  C -->|"stdout JSON (pilote fluentd)"| FB["Fluent Bit"]
```

Entrant : `services/{auth,orders,inventory,payments,dashboard,logs}/compose.yaml`, `docker/compose/tools.yaml`
(`seed-auth`), `docker/templates/compose.template.yaml`. Sortant : rien à l'exécution, l'image est autonome.

## 3. Structure détaillée

```
docker/images/python/
├── README.md
└── Dockerfile
```

| Fichier | Rôle |
|---|---|
| `Dockerfile` | Base `python:${PYTHON_VERSION}-slim` ; `curl` (healthcheck) ; boucle `pip install` sur chaque `libs/python/*/` qui a un `pyproject.toml` ; `pip install -r requirements.txt` ; copie `app/` dans `/srv/app` et `contracts/` dans `/contracts` ; utilisateur `app` (uid 10001) ; `CMD uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers` |

Point d'entrée à l'exécution : `app.main:app` du service (objet FastAPI).

## 4. Fonctionnement technique et fonctionnel

- **Ordre des couches** pensé pour le cache : bibliothèque commune, puis `requirements.txt` (copié seul dans
  `/tmp`), puis le code. Modifier `app/` ne relance pas `pip install`.
- **Variables d'environnement** : `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1` (logs immédiats),
  `PIP_NO_CACHE_DIR=1`, `PIP_DISABLE_PIP_VERSION_CHECK=1`.
- **Sécurité** : exécution sans droits root (`useradd --uid 10001 app`). Le service `auth` remplace cet uid par
  `user: "${HOST_UID:-1000}"` dans son compose pour pouvoir lire `secrets/jwt_private.pem` (droits 600).
- **Santé** : `HEALTHCHECK` toutes les 10 s, `curl -sf http://localhost:8000/healthz`, 5 essais ; c'est ce
  statut qu'attendent les `depends_on: condition: service_healthy` (`seed-auth`, `traffic-generator`).
- **`--proxy-headers`** : uvicorn fait confiance aux en-têtes `X-Forwarded-*` posés par Traefik.

## 5. Flux de données et interactions

Construction : `docker compose build <service>` envoie la racine du dépôt comme contexte, avec
`SERVICE_DIR=services/<nom>` et `PYTHON_VERSION`. Exécution : Traefik route `/v1/<préfixe>` vers le port 8000 ;
le service lit ses variables (`DATABASE_URL`, `JWT_PUBLIC_KEY_PATH`, `*_URL`...) depuis son compose, écrit
ses logs JSON sur la sortie standard, expose `/metrics`.

## 6. Démarrage et exécution

| Argument / variable | Rôle | Défaut |
|---|---|---|
| `PYTHON_VERSION` (build) | version de Python | `3.12` (`.env.example`) |
| `SERVICE_DIR` (build) | dossier du service à copier | aucun (obligatoire) |

```bash
make build s=orders          # construit watchstore/orders:dev
make restart s=orders        # reconstruit et relance après modification du code
docker compose build auth seed-auth
```

## 7. Exemples pratiques

```bash
# Vérifier le healthcheck d'un service
docker inspect --format '{{.State.Health.Status}}' watchstore-orders-1      # healthy
# Shell dans le conteneur (utilisateur app)
make shell s=orders
# Vérifier que la bibliothèque commune est installée
docker compose exec orders python -c "import watchstore_common; print(watchstore_common.__file__)"
```

## 8. Guide de navigation et de maintenance

- Nouvelle dépendance d'un service : `services/<nom>/requirements.txt` (pas ici).
- Nouveau paquet système pour tous les services : ligne `apt-get install` du Dockerfile.
- Un service sans `requirements.txt` fait échouer le build (`COPY` obligatoire) : le modèle
  `docker/templates/python/` en fournit un.
- Logs : `make logs s=<service>`. Erreur fréquente : `ModuleNotFoundError: watchstore_common` si
  `libs/python/watchstore_common/pyproject.toml` est absent ou invalide.

---
Liens : [README parent (docker/images)](../README.md) · [libs/](../../../libs/README.md) · [services/](../../../services/README.md)
