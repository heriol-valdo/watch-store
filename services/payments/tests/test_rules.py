import os

os.environ.setdefault("JWT_PUBLIC_KEY_PATH", __file__)  # le contenu n'est pas utilisé par ce test
from app.main import decide  # noqa: E402


def test_carte_de_test_refusee():
    assert decide(1000, "0000") == "CARD_DECLINED_TEST"


def test_montant_au_dessus_du_seuil():
    assert decide(10**9, "4242") == "AMOUNT_OVER_LIMIT"


def test_paiement_accepte():
    assert decide(24900, "4242") is None
