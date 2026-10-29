// Après l'import des exemples : le compteur product_id doit dépasser les identifiants déjà utilisés.
db = db.getSiblingDB("catalog");
db.counters.updateOne({ _id: "product_id" }, { $max: { seq: 34 } }, { upsert: true });
