#!/usr/bin/env bash
# Ajoute le schéma et le rôle d'un nouveau service à une base DÉJÀ initialisée (sans tout effacer).
# Usage (depuis la racine) : make db-add-schema NAME=<nom>
set -euo pipefail
set -a; source .env; set +a
NAME=${1:?nom du schéma}; VAR="$(echo "$NAME" | tr 'a-z' 'A-Z')_DB_PWD"; PWD_="${!VAR:?$VAR absent du .env}"
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v name="$NAME" -v pwd="$PWD_" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', 'svc_' || :'name', :'pwd') \gexec
SELECT format('CREATE SCHEMA %I AUTHORIZATION %I', :'name', 'svc_' || :'name') \gexec
SELECT format('ALTER ROLE %I SET search_path = %I', 'svc_' || :'name', :'name') \gexec
SQL
echo "schéma $NAME et rôle svc_$NAME créés"
