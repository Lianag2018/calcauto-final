"""Onglet « Relances » d'eTradeValue : « Fait » / « Plus tard » signés. Base simulée en mémoire."""
import asyncio
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services import etv_crm as c  # noqa: E402
from services.etv_link import LinkError, sign  # noqa: E402

SECRET = "s" * 40
NOW = datetime(2026, 12, 4, 15, 0)


class Col:
    def __init__(self, rows=()):
        self.rows = [dict(r) for r in rows]

    def _ok(self, r, q):
        return all((r.get(k) in v["$in"]) if isinstance(v, dict) else r.get(k) == v for k, v in q.items())

    def find(self, q):
        rows = [dict(r) for r in self.rows if self._ok(r, q)]

        async def to_list(_n):
            return rows
        return SimpleNamespace(to_list=to_list)

    async def find_one(self, q):
        for r in self.rows:
            if self._ok(r, q):
                return dict(r)
        return None

    async def update_one(self, q, upd):
        for r in self.rows:
            if self._ok(r, q):
                r.update(upd["$set"])
                return SimpleNamespace(matched_count=1)
        return SimpleNamespace(matched_count=0)

    async def update_many(self, q, upd):
        n = 0
        for r in self.rows:
            if self._ok(r, q):
                r.update(upd["$set"])
                n += 1
        return SimpleNamespace(matched_count=n)


def _db():
    users = [
        {"id": "u1", "dealer_slug": "kennebec", "etv_username": "marc", "email": "marc@x.ca"},
        {"id": "u2", "dealer_slug": "kennebec", "etv_username": "julie", "email": "julie@x.ca"},
        {"id": "u3", "dealer_slug": "weedon", "etv_username": "paul", "email": "paul@x.ca"},
    ]
    subs = [
        {"id": "s1", "owner_id": "u1", "submission_date": datetime(2026, 12, 1), "followup_step": 0,
         "reminder_date": datetime(2026, 12, 3), "reminder_done": False, "notes": "Veut un Ram"},
        {"id": "s3", "owner_id": "u3", "submission_date": datetime(2026, 12, 1), "followup_step": 0,
         "reminder_date": datetime(2026, 12, 3), "reminder_done": False},
    ]
    contacts = [{"id": "c1", "owner_id": "u2", "source": "etradevalue", "etv_eval_id": "ev-1",
                 "dealer_slug": "kennebec",
                 "followups": [{"day": 2, "due": datetime(2026, 12, 3), "done": False},
                               {"day": 7, "due": datetime(2026, 12, 8), "done": False}]},
                # Copie du même dossier chez le directeur (u1), et un dossier d'une autre concession.
                {"id": "c2", "owner_id": "u1", "source": "etradevalue", "etv_eval_id": "ev-1",
                 "dealer_slug": "kennebec"},
                {"id": "c3", "owner_id": "u3", "source": "etradevalue", "etv_eval_id": "ev-1",
                 "dealer_slug": "weedon"}]
    return SimpleNamespace(users=Col(users), submissions=Col(subs), contacts=Col(contacts))


def req(**kw):
    base = {"dealer": "kennebec", "actor": "marc", "scope": "seller", "kind": "submission", "id": "s1",
            "action": "done", "until": "", "note": "", "day": None}
    base.update(kw)
    return base


def run(coro):
    return asyncio.run(coro)


def test_fait_suit_la_regle_2_7_30():
    db = _db()
    out = run(c.act(db, req(note="Rappelé, rendez-vous samedi"), now=NOW))
    s1 = db.submissions.rows[0]
    assert s1["followup_step"] == 1 and s1["reminder_done"] is False and s1["status"] == "contacted"
    assert s1["reminder_date"] == datetime(2026, 12, 8)  # 7 jours après l'envoi
    assert out["next"].startswith("2026-12-08")
    assert s1["notes"].startswith("Veut un Ram\n[2026-12-04 15:00 UTC · marc] Rappelé")


def test_double_clic_ne_saute_pas_une_etape():
    db = _db()
    run(c.act(db, req(), now=NOW))
    run(c.act(db, req(), now=NOW + timedelta(seconds=3)))
    assert db.submissions.rows[0]["followup_step"] == 1


def test_plus_tard_deplace_la_date():
    db = _db()
    out = run(c.act(db, req(action="snooze", until="2026-12-05T13:00:00Z"), now=NOW))
    assert db.submissions.rows[0]["reminder_date"] == datetime(2026, 12, 5, 13, 0)
    assert db.submissions.rows[0]["reminder_done"] is False and out["next"].startswith("2026-12-05")


@pytest.mark.parametrize("until", ["2026-12-01T00:00:00Z", "2028-01-01T00:00:00Z", "pas une date"])
def test_plus_tard_refuse_date_passee_ou_lointaine(until):
    with pytest.raises(LinkError):
        run(c.act(_db(), req(action="snooze", until=until), now=NOW))


