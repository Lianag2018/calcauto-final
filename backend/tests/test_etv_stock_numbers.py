"""Numéros de stock à donner depuis eTradeValue : appel signé, rôle vérifié, même base que CalcAuto."""
import asyncio
import hashlib
import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services import etv_stock_numbers as e  # noqa: E402
from services.etv_link import LinkError, sign  # noqa: E402

SECRET = "s" * 40


def _signed(body, stamp=None, prefix="stocknum"):
    raw = json.dumps(body).encode()
    stamp = stamp or int(time.time())
    return raw, stamp, sign(SECRET.encode(), f"{prefix}:{stamp}:{hashlib.sha256(raw).hexdigest()}")


BODY = {"dealer": "kennebec", "action": "set", "username": "daniel", "role": "Admin",
        "vin": "3C6UR5EL0VG417104", "stock_no": "47038"}


def test_la_demande_signee_est_acceptee(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", SECRET)
    req = e.verify(*_signed(BODY))
    assert req["dealer"] == "kennebec" and req["action"] == "set" and req["role"] == "admin"
    assert req["vin"] == "3C6UR5EL0VG417104" and req["stock_no"] == "47038"
    user = e.user_for(req)
    assert user["dealer_slug"] == "kennebec" and user["id"] == "etv-stock-kennebec"


def test_mauvaise_signature_ou_autre_prefixe_refuses(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", SECRET)
    raw, stamp, sig = _signed(BODY)
    for bad in [(raw, stamp, "x"), (raw, stamp - 1000, sig), (raw + b" ", stamp, sig), (raw, "abc", sig),
                _signed(BODY, prefix="team")]:
        with pytest.raises(LinkError) as err:
            e.verify(*bad)
        assert err.value.status == 401


@pytest.mark.parametrize("change, status", [({"role": "conseiller"}, 403), ({"dealer": "../x"}, 400),
                                            ({"action": "delete"}, 400), ({"username": ""}, 400)])
def test_vendeur_ou_demande_invalide_refuses(monkeypatch, change, status):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", SECRET)
    with pytest.raises(LinkError) as err:
        e.verify(*_signed({**BODY, **change}))
    assert err.value.status == status


def test_le_conseiller_lit_la_liste_mais_ne_donne_pas_de_numero(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", SECRET)
    lu = e.verify(*_signed({**BODY, "action": "list", "role": "conseiller"}))
    assert lu["action"] == "list" and lu["role"] == "conseiller"
    for role in ("grossiste", "client", ""):
        with pytest.raises(LinkError) as err:
            e.verify(*_signed({**BODY, "action": "list", "role": role}))
        assert err.value.status == 403


def test_sans_cle_refuse(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", "")
    with pytest.raises(LinkError):
        e.verify(*_signed(BODY))


def test_la_route_utilise_la_meme_liste_et_la_meme_saisie(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", SECRET)
    import routers.etv as etv_router
    import routers.inventory as inventory
    seen = []

    async def rows(user):
        seen.append(("list", user["dealer_slug"]))
        return {"vehicles": [], "to_fill": 0}

    async def assign(user, vin, stock, by):
        seen.append(("set", user["dealer_slug"], vin, stock, by))
        return {"ok": True, "vin": vin, "stock_no": stock}

    monkeypatch.setattr(inventory, "stock_number_rows", rows)
    monkeypatch.setattr(inventory, "assign_stock_number", assign)

    class Req:
        def __init__(self, raw):
            self.raw = raw

        async def body(self):
            return self.raw

    for body in ({**BODY, "action": "list"}, BODY):
        raw, stamp, sig = _signed(body)
        asyncio.run(etv_router.stock_numbers_from_etv(Req(raw), str(stamp), sig))
    assert seen == [("list", "kennebec"), ("set", "kennebec", "3C6UR5EL0VG417104", "47038", "etv:daniel")]
