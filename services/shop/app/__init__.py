"""Paquet applicatif du service Shop (boutique en ligne, Python / FastAPI), lancé par uvicorn sous le nom app.main:app.

Rôle : API publique du site marchand, appelée uniquement par le front storefront (Nginx relaie /api vers shop:8000).
Tout le code est dans main.py : catalogue (GraphQL du Catalogue, stock d'Inventory), comptes clients facultatifs
(schéma PostgreSQL shop : accounts, sessions), commande et paiement (Saga d'Orders), contrôle de fraude (Dashboard).
Aucun modèle généré (pas de contrat OpenAPI shop.v1.yaml à ce jour).
"""
