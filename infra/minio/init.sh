#!/bin/sh
# Crée les buckets listés dans MINIO_BUCKETS (idempotent) ; versionne celui des sauvegardes.
# Silo fournit « mc » ou « mcli » selon la version.
set -eu
MC=$(command -v mc || command -v mcli)
$MC alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD"
for b in $MINIO_BUCKETS; do $MC mb --ignore-existing "local/$b"; done
$MC version enable local/watchstore-backups 2>/dev/null || true
echo "buckets prêts : $MINIO_BUCKETS"
