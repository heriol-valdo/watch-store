"""Règle de décision du paiement simulé (app.main.decide), testée sans base ni HTTP.

Entrées : montant en centimes et 4 derniers chiffres de la carte.
Vérifie : carte 0000 -> CARD_DECLINED_TEST (prioritaire), montant > PAYMENT_LIMIT_CENTS -> AMOUNT_OVER_LIMIT,
sinon None (paiement accepté). Le seuil vient de Settings (500000 centimes par défaut).
"""
import os

os.environ.setdefault("JWT_PUBLIC_KEY_PATH", __file__)  # le contenu n'est pas utilisé par ce test
from app.main import decide  # noqa: E402


def test_carte_de_test_refusee():
    assert decide(1000, "0000") == "CARD_DECLINED_TEST"


def test_montant_au_dessus_du_seuil():
    assert decide(10**9, "4242") == "AMOUNT_OVER_LIMIT"


def test_paiement_accepte():
    assert decide(24900, "4242") is None


def test_stripe_accepte_avec_empreinte():
    from app.main import stripe_outcome
    body = {"id": "pi_1", "status": "succeeded", "latest_charge": {"payment_method_details": {"card": {"fingerprint": "fp_abc"}}}}
    assert stripe_outcome(200, body) == (None, "pi_1", "fp_abc")


def test_stripe_carte_refusee():
    from app.main import stripe_outcome
    body = {"error": {"code": "card_declined", "decline_code": "insufficient_funds", "payment_intent": {"id": "pi_2"}}}
    assert stripe_outcome(402, body) == ("INSUFFICIENT_FUNDS", "pi_2", None)


def test_stripe_3ds_refuse_proprement():
    from app.main import stripe_outcome
    assert stripe_outcome(200, {"id": "pi_3", "status": "requires_action"})[0] == "AUTHENTICATION_REQUIRED"
