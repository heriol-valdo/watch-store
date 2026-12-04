# data/dashboard-api/app : code du service Dashboard

## 1. Présentation et rôle

Paquet Python `app`, chargé par uvicorn (`app.main:app`, port 8000) dans l'image `docker/images/python`.
Tout le service tient dans `main.py` : configuration, lecture du schéma `analytics`, flux SSE, état de fraude d'un client
(appelé par la boutique), santé et écran Flux.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  T["Traefik"] -->|"HTTP / SSE"| MAIN["main.py"]
  SHOP["services/shop-service (svc-web)"] -->|"GET /v1/fraud/customers/{id}"| MAIN
  MAIN -->|"SQL"| A[("analytics")]
  MAIN -->|"HTTP"| P["Prometheus"]
  MAIN -->|"HTTP"| KC["Kafka Connect"]
  MAIN -->|"HTTP"| F["Flink REST"]
  MAIN -->|"configparser"| OF["/config/ofelia.ini"]
  MAIN --> LIB["watchstore_common<br/>app_factory, security, errors"]
```

## 3. Structure détaillée

```
app/
├── __init__.py
└── main.py
```

| Fichier | Rôle |
|---|---|
| `__init__.py` | Marque le paquet ; docstring seulement. |
| `main.py` | **Point d'entrée** : `Settings` (URL Prometheus, Kafka Connect, Flink, chemin Ofelia, `fraud_block_minutes`), lifespan (pool asyncpg 1 à 5), routes `summary`, `hourly`, `fraud_status`, `alerts`, `alerts_stream`, `fill_rate`, `health`, `pipeline`, et helpers `_totals`, `_schedule`, `_lake_jobs`, `_prom`. |

## 4. Fonctionnement technique et fonctionnel

| Fonction | Responsabilité |
|---|---|
| `_totals(start_sql, end_sql)` | Somme des métriques entre deux expressions SQL fixes (pas de saisie utilisateur) et heure du dernier calcul. |
| `summary()` | Aujourd'hui, hier à heure égale, dernier `stockout_rate`, fraîcheur des données. |
| `hourly(day_offset)` | Agrégation par `date_trunc('hour', window_start)`, `day_offset` borné à 0..30. |
| `fraud_status(customer_id)` | Alertes `fraud_*` du client (`subject_id`) des `fraud_block_minutes` dernières minutes (20 au plus) ; `blocked` = au moins une `critical`, `blocked_until` = la plus récente + `fraud_block_minutes`. |
| `alerts_stream()` | Générateur SSE : part du `MAX(detected_at)` courant, interroge chaque seconde. |
| `fill_rate()` | `DISTINCT ON (warehouse_id)` : dernière fenêtre de chaque entrepôt. |
| `health()` | Requêtes Prometheus `up` et `service:error_ratio:5m` ; seuil 1 % ; 503 si Prometheus est injoignable. |
| `_lake_jobs()` / `_schedule()` | Lecture des sections `[job-exec "..."]` d'Ofelia (sans interpolation, à cause de `date +%F`), script lancé, planning lisible. |
| `pipeline()` | Trois sous-tâches parallèles (`prometheus`, `connect`, `flink`) qui remplissent un même dictionnaire ; les métriques batch `watchstore_batch_last_success_timestamp_seconds` et `watchstore_batch_rows` sont rattachées aux jobs Ofelia par nom de script. |

Les tables sont nommées sans préfixe : le `search_path` du rôle `svc_analytics` vaut `analytics`.

## 5. Flux de données et interactions

Requête > `require_role(...)` (JWT revérifié) > SQL ou HTTP > dictionnaires > JSON (ou flux `text/event-stream`).
`pipeline` : `ofelia.ini` > liste des jobs ; Prometheus > services, topics, retards, métriques batch ; Kafka Connect >
connecteurs ; Flink > jobs et checkpoints ; échecs > `unavailable`.

## 6. Démarrage et exécution

Lancé par `docker compose up -d dashboard` (variables dans `../compose.yaml`). En local : `uvicorn app.main:app --port 8000`
depuis `data/dashboard-api`, avec `DATABASE_URL`, `JWT_PUBLIC_KEY_PATH` et, si besoin, `PROMETHEUS_URL`,
`KAFKA_CONNECT_URL`, `FLINK_URL`, `OFELIA_CONFIG`.

| Variable | Rôle | Défaut (`main.py`) |
|---|---|---|
| `PROMETHEUS_URL` | Prometheus | `http://prometheus:9090` |
| `KAFKA_CONNECT_URL` | Kafka Connect | `http://kafka-connect:8083` |
| `FLINK_URL` | Flink JobManager | `http://flink-jobmanager:8081` |
| `OFELIA_CONFIG` | Fichier Ofelia | `/config/ofelia.ini` |
| `FRAUD_BLOCK_MINUTES` | Durée de blocage après une alerte de fraude critique | `30` |

## 7. Exemples pratiques

```bash
curl -s localhost:8080/v1/platform/pipeline -H "Authorization: Bearer $ADMIN_TOKEN" | jq '.unavailable, .lake[0]'
# []
# {"job":"pg-partitions","schedule":"tous les jours à ...","script":...,"last_success":...,"rows":{}}
```

| Pour… | Ouvrir |
|---|---|
| Nouvelle route de lecture | `main.py` (après `contracts/openapi/dashboard.v1.yaml`) |
| Nouvelle métrique dans l'écran Flux | `main.py`, fonction interne `prometheus()` de `pipeline` |
| Règle de blocage fraude | `main.py`, `fraud_status` |

## 8. Guide de navigation et de maintenance

- Ne jamais insérer de paramètre utilisateur dans les fragments SQL de `_totals` : ils sont écrits en dur.
- Si le fichier grossit, extraire `pipeline` et ses helpers dans un module dédié (ex. `platform.py`).
- Logs : `docker compose logs -f dashboard`.

---
Liens : [README parent (data/dashboard-api)](../README.md)
