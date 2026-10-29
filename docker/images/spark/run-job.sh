#!/usr/bin/env bash
# Lance un job du lake : ./run-job.sh staging.py orders --date 2026-11-02
set -euo pipefail
JOB=${1:?nom du job (fichier de lake/jobs)}; shift
exec /opt/spark/bin/spark-submit --conf spark.jars.ivy=/tmp/.ivy2 --packages "$SPARK_PACKAGES" "jobs/$JOB" "$@"
