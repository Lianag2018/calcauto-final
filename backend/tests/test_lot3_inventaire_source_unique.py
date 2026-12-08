"""Lot 3 (7 déc. 2026) : l'inventaire commun lu dans eTradeValue, comme celui des autres
concessions. Interrupteur fermé par défaut. Base simulée, aucun réseau."""
import asyncio
import os
import sys
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _name in ("pytesseract", "pdfplumber", "pypdf", "cv2", "numpy", "PIL", "PIL.Image", "openpyxl", "fitz",
              "pdf2image", "pypdfium2"):  # absents de certains postes ; présents en CI
    try:
        __import__(_name)
    except ImportError:
        sys.modules[_name] = MagicMock()

from routers import inventory  # noqa: E402
from services import etv_inventory as ei  # noqa: E402
from services.etv_link import SHARED_INVENTORY_DEALER  # noqa: E402
from services.shared_inventory import SHARED_OWNER  # noqa: E402

SYNC = datetime(2026, 12, 8, 2, 0)


def _match(row, query):
    for key, want in query.items():
        got = row.get(key)
        if isinstance(want, dict):
            if "$in" in want and got not in want["$in"]:
                return False
            if "$type" in want and not isinstance(got, datetime):
                return False
        elif got != want:
            return False
    return True


class Col:
    def __init__(self, rows=()):
        self.rows = [dict(r) for r in rows]

    def find(self, query=None, _proj=None):
        rows = [dict(r) for r in self.rows if _match(r, query or {})]

        async def to_list(_n):
            return rows
        return SimpleNamespace(to_list=to_list)

    async def find_one(self, query, _proj=None, sort=None):
        hits = [dict(r) for r in self.rows if _match(r, query)]
        if sort:
            hits.sort(key=lambda r: r.get(sort[0][0]), reverse=sort[0][1] < 0)
        return hits[0] if hits else None


def copy_row(stock, **over):
    return {"owner_id": SHARED_OWNER, "stock_no": stock, "vin": f"VIN{stock}", "type": "neuf", "year": 2027,
            "status": "disponible", "asking_price": 70000, "pdsf": 75000, "model_code": "DT6X98",
            "last_synced_at": SYNC, **over}


def site_row(stock, **over):
    return {"stock": stock, "vin": f"VIN{stock}", "type": "neuf", "year": 2027, "price": 70000, "pdsf": 75000,
            "model_code": "dt6x98", "body_style": "Crew Cab", "brand": "Ram", "model": "1500", "title": "Ram 1500 2027",
            "url": "https://site.test/" + stock, "last_seen": "2026-12-08T02:00:00+00:00", **over}


def payload(*rows, dealer=SHARED_INVENTORY_DEALER):
    return {"dealer": dealer, "stellantis": True, "updated_at": "2026-12-08T02:00:00+00:00", "vehicles": list(rows)}


KEN = {"id": "k1", "dealer_slug": SHARED_INVENTORY_DEALER, "etv_username": "marie", "etv_role": "conseiller"}
AILLEURS = {"id": "w1", "dealer_slug": "weedon", "etv_username": "paul", "etv_role": "conseiller"}
ANCIEN = {"id": "vieux"}


@pytest.fixture
def world(monkeypatch):
    ei._cache.clear()
    monkeypatch.delenv(ei.SWITCH, raising=False)
    db = SimpleNamespace(inventory=Col([copy_row("A1"), copy_row("A2", asking_price=65000),
                                        {"owner_id": "k1", "stock_no": "P1", "type": "occasion", "status": "disponible"}]))
    monkeypatch.setattr(inventory, "db", db)
    state = SimpleNamespace(db=db, answer=payload(site_row("A1"), site_row("B9", type="occasion", pdsf=0)), calls=0)

    async def fake_payload(user):
        state.calls += 1
        if isinstance(state.answer, dict) and not state.answer.get("unavailable"):
            ei._cache[str(user.get("dealer_slug")).lower()] = {"at": 0, "payload": state.answer}
        return state.answer
    monkeypatch.setattr(inventory, "_site_payload", fake_payload)
    state.open = lambda: monkeypatch.setenv(ei.SWITCH, "etradevalue")
    return state


def run(coro):
    return asyncio.run(coro)


def stocks(rows):
    return [r["stock_no"] for r in rows]


def test_interrupteur_ferme_rien_ne_change(world):
    assert not ei.shared_from_site()
    rows = run(world.db.inventory.find({}).to_list(None))
    assert stocks(run(inventory._on_site_only(rows, KEN))) == ["A1", "A2", "P1"]
    assert run(inventory._shared_one(KEN, "A2"))["asking_price"] == 65000
    assert world.calls == 0  # eTradeValue n'est même pas appelé


