"""Paquet des jobs PySpark du lakehouse WatchStore (raw > staging > curated > consumption).

En production, chaque fichier est lancé seul par docker/images/spark/run-job.sh (spark-submit jobs/<job>.py) :
les imports entre jobs sont alors absolus (from common import ...). Ce fichier n'existe que pour les tests,
qui importent le paquet depuis lake/ (from jobs import quality). Il ne contient aucun code.
"""
