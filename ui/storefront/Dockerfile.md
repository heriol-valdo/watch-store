# ui/storefront/ : image de la boutique en ligne (Node pour construire, Nginx pour servir)

## 1. Présentation et rôle

Construit la boutique SolidJS de [`ui/storefront/`](../../../storefront/README.md) et la sert en fichiers statiques avec
Nginx. Ce Nginx est aussi le **relais de l'API** : `/api/` part vers le service [`shop`](../../../services/shop/README.md)
par le réseau Docker. Le conteneur `storefront` (déclaré dans `ui/storefront/compose.yaml`) publie son port 80 sur
`${BIND_ADDRESS}:${STOREFRONT_PORT}` (8090 par défaut) **sans passer par Traefik** : la boutique et la console
(`ui/console`, servie par Traefik sur 8080) sont deux sites distincts.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  SF["ui/storefront/ (SolidJS)"] --> BUILD["étape node<br/>npm ci + npm run build"]
  BUILD -->|"dist/"| NG["étape nginx<br/>conf.d/default.conf"]
  NAV["Navigateur"] -->|"http://localhost:8090"| NG
  NG -->|"/api/ -> http://shop:8000"| SHOP["shop"]
  NG -->|"index.html, js, css, svg"| NAV
```

Entrant : `ui/storefront/compose.yaml` (`build: { context: ., dockerfile: ui/storefront/Dockerfile }`).
Sortant : copie de `ui/storefront/` ; à l'exécution, appels HTTP vers `shop:8000`.

## 3. Structure détaillée

```
ui/storefront/
├── README.md
├── Dockerfile
└── default.conf.template
```

| Fichier | Rôle |
|---|---|
| `Dockerfile` | Étape `node:${NODE_VERSION}-alpine` (WORKDIR `/app/storefront`) : copie `package.json` et `package-lock.json`, `npm ci` (ou `npm install` en secours), copie `ui/storefront/`, `npm run build`. Étape `nginx:${NGINX_VERSION}` : `ENV MINIO_PUBLIC_ORIGIN=http://localhost:9000`, `default.conf.template` dans `/etc/nginx/templates/` (rendu en `/etc/nginx/conf.d/default.conf` au démarrage), `dist/` dans `/usr/share/nginx/html`, `HEALTHCHECK` wget sur `http://127.0.0.1/`. Tag produit : `watchstore/storefront:dev`. |
| `default.conf.template` | Serveur port 80 : `/api/` → `http://shop:8000` (en-têtes `Host`, `X-Real-IP`, `X-Forwarded-For`, lecture 30 s) ; `try_files $uri /index.html` (application monopage) ; cache 7 jours sur js, css, svg, png, webp, woff2 (`expires 7d` seul) ; en-têtes de sécurité et CSP sur toutes les réponses ; `server_tokens off` ; corps limité à 64 ko. |

## 4. Fonctionnement technique et fonctionnel

- `npm run build` = `tsc --noEmit && vite build` (`ui/storefront/package.json`) : une erreur de type fait échouer le
  build de l'image. Contrairement à l'image de la console, **aucune génération depuis `contracts/`** et **aucune page
  d'attente** : `ui/storefront/package.json` doit exister.
- `default.conf.template` est un **gabarit** : copié dans `/etc/nginx/templates/`, il est passé dans `envsubst` au
  démarrage par l'image officielle, qui écrit `/etc/nginx/conf.d/default.conf`. Seules les variables d'environnement
  définies sont remplacées (`MINIO_PUBLIC_ORIGIN`) : `$host`, `$uri`, `$remote_addr` restent des variables Nginx.
