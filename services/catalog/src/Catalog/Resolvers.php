<?php
/**
 * Logique métier du catalogue : un résolveur par champ du contrat contracts/graphql/catalog.v1.graphql.
 *
 * Entrées : arguments GraphQL et contexte (principal du JWT, service_headers avec le jeton svc-catalog).
 * Sorties : tableaux PHP sérialisés par graphql-php (Product, ProductConnection, payloads des mutations).
 * Interactions : ProductRepository (MongoDB), AttributeTemplates (gabarits), MediaUrls (MinIO), service
 *   Stock via ResilientClient (PUT /v1/inventory/{id} à la création, GET /v1/inventory/{id} pour stock et
 *   totalAvailable) et service Commandes (GET /v1/order-lines/exists avant une suppression).
 * Règles : snake_case en base, camelCase dans le contrat ; enums stockés en minuscules ; suppression refusée
 *   si le produit a déjà été commandé (PRODUCT_HAS_ORDERS) ; Black Friday de 1 à 90 % sur les produits
 *   actifs, au moins un critère ; currentPrice applique la promotion pendant sa période seulement.
 */
declare(strict_types=1);

namespace App\Catalog;

use App\GraphQL\ClientError;
use MongoDB\BSON\UTCDateTime;
use WatchStore\Common\ResilientClient;

/**
 * Resolvers du contrat contracts/graphql/catalog.v1.graphql.
 * Les droits (@auth) sont appliqués en amont par SchemaFactory, sur chaque champ.
 */
final class Resolvers
{
    private const UNION = ['automatique' => 'AutomaticAttributes', 'quartz' => 'QuartzAttributes',
                           'connectee' => 'SmartAttributes', 'bracelet' => 'StrapAttributes'];
    /** Au-delà, la saisie est presque sûrement une erreur (100 % = produit gratuit). */
    private const MAX_PROMOTION_PERCENT = 90;

    public function __construct(private readonly ProductRepository $repo, private readonly AttributeTemplates $templates,
                                private readonly ResilientClient $inventory, private readonly ResilientClient $orders,
                                private readonly MediaUrls $media) {}

    /** @return array<string, array<string, callable>> resolvers par type */
    public function map(): array
    {
        return [
            'Query' => [
                'product' => fn ($root, array $a) => $this->repo->find($a['productId']),
                'productsByIds' => fn ($root, array $a) => $this->repo->findMany($a['productIds']),
                'products' => fn ($root, array $a) => $this->connection($a),
                'brands' => fn () => $this->brands(),
            ],
            'Mutation' => [
                'createProduct' => fn ($root, array $a, $ctx) => ['product' => $this->create($a['input'], $ctx)],
                'updateProduct' => fn ($root, array $a) => ['product' => $this->update($a['productId'], $a['input'])],
                'archiveProduct' => fn ($root, array $a) => ['product' => $this->status($a['productId'], 'inactive')],
                'restoreProduct' => fn ($root, array $a) => ['product' => $this->status($a['productId'], 'active')],
                'deleteProduct' => fn ($root, array $a, $ctx) => $this->delete($a['productId'], $ctx),
                'launchBlackFriday' => fn ($root, array $a) => $this->launchBlackFriday($a['input']),
            ],
            'Product' => [
                'productId' => fn (array $p) => $p['product_id'],
                'collectionName' => fn (array $p) => $p['collection_name'] ?? null,
                'category' => fn (array $p) => strtoupper($p['category']),
                'status' => fn (array $p) => strtoupper($p['status']),
                'gender' => fn (array $p) => isset($p['gender']) ? strtoupper($p['gender']) : null,
                'price' => fn (array $p) => self::money($p['price_cents']),
                'currentPrice' => fn (array $p) => self::money(self::currentPrice($p)),
                'launchDate' => fn (array $p) => self::iso($p['launch_date']),
                'createdAt' => fn (array $p) => self::iso($p['created_at']),
                'updatedAt' => fn (array $p) => self::iso($p['updated_at']),
                'attributes' => fn (array $p) => $p['attributes'] + ['__category' => $p['category']],
                'rawAttributes' => fn (array $p) => $p['attributes'],
                'tags' => fn (array $p) => $p['tags'] ?? [],
                'images' => fn (array $p) => $p['images'] ?? [],
                'stock' => fn (array $p, $a, $ctx) => $this->stock($p['product_id'], $ctx),
                'totalAvailable' => fn (array $p, $a, $ctx) => array_sum(array_column($this->stock($p['product_id'], $ctx), 'available')),
            ],
            'ProductImage' => [
                'objectKey' => fn (array $i) => $i['object_key'],
                'role' => fn (array $i) => strtoupper($i['role']),
                'url' => fn (array $i, array $a) => $this->media->presigned($i['object_key']),
            ],
            'Promotion' => [
                'startsAt' => fn (array $pr) => self::iso($pr['starts_at']),
                'endsAt' => fn (array $pr) => self::iso($pr['ends_at']),
            ],
        ];
    }

