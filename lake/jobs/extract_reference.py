"""Batch nocturne (cron) : extractions de référence vers raw puis curated.
PostgreSQL (entrepôts, lu avec le rôle backup_ro) et MongoDB (catalogue) => dim_warehouses, dim_products.
Les produits passent les règles de qualité `dim_products` (conf/quality_rules.yaml) : les lignes rejetées
(doublon de product_id, prix nul ou négatif...) vont dans quarantine/dim_products, pas dans la dimension."""
import os

from common import ZONES, push_success, spark
from pyspark.sql import functions as F
from quality import split


def main() -> None:
    s = spark("extract-reference")
    # driver explicite : le jar PostgreSQL vient de --packages, invisible pour le DriverManager JDBC sans lui
    wh = (s.read.format("jdbc").option("url", "jdbc:postgresql://postgres:5432/watchstore").option("driver", "org.postgresql.Driver")
          .option("dbtable", "inventory.warehouses").option("user", "backup_ro")
          .option("password", os.environ["BACKUP_DB_PWD"]).load())
    wh.write.format("delta").mode("overwrite").save(f"{ZONES['curated']}/dim_warehouses")

    products = (s.read.format("mongodb").option("connection.uri", os.environ["MONGO_BACKUP_URI"])
                .option("database", "catalog").option("collection", "products").load()
                .select("product_id", "sku", "name", "brand", "category", "price_cents", "status",
                        F.to_date("launch_date").alias("launch_date")))
    valid, rejected, report = split(products, "dim_products")
    valid.write.format("delta").mode("overwrite").save(f"{ZONES['curated']}/dim_products")
    (rejected.write.format("delta").mode("overwrite").option("overwriteSchema", "true")
     .save(f"{ZONES['quarantine']}/dim_products"))
    push_success("extract-reference", {"warehouses": wh.count(), "products": report["valid"],
                                       "products_rejected": report["rejected"]})
    print(f"extract-reference : {report}")


if __name__ == "__main__":
    main()
