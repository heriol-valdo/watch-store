-- Job cron pg-outbox-purge (infra/cron/ofelia.ini) : lignes outbox de plus de 7 jours, déjà publiées
-- par Debezium (lues dans le WAL). Fonctions définies dans sql/10_maintenance.sql.
-- Ce dossier n'est PAS exécuté à l'initialisation (seuls les fichiers /sql/[0-9]*.sql le sont).
SELECT orders.purge_outbox()    AS orders_purgees,
       inventory.purge_outbox() AS inventory_purgees,
       payments.purge_outbox()  AS payments_purgees;
