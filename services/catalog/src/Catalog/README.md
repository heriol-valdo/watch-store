# services/catalog/src/Catalog : logique métier du catalogue

## 1. Présentation et rôle

Cœur métier du service : les résolveurs GraphQL (lecture, création, modification, archivage, suppression,
Black Friday), l'accès à MongoDB, la validation des attributs par catégorie et la signature des URL
d'images MinIO. C'est ici que s'appliquent les règles du catalogue (identifiant `WS-000123`, verrou
optimiste, interdiction de supprimer un produit commandé, calcul du prix courant).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  SF["GraphQL/SchemaFactory<br/>(contrôle @auth)"] -->|"Resolvers::map()"| R["Resolvers"]
  R --> PR["ProductRepository"]
  R --> AT["AttributeTemplates"]
  R --> MU["MediaUrls"]
  R -->|"ResilientClient HTTP<br/>PUT, GET /v1/inventory/{id}"| INV["inventory"]
  R -->|"ResilientClient HTTP<br/>GET /v1/order-lines/exists"| ORD["orders"]
  PR -->|"driver MongoDB"| M[("catalog.products<br/>catalog.counters")]
  AT -->|"fichier"| TPL["/contracts/catalog/<br/>attribute_templates.json"]
  MU -.->|"signature SigV4 locale"| MINIO[("MinIO watchstore-media")]
  M -->|"change stream Debezium"| K[["watchstore.catalog.v1"]]
```

Entrant : `SchemaFactory` (résolveurs appelés par graphql-php). Sortant : MongoDB, Inventory, Orders (HTTP
avec le jeton `svc-catalog`), fichier de gabarits ; MinIO est seulement la cible des URL signées.

## 3. Structure détaillée

```
Catalog/
├── AttributeTemplates.php
├── MediaUrls.php
├── ProductRepository.php
└── Resolvers.php
```

| Fichier | Rôle |
|---|---|
| `Resolvers.php` | Table `map()` des résolveurs par type (`Query`, `Mutation`, `Product`, `ProductImage`, `Promotion`) ; règles métier ; conversions snake_case/camelCase et enums ; `currentPrice()` (statique, testée) ; `attributesType()` et `attributeField()` (union d'attributs). |
| `ProductRepository.php` | Accès MongoDB : `nextProductId`, `find`, `findMany`, `search`, `insert`, `update` (verrou optimiste), `setStatus`, `activeBrands`, `applyPromotion`, `delete`. |
| `AttributeTemplates.php` | Charge `attribute_templates.json` (sans `_comment`) et renvoie la liste des erreurs d'un jeu d'attributs. |
| `MediaUrls.php` | Client S3 (aws-sdk) vers `MEDIA_PUBLIC_ENDPOINT` ; URL `GetObject` présignée 10 minutes, bucket `watchstore-media`. |

## 4. Fonctionnement technique et fonctionnel

| Opération | Méthodes | Règles et erreurs |
|---|---|---|
| `product`, `productsByIds` | `find`, `findMany` | `null` si absent |
| `products` | `connection` → `search` | `first` ≤ 100 (20 par défaut) ; curseur = base64 du `product_id` ; `first + 1` lus pour `hasNextPage` ; recherche plein texte `$text` en français |
| `brands` | `activeBrands` | marques non vides des produits `active`, tri naturel insensible à la casse |
| `createProduct` | `validate`, `nextProductId`, `insert`, PUT Inventory | `VALIDATION_FAILED` ; `currency=EUR`, `status=active`, `version=1`, `promotion=null` ; stock initial par entrepôt |
| `updateProduct` | `find`, `validate`, `update` | `NOT_FOUND`, `VALIDATION_FAILED`, `VERSION_CONFLICT` ; champs modifiables : name, description, priceCents, images, attributes, tags |
| `archiveProduct`, `restoreProduct` | `setStatus` | `NOT_FOUND` ; `archived_at` posé ou remis à `null` ; `version` incrémentée |
| `deleteProduct` | GET Orders, `delete` | `PRODUCT_HAS_ORDERS` si `ordered=true` ; sinon `{deleted: true, archivedInstead: false}` |
| `launchBlackFriday` | `applyPromotion` | `percent` de 1 à 90 (`MAX_PROMOTION_PERCENT`), dates ISO 8601, `endsAt > startsAt`, `code` non vide (`BLACK_FRIDAY` par défaut), au moins un critère, `productIds` non vide ; produits `active` seulement |
| `Product.stock`, `totalAvailable` | GET Inventory | `[{warehouseId, available}]` et leur somme |
| `Product.currentPrice` | `currentPrice()` | remise entière (`intdiv`) si `starts_at ≤ maintenant ≤ ends_at` |

Gabarits (`contracts/catalog/attribute_templates.json`) : `automatique` (calibre, reserve_marche_h,
etancheite_m, diametre_mm, materiau_boitier), `quartz` (type_pile, etancheite_m, diametre_mm,
materiau_boitier), `connectee` (autonomie_jours, os, capteurs, compatibilite), `bracelet` (largeur_mm,
matiere), plus leurs attributs facultatifs. Un attribut non prévu est refusé.

## 5. Flux de données et interactions

1. `SchemaFactory` vérifie le rôle puis appelle le résolveur avec `($root, $args, $ctx)` ; `$ctx` contient
   `principal` et `service_headers` (jeton `svc-catalog`).
2. Le résolveur valide, puis lit ou écrit via `ProductRepository` (documents en tableaux PHP).
3. Les appels vers Inventory et Orders passent par les `ResilientClient` injectés (timeout, retry,
   disjoncteur Redis, `traceparent`).
4. Les résolveurs de `Product` mettent en forme : enums en majuscules, dates ISO 8601, `Money`, URL d'images.
5. Chaque écriture MongoDB est publiée par Debezium dans `watchstore.catalog.v1`, puis recopiée dans le lake.

## 6. Démarrage et exécution

Aucune commande propre. Dépendances à l'exécution : MongoDB (`MONGO_URI`), Inventory (`INVENTORY_URL`),
Orders (`ORDERS_URL`), Redis, fichier `ATTRIBUTE_TEMPLATES_PATH`, variables MinIO.

| Variable | Rôle | Défaut |
|---|---|---|
| `ATTRIBUTE_TEMPLATES_PATH` | gabarits | `/contracts/catalog/attribute_templates.json` |
| `MEDIA_PUBLIC_ENDPOINT` | hôte des URL signées | `http://localhost:${MINIO_API_PORT}` (code : `http://localhost:9000` si absent) |
| `MINIO_MEDIA_KEY`, `MINIO_MEDIA_SECRET` | identifiants de signature | `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD` |

