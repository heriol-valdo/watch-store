# services/shop-service/app : code du service Shop (boutique en ligne)

## 1. Présentation et rôle

Paquet Python `app`, chargé par uvicorn (`app.main:app`, port 8000) dans l'image `docker/images/python`.
Tout le service tient dans `main.py` : configuration, clients résilients vers les services internes, catalogue,
comptes clients (schéma `shop`), commande et paiement, suivi de commande, limite de débit.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  NG["Nginx storefront<br/>location /api/"] -->|"HTTP"| MAIN["main.py"]
  MAIN -->|"asyncpg (svc_shop)"| PG[("shop.accounts<br/>shop.sessions")]
  MAIN -->|"ServiceTokenProvider"| AUTH["auth /v1/auth/token"]
  MAIN -->|"ResilientClient"| CAT["catalog GraphQL"]
  MAIN -->|"ResilientClient"| INV["inventory"]
  MAIN -->|"ResilientClient"| ORD["orders"]
  MAIN -->|"ResilientClient"| DASH["dashboard /v1/fraud"]
  MAIN --> LIB["watchstore_common<br/>app_factory, errors, logs, resilience, service_token"]
```

## 3. Structure détaillée

```
app/
├── __init__.py
├── contract_models.py
└── main.py
```

| Fichier | Rôle |
|---|---|
| `__init__.py` | Marque le paquet ; docstring seulement. |
| `contract_models.py` | **Généré** par `make gen` depuis `contracts/openapi/shop.v1.yaml`, non importé, comparé en CI. Ne pas modifier. |
| `main.py` | **Point d'entrée** : `Settings`, `create_app` (logs, erreurs, traces, `/healthz`, `/metrics`), `lifespan` (pool asyncpg 1 à 5 et quatre `ResilientClient`), puis les routes `/api/...` regroupées en trois blocs commentés : catalogue, comptes clients, commande et paiement. |

## 4. Fonctionnement technique et fonctionnel

| Élément | Responsabilité |
|---|---|
| `Settings` | URL des services (`auth`, `orders`, `catalog`, `inventory`, `dashboard`), compte `svc-web`, `stripe_publishable_key`, durée de session, `cookie_secure`, plafonds anti-rafale. |
| `lifespan` | Crée `ServiceTokenProvider` et les clients `orders`, `catalog`, `inventory`, `dashboard` (timeouts 0,5 s / 8 s, 1 retry, disjoncteur 5 échecs / 15 s, 40 appels simultanés). |
| `PRODUCT_FIELDS`, `LIST_QUERY`, `ONE_QUERY`, `SORTS` | Requêtes GraphQL (fragments par type d'attributs : automatique, quartz, connectée, bracelet ; images `url(width: 1200)`) et correspondance des tris de l'URL. |
| `gql()` | `POST /v1/catalog/graphql` ; erreur 4xx ou `errors` GraphQL → 502 `CATALOG_ERROR`. |
| `available()` | Somme des `available` positifs de `GET /v1/inventory/{id}` (0 si erreur). |
| `config`, `products`, `product` | Routes du catalogue (produits `ACTIVE` seulement). |
| `hash_password`, `check_password`, `token_hash` | scrypt salé, comparaison à temps constant, SHA-256 du jeton de session. |
| `Register`, `Login` | Modèles Pydantic (e-mail validé, mot de passe ≥ 10 caractères à la création). |
| `open_session`, `current_account`, `public` | Création de session + cookie `ws_session`, lecture du compte par cookie, profil public. |
| `register`, `login`, `logout`, `me`, `my_orders` | Routes `/api/account/...`. |
| `Line`, `Card`, `Checkout` | Modèles de commande : `product_id` au format `WS-000000`, quantité 1 à 10, 1 à 20 lignes ; carte = `card_last4` + `card_fingerprint` (64 hexadécimaux) ou `stripe_payment_method` (`pm_...`). |
| `limit()`, `_purge()` | Anti-rafale en mémoire par action, IP (`X-Real-IP`) et e-mail, fenêtre 10 min (`WINDOW_S`) ; 429 au-delà. Les clés inactives depuis 10 min sont supprimées au plus une fois par minute (`PURGE_EVERY_S`). |
| `find_customer`, `customer_for` | Client Orders par e-mail, création si absent (409 concurrent → relecture). |
| `checkout` | Limite, client, contrôle de fraude (Dashboard), `POST /v1/orders` idempotent (`web-<checkout_id>`), traduction des codes. |
| `customer_orders()` | Générateur asynchrone : toutes les commandes d'un client, pages de 100 d'Orders suivies par `next_cursor` (`MAX_ORDER_PAGES` = 50) ; non 200 > 502 `ORDER_ERROR`. |
| `lookup` | Suivi sans compte : e-mail + référence, cherchée dans toutes les commandes du client (arrêt dès qu'elle est trouvée). |

Règles métier : un client bloqué par la fraude reçoit 403 sans appel à la Saga ; le même `checkout_id` renvoie
toujours la même commande ; un compte n'est jamais nécessaire pour commander ; les tables `shop` ne contiennent
ni numéro de carte ni mot de passe en clair.

## 5. Flux de données et interactions

1. Nginx relaie `/api/...` ; FastAPI valide le corps (422 si invalide).
2. Les routes catalogue lisent Catalog (GraphQL) et Inventory ; les routes compte lisent ou écrivent `shop.*`.
3. `checkout` : `limit` → `customer_for` (Orders) → Dashboard `/v1/fraud/customers/{cid}` → Orders `POST /v1/orders`
   (la Saga appelle Catalog, Inventory, Payments) → réponse réduite `{order_id, order_ref, status, total_cents}`.
4. Les erreurs passent par `ApiError` (format commun `{code, message, trace_id}`) et sont affichées telles quelles par
   le front (`ui/storefront/src/api.ts`).

## 6. Démarrage et exécution

```bash
docker compose up -d --build shop         # code copié dans l'image : reconstruire après modification
ruff check services/shop-service                  # lint (règles du ruff.toml racine)
```

Variables : voir [../README.md](../README.md), section 6.

## 7. Exemples pratiques

```bash
curl -s -c /tmp/ws.txt -X POST localhost:8090/api/account/register -H 'Content-Type: application/json' \
  -d '{"email":"bob@example.com","password":"motdepasse-long","first_name":"Bob","last_name":"Durand"}'
# 201 {"email":"bob@example.com","first_name":"Bob","last_name":"Durand","created_at":"..."}  + cookie ws_session
curl -s -b /tmp/ws.txt localhost:8090/api/account/orders      # {"items":[...]}
```

| Pour… | Ouvrir |
|---|---|
| Ajouter une route | `main.py` (respecter le préfixe `/api`, relayé par Nginx) |
| Changer les messages d'erreur | `main.py`, `checkout` et les `ApiError(...)` |
| Changer le hachage des mots de passe | `hash_password` / `check_password` (garder la lecture de l'ancien format) |

## 8. Guide de navigation et de maintenance

- Les appels sortants passent tous par `app.state.<service>` ; un nouveau service appelé = un `ResilientClient`
  de plus dans `lifespan` et, si besoin, un scope de plus pour `svc-web` (`services/auth-service/app/seed.py`).
- Logs : `make logs s=shop` ; les fonctions écrivent par `log(logger, ...)` (format `contracts/logs/`).
- Piège : `_hits` (limite de débit) grossit avec chaque IP et e-mail vus et n'est jamais purgé des clés vides.

---
Liens : [README parent (services/shop-service)](../README.md)
