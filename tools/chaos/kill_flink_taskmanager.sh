#!/usr/bin/env bash
# Démo tolérance aux pannes : arrêt brutal (SIGKILL) du TaskManager pendant le trafic.
# Flink relance les jobs depuis le dernier checkpoint ; puis `make check-counts` doit afficher un écart de 0.
set -euo pipefail
echo ">> kill -9 du TaskManager"; docker compose kill -s SIGKILL flink-taskmanager
sleep 10
echo ">> redémarrage"; docker compose start flink-taskmanager
echo ">> suivre la reprise sur http://localhost:8084 puis lancer : make check-counts"
