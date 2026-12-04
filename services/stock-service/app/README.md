# services/stock-service/app : code du service Stock

## 1. Présentation et rôle

Paquet Python `app` du service inventory, copié dans l'image et servi par `uvicorn app.main:app` (port
8000). Tout le service tient dans `main.py` : routes de stock et d'entrepôts, réservations tout ou rien
pour la Saga d'Orders (réserver, libérer, confirmer), tâche de fond d'expiration des réservations, et
écriture des événements outbox. Il ne parle qu'à PostgreSQL (schéma `inventory`).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  IN["orders, catalog (direct :8000)<br/>front, admin (Traefik)"] -->|HTTP| MAIN["main.py"]
  MAIN --> CM["contract_models.py<br/>(généré)"]
  MAIN -->|"SQL asyncpg"| PG[("inventory.*<br/>+ outbox")]
  TASK["tâche reservations_expire<br/>(watchstore_common.periodic)"] --> MAIN
  LIB["watchstore_common<br/>app_factory, security, events, periodic, logs"] -.-> MAIN
  PG -->|Debezium| K[["watchstore.inventory.v1"]]
```

Entrant : HTTP (Orders, Catalog, front), tests de `../tests/`. Sortant : PostgreSQL ; indirectement Kafka.

## 3. Structure détaillée

```
app/
├── __init__.py          paquet (docstring seule)
├── contract_models.py   GÉNÉRÉ, ne pas modifier
└── main.py              POINT D'ENTRÉE
```

| Fichier | Rôle |
|---|---|
| `__init__.py` | Marque le paquet ; aucune logique. |
| `contract_models.py` | **Généré** depuis `contracts/openapi/inventory.v1.yaml` (`Warehouse`, `StockLevel`, `Reservation`, `ReservationState`, enums) ; comparé par la CI. |
| `main.py` | **Point d'entrée** : `Settings` (intervalle et lot d'expiration), `lifespan` (pool 2 à 10, tâche périodique), `outbox()`, `reserve()`, `_close()`, `expire_reservations()`, `release()`, `confirm()`, `warehouses()`, `low_stock()`, `product_stock()`, `set_stock()`. |

## 4. Fonctionnement technique et fonctionnel

| Fonction | Responsabilité |
|---|---|
| `outbox(conn, warehouse_id, event_type, product_id, extra)` | Relit la ligne de stock + `capacity_units` de l'entrepôt et écrit l'enveloppe dans `inventory.outbox` (`source="inventory-service"`, clé `warehouse_id`). |
| `reserve` | Rejeu si `idem_key` connu (200) ; sinon transaction : `reservations`, puis par ligne choix de l'entrepôt au plus grand disponible, `reserve_line()`, `reservation_lines`, outbox `stock_reserved`. 409 `INSUFFICIENT_STOCK` si une ligne échoue. Requête simultanée avec la même clé : violation de `reservations_idem_key_key` (`IDEM_CONSTRAINT`) interceptée, transaction annulée, réservation existante renvoyée (200). |
| `_close(reservation_id, to_status, event, extra)` | Statut relu `FOR UPDATE` ; idempotent si déjà fermé ; `released`/`expired` rendent `reserved`, `confirmed` diminue aussi `on_hand` ; `stock_movements` ; outbox par ligne. 404 si inconnue. |
| `expire_reservations` | Un passage de la tâche de fond : lot de réservations `active` expirées, une transaction chacune via `_close(..., "expired", "stock_released", {"reason":"expired", ...})`. Renvoie le nombre expiré. |
| `warehouses`, `low_stock`, `product_stock` | Lectures SQL (`warehouses` + agrégat, vue `stock_available` : colonnes du schéma `StockLevel`, `version` comprise). |
| `set_stock` | Upsert absolu de `on_hand` (et `reorder_threshold` optionnel, `version + 1`), outbox `stock_changed` par entrepôt. |

## 5. Flux de données et interactions

Requête JSON → route → transaction asyncpg (tables `stock_levels`, `reservations`, `reservation_lines`,
`stock_movements`) → `outbox()` dans la même transaction → réponse JSON. Debezium publie ensuite l'outbox
dans `watchstore.inventory.v1`, lu par Flink (`LowStockAlertJob`, `WarehouseFillJob`, `KpiRealtimeJob`) et
le lake. La tâche `reservations_expire` suit le même chemin sans requête HTTP.

## 6. Démarrage et exécution

Lancé par `make up` / `make restart s=inventory`. Hors Docker :
`cd services/stock-service && DATABASE_URL=... JWT_PUBLIC_KEY_PATH=... uvicorn app.main:app --port 8000`.
Variables : `DATABASE_URL`, `JWT_PUBLIC_KEY_PATH`, `RESERVATION_SWEEP_INTERVAL_S` (60, 0 = désactivée),
`RESERVATION_SWEEP_BATCH_SIZE` (100) ; tableau complet dans [../README.md](../README.md), section 6.

## 7. Exemples pratiques

| Pour... | Modifier |
|---|---|
| la règle de choix d'entrepôt | requête `SELECT warehouse_id FROM stock_available ... ORDER BY available DESC LIMIT 1` de `reserve` |
| le contenu des événements de stock | `outbox()` |
| le seuil de « saturation proche » | colonne `warehouses.alert_threshold_pct` (comparée dans `warehouses()`) |
| désactiver l'expiration (débogage) | `INVENTORY_RESERVATION_SWEEP_INTERVAL_S=0` dans `.env` |

```bash
curl -s -X POST http://localhost:8080/v1/reservations/<id>/release -H "Authorization: Bearer $ADMIN_TOKEN"
# {"reservation_id":"<id>","status":"released"}   (renvoyé tel quel si déjà fermée)
```

## 8. Guide de navigation et de maintenance

- Garder toute écriture de stock dans une transaction qui appelle `outbox()`.
- `_close` est partagé par release, confirm et l'expiration : un changement s'applique aux trois.
- Logs : `make logs s=inventory` ; Loki `{service="inventory"}`.
- Ne pas éditer `contract_models.py` (régénérer avec `datamodel-codegen`, commande dans la CI).

---

Liens : [README parent (services/stock-service)](../README.md) · [tests](../tests/README.md)
