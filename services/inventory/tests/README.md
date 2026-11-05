# services/inventory/tests : tests unitaires du service Stock

## 1. Présentation et rôle

Tests pytest de la tâche de fond qui libère les réservations expirées, et de l'utilitaire de tâches
périodiques (`watchstore_common.periodic`). Ils tournent **sans base** (pool et `_close` remplacés par des
doubles). Lancés par la CI (job `python`, service `inventory`).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  PY["pytest"] --> T["test_expiry.py"]
  T -->|"monkeypatch _close<br/>Pool factice"| MAIN["app/main.py<br/>expire_reservations"]
  T --> PER["watchstore_common.periodic<br/>start_periodic / stop_periodic"]
  CI["CI .github/workflows/ci.yml"] --> PY
```

## 3. Structure détaillée

```
tests/
└── test_expiry.py
```

| Fichier | Rôle |
|---|---|
| `test_expiry.py` | `Pool` factice qui vérifie la requête SQL (`status = 'active'`, `expires_at < now()`) et la taille de lot ; 3 tests : libération qui continue après une erreur et ne compte que les `expired` ; tâche périodique qui survit aux erreurs ; tâche désactivée si l'intervalle vaut 0. |

## 4. Fonctionnement technique et fonctionnel

`fake_close` simule trois cas : exception (verrou), réservation confirmée entre-temps (statut `confirmed`
renvoyé) et expiration réussie ; `expire_reservations()` doit renvoyer 1 et avoir tenté les trois. Le test
de `start_periodic` utilise un intervalle de 10 ms et vérifie au moins 3 exécutions malgré une première erreur.

## 5. Flux de données et interactions

Lignes factices `{reservation_id, order_id}` → `expire_reservations()` → `_close` remplacé → compteur
renvoyé et appels enregistrés (`seen`) comparés aux attentes.

## 6. Démarrage et exécution

```bash
cd services/inventory
pip install -e ../../libs/python/watchstore_common pytest pytest-asyncio
JWT_PUBLIC_KEY_PATH=/dev/null pytest -q          # 3 tests
```

| Variable | Rôle | Défaut |
|---|---|---|
| `JWT_PUBLIC_KEY_PATH` | lue à l'import de `app.main` (contenu non utilisé) | forcée au fichier de test si absente |

Attention : `make test` à la racine ne lance pas ce dossier (boucle `auth orders payments logs`).

## 7. Exemples pratiques

```bash
pytest -q -k periodique          # seulement les tests de la tâche périodique
```

Pour tester une nouvelle règle de `_close` (sans base), suivre le modèle `fake_close` ; un test SQL réel
demanderait une base PostgreSQL (non prévu ici, couvert par `tests/e2e`).

## 8. Guide de navigation et de maintenance

- Si la requête de `expire_reservations` change, adapter les `assert` du `Pool` factice.
- Les routes HTTP d'inventory n'ont pas de test unitaire : la réservation et la compensation sont
  vérifiées de bout en bout par `tests/e2e/test_parcours.py` (stock inchangé après un paiement refusé).

---

Liens : [README parent (services/inventory)](../README.md) · [app](../app/README.md)
