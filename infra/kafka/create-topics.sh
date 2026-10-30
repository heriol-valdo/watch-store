#!/usr/bin/env bash
# Crée chaque topic de topics.txt (idempotent : --if-not-exists).
set -euo pipefail
grep -v '^\s*#' /kafka/topics.txt | grep -v '^\s*$' | while read -r name parts opts; do
  args=(--bootstrap-server kafka:9092 --create --if-not-exists --topic "$name" --partitions "$parts" --replication-factor 1)
  for o in $opts; do args+=(--config "$o"); done
  /opt/kafka/bin/kafka-topics.sh "${args[@]}"
done
echo "topics prêts"
