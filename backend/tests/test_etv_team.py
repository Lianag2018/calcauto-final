"""Vue « Mon équipe » : lecture signée des calculs d'UNE concession. Base simulée, aucune écriture."""
import asyncio
import hashlib
import json
import os
import sys
import time
from datetime import datetime
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services import etv_team as t  # noqa: E402
from services.etv_link import DEMO_EMAIL, LinkError, sign  # noqa: E402

SECRET = "s" * 40


class Col:
    def __init__(self, rows=()):
        self.rows = [dict(r) for r in rows]
        self.writes = 0

    def find(self, q):
        def ok(r):
            for k, v in q.items():
                if isinstance(v, dict) and "$in" in v:
                    if r.get(k) not in v["$in"]:
                        return False
                elif r.get(k) != v:
                    return False
            return True
        rows = [dict(r) for r in self.rows if ok(r)]

        async def to_list(_n):
            return rows
        return SimpleNamespace(to_list=to_list)

    async def find_one(self, q):
        for r in self.rows:
            if all(r.get(k) == v for k, v in q.items()):
                return dict(r)
        return None

    def __getattr__(self, name):
        if name.startswith(("insert", "update", "delete", "replace")):
            raise AssertionError("aucune écriture attendue")
        raise AttributeError(name)


def _db():
    users = [
        {"id": "u1", "dealer_slug": "kennebec", "etv_username": "marc", "etv_name": "Marc", "email": "marc@kennebec.etradevalue"},
        {"id": "u2", "dealer_slug": "kennebec", "etv_username": "julie", "etv_name": "Julie", "email": "julie@x.ca"},
        {"id": "u3", "dealer_slug": "weedon", "etv_username": "paul", "email": "paul@weedon.etradevalue"},
        {"id": "adm", "is_admin": True, "email": "admin@calcauto.ca", "name": "Proprietaire"},
        {"id": "adm2", "dealer_slug": "kennebec", "is_admin": True, "email": "autre-admin@x.ca"},
        {"id": "demo", "dealer_slug": "kennebec", "email": DEMO_EMAIL},
    ]
    subs = [
        {"id": "s1", "owner_id": "u1", "client_name": "Luc", "client_phone": "418-555-0101", "client_email": "",
         "vehicle_year": 2026, "vehicle_brand": "Ram", "vehicle_model": "1500", "vehicle_price": 61000,
         "payment_monthly": 899.5, "term": 84, "status": "pending", "submission_date": datetime(2026, 12, 1),
         "reminder_date": datetime(2026, 12, 4), "reminder_done": False, "calculator_state": {"secret": 1}},
        {"id": "s2", "owner_id": "u2", "client_name": "Ana", "submission_date": datetime(2026, 12, 2)},
        {"id": "s3", "owner_id": "u3", "client_name": "Weedon", "submission_date": datetime(2026, 12, 2)},
        {"id": "s4", "owner_id": "adm", "client_name": "Admin", "submission_date": datetime(2026, 12, 2)},
        {"id": "s5", "owner_id": "demo", "client_name": "Démo", "submission_date": datetime(2026, 12, 2)},
        {"id": "s6", "owner_id": "adm2", "client_name": "Autre admin", "submission_date": datetime(2026, 12, 2)},
    ]
    contacts = [
        {"id": "c1", "owner_id": "u1", "name": "Luc", "phone": "4185550101", "source": "etv", "etv_eval_id": "ev-1",
         "created_at": datetime(2026, 11, 30), "notes": "[2026-12-16 14:00 UTC · marc] Rappeler samedi"},
        {"id": "c2", "owner_id": "u3", "name": "Weedon", "created_at": datetime(2026, 11, 30)},
    ]
    return SimpleNamespace(users=Col(users), submissions=Col(subs), contacts=Col(contacts))


def run(coro):
    return asyncio.run(coro)


