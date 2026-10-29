-- Job cron pg-partitions (infra/cron/ofelia.ini) : partitions mensuelles de orders et order_lines,
-- mois courant + 3 mois d'avance. Fonction définie dans sql/10_maintenance.sql.
-- Ce dossier n'est PAS exécuté à l'initialisation (seuls les fichiers /sql/[0-9]*.sql le sont).
SELECT * FROM orders.create_future_partitions(3);
