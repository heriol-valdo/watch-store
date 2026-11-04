# frontend/src — code de la console SolidJS

## 1. Présentation et rôle

`src/` contient tout le code exécuté dans le navigateur : point d'entrée, routeur et coquille de la console,
feuille de style, et les sous-dossiers clients API, composants, services transverses et pages. C'est le seul
dossier compilé par `tsc` (`tsconfig.json` : `include: ["src"]`) et regroupé par Vite.

## 2. Positionnement dans l'architecture

```mermaid
flowchart TB
  H["index.html"] --> I["index.tsx"]
  I --> A["App.tsx<br/>Router · Layout · Shell"]
  I --> CSS["styles.css"]
  A --> P["pages/"]
  A --> L["lib/ (auth, alerts, todo, format)"]
  P --> CO["components/"]
  P --> L
  P --> API["api/client.ts"]
  L --> API
  API -->|"HTTP /v1, GraphQL, SSE via Traefik"| S["services WatchStore"]
```

Entrant : `index.html` (Vite). Sortant : les services via la gateway (REST, GraphQL, SSE), `GET /tools.json`.

## 3. Structure détaillée

```
src/
├── index.tsx        point d'entrée
├── App.tsx          routeur, garde d'authentification, coquille
├── styles.css       thème global
├── api/             clients typés (+ generated/, généré)
├── components/      composants réutilisables
├── lib/             session, SSE, alertes, compteurs, formats
└── pages/           un écran par onglet + Login
```

| Fichier / dossier | Rôle |
|---|---|
| `index.tsx` | **Point d'entrée** : importe `styles.css` et monte `<App />` dans `#root`. |
| `App.tsx` | Routes (`/`, `/commandes`, `/catalogue`, `/logistique`, `/flux`, `/observabilite`, `/outils`, `/admin`, `*` → `/`), pages en `lazy()`. `Layout` : `Login` sans session, sinon `Shell` (barre latérale `SECTIONS` filtrée par rôle avec pastilles, fil d'Ariane, palette Ctrl/⌘ + K, horloge, son, menu de compte `GET /v1/auth/me`, toast d'alerte). |
| `styles.css` | Thème sombre « salle de contrôle », variables `:root`, sections par écran. |
| [`api/`](api/README.md) | Clients `openapi-fetch` et `gql()`. |
| [`components/`](components/README.md) | `DataTable` et compagnons, `Freshness`, `ProductForm`, `RoleGuard`. |
| [`lib/`](lib/README.md) | `auth`, `sse`, `alerts`, `todo`, `format`. |
| [`pages/`](pages/README.md) | `Overview`, `Orders`, `Catalog`, `Logistics`, `Flow`, `Observability`, `Tools`, `Admin`, `Login`. |

## 4. Fonctionnement technique et fonctionnel

- **Réactivité SolidJS** : signaux (`createSignal`), données distantes (`createResource`) ; seul le texte qui
  change est mis à jour (ADR-017).
- **Garde d'authentification** : `Layout` affiche `Login` tant que `session()` (lib/auth) est vide.
- **Navigation par rôle** : `SECTIONS` associe chaque onglet à ses rôles et à un compteur `todo()` éventuel
  (critique, paiements refusés, stock bas, services dégradés). Filtrage d'affichage uniquement (API → 403).
- **Palette** « Aller à… » : Ctrl/⌘ + K, flèches, Entrée, Échap.
- **Déconnexion** : `resetTodo()`, `resetAlerts()` (ferme le SSE), `logout()`.

## 5. Flux de données et interactions

`index.html` → `index.tsx` → `App` ; après connexion, `Shell` démarre `todo()` (requêtes toutes les 20 s) et
`liveAlerts()` (historique + SSE) ; chaque page charge ses données par `api/client.ts` et se rafraîchit par
minuterie. Les alertes reçues remontent en toast dans `Shell` et dans le journal de la Vue d'ensemble.

## 6. Démarrage et exécution

```bash
cd frontend && npm install && npm run gen:api
npm run dev            # http://localhost:5173 (pile lancée : make up)
npx tsc --noEmit       # vérification des types
```

Aucune variable d'environnement lue par `src/` (chemins relatifs uniquement). Voir le [README parent](../README.md).

## 7. Exemples pratiques

- Ajouter un onglet « Retours » réservé à `logistics` : créer `pages/Returns.tsx`, puis dans `App.tsx`
  `const Returns = lazy(() => import("./pages/Returns"));`, `<Route path="/retours" component={Returns} />` et une
  entrée `{ path: "/retours", label: "Retours", icon: …, roles: ["admin", "logistics"] }` dans `SECTIONS`.
- Ouvrir la palette : Ctrl + K, taper « obs », Entrée → `/observabilite`.

## 8. Guide de navigation et de maintenance

| Pour… | Ouvrir |
|---|---|
| Routes, menu, rôles des onglets, en-tête | `App.tsx` |
| Couleurs, mise en page | `styles.css` |
| Appels réseau | `api/client.ts` |
| Comportement d'un écran | `pages/<Écran>.tsx` |

Pièges : `noUncheckedIndexedAccess` est actif (accès indexés potentiellement `undefined`) ; une route ajoutée
sans entrée `SECTIONS` est accessible mais invisible dans le menu.

---
Liens : [README parent](../README.md) · [api/](api/README.md) · [components/](components/README.md) ·
[lib/](lib/README.md) · [pages/](pages/README.md)