def test_seulement_la_concession_jamais_demo_ni_autre(monkeypatch):
    monkeypatch.delenv("CALCAUTO_ADMIN_DEALERS", raising=False)
    out = run(t.team_crm(_db(), "kennebec", "admin@calcauto.ca"))
    # s4 = compte propriétaire (sa concession : Kennebec par défaut) ; jamais démo, autre admin ni Weedon.
    assert [s["id"] for s in out["submissions"]] == ["s2", "s4", "s1"]  # plus récent d'abord
    assert [c["id"] for c in out["contacts"]] == ["c1"]
    assert {s["username"] for s in out["sellers"]} == {"marc", "julie", "admin"}
    s1 = out["submissions"][2]
    assert s1["seller"] == "marc" and s1["vehicle"] == "2026 Ram 1500" and s1["payment_monthly"] == 899.5
    assert s1["reminder_date"].startswith("2026-12-04") and s1["reminder_done"] is False
    assert "calculator_state" not in s1 and "owner_id" not in s1
    assert out["submissions"][1]["seller"] == "admin" and out["submissions"][1]["seller_name"] == "Proprietaire"
    assert out["contacts"][0]["etv_eval_id"] == "ev-1"
    assert out["contacts"][0]["notes"].endswith("Rappeler samedi")  # note du dossier de reprise (16 déc.)
    assert out["truncated"] is False


def test_proprietaire_seulement_dans_sa_concession(monkeypatch):
    monkeypatch.delenv("CALCAUTO_ADMIN_DEALERS", raising=False)
    weedon = run(t.team_crm(_db(), "weedon", "admin@calcauto.ca"))
    assert [s["id"] for s in weedon["submissions"]] == ["s3"]
    monkeypatch.setenv("CALCAUTO_ADMIN_DEALERS", "weedon,kennebec")
    assert "s4" in [s["id"] for s in run(t.team_crm(_db(), "weedon", "admin@calcauto.ca"))["submissions"]]
    assert "s4" not in [s["id"] for s in run(t.team_crm(_db(), "kennebec", "admin@calcauto.ca"))["submissions"]]


def test_proprietaire_relie_garde_son_nom_etv(monkeypatch):
    monkeypatch.delenv("CALCAUTO_ADMIN_DEALERS", raising=False)
    db = _db()
    for u in db.users.rows:
        if u["id"] == "adm":
            u["etv_username"] = "dgiroux"
    out = run(t.team_crm(db, "kennebec", "admin@calcauto.ca"))
    assert [s["seller"] for s in out["submissions"] if s["id"] == "s4"] == ["dgiroux"]


def test_sans_courriel_proprietaire_aucun_admin(monkeypatch):
    monkeypatch.delenv("CALCAUTO_ADMIN_DEALERS", raising=False)
    out = run(t.team_crm(_db(), "kennebec"))
    assert [s["id"] for s in out["submissions"]] == ["s2", "s1"]


def test_concession_sans_vendeur():
    out = run(t.team_crm(_db(), "inconnue"))
    assert out == {"dealer": "inconnue", "sellers": [], "submissions": [], "contacts": [], "truncated": False}


def test_plafond(monkeypatch):
    monkeypatch.setattr(t, "MAX_ROWS", 1)
    out = run(t.team_crm(_db(), "kennebec", "admin@calcauto.ca"))
    assert len(out["submissions"]) == 1 and out["truncated"] is True


def _signed(body, stamp=None, secret=SECRET):
    raw = json.dumps(body).encode()
    stamp = stamp or int(time.time())
    return raw, stamp, sign(secret.encode(), f"team:{stamp}:{hashlib.sha256(raw).hexdigest()}")


def test_signature(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", SECRET)
    raw, stamp, sig = _signed({"dealer": "kennebec"})
    assert t.verify_team(raw, stamp, sig) == "kennebec"
    for bad in [(raw, stamp, "x"), (raw, stamp - 1000, sig), (raw + b" ", stamp, sig), (raw, "abc", sig)]:
        with pytest.raises(LinkError) as e:
            t.verify_team(*bad)
        assert e.value.status == 401
    # Signature d'un transfert : refusée ici (préfixe différent).
    tr = sign(SECRET.encode(), f"transfer:{stamp}:{hashlib.sha256(raw).hexdigest()}")
    with pytest.raises(LinkError):
        t.verify_team(raw, stamp, tr)
    for body in ({"dealer": "../x"}, {"dealer": ""}, ["kennebec"]):
        r, s2, g = _signed(body)
        with pytest.raises(LinkError) as e:
            t.verify_team(r, s2, g)
        assert e.value.status == 400


def test_sans_cle_refuse(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", "")
    raw, stamp, sig = _signed({"dealer": "kennebec"})
    with pytest.raises(LinkError):
        t.verify_team(raw, stamp, sig)