    /**
     * Résolution de l'union : le type GraphQL dépend de la catégorie de la montre.
     *
     * @param array<string, mixed> $attrs
     */
    public static function attributesType(array $attrs): string
    {
        return self::UNION[$attrs['__category']];
    }

    /**
     * Les attributs Mongo sont en snake_case, le contrat GraphQL en camelCase.
     *
     * @param array<string, mixed> $attrs
     */
    public static function attributeField(array $attrs, string $field): mixed
    {
        return $attrs[strtolower(preg_replace('/(?<!^)[A-Z]/', '_$0', $field))] ?? null;
    }

    /**
     * @param array<string, mixed> $in
     * @param array<string, mixed> $ctx
     * @return array<string, mixed>
     */
    private function create(array $in, array $ctx): array
    {
        $category = strtolower($in['category']);
        if ($errors = $this->templates->validate($category, $in['attributes'])) {
            throw new ClientError(implode(' ; ', $errors), extensions: ['code' => 'VALIDATION_FAILED']);
        }
        $id = $this->repo->nextProductId();
        $this->repo->insert([
            'product_id' => $id, 'sku' => $in['sku'], 'name' => $in['name'], 'brand' => $in['brand'],
            'collection_name' => $in['collectionName'] ?? null, 'category' => $category,
            'gender' => isset($in['gender']) ? strtolower($in['gender']) : null, 'price_cents' => $in['priceCents'],
            'currency' => 'EUR', 'status' => 'active', 'launch_date' => new UTCDateTime(strtotime($in['launchDate']) * 1000),
            'description' => $in['description'] ?? '', 'images' => $in['images'] ?? [], 'attributes' => $in['attributes'],
            'tags' => $in['tags'] ?? [],
        ]);
        // Le stock vit dans un autre service : création par API, idempotente (PUT). Contrôlée par un job si elle échoue.
        $levels = array_map(fn ($s) => ['warehouse_id' => $s['warehouseId'], 'on_hand' => $s['quantity']], $in['initialStock'] ?? []);
        $this->inventory->request('PUT', "/v1/inventory/$id", ['json' => ['reason' => 'initial', 'levels' => $levels], 'headers' => $ctx['service_headers']]);
        return $this->repo->find($id);
    }

    /**
     * @param array<string, mixed> $in
     * @return array<string, mixed>
     */
    private function update(string $id, array $in): array
    {
        $map = ['name' => 'name', 'description' => 'description', 'priceCents' => 'price_cents', 'images' => 'images', 'attributes' => 'attributes', 'tags' => 'tags'];
        $set = [];
        foreach ($map as $gql => $mongo) {
            if (array_key_exists($gql, $in)) { $set[$mongo] = $in[$gql]; }
        }
        $current = $this->repo->find($id) ?? throw new ClientError('Produit introuvable', extensions: ['code' => 'NOT_FOUND']);
        if (isset($set['attributes']) && ($errors = $this->templates->validate($current['category'], $set['attributes']))) {
            throw new ClientError(implode(' ; ', $errors), extensions: ['code' => 'VALIDATION_FAILED']);
        }
        if (!$this->repo->update($id, $in['expectedVersion'], $set)) {
            throw new ClientError('Le produit a été modifié entre-temps', extensions: ['code' => 'VERSION_CONFLICT']);
        }
        return $this->repo->find($id);
    }

    /** @return array<string, mixed> */
    private function status(string $id, string $status): array
    {
        $this->repo->find($id) ?? throw new ClientError('Produit introuvable', extensions: ['code' => 'NOT_FOUND']);
        $this->repo->setStatus($id, $status);
        return $this->repo->find($id);
    }

    /**
     * Produit déjà commandé : on refuse la suppression, il faut archiver (sujet, slide 5).
     *
     * @param array<string, mixed> $ctx
     * @return array<string, mixed>
     */
    private function delete(string $id, array $ctx): array
    {
        $r = $this->orders->request('GET', '/v1/order-lines/exists', ['query' => ['product_id' => $id], 'headers' => $ctx['service_headers']]);
        if ($r->toArray()['ordered']) {
            throw new ClientError('Produit déjà commandé : archivez-le au lieu de le supprimer', extensions: ['code' => 'PRODUCT_HAS_ORDERS']);
        }
        $this->repo->delete($id);
        return ['deleted' => true, 'archivedInstead' => false, 'product' => null];
    }

    /**
     * Marques distinctes des produits actifs, ordre alphabétique sans tenir compte de la casse.
     *
     * @return list<string>
     */
    private function brands(): array
    {
        $brands = $this->repo->activeBrands();
        sort($brands, \SORT_NATURAL | \SORT_FLAG_CASE);
        return $brands;
    }

