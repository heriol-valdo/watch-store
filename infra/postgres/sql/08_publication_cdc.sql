-- Publication logique des tables outbox pour Debezium (pgoutput).
-- Exige wal_level=logical (voir docker-compose, commande postgres).
-- Exécuté en superutilisateur après les scripts 01 à 03.
CREATE PUBLICATION watchstore_outbox FOR TABLE orders.outbox, inventory.outbox, payments.outbox;
