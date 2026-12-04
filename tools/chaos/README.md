# tools/chaos/ : pannes volontaires pour les démonstrations

## 1. Présentation et rôle

Deux scripts Bash qui provoquent des pannes **contrôlées** pendant que la pile tourne, pour montrer deux
propriétés exigées par le sujet :

| Script | Cible make | Panne | Ce qu'on démontre |
|---|---|---|---|
| `stop_service.sh` | `make chaos-stock` (= `stop_service.sh inventory 60`) | Le service `inventory` est arrêté 60 s | Résilience de la Saga : timeouts, disjoncteur ouvert dans Orders, statut « dégradé » dans Grafana |
| `kill_flink_taskmanager.sh` | `make chaos-flink` | `SIGKILL` du conteneur `flink-taskmanager`, puis redémarrage | Reprise de Flink depuis le dernier checkpoint, sans perte ni doublon (vérifiée par `make check-counts`) |

Les scripts tournent **sur la machine** (pas dans un conteneur) et pilotent Docker Compose depuis la racine du dépôt.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  MK["Makefile<br/>chaos-stock, chaos-flink"] --> S1["stop_service.sh"]
  MK --> S2["kill_flink_taskmanager.sh"]
  S1 -->|"docker compose stop / start"| INV["inventory"]
  S2 -->|"docker compose --profile stream kill -s SIGKILL / start"| TM["flink-taskmanager"]
  ORD["orders (Saga)"] -->|"HTTP réservations"| INV
  ORD -.->|"circuit_breaker_state"| PROM["Prometheus / Grafana"]
  TM -->|"checkpoints"| MINIO[("MinIO<br/>watchstore-checkpoints")]
  TM -->|"upsert idempotent"| AN[("PostgreSQL analytics")]
  CC["make check-counts"] -->|"Kafka vs analytics"| AN
```

Dépendances : uniquement le CLI `docker compose` (aucun protocole applicatif). Les effets s'observent dans les
réponses HTTP des services, dans Prometheus et Grafana (profil `obs`) et dans l'interface Flink (profil `stream`).

## 3. Structure détaillée

```
tools/chaos/
├── README.md
├── kill_flink_taskmanager.sh
└── stop_service.sh
```

| Fichier | Rôle |
|---|---|
| `stop_service.sh` | `stop_service.sh <service> [secondes]` : `docker compose stop`, pause (60 s par défaut), `docker compose start`. Générique : fonctionne pour n'importe quel service. **Point d'entrée** de `make chaos-stock`. |
| `kill_flink_taskmanager.sh` | `docker compose --profile stream kill -s SIGKILL flink-taskmanager`, pause de 10 s, `docker compose --profile stream start flink-taskmanager`. **Point d'entrée** de `make chaos-flink`. |

## 4. Fonctionnement technique et fonctionnel

**Panne du stock (`chaos-stock`).** Pendant l'arrêt, chaque `POST /v1/orders` échoue à l'étape de réservation.
Le client résilient de Orders (`libs/python/watchstore_common/src/watchstore_common/resilience.py`, réglages dans
`services/orders-service/app/config.py` : `breaker_failure_threshold = 5`, `breaker_reset_timeout_s = 15.0`) :

1. compte les échecs réseau consécutifs ; la commande est annulée (`inventory_unavailable`) et l'API répond **503** ;
2. après 5 échecs, le disjoncteur **s'ouvre** : réponse immédiate `503 DEPENDENCY_UNAVAILABLE` avec `Retry-After: 15`,
   métrique `circuit_breaker_state{target="inventory"} = 2` ;
3. 15 s plus tard, demi-ouvert (une requête d'essai) ; quand `inventory` est revenu, un succès le referme (0).

`GET /v1/platform/health` (profil `obs`) passe la cible en `degraded` si elle ne répond plus ou dépasse 1 % d'erreurs
5xx sur 5 minutes.

**Panne de Flink (`chaos-flink`).** Le `SIGKILL` empêche tout arrêt propre. Le JobManager détecte la perte du
TaskManager et relance les jobs (stratégie `exponential-delay`) depuis le dernier checkpoint `EXACTLY_ONCE` stocké dans
MinIO (`s3://watchstore-checkpoints/flink`) : offsets Kafka et état sont restaurés ensemble. Les écritures dans
`analytics` sont idempotentes (`INSERT ... ON CONFLICT`), le sink Kafka est transactionnel : rejouer un événement ne
crée pas de doublon (ADR-009).

