# Service dashboard (Python / FastAPI)

Lecture seule des résultats calculés par Flink (schéma analytics) et flux SSE des alertes.

| | |
|---|---|
| Contrat | `contracts/openapi/dashboard.v1.yaml` |
| Données | PostgreSQL, schéma `analytics` (rôle `svc_analytics`, partagé avec Flink qui y écrit) |
| Modèles | aucun `app/contract_models.py` dans ce service (voir section 8) |
| Transverse | `libs/python/watchstore_common` (app_factory, sécurité, erreurs ; logs et télémétrie via `create_app`) |

## 1. Présentation et rôle

Dashboard est la **couche de restitution** du temps réel : il ne calcule rien et n'écrit rien. Il lit ce que les jobs
Flink ont écrit dans le schéma `analytics` (KPI à la minute, alertes, remplissage des entrepôts) et le sert au front :

- **Vue d'ensemble** : totaux du jour comparés à hier à heure égale, courbe horaire, dernières alertes ;
- **alertes en direct** en Server-Sent Events (`/v1/dashboard/alerts/stream`), sonores côté front pour les critiques ;
- **Logistique** : taux de remplissage de chaque entrepôt ;
- **Plateforme** (admin) : santé des cibles Prometheus et instantané de toute la chaîne de données pour l'écran
  « Flux & orchestration » (services, topics Kafka, retards des consommateurs, connecteurs Debezium, jobs Flink, jobs du lake).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  K[["Kafka<br/>payments, inventory, clickstream"]] --> F["Flink (6 jobs)"]
  F -->|"JDBC upsert (svc_analytics)"| A[("PostgreSQL analytics<br/>kpi_windows, alerts, warehouse_fill")]
  FE["Front SolidJS"] -->|"HTTP + SSE"| T["Traefik :8080<br/>api-chain"]
  T --> D["dashboard :8000"]
  D -->|"SELECT"| A
  D -->|"HTTP /api/v1/query"| P["Prometheus :9090<br/>(profil obs)"]
  D -->|"HTTP /connectors"| KC["Kafka Connect :8083<br/>(profil stream)"]
  D -->|"HTTP /jobs"| FJ["Flink JobManager :8081<br/>(profil stream)"]
  D -->|"fichier monté"| OF["infra/cron/ofelia.ini"]
```

| Sens | Qui / quoi | Protocole |
|---|---|---|
| Entrant | Front via Traefik (`/v1/dashboard`, `/v1/logistics`, `/v1/platform`) | HTTP + JWT, SSE |
| Sortant | PostgreSQL `analytics` (rôle `svc_analytics`) | SQL (asyncpg) |
| Sortant | Prometheus, Kafka Connect, Flink (API REST) | HTTP (httpx) |
| Fichier monté | `./infra/cron/ofelia.ini` > `/config/ofelia.ini` (lecture seule) | fichier INI |
| Sortant | Logs > Fluent Bit ; traces > otel-collector ; `/metrics` collecté par Prometheus | JSON, OTLP, HTTP |

Le service n'est appelé par aucun autre service et ne produit aucun événement Kafka.

## 3. Structure détaillée

```
services/dashboard/
├── README.md
├── compose.yaml
├── pyproject.toml
├── requirements.txt
└── app/
    ├── __init__.py
    └── main.py        point d'entrée : configuration, toutes les routes
