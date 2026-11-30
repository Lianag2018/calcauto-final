"""Transfert du CRM CalcAuto : signature, propriétaires, aucun effacement. Aucune base réelle."""
import asyncio
import hashlib
import json
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services import etv_transfer as t  # noqa: E402
from services.etv_link import LinkError, sign  # noqa: E402

SECRET = "s" * 40


class Col:
    def __init__(self, rows=()):
        self.rows = [dict(r) for r in rows]

    def _hit(self, q):
        return [r for r in self.rows if all(r.get(k) == v for k, v in q.items())]

    async def find_one(self, q):
        hit = self._hit(q)
        return dict(hit[0]) if hit else None

    def find(self, q):
        rows = [dict(r) for r in self._hit(q)]

        async def to_list(_n):
            return rows
        return SimpleNamespace(to_list=to_list)

    async def insert_one(self, row):
        self.rows.append(row)

    async def update_one(self, q, u):
        hit = self._hit(q)[:1]
        for r in hit:
            r.update(u["$set"])
        return SimpleNamespace(modified_count=len(hit))

    async def update_many(self, q, u):
        hit = self._hit(q)
        for r in hit:
            r.update(u["$set"])
        return SimpleNamespace(modified_count=len(hit))

    async def delete_many(self, q):
        self.rows = [r for r in self.rows if r not in self._hit(q)]


def base(**extra):
    cols = dict(users=[{"id": "A", "email": "marc@weedon.etradevalue", "etv_username": "marc", "dealer_slug": "weedon"},
                       {"id": "B", "email": "julie@weedon.etradevalue", "etv_username": "julie", "dealer_slug": "weedon"}],
                contacts=[], submissions=[], better_offers=[], tokens=[])
    cols.update(extra)
    return SimpleNamespace(**{k: Col(v) for k, v in cols.items()})


REQ = {"dealer": "weedon", "from": "marc", "to": "julie", "to_role": "conseiller", "to_name": "Julie", "deactivate": True}


def run(db, **change):
    return asyncio.run(t.transfer(db, {**REQ, **change}, "patron@x.ca"))


def test_tout_suit_et_rien_n_est_efface():
    db = base(contacts=[{"id": "1", "owner_id": "A", "name": "Client"},
                        {"id": "2", "owner_id": "A", "etv_eval_id": "e2", "etv_advisor": "marc", "followups": [1]},
                        {"id": "3", "owner_id": "A", "etv_eval_id": "e3", "etv_advisor": "paul"},
                        {"id": "4", "owner_id": "B", "etv_eval_id": "e4", "etv_advisor": "marc"},
                        {"id": "5", "owner_id": "A", "etv_eval_id": "e4", "etv_advisor": "marc", "desired_local": {"stock": "1"}},
                        {"id": "9", "owner_id": "Z"}],
              submissions=[{"id": "s", "owner_id": "A", "reminder_date": "d"}, {"id": "z", "owner_id": "Z"}],
              better_offers=[{"submission_id": "s", "owner_id": "A"}], tokens=[{"user_id": "A"}, {"user_id": "B"}])
    out = run(db)
    owner = {c["id"]: c["owner_id"] for c in db.contacts.rows}
    assert owner == {"1": "B", "2": "B", "3": "A", "4": "B", "5": "A", "9": "Z"}
    assert [c for c in db.contacts.rows if c["id"] == "4"][0]["desired_local"] == {"stock": "1"}
    assert db.submissions.rows[0]["owner_id"] == "B" and db.submissions.rows[0]["transferred_from"] == "A"
    assert db.submissions.rows[1]["owner_id"] == "Z" and db.better_offers.rows[0]["owner_id"] == "B"
    assert db.tokens.rows == [{"user_id": "B"}]
    assert (out["contacts"], out["soumissions"], out["deja_chez_lui"]) == (2, 1, 1)
    again = run(db)
    assert again["contacts"] == again["soumissions"] == 0


def test_celui_qui_recoit_n_est_jamais_venu():
    db = base(users=[{"id": "A", "email": "marc@weedon.etradevalue"}], submissions=[{"id": "s", "owner_id": "A"}])
    run(db)
    new = [u for u in db.users.rows if u["email"] == "julie@weedon.etradevalue"][0]
    assert new["password_hash"] == "" and new["is_admin"] is False
    assert db.submissions.rows[0]["owner_id"] == new["id"]


@pytest.mark.parametrize("linked", [
    {"is_admin": True, "dealer_slug": "weedon", "email": "x@y.ca"},
    {"dealer_slug": "weedon", "email": "patron@x.ca"},
    {"dealer_slug": "kia", "email": "x@y.ca"},
])
def test_compte_relie_protege(linked):
    db = base(users=[{"id": "P", "etv_link_key": "marc@weedon.etradevalue", **linked}],
              submissions=[{"id": "s", "owner_id": "P"}])
    assert run(db)["compte_relie_ignore"] is True
    assert db.submissions.rows[0]["owner_id"] == "P"


def test_compte_relie_de_la_concession_suit():
    db = base(submissions=[{"id": "s", "owner_id": "P"}])
    db.users.rows.append({"id": "P", "email": "m@y.ca", "dealer_slug": "weedon", "etv_link_key": "marc@weedon.etradevalue"})
    run(db, deactivate=False)
    assert db.submissions.rows[0]["owner_id"] == "B"


def test_recepteur_bloque_ne_deplace_rien():
    db = base(submissions=[{"id": "s", "owner_id": "A"}])
    db.users.rows[1]["is_blocked"] = True
    with pytest.raises(LinkError):
        run(db)
    assert db.submissions.rows[0]["owner_id"] == "A"


def signed(data, stamp="1000"):
    raw = json.dumps(data).encode()
    return raw, stamp, sign(SECRET.encode(), f"transfer:{stamp}:{hashlib.sha256(raw).hexdigest()}")


def test_signature(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", SECRET)
    raw, stamp, sig = signed(REQ)
    assert t.verify_transfer(raw, stamp, sig, now=1000) == REQ
    for bad in ((raw + b" ", stamp, sig, 1000), (raw, stamp, "é", 1000), (raw, stamp, sig, 2000), (raw, "x", sig, 1000)):
        with pytest.raises(LinkError):
            t.verify_transfer(*bad[:3], now=bad[3])
    for change in ({"to": "marc"}, {"to_role": "grossiste"}, {"dealer": "../x"}, {"from": "a@b"}):
        with pytest.raises(LinkError):
            t.verify_transfer(*signed({**REQ, **change}), now=1000)
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", "")
    with pytest.raises(LinkError):
        t.verify_transfer(raw, stamp, sig, now=1000)