    /**
     * Promotion groupée (bonus de la matrice des droits). Le prix catalogue (price_cents) ne change pas :
     * seule la promotion est posée, et currentPrice() l'applique pendant sa période de validité.
     *
     * @param array<string, mixed> $in
     * @return array<string, mixed>
     */
    private function launchBlackFriday(array $in): array
    {
        $errors = [];
        $percent = $in['percent'];
        if ($percent < 1 || $percent > self::MAX_PROMOTION_PERCENT) {
            $errors[] = 'percent doit être compris entre 1 et ' . self::MAX_PROMOTION_PERCENT;
        }
        $code = trim((string) ($in['code'] ?? 'BLACK_FRIDAY'));
        if ($code === '') {
            $errors[] = 'code ne peut pas être vide';
        }
        $startsAt = self::parseDate($in['startsAt'], 'startsAt', $errors);
        $endsAt = self::parseDate($in['endsAt'], 'endsAt', $errors);
        if ($startsAt && $endsAt && $endsAt <= $startsAt) {
            $errors[] = 'endsAt doit être postérieur à startsAt';
        }
        $criteria = [];
        if (isset($in['category'])) {
            $criteria['category'] = strtolower($in['category']);
        }
        if (isset($in['productIds'])) {
            if ($in['productIds'] === []) {
                $errors[] = 'productIds ne peut pas être une liste vide';
            }
            $criteria['product_ids'] = array_values(array_unique($in['productIds']));
        }
        if (isset($in['launchedBefore']) && ($before = self::parseDate($in['launchedBefore'], 'launchedBefore', $errors))) {
            $criteria['launched_before'] = new UTCDateTime($before);
        }
        if ($criteria === [] && !isset($in['launchedBefore'])) {
            // Garde-fou : on ne remise pas tout le catalogue par erreur.
            $errors[] = 'indiquez au moins un critère : category, productIds ou launchedBefore';
        }
        if ($errors) {
            throw new ClientError(implode(' ; ', $errors), extensions: ['code' => 'VALIDATION_FAILED']);
        }
        $promotion = ['code' => $code, 'percent' => $percent,
                      'starts_at' => new UTCDateTime($startsAt), 'ends_at' => new UTCDateTime($endsAt)];
        $count = $this->repo->applyPromotion($criteria, $promotion);
        return ['affectedCount' => $count, 'promotion' => $promotion];
    }

    /** @param list<string> $errors */
    private static function parseDate(mixed $value, string $field, array &$errors): ?\DateTimeImmutable
    {
        try {
            return new \DateTimeImmutable((string) $value);
        } catch (\Exception) {
            $errors[] = "$field n'est pas une date valide (ISO 8601 attendu)";
            return null;
        }
    }

    /**
     * @param array<string, mixed> $a
     * @return array<string, mixed>
     */
    private function connection(array $a): array
    {
        $first = min($a['first'] ?? 20, 100);
        $sort = match ($a['sort'] ?? 'NEWEST') {
            'PRICE_ASC' => ['price_cents' => 1], 'PRICE_DESC' => ['price_cents' => -1],
            'NAME_ASC' => ['name' => 1], default => ['product_id' => 1],
        };
        $rows = $this->repo->search($a['filter'] ?? [], $sort, $first, isset($a['after']) ? base64_decode($a['after']) : null);
        $hasNext = count($rows) > $first;
        $rows = array_slice($rows, 0, $first);
        $edges = array_map(fn ($p) => ['cursor' => base64_encode($p['product_id']), 'node' => $p], $rows);
        return ['edges' => $edges, 'totalCount' => count($edges),
                'pageInfo' => ['hasNextPage' => $hasNext, 'endCursor' => $edges ? end($edges)['cursor'] : null]];
    }

    /**
     * @param array<string, mixed> $ctx
     * @return list<array{warehouseId: string, available: int}>
     */
    private function stock(string $productId, array $ctx): array
    {
        $rows = $this->inventory->request('GET', "/v1/inventory/$productId", ['headers' => $ctx['service_headers']])->toArray(false);
        return array_map(fn ($r) => ['warehouseId' => $r['warehouse_id'], 'available' => $r['available']], $rows);
    }

    /** @param array<string, mixed> $p */
    public static function currentPrice(array $p): int
    {
        $promo = $p['promotion'] ?? null;
        $now = time() * 1000;
        if ($promo && (int) (string) $promo['starts_at'] <= $now && $now <= (int) (string) $promo['ends_at']) {
            return intdiv($p['price_cents'] * (100 - $promo['percent']), 100);
        }
        return $p['price_cents'];
    }

    /** @return array{cents: int, currency: string, formatted: string} */
    private static function money(int $cents): array
    {
        return ['cents' => $cents, 'currency' => 'EUR', 'formatted' => number_format($cents / 100, 2, ',', ' ') . ' €'];
    }

    private static function iso(mixed $d): string
    {
        return $d instanceof UTCDateTime ? $d->toDateTime()->format(\DATE_ATOM) : (string) $d;
    }
}
