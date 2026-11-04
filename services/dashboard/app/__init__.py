"""Paquet applicatif du service Dashboard (Python / FastAPI), lancé par uvicorn sous le nom app.main:app.

Rôle : lecture seule du schéma PostgreSQL analytics (écrit par Flink), flux SSE des alertes, santé de la plateforme
(Prometheus) et instantané de la chaîne de données (Prometheus, Kafka Connect, Flink, planning Ofelia).
Tout le code est dans main.py ; aucun modèle généré n'est présent dans ce paquet.
"""
