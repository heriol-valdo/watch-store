#!/bin/sh
# Construit la liste des contrats à partir des fichiers présents : un contrat ajouté apparaît sans configuration.
# En tête et affichée par défaut : la documentation unique générée à la construction de l'image (merge_contracts.py).
cd /usr/share/nginx/html/contracts 2>/dev/null || exit 0
URLS="["; sep=""
if [ -e ../all/watchstore.v1.json ]; then
  URLS="[{\"url\":\"/all/watchstore.v1.json\",\"name\":\"Toutes les API\"}"; sep=","
  export URLS_PRIMARY_NAME="Toutes les API"
fi
for f in *.yaml; do
  [ -e "$f" ] || continue
  URLS="$URLS$sep{\"url\":\"/contracts/$f\",\"name\":\"${f%.yaml}\"}"; sep=","
done
export URLS="$URLS]"
cd /   # le configurateur de l'image résout ses chemins depuis le répertoire courant
exec /docker-entrypoint.sh nginx -g "daemon off;"
