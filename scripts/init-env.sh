#!/usr/bin/env bash
# Crée .env depuis .env.example en remplaçant chaque valeur CHANGE_ME par un secret aléatoire,
# puis génère la paire de clés JWT (RS256). Ne touche à rien si .env existe déjà.
# Lancé par : make init (et donc par make config, up, up-*), le hook pre-commit compose-config, la CI (log-pipeline).
# Entrées  : .env.example (racine), openssl (rand -hex 16, genpkey RSA 2048).
# Sorties  : .env (chmod 600) ; secrets/jwt_private.pem (chmod 600, monté par Auth seul) et secrets/jwt_public.pem
#            (monté par tous les services) ; secrets/connect.properties (CDC_DB_PWD, MONGO_CDC_PWD, chmod 600),
#            lu par Kafka Connect (Debezium) via ${file:/run/secrets/connect.properties:...}.
# Idempotent : .env et les clés existants sont conservés ; connect.properties est réécrit à chaque appel depuis .env.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ ! -f .env.example ]; then
  echo "ERREUR : .env.example est introuvable dans $(pwd)."
  echo "C'est un fichier caché (son nom commence par un point) : il a sans doute été oublié lors de la copie."
  echo "Vérifiez avec : ls -a    puis recopiez le dossier complet avec : cp -a <dossier-décompressé>/. ."
  exit 1
fi
if [ -f .env ]; then
  echo ".env existe déjà : rien n'est modifié (supprimez-le pour le régénérer)."
else
  # Seules les VALEURS (lignes CLE=...) sont remplacées : les commentaires qui citent CHANGE_ME restent intacts.
  while IFS= read -r line; do
    if [[ "$line" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]]; then
      while [[ "$line" == *CHANGE_ME* ]]; do
        line="${line/CHANGE_ME/$(openssl rand -hex 16)}"
      done
    fi
    printf '%s\n' "$line"
  done < .env.example > .env
  chmod 600 .env
  echo ".env créé avec des secrets aléatoires."
fi
mkdir -p secrets
if [ ! -f secrets/jwt_private.pem ]; then
  openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out secrets/jwt_private.pem 2>/dev/null
  openssl rsa -in secrets/jwt_private.pem -pubout -out secrets/jwt_public.pem 2>/dev/null
  chmod 600 secrets/jwt_private.pem
  echo "Clés JWT générées dans secrets/."
fi
# Fichier de secrets lu par Kafka Connect (Debezium) pour ne pas mettre de mot de passe dans les connecteurs
set -a; source .env; set +a
printf 'CDC_DB_PWD=%s\nMONGO_CDC_PWD=%s\n' "$CDC_DB_PWD" "$MONGO_CDC_PWD" > secrets/connect.properties
chmod 600 secrets/connect.properties