Tests : `vendor/bin/phpunit tests` (`AttributeTemplatesTest`, `TelemetryTest::testPromotionAppliqueeSeulementPendantSaPeriode`).

## 7. Exemples pratiques

```graphql
mutation {
  createProduct(input: { sku: "DEMO-001", name: "Plongeuse 300", brand: "Kairos", category: AUTOMATIQUE,
    gender: MIXTE, collectionName: "Abysse", priceCents: 129000, launchDate: "2026-11-04T00:00:00+01:00",
    attributes: { calibre: "K-21", reserve_marche_h: 72, etancheite_m: 300, diametre_mm: 42, materiau_boitier: "acier" },
    initialStock: [{ warehouseId: "WH-REI", quantity: 5 }] }) {
    product { productId version price { formatted } totalAvailable } } }
# {"data":{"createProduct":{"product":{"productId":"WS-0000xx","version":1,"price":{"formatted":"1 290,00 €"},"totalAvailable":5}}}}
```

```graphql
mutation { launchBlackFriday(input: { percent: 95, startsAt: "2026-11-27", endsAt: "2026-11-30" }) { affectedCount } }
# VALIDATION_FAILED : « percent doit être compris entre 1 et 90 ; indiquez au moins un critère : category, productIds ou launchedBefore »
```

| Pour… | Ouvrir |
|---|---|
| un nouveau champ calculé de `Product` | `Resolvers.php`, bloc `'Product'` de `map()` |
| un nouveau filtre de recherche | `ProductRepository::search` (et `ProductFilter` dans le contrat) |
| le pourcentage maximal de promotion | `Resolvers::MAX_PROMOTION_PERCENT` (et le validateur Mongo) |

## 8. Guide de navigation et de maintenance

- Toute nouvelle clé écrite en base doit être prévue par le validateur `$jsonSchema` strict de
  `infra/mongo/init/01_catalog_collection.js`, sinon l'écriture est refusée par MongoDB.
- Garder la conversion des noms : snake_case en base, camelCase dans le contrat (`attributeField`).
- Une erreur métier se lève avec `ClientError` et un code du contrat (en-tête du fichier SDL).
- Pièges connus (à vérifier, non corrigés) :
  - `createProduct` écrit `collection_name` et `gender` à `null` quand ils sont omis, et `images` tel que
    reçu (`objectKey`, rôle en majuscules) alors que le validateur Mongo attend des chaînes, un enum en
    minuscules et `object_key` ;
  - `totalCount` vaut le nombre d'éléments de la page, pas le total ;
  - `NEWEST` trie par `product_id` croissant (les plus anciens d'abord) ; le curseur `product_id > after`
    ne suit pas les tris par prix ou par nom ;
  - `stock` et `totalAvailable` appellent Inventory une fois chacun et par produit (pas de regroupement,
    contrairement à la mention « DataLoader » du contrat) ;
  - l'argument `width` de `ProductImage.url` n'est pas utilisé.

Liens : [README parent](../README.md) · [README du service](../../README.md)
