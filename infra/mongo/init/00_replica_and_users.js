// Exécuté par l'image mongo au premier démarrage (docker-entrypoint-initdb.d).
// Le replica set à un nœud est nécessaire pour les transactions et pour
// le change stream lu par Debezium (ADR-018). rs.initiate est fait par le healthcheck.
const catalogPwd = process.env.MONGO_CATALOG_PWD;
const cdcPwd = process.env.MONGO_CDC_PWD;
db = db.getSiblingDB("admin");
db.createUser({ user: "svc_catalog", pwd: catalogPwd, roles: [{ role: "readWrite", db: "catalog" }] });
db.createUser({ user: "svc_cdc", pwd: cdcPwd, roles: [{ role: "read", db: "catalog" }, { role: "read", db: "local" }, { role: "read", db: "config" }, { role: "clusterMonitor", db: "admin" }] });
db.createUser({ user: "backup", pwd: process.env.MONGO_BACKUP_PWD, roles: [{ role: "backup", db: "admin" }] });
