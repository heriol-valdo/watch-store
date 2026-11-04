#!/usr/bin/env bash
# infra/postgres/add-schema.sh : exécuté sur la machine (pas dans un conteneur), depuis la racine du dépôt.
# Ajoute le schéma et le rôle d'un nouveau service à une base DÉJÀ initialisée (sans tout effacer),
# là où init/00_roles_and_schemas.sh ne sera plus rejoué.
# Usage (depuis la racine) : make db-add-schema NAME=<nom>
# Entrées : .env (POSTGRES_USER, POSTGRES_DB et <NOM>_DB_PWD, obligatoire) ; conteneur postgres démarré.
# Effet : rôle svc_<nom> (LOGIN), schéma <nom> qui lui appartient, search_path du rôle = <nom>.
# Ne fait PAS, contrairement à l'init : droits de lecture par défaut de backup_ro, tables du service.
# Échoue si le rôle ou le schéma existe déjà (CREATE sans IF NOT EXISTS).
set -euo pipefail
set -a; source .env; set +a
NAME=${1:?nom du schéma}; VAR="$(echo "$NAME" | tr 'a-z' 'A-Z')_DB_PWD"; PWD_="${!VAR:?$VAR absent du .env}"
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v name="$NAME" -v pwd="$PWD_" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', 'svc_' || :'name', :'pwd') \gexec
SELECT format('CREATE SCHEMA %I AUTHORIZATION %I', :'name', 'svc_' || :'name') \gexec
SELECT format('ALTER ROLE %I SET search_path = %I', 'svc_' || :'name', :'name') \gexec
SQL
echo "schéma $NAME et rôle svc_$NAME créés"
