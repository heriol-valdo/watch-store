# services/catalog-service/ : image commune des services PHP (FrankenPHP)

## 1. Présentation et rôle

Image des services PHP, aujourd'hui le seul **Catalogue** (`services/catalog-service`, Symfony, API GraphQL sur
MongoDB). Elle repose sur FrankenPHP : serveur web Caddy et PHP dans un seul processus, à l'écoute du port
8000 comme tous les services du projet. Un service créé par `make new-service LANG=php` l'utilise aussi.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  LIB["libs/php/watchstore-common"] --> IMG["services/catalog-service/Dockerfile"]
  SV["services/catalog-service/<br/>composer.json, src/, config/, public/"] --> IMG
  CON["contracts/ (SDL GraphQL, gabarits)"] --> IMG
  IMG --> C["conteneur catalog :8000"]
  TR["Traefik /v1/catalog"] --> C
  C -->|"MongoDB"| MG[("catalog.products")]
  C -->|"Redis : disjoncteur, jeton"| RD[("redis")]
  C -->|"HTTP + jeton svc-catalog"| INV["inventory, orders, auth"]
```

Entrant : `services/catalog-service/compose.yaml`, `scripts/templates/compose.template.yaml`.

## 3. Structure détaillée

```
services/catalog-service/
├── README.md
└── Dockerfile
```

| Fichier | Rôle |
|---|---|
| `Dockerfile` | Base `dunglas/frankenphp:${PHP_FRANKENPHP_VERSION}` ; extensions `mongodb redis pdo_pgsql opcache zip intl` ; Composer 2 ; `libs/php` dans `/libs/php` ; code du service dans `/app` ; `composer install --no-dev` si `composer.json` ; `contracts/` dans `/contracts` ; dossier `var/` inscriptible ; `HEALTHCHECK` sur `/healthz` |

## 4. Fonctionnement technique et fonctionnel

- `ENV SERVER_NAME=:8000 APP_ENV=prod` : Caddy écoute sur 8000 en HTTP simple (TLS fait par personne, Traefik
  est en amont), Symfony en mode production.
- Le `composer.json` du service référence la bibliothèque commune par `../../libs/php` ; le Dockerfile réécrit
  ce chemin en `/libs/php` (`sed`) avant `composer install --prefer-dist --optimize-autoloader`.
- Le SDL `contracts/graphql/catalog.v1.graphql` est lu tel quel depuis `/contracts` par le service
  (aucun type GraphQL redéclaré en PHP).
- `HEALTHCHECK` : `php -r` qui lit `http://localhost:8000/healthz` (toutes les 10 s, 5 essais).
- Comme PHP ne garde rien en mémoire entre deux requêtes, l'état du disjoncteur et le jeton de service sont dans
  Redis (d'où l'extension `redis`).

## 5. Flux de données et interactions

Build : contexte racine, `SERVICE_DIR=services/catalog-service`. Exécution : Traefik envoie `/v1/catalog/*` au port
8000 ; le service lit MongoDB, appelle Inventory et Orders avec le jeton du compte `svc-catalog`, écrit ses
logs JSON sur la sortie standard (Fluent Bit), expose `/metrics`.

## 6. Démarrage et exécution

| Argument | Rôle | Défaut |
|---|---|---|
| `PHP_FRANKENPHP_VERSION` | tag FrankenPHP | `1-php8.3` |
| `SERVICE_DIR` | dossier du service | aucun (obligatoire) |

```bash
make build s=catalog
make restart s=catalog
```

Docker Desktop sous Linux : si `install-php-extensions` ne résout pas `pecl.php.net`, créer le builder
`watchstore-dns` (le `Makefile` le détecte et exporte `BUILDX_BUILDER`) ; voir `docs/FLUX.md`, section 15.

## 7. Exemples pratiques

```bash
docker compose exec catalog php -m | grep -E 'mongodb|redis'      # extensions présentes
docker compose exec catalog ls /contracts/graphql                   # catalog.v1.graphql
curl -s -X POST http://localhost:8080/v1/catalog/graphql -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"query":"{ brands }"}'
```

## 8. Guide de navigation et de maintenance

- Nouvelle extension PHP : ligne `install-php-extensions`. Nouvelle dépendance : `composer.json` du service.
- Logs : `make logs s=catalog`. Erreur fréquente : `var/` non inscriptible (corrigé par `chmod -R 777 var`).
- La CI (job `php`) installe PHP 8.3 avec les mêmes extensions et lance PHPStan niveau 6 et PHPUnit.

---
Liens : [README parent (docker/images)](../README.md) · [services/catalog-service](../../../services/catalog/README.md) · [libs/](../../../libs/README.md)
