# frontend/src/lib — session, temps réel et utilitaires

## 1. Présentation et rôle

Services transverses du front, sans interface : la session JWT (`auth.ts`), la lecture du flux SSE des alertes
(`sse.ts`), le flux d'alertes partagé avec son et notification (`alerts.ts`), les compteurs « À traiter »
(`todo.ts`) et le formatage français (`format.ts`).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  LG["pages/Login"] --> AU["auth.ts"]
  API["api/client.ts"] --> AU
  SSE["sse.ts"] --> AU
  AL["alerts.ts"] --> SSE
  AL --> API
  TD["todo.ts"] --> API
  TD --> AU
  APP["App.tsx"] --> AL & TD & AU
  OV["pages/Overview"] --> AL & TD
  AU -->|"POST /v1/auth/login, /v1/auth/refresh"| AUTH["service auth"]
  SSE -->|"SSE GET /v1/dashboard/alerts/stream"| D["service dashboard"]
```

## 3. Structure détaillée

```
lib/
├── alerts.ts
├── auth.ts
├── format.ts
├── sse.ts
└── todo.ts
```

| Fichier | Rôle |
|---|---|
| `auth.ts` | Signal `session` (jeton en mémoire), `login()`, `logout()`, `accessToken()` (refresh 1 min avant expiration), `hasRole()`, type `Role`. |
| `sse.ts` | `subscribeAlerts(onAlert)` : SSE par `fetch` en flux avec `Authorization`, reconnexion 2 s ; type `LiveAlert`. |
| `alerts.ts` | `liveAlerts()` (singleton : historique + direct, 50 dernières, `latest` en toast 8 s, son), `playAlert()`, `resetAlerts()`. |
| `todo.ts` | `todo()` (singleton : compteurs rafraîchis toutes les 20 s), `resetTodo()`. |
| `format.ts` | `euros`, `dateTime`, `pct`, `int`, `ago` ; libellés `ORDER_STATUS`, `ALERT_TYPE`, `SEVERITY`. |

## 4. Fonctionnement technique et fonctionnel

- **JWT** : `login()` reçoit `access_token` (RS256, 15 min), `refresh_token`, `expires_in`, lit `sub` et `roles`
  dans le payload (sans vérifier la signature : c'est le rôle de Traefik et des services). Pas de `localStorage`
  pour le jeton : recharger = se reconnecter. `accessToken()` renouvelle via `POST /v1/auth/refresh` (refresh à
  usage unique) ; un échec déconnecte.
- **SSE** : `EventSource` ne permet pas d'en-tête `Authorization`, d'où `fetch` + `TextDecoderStream`. Les
  événements sont séparés par une ligne vide ; seule la ligne `data: ` est décodée en JSON. Le serveur envoie un
  `: keep-alive` chaque seconde.
- **Alertes** : son Web Audio — critique : 2 bips à 988 Hz puis 1319 Hz ; attention : 1 bip à 660 Hz ; info :
  silencieux ; au plus un son toutes les 3 s (sauf test). Préférence dans `localStorage` (`watchstore.sound`).
  Activer le son joue un bip de confirmation (et débloque l'audio du navigateur par ce clic).
- **Compteurs** : `critical`/`warning` = alertes de la dernière heure ; `lowStock`, `outOfStock` (disponible = 0) ;
  `saturated` (statut `saturation_proche`) ; `degraded` (santé ≠ `ok`) ; `failedPayments`, `pendingOrders`
  (commandes du jour, `limit=100`). Chaque requête n'est faite que pour les rôles autorisés (les rôles sont lus à la
  création du singleton).
- Les singletons utilisent `createRoot` pour vivre hors des composants ; `reset*()` les détruit à la déconnexion.

## 5. Flux de données et interactions

```mermaid
sequenceDiagram
  participant AL as alerts.ts
  participant S as sse.ts
  participant D as dashboard
  AL->>D: GET /v1/dashboard/alerts (historique)
  AL->>S: subscribeAlerts(cb)
  S->>D: GET /v1/dashboard/alerts/stream (Bearer)
  loop flux
    D-->>S: event: alert / data: {...}
    S-->>AL: onAlert(alerte)
    AL-->>AL: liste (50), son, latest (toast 8 s)
  end
  Note over S,D: coupure → nouvelle tentative après 2 s
```

## 6. Démarrage et exécution

Modules importés par l'application, pas d'exécution autonome. Aucune variable d'environnement. Pour avoir des
alertes : `make up-stream` (jobs Flink) puis par exemple `make demo-rupture`.

## 7. Exemples pratiques

```ts
import { login, hasRole, accessToken } from "./auth";
const err = await login("logistics@watchstore.local", "<DEMO_PASSWORD>");  // null si OK
hasRole("admin", "logistics");                                             // true
const jwt = await accessToken();                                           // renouvelé si besoin

import { ago, euros } from "./format";
euros(129900);   // "1 299,00 €"
ago(new Date(Date.now() - 180_000).toISOString());   // "il y a 3 min"
```

## 8. Guide de navigation et de maintenance

- Nouveau type d'alerte émis par Flink : ajouter son libellé dans `ALERT_TYPE` (`format.ts`).
- Nouveau statut de commande : `ORDER_STATUS` (`format.ts`) et, si besoin, `TONE`/`NEXT` de `pages/Orders.tsx`.
- Nouvelle pastille de menu : calculer le compteur dans `todo.ts`, le brancher dans `SECTIONS` (`App.tsx`).
- Pas d'alertes : vérifier `make logs s=dashboard` et que le profil `stream` tourne ; dans le navigateur, onglet
  Réseau, la requête `alerts/stream` doit rester ouverte.
- Piège : appeler `liveAlerts()` ou `todo()` avant la connexion crée le singleton avec une session vide.

---
Liens : [README parent](../README.md)
