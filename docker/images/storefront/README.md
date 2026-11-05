# docker/images/storefront/ : image de la boutique en ligne (Node pour construire, Nginx pour servir)

## 1. Présentation et rôle

Construit la boutique SolidJS de [`storefront/`](../../../storefront/README.md) et la sert en fichiers statiques avec
Nginx. Ce Nginx est aussi le **relais de l'API** : `/api/` part vers le service [`shop`](../../../services/shop/README.md)
par le réseau Docker. Le conteneur `storefront` (déclaré dans `storefront/compose.yaml`) publie son port 80 sur
`${BIND_ADDRESS}:${STOREFRONT_PORT}` (8090 par défaut) **sans passer par Traefik** : la boutique et la console
(`docker/images/frontend`, servie par Traefik sur 8080) sont deux sites distincts.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  SF["storefront/ (SolidJS)"] --> BUILD["étape node<br/>npm ci + npm run build"]
  BUILD -->|"dist/"| NG["étape nginx<br/>conf.d/default.conf"]
  NAV["Navigateur"] -->|"http://localhost:8090"| NG
  NG -->|"/api/ -> http://shop:8000"| SHOP["shop"]
  NG -->|"index.html, js, css, svg"| NAV
```

Entrant : `storefront/compose.yaml` (`build: { context: ., dockerfile: docker/images/storefront/Dockerfile }`).
Sortant : copie de `storefront/` ; à l'exécution, appels HTTP vers `shop:8000`.

## 3. Structure détaillée

```
docker/images/storefront/
├── README.md
├── Dockerfile
└── nginx.conf
```

| Fichier | Rôle |
|---|---|
| `Dockerfile` | Étape `node:${NODE_VERSION}-alpine` (WORKDIR `/app/storefront`) : copie `package.json` et `package-lock.json`, `npm ci` (ou `npm install` en secours), copie `storefront/`, `npm run build`. Étape `nginx:${NGINX_VERSION}` : `nginx.conf` en `/etc/nginx/conf.d/default.conf`, `dist/` dans `/usr/share/nginx/html`, `HEALTHCHECK` wget sur `http://127.0.0.1/`. Tag produit : `watchstore/storefront:dev`. |
| `nginx.conf` | Serveur port 80 : `/api/` → `http://shop:8000` (en-têtes `Host`, `X-Real-IP`, `X-Forwarded-For`, lecture 30 s) ; `try_files $uri /index.html` (application monopage) ; cache 7 jours sur js, css, svg, png, webp, woff2 ; en-têtes de sécurité et CSP ; `server_tokens off` ; corps limité à 64 ko. |

## 4. Fonctionnement technique et fonctionnel

- `npm run build` = `tsc --noEmit && vite build` (`storefront/package.json`) : une erreur de type fait échouer le
  build de l'image. Contrairement à l'image de la console, **aucune génération depuis `contracts/`** et **aucune page
  d'attente** : `storefront/package.json` doit exister.
- `nginx.conf` est copié comme **fichier fixe** (pas comme gabarit `templates/`) : aucune variable d'environnement
  n'y est remplacée.
- **Content-Security-Policy** : `default-src 'self'` ; scripts : soi + `https://js.stripe.com` ; cadres : Stripe
  (`js.stripe.com`, `hooks.stripe.com`) ; connexions : soi + `https://api.stripe.com` ; images : soi, `data:`, `blob:`,
  `http://localhost:9000` (photos MinIO), `https://*.stripe.com` ; styles : soi, `'unsafe-inline'`, Google Fonts ;
  polices : `fonts.gstatic.com`. S'y ajoutent `X-Content-Type-Options nosniff`, `Referrer-Policy
  strict-origin-when-cross-origin`, `X-Frame-Options DENY`.
- **Même origine** : le navigateur appelle `/api/...` sur le port de la boutique ; ni CORS ni jeton. `X-Real-IP`
  transmet l'adresse du client à shop pour sa limite de débit.

## 5. Flux de données et interactions

1. Build : `storefront/` → `tsc` → `vite build` → `dist/` → image Nginx.
2. Exécution : navigateur → Nginx (port 80, publié sur 8090) → `index.html` et ressources ; les appels `/api/...`
   sont relayés à `shop:8000`, qui répond en JSON.

## 6. Démarrage et exécution

| Variable | Rôle | Défaut |
|---|---|---|
| `NODE_VERSION` (build) | version de Node | `22` |
| `NGINX_VERSION` (build) | image Nginx | `1.27-alpine` |
| `STOREFRONT_PORT` (compose) | port publié sur la machine | `8090` |

```bash
docker compose build storefront && docker compose up -d storefront   # ou make restart s=storefront
```

## 7. Exemples pratiques

```bash
curl -sI http://localhost:8090/montre/WS-000001 | head -1   # HTTP/1.1 200 OK (index.html)
curl -s  http://localhost:8090/api/config                   # réponse de shop, relayée par Nginx
curl -sI http://localhost:8090/ | grep -iE 'content-security|x-frame'
docker compose exec storefront nginx -T | head -30           # configuration chargée
```

| Pour… | Ouvrir |
|---|---|
| Autoriser un domaine tiers (script, image, police) | `nginx.conf`, en-tête `Content-Security-Policy` |
| Changer le délai d'attente de l'API | `nginx.conf`, `proxy_read_timeout` |
| Changer la version de Node ou Nginx | `.env` (`NODE_VERSION`, `NGINX_VERSION`), partagées avec la console |

## 8. Guide de navigation et de maintenance

- Logs : `make logs s=storefront` (accès et erreurs Nginx ; un 502 sur `/api/` = shop arrêté ou en redémarrage).
- Échec de build : `docker compose build storefront --progress=plain`, lire la sortie de `tsc`.
- Pièges :
  - Héritage `add_header` de Nginx : un bloc `location` qui déclare son propre `add_header` n'hérite plus de ceux du
    `server`. La règle de cache des fichiers statiques (`location ~* \.(js|css|...)`) en déclare un : les fichiers js,
    css, svg... sont donc servis **sans** CSP ni en-têtes de sécurité (seuls `index.html` et `/api/` les portent).
  - `http://localhost:9000` est écrit en dur dans la CSP : changer `MINIO_API_PORT` bloque les photos (l'illustration
    SVG prend alors le relais).
  - Le Nginx résout `shop` au démarrage : si shop n'existe pas encore, le conteneur peut échouer à démarrer
    (`depends_on: shop` dans `storefront/compose.yaml`).

---
Liens : [README parent (docker/images)](../README.md) · [storefront/](../../../storefront/README.md) · [services/shop](../../../services/shop/README.md) · [frontend (console)](../frontend/README.md)
