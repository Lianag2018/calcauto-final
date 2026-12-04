"""Véhicule choisi dans CalcAuto → véhicule convoité de la fiche eTradeValue (4 déc. 2026)."""
import base64
import hashlib
import hmac

import pytest

SECRET = "cle-inventee-pour-les-tests-0123456789abcdef"
USER = {"dealer_slug": "kennebec", "etv_username": "marie", "etv_role": "conseiller"}


def _sig(message):
    raw = hmac.new(SECRET.encode(), message.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@pytest.fixture(autouse=True)
def _secret(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", SECRET)


def test_signature_covers_dossier_vehicle_price_and_label():
    from services.etv_link import desired_request
    req = desired_request(USER, "e1", {"stock": "46103A", "label": "2025 Ram 1500", "price": 62995.4}, now=5000)
    assert req["params"] == {"dealer": "kennebec", "username": "marie", "role": "conseiller"}
    assert req["json"] == {"stock": "46103A", "label": "2025 Ram 1500", "price": 62995.4}
    assert req["headers"]["X-CalcAuto-Signature"] == _sig(
        "desired:5000:kennebec:marie:conseiller:e1:46103A:62995:2025 Ram 1500")


def test_price_text_same_rule_as_etradevalue():
    from services.etv_link import price_text
    assert price_text(62995.4) == "62995" and price_text(None) == "" and price_text(0) == "" and price_text("x") == ""


def test_refused_without_dossier_or_link():
    from services.etv_link import LinkError, desired_request
    with pytest.raises(LinkError):
        desired_request(USER, "", {"stock": "A"})
    with pytest.raises(LinkError):
        desired_request({"dealer_slug": "kennebec"}, "e1", {"stock": "A"})
