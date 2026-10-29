# Service logs (Python / FastAPI)

Point d'accès unique aux logs de **tout le système** et journal d'audit infalsifiable (ADR-020).
Chaîne complète : `docs/logging.md`.

| Route (admin) | Rôle |
|---|---|
| `GET /v1/logs/search` | recherche par service, niveau, langage, catégorie, texte, trace_id, période (24 h max) |
| `GET /v1/logs/trace/{trace_id}` | tous les logs d'une requête à travers Python, PHP et la gateway, dans l'ordre |
| `GET /v1/logs/stats` | volume par service et par niveau, erreurs en tête |
| `GET /v1/audit` | journal d'audit (connexions, 401, 403, actions admin) |
| `GET /v1/audit/verify` | recalcule la chaîne de hachage : preuve qu'aucune entrée n'a été modifiée |

Sécurité : l'utilisateur ne saisit jamais de LogQL (`app/logql.py` construit la requête depuis des filtres
validés) ; les données sensibles sont masquées deux fois (collecteur puis `app/masking.py`) ;
le rôle PostgreSQL du service n'a que INSERT et SELECT sur l'audit.

```bash
pip install -e ../../libs/python/watchstore_common aiokafka pytest pytest-asyncio
pytest -q     # injection LogQL refusée, masquage, falsification de l'audit détectée
```
