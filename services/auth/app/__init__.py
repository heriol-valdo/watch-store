"""Paquet applicatif du service Auth (Python / FastAPI), lancé par uvicorn sous le nom app.main:app.

Rôle : connexion des comptes humains, émission des JWT RS256, jetons des comptes techniques, administration des comptes.
Modules : main (routes HTTP), config (variables d'environnement), store (schéma PostgreSQL auth), tokens (signature RS256),
passwords (bcrypt, empreintes SHA-256), ratelimit (compteur Redis), seed (données de démonstration, conteneur seed-auth),
contract_models (modèles Pydantic GÉNÉRÉS depuis contracts/openapi/auth.v1.yaml, ne pas modifier).
"""
