# services/logs/tests : tests unitaires du service Logs

## 1. Présentation et rôle

Tests des fonctions pures du service, sans Loki, sans Kafka et sans PostgreSQL : construction sûre du LogQL, refus des
injections, masquage des données sensibles et détection d'une falsification du journal d'audit.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  T["test_logs_unit.py"] --> LQ["app/logql.py"]
  T --> MSK["app/masking.py"]
  T --> AC["app/audit_chain.py"]
  CI["make test / CI (job python)"] --> T
```

Entrant : `make test`, CI. Sortant : aucun service externe.

## 3. Structure détaillée

```
tests/
└── test_logs_unit.py
```

| Fichier | Rôle |
|---|---|
| `test_logs_unit.py` | 7 tests : requête LogQL attendue pour des filtres valides ; 4 filtres refusés (injection dans `service`, niveau `panic`, `trace_id` invalide, catégorie inconnue) ; masquage (email, Bearer, JWT, carte, mot de passe ; `@watchstore.local` conservé) ; chaîne d'audit valide puis cassée à l'id 2 après modification. |

## 4. Fonctionnement technique et fonctionnel

- `_chain()` reconstruit une chaîne comme le ferait `consumer.append()`, sans base.
- La falsification passe `http_code` de 403 à 200 sur la deuxième ligne : `verify()` renvoie
  `{"valid": False, "checked": 1, "broken_at_id": 2}`.

## 5. Flux de données et interactions

`LogFilter` > `logql.build` > chaîne LogQL comparée ; enregistrements de log > `from_log_record` > `entry_hash` > `verify`.

## 6. Démarrage et exécution

```bash
cd services/logs
pip install -e ../../libs/python/watchstore_common aiokafka pytest pytest-asyncio
JWT_PUBLIC_KEY_PATH=/dev/null pytest -q     # 7 passed
```

| Variable | Rôle | Défaut |
|---|---|---|
| `JWT_PUBLIC_KEY_PATH` | Valeur factice, comme dans `make test` et la CI | `/dev/null` |

## 7. Exemples pratiques

```bash
pytest -q -k filtres_refuses  # les 4 cas paramétrés, dont la tentative d'injection LogQL
pytest -q -k chaine           # falsification de l'audit détectée
```

## 8. Guide de navigation et de maintenance

- Tout nouveau filtre de `logql.py` doit avoir un cas accepté et un cas refusé ici.
- Tout nouveau motif de `masking.py` doit avoir une assertion dans `test_masquage`.
- Les routes HTTP (Loki, base réelle) ne sont pas testées ici : utiliser la pile lancée et `tests/e2e`.

---
Liens : [README parent (services/logs)](../README.md)
