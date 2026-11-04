# frontend/src/components — composants réutilisables

## 1. Présentation et rôle

Briques d'interface partagées par plusieurs écrans : le tableau générique de la console (`DataTable` et ses
compagnons), le badge de fraîcheur des données temps réel, le formulaire produit du catalogue et la garde
d'affichage par rôle. Seul `ProductForm` fait des appels réseau (GraphQL).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  subgraph pages
    O["Orders"]; AD["Admin"]; F["Flow"]; OB["Observability"]; OV["Overview"]; CA["Catalog"]
  end
  O & AD & F & OB --> DT["DataTable.tsx"]
  OV --> FR["Freshness.tsx"]
  OV & CA --> RG["RoleGuard.tsx"]
  CA --> PF["ProductForm.tsx"]
  RG --> AU["lib/auth.ts hasRole()"]
  PF -->|"gql() POST /v1/catalog/graphql"| CAT["service catalog (PHP)"]
```

## 3. Structure détaillée

```
components/
├── DataTable.tsx
├── Freshness.tsx
├── ProductForm.tsx
└── RoleGuard.tsx
```

| Fichier | Rôle |
|---|---|
| `DataTable.tsx` | `DataTable<T>` (filtres, recherche, tri, pagination, actions par ligne), `Select`, `Person`, `Pill`, `ICON`, `IconAction`. Aucun appel réseau. |
| `Freshness.tsx` | Badge « données d'il y a N s », avertissement au-delà de 120 s, « aucune donnée » si `null`. |
| `ProductForm.tsx` | Création (`createProduct`) / modification (`product` puis `updateProduct` avec `expectedVersion`) d'une montre. |
| `RoleGuard.tsx` | Affiche ses enfants si la session a l'un des rôles, sinon `fallback`. |

## 4. Fonctionnement technique et fonctionnel

- **DataTable** : les lignes sont fournies déjà chargées (`rows`) ; `searchText(row)` active la recherche,
  `columns[].sort` rend une colonne triable (premier clic : décroissant), `pageSizes` défaut `[10, 25, 50]`,
  `rowClass`, `actions`, `empty`, `loading`. Tout est calculé dans le navigateur (`createMemo`).
- **Pill** : tons `ok | warn | bad | info | muted`, chacun avec une icône SVG.
- **Freshness** : `seconds` = `data_freshness_seconds` de `GET /v1/dashboard/summary` ; > 120 s = classe `warn`.
- **ProductForm** :
  - champs d'attributs par catégorie (`FIELDS` : AUTOMATIQUE, QUARTZ, CONNECTEE, BRACELET), reflet manuel de
    `contracts/catalog/attribute_templates.json` ; types `text`, `number`, `list` (séparée par des virgules) ;
  - prix saisi en euros, envoyé en `priceCents` ; création avec `launchDate` = maintenant et
    `initialStock: [{ warehouseId: "WH-REI", quantity }]` ;
  - modification : la catégorie n'est pas modifiable, `expectedVersion` = version lue (verrou optimiste) ;
  - erreurs GraphQL affichées telles quelles (`VALIDATION_FAILED`, `VERSION_CONFLICT`, `FORBIDDEN`).
- **RoleGuard** : `hasRole(...roles)` ; confort uniquement, l'API refuse de toute façon.

## 5. Flux de données et interactions

`Catalog.tsx` ouvre `ProductForm` (`productId` = `null` pour créer) → mutation GraphQL → `onDone()` → la page
recharge sa liste. Les autres composants reçoivent leurs données par props et ne remontent que des événements
(`onClick`, `onChange`).

## 6. Démarrage et exécution

Pas d'exécution autonome : composants importés par les pages. Vérification : `cd frontend && npx tsc --noEmit`.

## 7. Exemples pratiques

```tsx
<DataTable
  rows={orders()} rowKey={(o) => o.order_id}
  searchText={(o) => `${o.order_ref} ${o.customer_name}`}
  defaultSort={{ key: "date", dir: "desc" }}
  columns={[{ key: "date", label: "Date", sort: (a, b) => a.created_at.localeCompare(b.created_at), render: (o) => o.created_at }]}
  actions={(o) => <IconAction icon={ICON.truck} label="Marquer expédiée" onClick={() => ship(o)} />} />

<RoleGuard roles={["admin", "catalog_manager"]}><button>+ Nouvelle montre</button></RoleGuard>
```

## 8. Guide de navigation et de maintenance

- Nouvel attribut ou nouvelle catégorie de montre : mettre à jour `FIELDS` de `ProductForm.tsx` **et** les
  fragments GraphQL de `pages/Catalog.tsx`, en cohérence avec `contracts/catalog/attribute_templates.json`.
- Nouvelle icône d'action : ajouter un tracé dans `ICON`.
- Styles : sections « Tableaux (components/DataTable.tsx) » et « Formulaires » de `styles.css`.
- Piège : `DataTable` ne pagine pas côté serveur ; il n'affiche que ce que la page a chargé (ex. 100 commandes).

---
Liens : [README parent](../README.md)