- **Content-Security-Policy** : `default-src 'self'` ; scripts : soi + `https://js.stripe.com` ; cadres : Stripe
  (`js.stripe.com`, `hooks.stripe.com`) ; connexions : soi + `https://api.stripe.com` ; images : soi, `data:`, `blob:`,
  `${MINIO_PUBLIC_ORIGIN}` (photos MinIO ; `http://localhost:${MINIO_API_PORT}` posé par `ui/storefront/compose.yaml`, défaut de l'image `http://localhost:9000`), `https://*.stripe.com` ; styles : soi, `'unsafe-inline'`, Google Fonts ;
  polices : `fonts.gstatic.com`. S'y ajoutent `X-Content-Type-Options nosniff`, `Referrer-Policy
  strict-origin-when-cross-origin`, `X-Frame-Options DENY`. Déclarés au niveau `server` et hérités par tous les
  `location` (aucun ne déclare son propre `add_header`) : `index.html`, `/api/` et fichiers statiques les portent.
  Le cache des fichiers statiques passe par `expires 7d` (`Expires` + `Cache-Control: max-age=604800`).
- **Même origine** : le navigateur appelle `/api/...` sur le port de la boutique ; ni CORS ni jeton. `X-Real-IP`
  transmet l'adresse du client à shop pour sa limite de débit.

## 5. Flux de données et interactions

1. Build : `ui/storefront/` → `tsc` → `vite build` → `dist/` → image Nginx.
2. Exécution : navigateur → Nginx (port 80, publié sur 8090) → `index.html` et ressources ; les appels `/api/...`
   sont relayés à `shop:8000`, qui répond en JSON.

## 6. Démarrage et exécution

| Variable | Rôle | Défaut |
|---|---|---|
| `NODE_VERSION` (build) | version de Node | `22` |
| `NGINX_VERSION` (build) | image Nginx | `1.27-alpine` |
| `STOREFRONT_PORT` (compose) | port publié sur la machine | `8090` |
| `MINIO_PUBLIC_ORIGIN` (conteneur) | origine des photos MinIO autorisée par la CSP (`http://localhost:${MINIO_API_PORT}` dans `ui/storefront/compose.yaml`) | `http://localhost:9000` |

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
| Autoriser un domaine tiers (script, image, police) | `default.conf.template`, en-tête `Content-Security-Policy` |
| Changer le délai d'attente de l'API | `default.conf.template`, `proxy_read_timeout` |
| Changer la version de Node ou Nginx | `.env` (`NODE_VERSION`, `NGINX_VERSION`), partagées avec la console |

## 8. Guide de navigation et de maintenance

- Logs : `make logs s=storefront` (accès et erreurs Nginx ; un 502 sur `/api/` = shop arrêté ou en redémarrage).
- Échec de build : `docker compose build storefront --progress=plain`, lire la sortie de `tsc`.
- Pièges :
  - Héritage `add_header` de Nginx : un bloc `location` qui déclare son propre `add_header` n'hérite plus de ceux du
    `server`. Ne pas en ajouter dans un `location` sans y répéter les quatre en-têtes de sécurité (vérifier avec
    `curl -sI http://localhost:8090/<fichier>.js | grep -i content-security`).
  - Origine des photos dans la CSP : `MINIO_PUBLIC_ORIGIN` suit `MINIO_API_PORT` (`ui/storefront/compose.yaml`). Pour
    servir les photos ailleurs (CDN, autre hôte), changer cette variable ; vérifier le rendu avec
    `docker compose exec storefront grep img-src /etc/nginx/conf.d/default.conf`.
  - Une nouvelle variable `${NOM}` dans le gabarit doit être DÉFINIE dans le conteneur (ENV du Dockerfile ou
    `environment` du compose), sinon elle reste littérale dans la configuration.
  - Le Nginx résout `shop` au démarrage : si shop n'existe pas encore, le conteneur peut échouer à démarrer
    (`depends_on: shop` dans `ui/storefront/compose.yaml`).

---
Liens : [README parent (docker/images)](../README.md) · [ui/storefront/](../../../storefront/README.md) · [services/shop-service](../../../services/shop/README.md) · [frontend (console)](../frontend/README.md)
