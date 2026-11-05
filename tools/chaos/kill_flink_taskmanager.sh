#!/usr/bin/env bash
# Démo tolérance aux pannes : arrêt brutal (SIGKILL) du TaskManager pendant le trafic.
# Flink relance les jobs depuis le dernier checkpoint ; puis `make check-counts` doit afficher un écart de 0.
# Lancé par : make chaos-flink (profil stream démarré : conteneurs flink-jobmanager et flink-taskmanager).
# Agit sur  : le conteneur flink-taskmanager (docker compose kill -s SIGKILL, pause de 10 s, docker compose start),
#             avec --profile stream : sans ce profil, Compose ne connaît pas le service (« no such service »).
# Preuve    : checkpoints EXACTLY_ONCE dans MinIO (s3://watchstore-checkpoints/flink), offsets Kafka repris,
#             écritures idempotentes dans analytics (ADR-009). Suivi : http://localhost:8084 (FLINK_UI_PORT).
set -euo pipefail
DC="docker compose --profile stream"
echo ">> kill -9 du TaskManager"; $DC kill -s SIGKILL flink-taskmanager
sleep 10
echo ">> redémarrage"; $DC start flink-taskmanager
echo ">> suivre la reprise sur http://localhost:8084 puis lancer : make check-counts"
