"""Note au dossier d'un client venu d'une reprise, à tout moment (16 déc. 2026).

Demandé par Daniel : chaque personne passée par une reprise est visible au CRM, et on peut y
mettre une note tout de suite ; seules les alertes (2, 7, 15 jours) sont programmées.
"""
import asyncio
import os
import sys
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from routers import etv  # noqa: E402


class Col:
    def __init__(self, rows):
        self.rows = [dict(r) for r in rows]

    def _ok(self, r, q):
        return all(r.get(k) == v for k, v in q.items())

    async def find_one(self, q):
        return next((dict(r) for r in self.rows if self._ok(r, q)), None)

    async def update_many(self, q, upd):
        for r in self.rows:
            if self._ok(r, q):
                r.update(upd["$set"])

USER = {"id": "u2", "etv_username": "julie", "dealer_slug": "kennebec"}


def _db():
    return SimpleNamespace(contacts=Col([
        {"id": "c1", "owner_id": "u2", "etv_eval_id": "ev-1", "dealer_slug": "kennebec", "followups": []},
        {"id": "c2", "owner_id": "u1", "etv_eval_id": "ev-1", "dealer_slug": "kennebec"},
        {"id": "c3", "owner_id": "u3", "etv_eval_id": "ev-1", "dealer_slug": "weedon"},
    ]))


@pytest.fixture
def db(monkeypatch):
    fake = _db()
    monkeypatch.setattr(etv, "db", fake)

    async def current(_auth):
        return USER
    monkeypatch.setattr(etv, "get_current_user", current)
    return fake


def run(coro):
    return asyncio.run(coro)


def test_note_va_au_dossier_et_a_ses_copies_de_la_concession(db):
    out = run(etv.add_dossier_note("ev-1", etv.DossierNote(note="  Veut un Hornet rouge  "), "Bearer x"))
    c1, c2, c3 = db.contacts.rows
    assert out["success"] and c1["notes"].endswith("· julie] Veut un Hornet rouge")
    assert c2["notes"] == c1["notes"] and "notes" not in c3


def test_note_vide_ou_dossier_d_un_autre_refuse(db):
    with pytest.raises(HTTPException) as err:
        run(etv.add_dossier_note("ev-1", etv.DossierNote(note="   "), "Bearer x"))
    assert err.value.status_code == 400
    with pytest.raises(HTTPException) as err:
        run(etv.add_dossier_note("ev-9", etv.DossierNote(note="x"), "Bearer x"))
    assert err.value.status_code == 404
