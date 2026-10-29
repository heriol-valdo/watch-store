# Connecteurs Debezium

Un fichier JSON par connecteur (`{"name": ..., "config": {...}}`), enregistré par `connect-init`.
Les mots de passe ne sont jamais écrits ici : `${file:/run/secrets/connect.properties:CDC_DB_PWD}`.
