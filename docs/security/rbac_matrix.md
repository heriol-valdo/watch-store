# Matrice des droits WatchStore (L = lire, E = écrire, non = 403)

| Action (API) | admin | catalog_manager | analyst | logistics | service_account |
|---|---|---|---|---|---|
| GET /v1/orders | L | non | L | L | L |
| POST /v1/orders | E | non | non | non | E (site marchand) |
| GET /v1/customers?email=, POST /v1/customers | L / E | non | non | non | L / E (svc-web, scope orders:create) |
| PATCH /v1/orders/{id}/status | E | non | non | E | non |
| GraphQL : query products / product | L | L | L | L | L |
| GraphQL : brands | L | L | L | L | non |
| GraphQL : createProduct, updateProduct, archiveProduct, deleteProduct | E | E | non | non | non |
| GraphQL : launchBlackFriday | E | E | non | non | non |
| GET /v1/warehouses | L | non | L | L | non |
| GET /v1/inventory/{id} | L | L | L | L | L |
| PUT /v1/inventory/{id} | E | non | non | E | E (svc-catalog) |
| POST /v1/reservations (+ release, confirm) | E | non | non | non | E (svc-orders) |
| POST /v1/payments, GET /v1/payments/{id}, GET /v1/payments?order_id= | E / L | non | non | non | E / L (svc-orders, scope payments:charge) |
| GET /v1/dashboard/* | L | L | L | L | non |
| GET /v1/logistics/warehouses/fill-rate | L | non | L | L | non |
| GET /v1/platform/health, GET /v1/platform/pipeline | L | non | non | non | non |
| GET /v1/fraud/customers/{id} (interne, sans route Traefik) | L | non | non | non | L (svc-web, scope fraud:read) |
| /v1/admin/* : comptes (liste, création, activation, mot de passe, suppression), rôles, comptes techniques, accès refusés | E | non | non | non | non |
| GET /v1/auth/me | L | L | L | L | L |
| GET /v1/logs/search, /trace, /stats | L | non | non | non | non |
| GET /v1/audit, /v1/audit/verify | L | non | non | non | non |

Comptes techniques et scopes : svc-orders {catalog:read, inventory:reserve, payments:charge},
svc-catalog {inventory:init, orders:exists}, svc-web {orders:create, fraud:read} (boutique services/shop-service et générateur
de trafic ; fraud:read : état de fraude d'un client lu au Dashboard avant le paiement). Source : services/auth-service/app/seed.py.
Les jobs PySpark (temps réel et lake) n'appellent aucune API : ils lisent Kafka et écrivent avec leur rôle PostgreSQL (svc_analytics).

Implémentation : dépendance `require_role("analyst", "admin")` en Python (libs/python), `JwtVerifier::requireRole` en PHP (libs/php, service Catalogue), directive `@auth`
vérifiée par le resolver en GraphQL. En cas de doute, refus (moindre droit).
