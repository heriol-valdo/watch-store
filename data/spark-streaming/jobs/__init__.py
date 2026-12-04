"""Jobs temps réel WatchStore en PySpark Structured Streaming (remplacent les 7 jobs Flink de l'ancien dossier streaming/).

Un module par job (mêmes noms fonctionnels que les jobs Flink) ; chacun expose QUERIES, la liste de ses requêtes
(common.Query). run_streaming.py les démarre toutes dans UN SEUL driver Spark local.
"""
from . import abandoned_cart, fraud_detection, kpi_realtime, low_stock_alert, order_peak, payment_failure_spike, warehouse_fill

JOBS = (kpi_realtime, low_stock_alert, payment_failure_spike, abandoned_cart, warehouse_fill, order_peak, fraud_detection)
