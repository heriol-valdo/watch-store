# services/payments/tests : tests unitaires du service Paiement

## 1. Présentation et rôle

Tests pytest du service payments, **sans base ni réseau** : règles pures `decide` (simulation) et
`stripe_outcome` (réponses Stripe construites à la main), et routes de lecture avec leur contrôle d'accès. Lancés par `make test` (racine) et la CI (job `python`, service `payments`).

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  PY["pytest"] --> TR["test_rules.py"] & TA["test_read_api.py"]
  TR -->|"appel direct"| DEC["app.main.decide<br/>app.main.stripe_outcome"]
  TA -->|"TestClient + Pool factice<br/>dependency_overrides"| MAIN["app.main (routes GET)"]
  CI["CI, make test"] --> PY
```

## 3. Structure détaillée

```
tests/
├── test_read_api.py
└── test_rules.py
```

| Fichier | Rôle |
|---|---|
| `test_rules.py` | 6 tests : 3 pour `decide` (carte `0000` refusée, montant au-dessus du seuil refusé, paiement accepté) et 3 pour `stripe_outcome` (`succeeded` avec empreinte, carte refusée `INSUFFICIENT_FUNDS`, 3-D Secure → `AUTHENTICATION_REQUIRED`). |
| `test_read_api.py` | `Pool` factice (un paiement), principal injecté (`svc-orders`, scope `payments:charge`) ; 6 tests : lecture sans `card_last4` ni `idem_key`, 404, 422 sur UUID invalide, liste par commande, 403 pour `analyst`, 403 pour un compte technique sans scope. |

## 4. Fonctionnement technique et fonctionnel

`current_principal` est remplacé par `dependency_overrides` : aucun jeton n'est signé ni vérifié. Le
dictionnaire `who` permet de changer rôles et scopes au sein d'un test. `JWT_PUBLIC_KEY_PATH` pointe vers
le fichier de test lui-même (lu par `create_app`, jamais utilisé).

## 5. Flux de données et interactions

Requête `TestClient` → route FastAPI → `require_role` (principal injecté) → `Pool` factice → réponse JSON
vérifiée. Pour `test_rules.py` : arguments → `decide` → raison de refus ou `None` ; code HTTP + corps JSON Stripe →
`stripe_outcome` → `(raison, id du PaymentIntent, empreinte)`.

## 6. Démarrage et exécution

```bash
cd services/payments
pip install -e ../../libs/python/watchstore_common pytest pytest-asyncio
JWT_PUBLIC_KEY_PATH=/dev/null pytest -q          # 12 tests
```

| Variable | Rôle | Défaut |
|---|---|---|
| `JWT_PUBLIC_KEY_PATH` | lue à l'import de `app.main` | forcée au fichier de test si absente |
| `PAYMENT_LIMIT_CENTS` | seuil utilisé par `decide` | 500000 (défaut du code) |

## 7. Exemples pratiques

```bash
pytest -q tests/test_rules.py
pytest -q tests/test_read_api.py -k interdit      # contrôles d'accès
```

## 8. Guide de navigation et de maintenance

- `POST /v1/payments` n'a pas de test unitaire : il est couvert de bout en bout par `tests/e2e`
  (paiement accepté 201, refusé 402). `charge_stripe` (appel HTTP réel) n'est pas testé : seule l'interprétation
  de la réponse (`stripe_outcome`) l'est.
- Une nouvelle colonne exposée doit être ajoutée aux lignes factices (`PAYMENT`) ; la colonne `provider`, ajoutée à
  `PAYMENT_COLS`, n'y figure pas encore (sans effet : le double ne lit pas le SQL).

---

Liens : [README parent (services/payments)](../README.md) · [app](../app/README.md)
