"""Coûtant : Kennebec relié seulement, jamais de faux profit, panne sans effet."""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services import invoice_costs as ic  # noqa: E402
from services.shared_inventory import SHARED_OWNER  # noqa: E402

VIN = "NIVFICTIF00000001"
USER = {"id": "u", "dealer_slug": "kennebec", "etv_username": "a", "etv_role": "conseiller"}
calls = []


class Client:
    status, body, fail = 200, {"vehicles": [{"vin": VIN, "cost": 40000, "msrp": 45000}, {"vin": "X", "cost": -1, "msrp": 5}, {"vin": "Y", "cost": True, "msrp": 5}, "z"]}, False
    def __init__(self, **_): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *_): return False
    async def get(self, url, params, headers):
        calls.append((url, params, headers))
        if Client.fail: raise ic.NETWORK_ERROR("x")
        return type("R", (), {"status_code": Client.status, "json": lambda _s: Client.body})()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", "s" * 40)
    monkeypatch.setattr(ic, "AsyncClient", Client)
    ic._cache.clear(); calls.clear(); Client.status, Client.fail = 200, False


def run(user, **over):
    v = [{"vin": VIN, "type": "neuf", "owner_id": SHARED_OWNER, "net_cost": 5, **over}]
    asyncio.run(ic.attach(v, user))
    return v[0]["net_cost"]


def test_conseiller_de_kennebec_et_appel_signe():
    assert run(USER) == 40000 and run(USER) == 40000
    assert len(calls) == 1 and calls[0][0].endswith("/api/calcauto/coutants")
    assert calls[0][2]["X-CalcAuto-Signature"]
    assert list(list(ic._cache.values())[0][1]) == [VIN]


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


def test_vehicule_a_venir_avec_pdsf_puis_numero_du_site():
    inv = {"vin": VIN, "cost": 40000, "msrp": 45000, "stage": "en_construction", "model_code": "AB1C23", "stock_no": ""}
    added = ic.complete([], {VIN: inv})
    assert [(r["vin"], r["pdsf"], r["stage"]) for r in added] == [(VIN, 45000, "en_construction")]
    assert "cost" not in added[0]
    listed = ic.complete([{"vin": VIN, "pdsf": 1, "stage": "en_route"}], {VIN: inv})
    assert [(r["pdsf"], r["stage"]) for r in listed] == [(45000, "en_route")]
    assert ic.complete([], {VIN: {**inv, "stock_no": "47001"}}) == []


def test_fiche_a_venir_calcule_son_profit():
    from services import dealerconnect_inventory as dc
    rows = ic.complete([], {VIN: {"vin": VIN, "cost": 40000, "msrp": 45000, "stage": "en_route"}})
    cards = dc.cards(rows, [], SHARED_OWNER, {})
    asyncio.run(ic.attach(cards, USER))
    assert (cards[0]["net_cost"], cards[0]["pdsf"], cards[0]["stock_pending"]) == (40000, 45000, True)


@pytest.mark.parametrize("liste,facture,attendu", [
    ("en_construction", "en_route", "en_route"), ("en_construction", "commande", "en_construction"),
    ("en_stock", "inconnu", "en_stock"), ("inconnu", "en_stock", "en_stock")])
def test_etape_avance_et_ne_recule_jamais(liste, facture, attendu):
    inv = {"vin": VIN, "cost": 40000, "msrp": 45000, "stage": facture}
    assert ic.complete([{"vin": VIN, "stage": liste}], {VIN: inv})[0]["stage"] == attendu


def test_niv_mal_lu_corrige_sans_deuxieme_fiche():
    from services import dealerconnect_inventory as dc
    faux = "NIVERRONE" + VIN[-8:]
    inv = {"vin": VIN, "cost": 40000, "msrp": 45000, "stage": "en_stock", "stock_no": ""}
    assert [r["vin"] for r in ic.complete([{"vin": faux, "stage": "en_stock"}], {VIN: inv})] == [VIN]
    assert dc.cards([{"vin": faux}], [VIN], SHARED_OWNER, {}) == []


def test_facture_pdf_signee_et_refusee_ailleurs(monkeypatch):
    class Pdf(Client):
        async def get(self, url, params, headers):
            calls.append((url, params, headers))
            return type("R", (), {"status_code": Client.status, "content": b"%PDF-1.4"})()
    monkeypatch.setattr(ic, "AsyncClient", Pdf)
    assert asyncio.run(ic.pdf(USER, VIN)) == b"%PDF-1.4"
    assert calls[0][0].endswith("/api/calcauto/facture") and calls[0][1]["vin"] == VIN
    for status, expected in ((404, 404), (403, 502)):
        Client.status = status
        with pytest.raises(ic.LinkError) as e:
            asyncio.run(ic.pdf(USER, VIN))
        assert e.value.status == expected
    calls.clear()
    with pytest.raises(ic.LinkError):
        asyncio.run(ic.pdf({**USER, "dealer_slug": "kia-thetford"}, VIN))
    assert not calls
