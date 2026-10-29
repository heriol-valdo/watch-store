# Service catalog (PHP / Symfony)

CRUD GraphQL des montres sur MongoDB. Le serveur est **construit depuis le contrat** :
`contracts/graphql/catalog.v1.graphql` est copié dans l'image et chargé par `BuildSchema` (ADR-016).
La directive `@auth` du contrat est appliquée à chaque champ.

| | |
|---|---|
| Point d'entrée | `POST /v1/catalog/graphql` |
| Données | MongoDB `catalog.products` (replica set), images dans MinIO `watchstore-media` |
| Événements | aucun code Kafka : Debezium lit le change stream (ADR-018) |
| Appels sortants | Stock (création du stock, lecture), Commandes (produit déjà commandé ?) avec circuit breaker Ganesha sur Redis |
| Gabarits d'attributs | `contracts/catalog/attribute_templates.json` (lu dans l'image sous /contracts) |

Requêtes et mutations hors CRUD :

- `brands` : marques distinctes des produits actifs, triées (admin, catalog_manager, analyst, logistics).
- `launchBlackFriday(input: { percent, startsAt, endsAt, category?, productIds?, launchedBefore?, code? })` :
  pose la même `promotion` sur tous les produits **actifs** sélectionnés (critères cumulés, au moins un),
  incrémente `version` et met à jour `updated_at` ; renvoie `affectedCount`. Le prix catalogue ne change pas :
  `currentPrice` applique la remise entre `startsAt` et `endsAt` (admin, catalog_manager).

```graphql
mutation { launchBlackFriday(input: { percent: 30, category: AUTOMATIQUE,
  startsAt: "2026-11-27T00:00:00+01:00", endsAt: "2026-11-30T23:59:59+01:00" }) { affectedCount } }
```

Observabilité (`src/EventListener/TelemetrySubscriber.php`) :

| | |
|---|---|
| Métriques (`/metrics`) | `http_requests_total{method, handler, status}`, `http_request_duration_seconds{method, handler}` : mêmes noms et labels que les services Python ; `service` est ajouté par Prometheus. Stockage Redis (promphp). |
| Traces | SDK OpenTelemetry, export OTLP/HTTP vers `OTLP_ENDPOINT` (le port gRPC 4317 est remplacé par 4318, chemin `/v1/traces`). `traceparent` entrant repris, propagé vers Stock et Commandes (`ResilientClient`). |
| Variables facultatives | `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` (URL complète), `OTEL_EXPORTER_OTLP_PROTOCOL` (`http/protobuf` par défaut, ou `http/json`), `OTEL_SDK_DISABLED=true` |

```bash
composer install
vendor/bin/phpunit tests     # les tests lisent directement contracts/
```

Image : `docker/images/php` (FrankenPHP). Le contrat GraphQL et les gabarits sont copiés sous `/contracts`.