```

| Fichier / dossier | Rôle |
|---|---|
| `compose.yaml` | **Démarrage** : image `docker/images/python`, `DATABASE_URL` (`svc_analytics`), `PROMETHEUS_URL`, `KAFKA_CONNECT_URL`, `FLINK_URL`, montage d'`ofelia.ini`, routeur Traefik sur les trois préfixes, labels Prometheus. |
| `pyproject.toml` | **Config** de développement et pytest (non utilisé par l'image). |
| `requirements.txt` | uvicorn ; le reste vient de `libs/python`. |
| `app/` | Code (voir [app/README.md](app/README.md)) ; **point d'entrée** `app/main.py` (la classe `Settings` y est aussi). |

Pas de dossier `tests/` : le service n'a pas de test unitaire (la CI accepte le code de sortie 5 de pytest).

## 4. Fonctionnement technique et fonctionnel

| Route | Rôles | Lit | Renvoie |
|---|---|---|---|
| `GET /v1/dashboard/summary` | admin, catalog_manager, analyst, logistics | `kpi_windows` | `orders_count`, `revenue_cents`, `avg_basket_cents` (= CA / commandes), `payment_failures` depuis minuit ; `stockout_rate` (dernière valeur) ; `data_freshness_seconds` (âge du dernier `computed_at`) ; `previous` = hier de minuit à la même heure |
| `GET /v1/dashboard/orders-hourly?day_offset=0` | idem | `kpi_windows` | Une ligne par heure ayant des données (`hour`, `orders`, `revenue_cents`, `payment_failures`), `day_offset` borné à 0..30 |
| `GET /v1/dashboard/alerts?limit=50` | idem | `alerts` | Dernières alertes, 200 au plus |
| `GET /v1/dashboard/alerts/stream` | idem | `alerts` | SSE : `event: alert` + `data: {...}` pour chaque alerte plus récente que la dernière vue, `: keep-alive` chaque seconde |
| `GET /v1/logistics/warehouses/fill-rate` | admin, analyst, logistics | `warehouse_fill` | Dernière mesure de chaque entrepôt (`fill_pct`, `status` `normal` ou `saturation_proche`) |
| `GET /v1/platform/health` | admin | Prometheus | Par cible : `target`, `job`, `service`, `language`, `status` (`ok` si `up=1` et ratio 5xx ≤ 1 %, sinon `degraded`) ; **503** `DEPENDENCY_UNAVAILABLE` si Prometheus est injoignable |
| `GET /v1/platform/pipeline` | admin | Prometheus, Kafka Connect, Flink, `ofelia.ini` | `services`, `topics`, `consumers`, `connectors`, `flink`, `lake`, `unavailable` |

Règles : les sommes de KPI ne portent que sur `orders_count`, `revenue_cents`, `payment_failures` (Flink n'écrit jamais
`avg_basket_cents`) ; `pipeline` interroge les trois sources en parallèle (`asyncio.gather(..., return_exceptions=True)`)
et liste une source en échec dans `unavailable` au lieu d'échouer ; les jobs Flink `CANCELED` sont ignorés ; le planning
Ofelia `0 15 1 * * *` est traduit en « tous les jours à 01:15 ».

## 5. Flux de données et interactions

```mermaid
sequenceDiagram
  participant I as Inventory (outbox)
  participant K as Kafka inventory.v1
  participant F as Flink LowStockAlertJob
  participant A as analytics.alerts
  participant D as Dashboard (SSE)
  participant B as Navigateur
  B->>D: GET /v1/dashboard/alerts/stream (fetch en flux + Bearer)
  I->>K: stock_reserved (Debezium)
  K->>F: événement
  F->>A: INSERT alerte (lot JDBC ≤ 1 s)
  loop chaque seconde
    D->>A: SELECT * FROM alerts WHERE detected_at > dernier vu
    D-->>B: event: alert / data: {...}
  end
