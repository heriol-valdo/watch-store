"""Démonstration de soutenance : historique, lecture d'une version passée, puis RESTORE."""
import sys

from common import ZONES, spark
from delta.tables import DeltaTable

path = f"{ZONES['curated']}/fact_stock_snapshots"
s = spark("time-travel")
t = DeltaTable.forPath(s, path)
t.history(5).select("version", "timestamp", "operation").show(truncate=False)
if len(sys.argv) > 1:
    v = int(sys.argv[1])
    print(f"Lignes à la version {v} :", s.read.format("delta").option("versionAsOf", v).load(path).count())
    t.restoreToVersion(v)
    print(f"Table restaurée à la version {v}")