def test_interrupteur_ouvert_l_inventaire_commun_vient_d_etradevalue(world):
    world.open()
    rows = run(world.db.inventory.find({}).to_list(None))
    got = run(inventory._on_site_only(rows, KEN))
    assert stocks(got) == ["A1", "B9", "P1"]  # A2 n'est plus sur le site ; la fiche personnelle reste
    a1 = got[0]
    assert a1["owner_id"] == SHARED_OWNER and a1["model_code"] == "DT6X98" and a1["source"] == "etradevalue"
    assert (a1["msrp"], a1["source_url"], a1["title_scraped"]) == (75000, "https://site.test/A1", "Ram 1500 2027")
    assert got[1]["msrp"] == 70000 and got[1]["type"] == "occasion"
    # Le tri de la requête s'applique aussi aux fiches lues.
    assert stocks(run(inventory._on_site_only(rows, KEN, lambda r: r.get("type") == "occasion"))) == ["B9", "P1"]
    assert run(inventory._shared_one(KEN, "A2")) is None and run(inventory._shared_one(KEN, "B9"))["stock_no"] == "B9"
    assert stocks(run(inventory._by_stock(KEN, "A1"))) == ["A1"]


def test_une_autre_concession_ne_recoit_jamais_l_inventaire_commun(world):
    world.open()
    assert run(inventory._shared_site_rows(AILLEURS)) is None
    assert run(inventory._shared_one(AILLEURS, "A1")) is None
    assert stocks(run(inventory._on_site_only([], AILLEURS))) == []


@pytest.mark.parametrize("answer", [
    {"dealer": SHARED_INVENTORY_DEALER, "vehicles": [], "unavailable": True},   # eTradeValue muet
    payload(),                                                                  # réponse vide : n'efface rien
    payload(site_row("X1"), dealer="weedon"),                                   # réponse d'une autre concession
])
def test_reponse_douteuse_on_garde_la_recopie(world, answer):
    world.open()
    world.answer = answer
    rows = run(world.db.inventory.find({}).to_list(None))
    assert stocks(run(inventory._on_site_only(rows, KEN))) == ["A1", "A2", "P1"]


def test_ancien_compte_non_relie_suit_la_derniere_lecture(world):
    world.open()
    rows = run(world.db.inventory.find({"owner_id": SHARED_OWNER}).to_list(None))
    assert stocks(run(inventory._on_site_only(rows, ANCIEN))) == ["A1", "A2"]  # rien de lu encore : recopie
    run(inventory._shared_site_rows(KEN))                                      # un compte relié a lu le site
    assert stocks(run(inventory._on_site_only(rows, ANCIEN))) == ["A1", "B9"]
    assert world.calls == 1  # l'ancien compte ne peut pas signer d'appel : aucun en son nom


def test_comparaison_avant_d_ouvrir():
    copy = [copy_row("A1"), copy_row("A2", asking_price=65000), copy_row("A3", model_code="")]
    site = ei.to_shared(payload(site_row("A1"), site_row("A3"), site_row("B9")), SHARED_OWNER)
    out = ei.compare(copy, site)
    assert (out["recopie"], out["etradevalue"], out["identiques"]) == (3, 3, 1)
    assert out["seulement_recopie"] == ["A2"] and out["seulement_etradevalue"] == ["B9"]
    assert out["ecarts"] == [{"stock_no": "A3", "ecarts": {"model_code": {"recopie": "", "etradevalue": "DT6X98"}}}]


def test_compteurs_d_une_autre_concession_suivent_sa_liste(world, monkeypatch):
    """Les compteurs lisaient seulement la base de CalcAuto : 0 partout au-dessus d'une liste pleine."""
    async def no_costs(_vehicles, _user):
        return None
    monkeypatch.setattr(inventory.invoice_costs, "attach", no_costs)
    world.answer = payload(site_row("W1"), site_row("W2", type="occasion", pdsf=0), dealer="weedon")
    stats = run(inventory._inventory_stats(AILLEURS))
    assert (stats["total"], stats["disponible"], stats["neuf"], stats["occasion"]) == (2, 2, 1, 1)
    assert stocks(run(inventory._on_site_only([], AILLEURS))) == []      # toujours rien de Kennebec


def test_compteurs_de_kennebec_inchanges(world, monkeypatch):
    async def no_costs(_vehicles, _user):
        return None
    monkeypatch.setattr(inventory.invoice_costs, "attach", no_costs)
    stats = run(inventory._inventory_stats(KEN))
    assert stats["total"] == 3 and world.calls == 0                      # aucune lecture d'eTradeValue

