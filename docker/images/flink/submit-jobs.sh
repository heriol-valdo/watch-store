#!/usr/bin/env bash
# Soumet au cluster chaque classe de FLINK_JOBS, si le jar existe. Idempotent : un job déjà en cours
# (même nom) n'est pas relancé. Après une panne du TaskManager, Flink reprend seul depuis le checkpoint.
set -euo pipefail
JAR=$(ls /opt/flink/usrlib/*.jar 2>/dev/null | head -1 || true)
[ -z "$JAR" ] && { echo "Aucun jar (streaming/ sans code) : rien à soumettre."; exit 0; }
JM=flink-jobmanager:8081
until /opt/flink/bin/flink list -m "$JM" >/dev/null 2>&1; do echo "attente du JobManager"; sleep 3; done
RUNNING=$(/opt/flink/bin/flink list -r -m "$JM" 2>/dev/null || true)
for cls in ${FLINK_JOBS:-}; do
  short=${cls##*.}
  # nom donné dans env.execute(...) : watchstore-<nom-en-kebab-case sans le suffixe Job>
  name="watchstore-$(echo "${short%Job}" | sed -E 's/([a-z])([A-Z])/\1-\2/g' | tr 'A-Z' 'a-z')"
  if echo "$RUNNING" | grep -q " $name "; then echo "$name déjà en cours"; continue; fi
  echo "soumission de $cls"; /opt/flink/bin/flink run -d -m "$JM" -c "$cls" "$JAR" || echo "échec de $cls"
done
