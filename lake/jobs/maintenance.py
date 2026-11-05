"""Batch nocturne : compaction des petits fichiers créés par le streaming (OPTIMIZE) puis VACUUM (ADR-005).

Tables traitées (TABLES) : raw des topics orders, payments, inventory, shipments, clickstream, et curated
fact_orders, fact_order_lines, fact_stock_snapshots, fact_shipments, dim_date ; une table absente est sautée.
VACUUM 168 h : les fichiers de plus de 7 jours non référencés sont supprimés, ce qui borne le time travel
(RESTORE possible seulement vers une version dont les fichiers existent encore). Cron 03:30.
"""
from common import ZONES, push_success, spark
from delta.tables import DeltaTable

TABLES = [f"{ZONES['raw']}/kafka/watchstore.{t}.v1" for t in ("orders", "payments", "inventory", "shipments", "clickstream")] + \
         [f"{ZONES['curated']}/{t}" for t in ("fact_orders", "fact_order_lines", "fact_stock_snapshots", "fact_shipments", "dim_date")]


def main() -> None:
    s = spark("maintenance")
    for path in TABLES:
        if DeltaTable.isDeltaTable(s, path):
            t = DeltaTable.forPath(s, path)
            t.optimize().executeCompaction()
            t.vacuum(168)   # 7 jours d'historique gardés pour le time travel
    push_success("maintenance")


if __name__ == "__main__":
    main()
