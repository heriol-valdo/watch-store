#!/bin/sh
# Enregistre chaque connecteur de connectors/*.json. S'il existe déjà (409), il est remplacé pour que la
# configuration du fichier s'applique ; Debezium reprend ensuite à ses offsets, conservés sous le même nom.
set -eu
until curl -sf http://kafka-connect:8083/connectors >/dev/null; do echo "attente de Kafka Connect"; sleep 3; done
post() { curl -s -o /dev/null -w "%{http_code}" -X POST -H 'Content-Type: application/json' --data @"$1" http://kafka-connect:8083/connectors; }
for f in /kc/connectors/*.json; do
  [ -e "$f" ] || { echo "aucun connecteur"; exit 0; }
  code=$(post "$f")
  if [ "$code" = 409 ]; then
    name=$(grep -o '"name": *"[^"]*"' "$f" | head -1 | cut -d'"' -f4)
    curl -s -o /dev/null -X DELETE "http://kafka-connect:8083/connectors/$name"
    sleep 2; code=$(post "$f")
  fi
  case "$code" in 201) echo "$f : OK";; *) echo "$f : échec HTTP $code"; exit 1;; esac
done
