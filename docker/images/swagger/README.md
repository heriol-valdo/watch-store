# docker/images/swagger/ : Swagger UI avec la documentation « Toutes les API »

## 1. Présentation et rôle

Image du conteneur `swagger-ui` (`docker/compose/gateway.yaml`, socle, `http://localhost:8083`). Elle affiche
les contrats OpenAPI de `contracts/openapi/` un par un et, en tête, une documentation unique « Toutes les API »
fusionnée à la construction de l'image par `infra/swagger/merge_contracts.py`.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  CON["contracts/"] -->|"COPY au build"| MERGE["étape merge<br/>merge_contracts.py"]
  MERGE -->|"watchstore.v1.json"| UI["swaggerapi/swagger-ui"]
  CON -->|"volume :ro au runtime<br/>contracts/openapi"| UI
  EP["infra/swagger/contracts-entrypoint.sh"] -->|"URLS"| UI
  NAV["Navigateur :8083"] --> UI
```

## 3. Structure détaillée

```
docker/images/swagger/
├── README.md
└── Dockerfile
```

| Fichier | Rôle |
|---|---|
| `Dockerfile` | Étape `python:${PYTHON_VERSION}-slim` (`pyyaml==6.0.2`) : `python /merge_contracts.py /contracts /out/watchstore.v1.json` ; étape `swaggerapi/swagger-ui:${SWAGGER_UI_VERSION}` : JSON copié dans `/usr/share/nginx/html/all/` |

## 4. Fonctionnement technique et fonctionnel

- La fusion est faite **au build** : un contrat modifié n'apparaît dans « Toutes les API » qu'après
  reconstruction (`make up` reconstruit, ou `docker compose build swagger-ui`).
- Les contrats individuels sont **montés** au démarrage (`./contracts/openapi` en lecture seule) : ils
  sont à jour sans reconstruction, après un simple redémarrage.
- `contracts-entrypoint.sh` (dans `infra/swagger/`) construit la variable `URLS` à partir des fichiers
  présents (un contrat ajouté apparaît sans configuration), met « Toutes les API » en premier
  (`URLS_PRIMARY_NAME`) puis lance l'entrypoint d'origine de l'image.

## 5. Flux de données et interactions

`contracts/**` → `merge_contracts.py` → `/all/watchstore.v1.json` ; `contracts/openapi/*.yaml` →
`/contracts/<nom>.yaml`. Le bouton « Try it out » appelle `http://localhost:8080/v1` (champ `servers` des
contrats), donc Traefik, avec un jeton saisi dans « Authorize ».

## 6. Démarrage et exécution

| Variable | Rôle | Défaut |
|---|---|---|
| `SWAGGER_UI_VERSION` | image Swagger UI | `v5.17.14` |
| `PYTHON_VERSION` | étape de fusion | `3.12` |
| `SWAGGER_PORT` | port publié | `8083` |

```bash
docker compose up -d --build swagger-ui
```

## 7. Exemples pratiques

```bash
curl -s http://localhost:8083/all/watchstore.v1.json | python3 -c 'import sys,json; print(len(json.load(sys.stdin)["paths"]))'
curl -s http://localhost:8083/contracts/orders.v1.yaml | head -5
```

## 8. Guide de navigation et de maintenance

- Documenter un nouveau service : déposer `contracts/openapi/<nom>.v1.yaml`, puis reconstruire `swagger-ui`.
- Logique de fusion : `infra/swagger/merge_contracts.py` ; liste des contrats : `infra/swagger/contracts-entrypoint.sh`.
- Logs : `make logs s=swagger-ui`. Échec de build = contrat YAML invalide (vérifier avec `make test`).

---
Liens : [README parent (docker/images)](../README.md) · [contracts/openapi](../../../contracts/openapi/README.md) · [infra/swagger](../../../infra/swagger/README.md)
