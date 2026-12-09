"""Fiche CRM créée sans attendre l'ouverture de CalcAuto : recopie signée, par compte relié. Base simulée."""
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
from services import etv_sync as s  # noqa: E402
from services.etv_link import DEMO_EMAIL, LinkError, sign  # noqa: E402

SECRET = "s" * 40
NOW = datetime(2026, 12, 8, 15, 0)


class Col:
    def __init__(self, rows=()):
        self.rows = [dict(r) for r in rows]

    def find(self, q):
        rows = [dict(r) for r in self.rows if all(r.get(k) == v for k, v in q.items())]

        async def to_list(_n):
            return rows
        return SimpleNamespace(to_list=to_list)

    async def find_one(self, q):
        for r in self.rows:
            if all(r.get(k) == v for k, v in q.items()):
                return dict(r)
        return None

    async def insert_one(self, row):
        self.rows.append(dict(row))

    async def update_one(self, q, change):
        for r in self.rows:
            if all(r.get(k) == v for k, v in q.items()):
                r.update(change["$set"])
                return


def _db():
    users = [
        {"id": "u1", "dealer_slug": "kennebec", "etv_username": "william", "etv_role": "conseiller", "email": "w@k"},
        {"id": "u2", "dealer_slug": "kennebec", "etv_username": "directeur", "etv_role": "directeur", "email": "d@k"},
        {"id": "u3", "dealer_slug": "weedon", "etv_username": "paul", "etv_role": "conseiller", "email": "p@w"},
        {"id": "u4", "dealer_slug": "kennebec", "etv_username": "parti", "etv_role": "conseiller", "email": "x@k", "is_blocked": True},
        {"id": "u5", "dealer_slug": "kennebec", "email": "ancien@x.ca"},                      # jamais relié
        {"id": "demo", "dealer_slug": "kennebec", "etv_username": "demo", "etv_role": "conseiller", "email": DEMO_EMAIL},
        {"id": "u6", "dealer_slug": "", "etv_username": "perdu", "etv_role": "conseiller", "email": "z@z"},
    ]
    return SimpleNamespace(users=Col(users), contacts=Col())


def _dossier(eval_id, advisor, name="Michael Exemple"):
    return {"id": eval_id, "created_at": "2026-12-08T14:38:41+00:00", "status": "PRIX RECU", "advisor": advisor,
            "client": {"name": name, "phone": "418 555-0101", "email": ""},
            "trade": {"year": "2015", "make": "ACURA", "model": "TLX", "value": 6500}, "desired": []}


def _signed(body, stamp=None, prefix="sync"):
    raw = json.dumps(body).encode()
    stamp = str(int(stamp if stamp is not None else time.time()))
    return raw, stamp, sign(SECRET.encode(), f"{prefix}:{stamp}:{hashlib.sha256(raw).hexdigest()}")


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", SECRET)


def test_la_demande_doit_etre_signee_recente_et_bien_formee():
    assert s.verify_sync(*_signed({"dealer": "kennebec"})) == "kennebec"
    assert s.verify_sync(*_signed({})) == ""                      # toutes les concessions
    raw, stamp, sig = _signed({"dealer": "kennebec"})
    for bad in ((raw, stamp, "x"), (raw + b" ", stamp, sig), (raw, "abc", sig),
                _signed({"dealer": "kennebec"}, stamp=time.time() - 3600), _signed({"dealer": "kennebec"}, prefix="team")):
        with pytest.raises(LinkError) as e:
            s.verify_sync(*bad)
        assert e.value.status == 401
    for body in ({"dealer": "Ken nebec"}, {"dealer": "../x"}, ["kennebec"]):
        with pytest.raises(LinkError) as e:
            s.verify_sync(*_signed(body))
        assert e.value.status == 400


def test_seuls_les_comptes_relies_et_actifs_de_la_concession():
    db = _db()
    ids = lambda dealer: sorted(u["id"] for u in asyncio.run(s.linked_users(db, dealer)))  # noqa: E731
    assert ids("kennebec") == ["u1", "u2"]
    assert ids("weedon") == ["u3"]
    assert ids("") == ["u1", "u2", "u3"]
    assert ids("levis") == []


def test_la_reprise_de_william_devient_sa_fiche_avec_ses_relances_sans_qu_il_ouvre_calcauto():
    db = _db()
    asked = []

    async def fetch(user):
        asked.append(user["etv_username"])
        return [_dossier("e1", "william")]

    out = asyncio.run(s.sync_all(db, "kennebec", fetch, NOW))
    assert sorted(asked) == ["directeur", "william"] and out == {"users": 2, "done": 2, "failed": 0, "created": 2}
    mine = next(c for c in db.contacts.rows if c["owner_id"] == "u1")
    assert mine["etv_eval_id"] == "e1" and mine["name"] == "Michael Exemple" and mine["dealer_slug"] == "kennebec"
    assert [f["day"] for f in mine["followups"]] == [2, 7, 15]       # relances au conseiller de la reprise
    boss = next(c for c in db.contacts.rows if c["owner_id"] == "u2")
    assert "followups" not in boss                                    # le directeur voit la fiche, sans doublon de relance
    assert not [c for c in db.contacts.rows if c["owner_id"] in ("u3", "u4", "u5", "demo")]


def test_une_deuxieme_recopie_ne_double_rien_et_garde_une_relance_deja_faite():
    db = _db()

    async def fetch(user):
        return [_dossier("e1", "william")]

    asyncio.run(s.sync_all(db, "kennebec", fetch, NOW))
    mine = next(c for c in db.contacts.rows if c["owner_id"] == "u1")
    mine["followups"][0]["done"] = True
    out = asyncio.run(s.sync_all(db, "kennebec", fetch, NOW))
    assert out["created"] == 0 and len(db.contacts.rows) == 2
    assert next(c for c in db.contacts.rows if c["owner_id"] == "u1")["followups"][0]["done"] is True


def test_un_compte_refuse_par_etradevalue_n_arrete_pas_les_autres():
    db = _db()

    async def fetch(user):
        if user["etv_username"] == "directeur":
            raise RuntimeError("refusé")
        return [_dossier("e1", "william"), {"id": "", "client": {"name": ""}}]

    out = asyncio.run(s.sync_all(db, "", fetch, NOW))
    assert out == {"users": 3, "done": 2, "failed": 1, "created": 2}
    assert sorted(c["owner_id"] for c in db.contacts.rows) == ["u1", "u3"]


def test_une_seule_recopie_a_la_fois_et_aucune_demande_perdue():
    p = s.Pending()
    assert p.ask("kennebec") is True                 # on lance
    assert p.ask("kennebec") is False                # déjà en cours : notée
    assert p.finish() == "kennebec"                  # on recommence une fois
    assert p.ask("weedon") is False and p.ask("levis") is False
    assert p.finish() == ""                          # deux concessions en attente : tout
    assert p.finish() is None and p.running is False
    assert p.ask("") is True
