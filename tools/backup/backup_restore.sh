#!/usr/bin/env bash
# Sauvegarde puis restauration testée (livrable volet 1).
# Lancé par `make backup-check` dans le conteneur ponctuel « backup » (profil backup, docker/compose/tools.yaml,
# image docker/images/backup). Variables lues depuis l'environnement (passées depuis le .env par Compose).
# Entrées  : PostgreSQL (rôle backup_ro, schémas orders inventory payments auth), MongoDB (utilisateur backup,
#            base catalog), MinIO (MINIO_ROOT_USER / MINIO_ROOT_PASSWORD).
# Sorties  : /backups/<horodatage>/ (*.dump format custom, catalog.archive gzip), copié dans le bucket versionné
#            watchstore-backups ; base jetable restore_check créée, comparée table par table puis supprimée.
# Code retour : 0 si tous les comptages concordent, 1 au premier écart (ou à la première commande en échec).
set -euo pipefail
PGUSER_=${POSTGRES_USER:-postgres}
PGDB=${POSTGRES_DB:-watchstore}
MC=$(command -v mc || command -v mcli)
STAMP=$(date +%Y%m%d_%H%M%S)
OUT=/backups/$STAMP && mkdir -p "$OUT"

# 1. Sauvegarde PostgreSQL (format custom, un fichier par schéma) et MongoDB
for s in orders inventory payments auth; do
  PGPASSWORD=$BACKUP_DB_PWD pg_dump -h postgres -U backup_ro -d "$PGDB" -n "$s" -Fc -f "$OUT/$s.dump"
done
mongodump --uri="mongodb://backup:${MONGO_BACKUP_PWD}@mongo:27017/?replicaSet=rs0&authSource=admin" --db=catalog --archive="$OUT/catalog.archive" --gzip

# 2. Copie vers MinIO (bucket watchstore-backups, versionné)
$MC alias set minio http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null
$MC cp --recursive "$OUT" "minio/watchstore-backups/$STAMP/"

# 3. Test de restauration dans une base jetable, puis comparaison des comptages
PGPASSWORD=$POSTGRES_PASSWORD dropdb -h postgres -U "$PGUSER_" --if-exists restore_check   # reste d'un essai interrompu
PGPASSWORD=$POSTGRES_PASSWORD createdb -h postgres -U "$PGUSER_" restore_check
for s in orders inventory payments auth; do
  PGPASSWORD=$POSTGRES_PASSWORD pg_restore -h postgres -U "$PGUSER_" -d restore_check --no-owner "$OUT/$s.dump"
done
# Comparaison table par table : le script échoue au premier comptage différent
for t in orders.orders orders.order_lines orders.customers inventory.stock_levels inventory.reservations payments.payments auth.users; do
  a=$(PGPASSWORD=$POSTGRES_PASSWORD psql -h postgres -U "$PGUSER_" -d "$PGDB" -tAc "SELECT count(*) FROM $t")
  b=$(PGPASSWORD=$POSTGRES_PASSWORD psql -h postgres -U "$PGUSER_" -d restore_check -tAc "SELECT count(*) FROM $t")
  [ "$a" = "$b" ] || { echo "ÉCHEC $t : $a lignes en base, $b restaurées"; exit 1; }
  echo "OK $t : $a lignes"
done
PGPASSWORD=$POSTGRES_PASSWORD dropdb -h postgres -U "$PGUSER_" restore_check
echo "Sauvegarde $STAMP restaurée et vérifiée"
