"""Paquet applicatif du service Logs (Python / FastAPI), lancé par uvicorn sous le nom app.main:app.

Rôle : recherche sûre dans Loki (logs de tout le système) et journal d'audit chaîné (schéma PostgreSQL audit).
Modules : main (routes HTTP /v1/logs et /v1/audit), config (variables d'environnement), logql (filtres validés > LogQL),
masking (masquage des données sensibles), consumer (consommateur Kafka watchstore.audit.v1), audit_chain (chaîne de hachage),
contract_models (modèles Pydantic GÉNÉRÉS depuis contracts/openapi/logs.v1.yaml, ne pas modifier).
"""
