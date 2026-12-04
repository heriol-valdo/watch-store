# services/logs-service/app : code du service Logs

## 1. Présentation et rôle

Paquet Python `app`, chargé par uvicorn (`app.main:app`, port 8000) dans l'image `docker/images/python`.
Il expose la recherche dans Loki et le journal d'audit, et fait tourner en tâche de fond le consommateur Kafka qui
alimente ce journal.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  T["Traefik"] -->|"HTTP"| MAIN["main.py"]
  MAIN --> LQ["logql.py"]
  MAIN --> MSK["masking.py"]
  MAIN -->|"HTTP"| LOKI[("Loki")]
  MAIN -->|"SELECT"| PG[("audit.events")]
  MAIN -->|"asyncio.create_task"| CONS["consumer.py"]
  K[["Kafka watchstore.audit.v1"]] --> CONS
  CONS --> AC["audit_chain.py"]
  CONS --> MSK
  CONS -->|"INSERT"| PG
  MAIN --> AC
```

## 3. Structure détaillée

```
app/
├── __init__.py
├── main.py
├── config.py
├── logql.py
├── masking.py
├── consumer.py
├── audit_chain.py
└── contract_models.py
```

| Fichier | Rôle |
|---|---|
| `__init__.py` | Marque le paquet ; docstring seulement. |
| `main.py` | **Point d'entrée** : `create_app`, lifespan (pool asyncpg 1 à 5, client httpx Loki timeout 5 s, tâche `consumer.run`), routes `/v1/logs/*` et `/v1/audit*`, helpers `_range`, `_loki` et `_query`. |
| `config.py` | `Settings` : `LOKI_URL`, `KAFKA_BOOTSTRAP`, `AUDIT_TOPIC`, `MAX_RANGE_HOURS`, `MAX_LINES`, `JAEGER_URL`. |
| `logql.py` | `LogFilter`, `build()`, `InvalidFilter` : traduction validée des filtres en LogQL. |
| `masking.py` | `mask()` : expressions régulières de masquage. |
| `consumer.py` | `run()` (boucle de consommation avec reprise) et `append()` (insertion chaînée d'un message). |
| `audit_chain.py` | Fonctions pures : `from_log_record`, `canonical`, `entry_hash`, `source_key`, `verify`, constante `GENESIS`. |
| `contract_models.py` | **Généré** depuis `contracts/openapi/logs.v1.yaml`, non importé, vérifié en CI. Ne pas modifier. |

## 4. Fonctionnement technique et fonctionnel

- `_range(start, end)` : fin = maintenant, début = fin − 1 h par défaut ; 422 `INVALID_RANGE` si la période dépasse
  `MAX_RANGE_HOURS` ou si début ≥ fin ; convertit en nanosecondes pour Loki.
- `_loki(path, params)` : seul point d'appel à Loki ; panne réseau (`httpx.HTTPError`) ou code différent de 200 >
  502 `LOG_BACKEND_ERROR` (format d'erreur commun). Utilisé par `_query`, `stats` et `services`.
- `_query()` : `GET /loki/api/v1/query_range`, `direction=backward`, limite min(`limit`, 500) ; chaque ligne reçoit les
  étiquettes du flux (`service`, `language`, `level`...) et passe par `mask()`.
- `consumer.run()` : `AIOKafkaConsumer(group_id="logs-audit", enable_auto_commit=False, auto_offset_reset="earliest",
  isolation_level="read_committed")` ; une erreur > log `audit_consumer_retry`, pause 10 s, nouveau consommateur.
- `consumer.append()` : `from_log_record` > masquage du `path` > transaction (verrou, dernier hash, INSERT
  `ON CONFLICT (source_key) DO NOTHING`).
- `audit_chain.verify()` : parcourt les lignes par `id` croissant ; s'arrête à la première où `prev_hash` ou `hash` ne
  correspond pas.

## 5. Flux de données et interactions

1. Recherche : `search()` > `logql.build(LogFilter(...))` > `_range` > `_query` > `{query, count, took_ms, lines}`.
2. Trace : `by_trace()` > filtre `trace_id` seul > les `MAX_RANGE_HOURS` (24 h) précédant un instant lu une seule fois >
   tri croissant > `jaeger_url` (`JAEGER_URL` + `/trace/<id>`).
3. Audit : message Kafka > `append()` > `audit.events` ; lecture : `audit()` (sans `details`), `audit_verify()` (avec
   `details` et hachages, `occurred_at` remis en ISO 8601 pour recalculer exactement le même JSON canonique).

## 6. Démarrage et exécution

Lancé par `docker compose up -d logs` (variables dans `../compose.yaml`). En local, depuis `services/logs-service` :
`uvicorn app.main:app --port 8000` avec `DATABASE_URL`, `LOKI_URL`, `KAFKA_BOOTSTRAP` et `JWT_PUBLIC_KEY_PATH`.

| Variable | Rôle | Défaut (`config.py`) |
|---|---|---|
| `LOKI_URL` | API Loki | `http://loki:3100` |
| `KAFKA_BOOTSTRAP` | Broker | `kafka:9092` |
| `AUDIT_TOPIC` | Topic consommé | `watchstore.audit.v1` |
| `MAX_RANGE_HOURS` | Période maximale | `24` |
| `MAX_LINES` | Lignes maximales | `500` |
| `JAEGER_URL` | Base du lien `jaeger_url` (compose : `http://localhost:${JAEGER_PORT}`) | `http://localhost:16686` |

## 7. Exemples pratiques

```python
from app import logql
logql.build(logql.LogFilter(services=["orders"], levels=["error"], category="audit"))
# '{project="watchstore", service=~"orders", level=~"error"} | json | category="audit"'
from app.masking import mask
mask("jean@gmail.com Bearer abc.def")   # '***@*** Bearer ***'
```

| Pour… | Ouvrir |
|---|---|
| Nouvelle route | `main.py` (après `contracts/openapi/logs.v1.yaml`) |
| Nouveau filtre | `logql.py` |
| Nouvelle donnée à masquer | `masking.py` |
| Comportement du consommateur (groupe, reprise) | `consumer.py` |

## 8. Guide de navigation et de maintenance

- Modifier `FIELDS` ou `canonical()` change le hachage : les entrées déjà écrites ne se vérifieraient plus.
- Le topic `watchstore.audit.v1` a une seule partition (`data/kafka/topics/topics.txt`) : condition de l'ordre de la chaîne.
- Logs : `docker compose logs -f logs` ; erreurs Loki : `docker compose logs loki`.

---
Liens : [README parent (services/logs-service)](../README.md)
