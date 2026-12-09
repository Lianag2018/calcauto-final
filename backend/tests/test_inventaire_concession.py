"""Inventaire de la concession dans CalcAuto (7 déc. 2026).

Règle de Daniel : jamais l'inventaire de Kennebec dans une autre concession, mais le sien à elle ;
pour une marque hors Stellantis (Kia), les usagés seulement. Aucun réseau : eTradeValue est une
fausse fonction.
"""
import asyncio
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("CALCAUTO_LINK_SECRET", "secret-de-test-assez-long-pour-signer-0123456789")

from services import etv_inventory as inv  # noqa: E402

WEEDON = {"id": "u1", "dealer_slug": "weedon", "etv_username": "marc", "etv_role": "conseiller"}
KIA = {"id": "u2", "dealer_slug": "kia-thetford", "etv_username": "kim", "etv_role": "conseiller"}
KENNEBEC = {"id": "u3", "dealer_slug": "kennebec", "etv_username": "marie", "etv_role": "conseiller"}


def payload(dealer, stellantis, updated="2026-12-07T03:00:00+00:00"):
    return {"dealer": dealer, "stellantis": stellantis, "updated_at": updated, "vehicles": [
        {"stock": "N1", "type": "neuf", "brand": "Ram", "model": "1500", "year": 2027, "price": 61000, "pdsf": 68000},
        {"stock": "O1", "type": "occasion", "brand": "Honda", "model": "Civic", "year": 2021, "price": 21000, "km": 64000},
        {"stock": "", "type": "occasion"},
    ]}


class Answer:
    def __init__(self, status, body):
        self.status_code, self.body = status, body

    def json(self):
        return self.body


class ETV:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    async def get(self, url, params=None, headers=None):
        self.calls.append((url, params, headers))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def setup_function():
    inv._cache.clear()


def test_only_another_dealer_reads_its_site_inventory():
    assert inv.reads_site_inventory(WEEDON) and inv.reads_site_inventory(KIA)
    assert not inv.reads_site_inventory(KENNEBEC)          # Kennebec garde sa copie partagée
    assert not inv.reads_site_inventory({"id": "demo"})     # compte sans concession : rien d'eTradeValue


def test_a_chrysler_dealer_gets_new_and_used_read_only():
    cars = inv.to_vehicles(payload("weedon", True), "weedon")
    assert [c["stock_no"] for c in cars] == ["N1", "O1"]
    assert all(c["read_only"] and not c["shared"] and c["owner_id"] == "ETV:weedon" for c in cars)
    assert cars[0]["msrp"] == 68000 and cars[1]["km"] == 64000


def test_a_kia_dealer_gets_used_only_even_if_new_ones_arrive():
    assert [c["stock_no"] for c in inv.to_vehicles(payload("kia-thetford", False), "kia-thetford")] == ["O1"]


def test_an_old_inventory_stays_shown_with_a_warning():
    now = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
    assert inv.summary(payload("weedon", True), 2, now)["stale"] is True
    fresh = inv.summary(payload("weedon", True, "2026-12-09T03:00:00Z"), 2, now)
    assert fresh["stale"] is False and fresh["count"] == 2 and fresh["stellantis"] is True
    assert inv.summary({"dealer": "weedon"}, 0, now)["stale"] is True   # jamais lu


def test_fetch_is_signed_for_the_account_dealer_and_cached():
    etv = ETV(Answer(200, payload("weedon", True)))
    got = asyncio.run(inv.fetch(WEEDON, etv.get, "https://etv.test", now=1000))
    url, params, headers = etv.calls[0]
    assert url == "https://etv.test/api/calcauto/inventaire" and params["dealer"] == "weedon"
    assert headers["X-CalcAuto-Signature"] and got["dealer"] == "weedon"
    asyncio.run(inv.fetch(WEEDON, etv.get, "https://etv.test", now=1300))
    assert len(etv.calls) == 1                               # gardé 10 minutes


def test_another_dealer_answer_or_an_outage_never_leaks_or_blocks():
    wrong = ETV(Answer(200, payload("kennebec", True)))
    assert asyncio.run(inv.fetch(WEEDON, wrong.get, "https://etv.test", now=1))["vehicles"] == []
    good = ETV(Answer(200, payload("weedon", True)))
    asyncio.run(inv.fetch(WEEDON, good.get, "https://etv.test", now=1))
    down = ETV(OSError("eTradeValue endormi"))
    kept = asyncio.run(inv.fetch(WEEDON, down.get, "https://etv.test", now=5000))
    assert kept["dealer"] == "weedon" and len(kept["vehicles"]) == 3   # dernière réponse connue
    inv._cache.clear()
    assert asyncio.run(inv.fetch(KIA, down.get, "https://etv.test", now=1)).get("unavailable") is True


def test_the_inventory_list_adds_the_site_without_replacing_a_hand_entered_record(monkeypatch):
    from routers import inventory as route

    async def site(user):
        return payload(user["dealer_slug"], True)
    monkeypatch.setattr(route, "_site_payload", site)
    mine = [{"stock_no": "N1", "owner_id": "u1", "type": "neuf"}]
    asyncio.run(route._add_site_inventory(mine, WEEDON, None, None, None, None))
    assert [v["stock_no"] for v in mine] == ["N1", "O1"] and mine[0]["owner_id"] == "u1"
    used = []
    asyncio.run(route._add_site_inventory(used, WEEDON, "occasion", None, None, None))
    assert [v["stock_no"] for v in used] == ["O1"]
    sold = []
    asyncio.run(route._add_site_inventory(sold, WEEDON, None, "vendu", None, None))
    assert sold == []                                       # le site ne montre que ce qui est en vente
    kennebec = []
    asyncio.run(route._add_site_inventory(kennebec, KENNEBEC, None, None, None, None))
    assert kennebec == []                                   # Kennebec ne passe pas par eTradeValue