def test_conseiller_ne_touche_pas_celles_des_autres():
    with pytest.raises(LinkError) as err:
        run(c.act(_db(), req(actor="julie"), now=NOW))
    assert err.value.status == 404


def test_directeur_touche_toute_sa_concession_seulement():
    db = _db()
    run(c.act(db, req(actor="directeur", scope="manager"), now=NOW))
    assert db.submissions.rows[0]["followup_step"] == 1
    with pytest.raises(LinkError):
        run(c.act(db, req(actor="directeur", scope="manager", id="s3"), now=NOW))  # Weedon
    with pytest.raises(LinkError):
        run(c.act(db, req(dealer="weedon", actor="paul", id="s1"), now=NOW))


def test_relance_evaluation_fait_et_plus_tard():
    db = _db()
    run(c.act(db, req(actor="julie", kind="followup", id="c1", day=2), now=NOW))
    steps = db.contacts.rows[0]["followups"]
    assert steps[0]["done"] is True and steps[1]["done"] is False
    run(c.act(db, req(actor="julie", kind="followup", id="c1", day=7, action="snooze",
                      until="2026-12-10T12:00:00+00:00"), now=NOW))
    assert db.contacts.rows[0]["followups"][1]["due"] == datetime(2026, 12, 10, 12, 0)
    with pytest.raises(LinkError):
        run(c.act(db, req(actor="julie", kind="followup", id="c1", day=30), now=NOW))


def test_note_sur_une_reprise_sans_toucher_la_relance():
    """16 déc. 2026 : la note va à la fiche du client et à ses copies de la concession seulement."""
    db = _db()
    out = run(c.act(db, req(actor="julie", kind="followup", id="c1", day=2, action="note",
                            note="Veut attendre le printemps"), now=NOW))
    c1, c2, c3 = db.contacts.rows
    assert c1["notes"] == "[2026-12-04 15:00 UTC · julie] Veut attendre le printemps"
    assert c2["notes"] == c1["notes"] and "notes" not in c3
    assert c1["followups"][0]["done"] is False and out["next"] is None and out["notes"] == c1["notes"]


def test_fait_avec_note_sur_une_reprise():
    db = _db()
    run(c.act(db, req(actor="julie", kind="followup", id="c1", day=2, note="Rappelé, pas répondu"), now=NOW))
    c1 = db.contacts.rows[0]
    assert c1["followups"][0]["done"] is True and c1["notes"].endswith("Rappelé, pas répondu")


def test_note_sur_un_calcul_garde_la_relance():
    db = _db()
    run(c.act(db, req(action="note", note="Conjointe doit voir le camion"), now=NOW))
    s1 = db.submissions.rows[0]
    assert s1["notes"].endswith("· marc] Conjointe doit voir le camion")
    assert s1["followup_step"] == 0 and s1["reminder_date"] == datetime(2026, 12, 3)


def test_note_reste_dans_les_droits():
    with pytest.raises(LinkError):  # pas sa relance
        run(c.act(_db(), req(actor="marc", kind="followup", id="c1", day=2, action="note", note="x"), now=NOW))


def test_notes_gardent_les_4000_derniers_caracteres():
    long = c.with_note("a" * 5000, "fin", "marc", NOW)
    assert len(long) == 4000 and long.endswith("fin")


def _signed(body, stamp, secret=SECRET):
    raw = json.dumps(body).encode()
    return raw, sign(secret.encode(), f"crm:{stamp}:{hashlib.sha256(raw).hexdigest()}")


def test_signature(monkeypatch):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", SECRET)
    stamp = int(time.time())
    body = {"dealer": "kennebec", "actor": "marc", "scope": "seller", "kind": "followup", "id": "c1",
            "action": "done", "day": 2}
    raw, sig = _signed(body, stamp)
    assert c.verify_action(raw, str(stamp), sig)["day"] == 2
    with pytest.raises(LinkError):
        c.verify_action(raw, str(stamp), _signed(body, stamp, "x" * 40)[1])
    with pytest.raises(LinkError):
        c.verify_action(raw, str(stamp - 1000), sig)
    raw, sig = _signed({**body, "action": "note", "note": "Rappeler samedi"}, stamp)
    assert c.verify_action(raw, str(stamp), sig)["action"] == "note"
    for bad in ({**body, "scope": "dieu"}, {**body, "kind": "autre"}, {**body, "day": None}, {**body, "dealer": "../x"},
                {**body, "action": "note", "note": "  "}):
        raw, sig = _signed(bad, stamp)
        with pytest.raises(LinkError):
            c.verify_action(raw, str(stamp), sig)
