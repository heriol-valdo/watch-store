# Temps réel (Java 17 / Apache Flink 1.19)

Projet Maven multi-modules : `common/` (enveloppe d'événement, DLQ, sources et sinks exactly-once)
et `jobs/` (une classe par job). Détail des jobs : `docs/streaming/jobs.md`. Choix : ADR-008 et ADR-009.

```bash
mvn -B verify                                  # tests (harnais d'opérateur Flink)
docker compose --profile stream up -d          # cluster + soumission automatique des jobs
```
