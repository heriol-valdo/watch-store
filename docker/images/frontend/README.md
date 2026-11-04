# docker/images/frontend/ : image du front SolidJS (Node pour construire, Nginx pour servir)

## 1. Présentation et rôle

Construit le front TypeScript / SolidJS de `frontend/` et le sert en fichiers statiques avec Nginx. Le conteneur
`frontend` (déclaré dans `frontend/compose.yaml`) est la route par défaut de Traefik (`PathPrefix(/)`, priorité 1) :
le navigateur charge l'application sur `http://localhost:8080`, puis appelle l'API `/v1/...` **à la même
adresse** (Traefik), sans passer par Nginx et sans CORS.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  CON["contracts/ (OpenAPI, GraphQL)"] -->|"npm run gen:api"| BUILD["étape node : npm ci + npm run build"]
  FE["frontend/ (SolidJS)"] --> BUILD
  PH["placeholder.html"] -.->|"si pas de package.json"| BUILD
  BUILD -->|"dist/"| NG["étape nginx<br/>nginx.conf (gabarit)"]
  NAV["Navigateur"] -->|"GET / :8080"| TR["Traefik"]
  TR -->|"route / priorité 1"| NG
  TR -->|"/v1/..."| API["services"]
  NG -->|"/tools.json : ports des consoles"| NAV
```

## 3. Structure détaillée

```
docker/images/frontend/
├── README.md
├── Dockerfile
├── nginx.conf
└── placeholder.html
```

| Fichier | Rôle |
|---|---|
| `Dockerfile` | Étape `node:${NODE_VERSION}-alpine` : copie `contracts/` dans `/app/contracts` et `frontend/` dans `/app/frontend`, `npm ci` (ou `npm install`) puis `npm run build` ; sinon copie `placeholder.html` en `dist/index.html`. Étape `nginx:${NGINX_VERSION}` : `nginx.conf` comme gabarit, `dist/` dans `/usr/share/nginx/html`, `HEALTHCHECK` wget |
| `nginx.conf` | Serveur sur le port 80 : `try_files $uri /index.html` (application monopage), `/tools.json` (ports des consoles, `Cache-Control: no-store`), cache de 7 jours sur js, css, svg, png, woff2 |
| `placeholder.html` | Page d'attente servie tant que `frontend/package.json` n'existe pas |

## 4. Fonctionnement technique et fonctionnel

- `npm run build` = `npm run gen:api && tsc --noEmit && vite build` (`frontend/package.json`) : les types
  TypeScript sont générés depuis `contracts/` par `frontend/scripts/gen-api.mjs`, puis le code est vérifié
  contre eux. Un contrat modifié qui casse le front fait donc échouer le build de l'image (et le job CI `front`).
- **Gabarit Nginx** : le fichier est copié dans `/etc/nginx/templates/default.conf.template`. Au démarrage,
  l'image officielle Nginx remplace les `${VAR}` **définies dans l'environnement** (`envsubst` limité aux
  variables existantes) : `$uri` reste intact. `frontend/compose.yaml` fournit `SWAGGER_PORT`, `PGADMIN_PORT`,
  `MONGO_EXPRESS_PORT`, `MINIO_CONSOLE_PORT`, `TRAEFIK_DASHBOARD_PORT`, `GRAFANA_PORT`, `JAEGER_PORT`,
  `FLINK_UI_PORT`.
- `/tools.json` permet à la page **Outils** du front d'afficher les vrais ports du `.env` (y compris un port
  changé, par exemple `GRAFANA_PORT=3001`).

## 5. Flux de données et interactions

1. Build : `contracts/` → types générés → `vite build` → `dist/`.
2. Exécution : Traefik → Nginx (port 80) → `index.html` et ressources ; le JavaScript appelle `/v1/...`
   (Traefik) et `/tools.json` (Nginx).

## 6. Démarrage et exécution

| Variable | Rôle | Défaut |
|---|---|---|
| `NODE_VERSION` (build) | version de Node | `22` |
| `NGINX_VERSION` (build) | image Nginx | `1.27-alpine` |
| `*_PORT` (exécution) | ports injectés dans `/tools.json` | valeurs de `.env.example` |

```bash
make build s=frontend && make restart s=frontend
```

## 7. Exemples pratiques

```bash
curl -s http://localhost:8080/tools.json
# {"swagger":"8083","pgadmin":"5050","mongo_express":"8081","minio":"9001","traefik":"8085","grafana":"3000","jaeger":"16686","flink":"8084"}
curl -sI http://localhost:8080/orders | head -1     # HTTP/1.1 200 OK (route du front, index.html)
```

## 8. Guide de navigation et de maintenance

- Nouvelle console dans la page Outils : ajouter sa variable dans `frontend/compose.yaml` et dans le JSON de
  `nginx.conf`.
- Une variable absente de l'environnement reste écrite `${X}` dans `/tools.json`.
- Logs : `make logs s=frontend` (logs d'accès Nginx). Échec de build : relancer
  `docker compose build frontend --progress=plain` et lire la sortie de `tsc`.

---
Liens : [README parent (docker/images)](../README.md) · [frontend/](../../../frontend/README.md) · [contracts/](../../../contracts/README.md)
