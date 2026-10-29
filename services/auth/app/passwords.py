"""Mots de passe et clés d'API hachés en bcrypt, jamais stockés en clair.
Les empreintes $2y$ (format PHP) et $2b$ (Python) sont équivalentes : on accepte les deux."""
import hashlib

import bcrypt

COST = 12


def hash_secret(secret: str) -> str:
    return bcrypt.hashpw(secret.encode(), bcrypt.gensalt(COST)).decode()


def verify_secret(secret: str, hashed: str) -> bool:
    if hashed.startswith("$2y$"):
        hashed = "$2b$" + hashed[4:]
    try:
        return bcrypt.checkpw(secret.encode(), hashed.encode())
    except ValueError:
        return False


def fingerprint(token: str) -> str:
    """Les refresh tokens sont stockés sous forme d'empreinte SHA-256."""
    return hashlib.sha256(token.encode()).hexdigest()