## 5. Flux de données et interactions

```mermaid
sequenceDiagram
  participant G as make demo (trafic)
  participant O as orders
  participant I as inventory
  participant S as stop_service.sh
  S->>I: docker compose stop inventory
  G->>O: POST /v1/orders
  O-xI: POST /v1/reservations (connexion refusée)
  O-->>G: 503 (x5, puis disjoncteur ouvert : 503 immédiat)
  S->>I: docker compose start inventory (après 60 s)
  O->>I: requête d'essai (demi-ouvert)
  I-->>O: 201
  O-->>G: 201 (disjoncteur refermé)
```

Pour Flink : trafic continu → `kill -9` du TaskManager → redémarrage → reprise au checkpoint → `make check-counts`
compare `payment_captured` dans `watchstore.payments.v1` et `SUM(value)` de `analytics.kpi_windows`
(`metric = 'orders_count'`).

## 6. Démarrage et exécution

Prérequis : pile lancée depuis la racine (`make up-stream`, plus `make up-obs` pour voir Grafana), et de préférence du
trafic en cours (`make demo` dans un autre terminal). Les scripts n'utilisent aucune variable d'environnement ; leurs
paramètres sont positionnels.

| Paramètre | Script | Rôle | Défaut |
|---|---|---|---|
| `$1` | `stop_service.sh` | Nom du service Compose à arrêter | obligatoire (`inventory` via make) |
| `$2` | `stop_service.sh` | Durée de l'arrêt en secondes | `60` |

```bash
make chaos-stock                          # inventory arrêté 60 s
bash tools/chaos/stop_service.sh payments 30
make chaos-flink && sleep 120 && make check-counts
```

## 7. Exemples pratiques

```text
$ make chaos-stock
>> arrêt de inventory pour 60 s
>> redémarrage de inventory

$ make chaos-flink
>> kill -9 du TaskManager
>> redémarrage
>> suivre la reprise sur http://localhost:8084 puis lancer : make check-counts

$ make check-counts
Kafka (payment_captured) : 1287
Flink (orders_count)      : 1287
Écart                     : 0
```

Observer le disjoncteur dans Prometheus (http://localhost:9090) : `circuit_breaker_state{target="inventory"}`.
Les KPI des 10 dernières minutes ne sont pas encore calculés (tolérance de retard de `KpiRealtimeJob`) : un écart
positif juste après la reprise se résorbe quand le trafic continue.

## 8. Guide de navigation et de maintenance

- **Nouvelle panne** : un script ici (shebang + `set -euo pipefail`) et une cible `chaos-*` dans le `Makefile`.
- **Régler le disjoncteur** : `services/orders-service/app/config.py` (Python), `libs/php/watchstore-common/src/ResilientClient.php` (PHP).
- **Checkpoints** : `FLINK_PROPERTIES` dans `data/kafka/compose.yaml`, intervalle par job dans `streaming/`.
- Logs : `make logs s=orders` (réponses 503 `DEPENDENCY_UNAVAILABLE`, message « inventory indisponible (circuit ouvert) »),
  `make logs s=flink-jobmanager`, `make logs s=flink-taskmanager` ; ou Grafana > Explore > Loki, `{service="orders"}`.
- `flink-taskmanager` est dans le profil `stream` : `kill_flink_taskmanager.sh` passe `--profile stream` à
  `docker compose kill` et `start` (sans lui, Compose répond « no such service »).
- Piège : sans trafic, ni le disjoncteur ni la reprise de Flink ne sont visibles.

---
Liens : [README parent](../README.md) · [traffic-generator/](../traffic-generator/README.md)
