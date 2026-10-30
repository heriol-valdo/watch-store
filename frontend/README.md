# Front (TypeScript / SolidJS)

Cinq onglets : Vue d'ensemble, Commandes, Catalogue, Logistique, Observabilité (ADR-017).
Les types des API sont **générés depuis `contracts/openapi`** : si un contrat change et que le front
ne suit pas, `npm run build` échoue. Le catalogue est lu en GraphQL avec l'union des attributs.

```bash
npm install
npm run dev        # http://localhost:5173, appels /v1 relayés vers la gateway (localhost:8080)
npm run build      # génère les types, vérifie avec tsc, construit
```

Le jeton est gardé en mémoire et renouvelé avant expiration. Les onglets sont filtrés selon le rôle
par confort ; les API contrôlent toujours les droits (403).
