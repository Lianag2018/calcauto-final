"""Coûtant : Kennebec relié seulement, jamais de faux profit, panne sans effet."""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:1")
os.environ.setdefault("DB_NAME", "t")

from services import invoice_costs as ic  # noqa: E402
from services.shared_inventory import SHARED_OWNER  # noqa: E402

VIN = "NIVFICTIF00000001"
USER = {"id": "u", "dealer_slug": "kennebec", "etv_username": "a", "etv_role": "conseiller"}
calls = []


class Client:
    status, body, fail = 200, {"costs": {VIN: 40000, "X": -1, "Y": True}}, False
    def __init__(self, **_): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *_): return False
    async def get(self, url, params, headers):
        calls.append((url, params, headers))
        if Client.fail: raise ic.httpx.ConnectError("x")
        return type("R", (), {"status_code": Client.status, "json": lambda _s: Client.body})()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", "s" * 40)
    monkeypatch.setattr(ic.httpx, "AsyncClient", Client)
    ic._cache.clear(); calls.clear(); Client.status, Client.fail = 200, False


def run(user, **over):
    v = [{"vin": VIN, "type": "neuf", "owner_id": SHARED_OWNER, "net_cost": 5, **over}]
    asyncio.run(ic.attach(v, user))
    return v[0]["net_cost"]


def test_conseiller_de_kennebec_et_appel_signe():
    assert run(USER) == 40000 and run(USER) == 40000
    assert len(calls) == 1 and calls[0][0].endswith("/api/calcauto/coutants")
    assert calls[0][2]["X-CalcAuto-Signature"]
    assert list(ic._cache.values())[0][1] == {VIN: 40000.0}


@pytest.mark.parametrize("user", [{"id": "demo"}, {**USER, "dealer_slug": "kia-thetford"}, {**USER, "etv_username": ""}])
def test_autres_comptes_ne_voient_rien(user):
    assert run(user) == 0 and not calls


def test_refus_ou_panne_aucun_coutant():
    Client.status = 403
    assert run(USER) == 0
    ic._cache.clear(); Client.fail = True
    assert run(USER) == 0


def test_occasion_et_facture_personnelle_intactes():
    assert run(USER, type="occasion") == 5 and run(USER, owner_id="u") == 5 and not calls
