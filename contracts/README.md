# Contrats

Seul dossier partagé par tous les langages. On l'écrit **avant** le code (contract-first).

| Fichier | Consommé par |
|---|---|
| `openapi/*.v1.yaml` | services Python (modèles Pydantic générés), front (types générés), Swagger UI, tests de contrat |
| `graphql/catalog.v1.graphql` | service PHP Catalogue (chargé tel quel), front, service Commandes |
| `events/event_envelope.schema.json` | producteurs (outbox Python, générateur), Flink (Java), PySpark |
| `logs/log_record.schema.json` | tous les services (Python, PHP), collecteur Fluent Bit, service Logs |

Validation : `make test-contracts`. Changement incompatible : nouveau fichier `v2`.