```

Le front n'utilise pas `EventSource` (pas d'en-tête `Authorization` possible) mais `fetch` en flux
(`frontend/src/lib/sse.ts`) et se reconnecte après 2 s.

## 6. Démarrage et exécution

Socle (`make up`) : le service démarre mais les KPI restent vides sans Flink. `make up-stream` alimente `analytics` ;
`make up-obs` active `/v1/platform/health` et la partie Prometheus de `/v1/platform/pipeline`.

```bash
docker compose up -d --build dashboard      # ou make restart s=dashboard
cd services/dashboard && pip install -e ../../libs/python/watchstore_common pytest pytest-asyncio
JWT_PUBLIC_KEY_PATH=/dev/null pytest -q      # aucun test aujourd'hui (code de sortie 5)
```

| Variable | Rôle | Défaut |
|---|---|---|
| `DATABASE_URL` | `postgresql://svc_analytics:${ANALYTICS_DB_PWD}@postgres:5432/${POSTGRES_DB}` | (compose) |
| `ANALYTICS_DB_PWD` | Mot de passe du rôle `svc_analytics` | `CHANGE_ME` (`.env.example`) |
| `PROMETHEUS_URL` | Santé et métriques | `http://prometheus:9090` |
| `KAFKA_CONNECT_URL` | État des connecteurs Debezium | `http://kafka-connect:8083` |
| `FLINK_URL` | Jobs et checkpoints | `http://flink-jobmanager:8081` |
| `OFELIA_CONFIG` | Planning des jobs du lake (code) | `/config/ofelia.ini` |
| `JWT_PUBLIC_KEY_PATH`, `OTLP_ENDPOINT`, `LOG_LEVEL`, `TZ` | Communs | `/run/secrets/jwt_public.pem`, `otel-collector:4317`, `INFO`, `Europe/Paris` |

## 7. Exemples pratiques

```bash
TOKEN=...   # jeton d'un compte analyst ou admin
curl -s localhost:8080/v1/dashboard/summary -H "Authorization: Bearer $TOKEN"
# {"orders_count":42,"revenue_cents":1835000,"avg_basket_cents":43690,"payment_failures":3,
#  "stockout_rate":0.02,"data_freshness_seconds":640,"previous":{...}}
curl -s "localhost:8080/v1/dashboard/orders-hourly?day_offset=1" -H "Authorization: Bearer $TOKEN"
curl -N localhost:8080/v1/dashboard/alerts/stream -H "Authorization: Bearer $TOKEN"
# : keep-alive
# event: alert
# data: {"alert_id":"...","alert_type":"low_stock","severity":"critical",...}
make demo-rupture        # provoque une alerte de rupture visible dans le flux
```

```sql
-- Ce que lit le résumé (pgAdmin, base watchstore)
SELECT metric, SUM(value) FROM analytics.kpi_windows
WHERE window_start >= date_trunc('day', now()) GROUP BY metric;
```

| Pour… | Ouvrir |
|---|---|
| Ajouter un indicateur | `streaming/` (calcul Flink), `infra/postgres/sql/05_analytics.sql` (contrainte `metric`), puis `app/main.py` |
| Changer la règle « dégradé » | `app/main.py` (`health`) et `infra/prometheus/rules.yml` (`service:error_ratio:5m`) |
| Ajouter une source à l'écran Flux | `app/main.py` (`pipeline`) et `frontend/src/pages/Flow.tsx` |

## 8. Guide de navigation et de maintenance

- **Logs** : `make logs s=dashboard` ; Loki `{service="dashboard"}`.
- **KPI à zéro** : profil `stream` absent, ou retard normal d'environ 10 minutes (tolérance aux événements tardifs de
  Flink, voir `docs/FLUX.md` section 9) ; `data_freshness_seconds` indique l'âge du dernier calcul.
- **`/v1/platform/health` en 503** : profil `obs` arrêté.
- **`unavailable` non vide** dans `/v1/platform/pipeline` : la source citée n'est pas lancée (profil `obs` ou `stream`).
- Chaque client SSE ouvert garde une boucle qui interroge PostgreSQL chaque seconde (pool de 5 connexions au plus).
- Incohérence connue : le contrat `contracts/openapi/dashboard.v1.yaml` existe mais aucun `app/contract_models.py`
  n'est versionné (contrairement aux autres services Python) ; la commande `make gen` citée par les en-têtes générés
  n'existe pas dans le `Makefile` (la génération se fait avec la commande datamodel-codegen de la CI).

---
Liens : [README parent (services)](../README.md) · [app/](app/README.md)
