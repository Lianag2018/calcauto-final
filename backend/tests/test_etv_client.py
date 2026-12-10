"""Identité d'un client corrigée depuis eTradeValue : changer le nom, fusionner deux fiches. Base simulée."""
import hashlib
import json
import os
import sys
import time
from datetime import datetime
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services import etv_client as c  # noqa: E402
from services.etv_link import LinkError, sign  # noqa: E402
from tests.test_etv_crm import Col, run  # noqa: E402

SECRET = "s" * 40
NOW = datetime(2026, 12, 10, 15, 0)


def _db():
    users = [
        {"id": "u1", "dealer_slug": "kennebec", "etv_username": "marc", "email": "marc@x.ca"},
        {"id": "u2", "dealer_slug": "kennebec", "etv_username": "julie", "email": "julie@x.ca"},
        {"id": "u3", "dealer_slug": "weedon", "etv_username": "paul", "email": "paul@x.ca"},
    ]
    sub = lambda i, owner, name, phone, **k: {"id": i, "owner_id": owner, "client_name": name, "client_phone": phone,  # noqa: E731
                                              "vehicle": "2026 Fiat 500e", **k}
    subs = [sub("k1", "u1", "Karen Exemple", "418 555-0303"), sub("k2", "u1", "Karen Exemple", "(418) 555 0303", vehicle="2027 Ram 1500"),
            sub("k3", "u1", "K. Exemple", "4185550404"), sub("j1", "u2", "Karen Exemple", "4185550303"),
            sub("w1", "u3", "Karen Exemple", "4185550303"), sub("a1", "u1", "Autre Client", "4185559999")]
    contacts = [{"id": "c1", "owner_id": "u1", "name": "Karen Exemple", "phone": "418-555-0303", "etv_eval_id": "ev-1"}]
    return SimpleNamespace(users=Col(users), submissions=Col(subs), contacts=Col(contacts))


def req(**kw):
    base = {"dealer": "kennebec", "actor": "marc", "scope": "seller", "from_name": "Karen Exemple", "from_phone": "4185550303",
            "to_name": "Paul Conjoint", "to_phone": ""}
    base.update(kw)
    return base


def names(db):
    return {r["id"]: (r["client_name"], r["client_phone"]) for r in db.submissions.rows}


def test_changer_le_nom_touche_tous_ses_calculs_et_garde_l_ancien():
    db = _db()
    out = run(c.apply(db, req(), now=NOW))
    assert out == {"success": True, "submissions": 2, "contacts": 1}
    got = names(db)
    assert got["k1"] == ("Paul Conjoint", "418 555-0303") and got["k2"][0] == "Paul Conjoint"
    assert db.submissions.rows[1]["vehicle"] == "2027 Ram 1500"                      # les calculs restent, véhicules différents aussi
    assert db.submissions.rows[0]["client_previous"] == [{"name": "Karen Exemple", "phone": "418 555-0303", "at": NOW, "by": "marc"}]
    assert db.contacts.rows[0]["name"] == "Paul Conjoint" and db.contacts.rows[0]["etv_eval_id"] == "ev-1"
    assert got["k3"][0] == "K. Exemple" and got["a1"][0] == "Autre Client"           # autre téléphone : autre client
    assert got["j1"][0] == "Karen Exemple"                                           # conseiller : jamais les fiches d'un collègue
    assert got["w1"][0] == "Karen Exemple"                                           # jamais une autre concession


def test_fusionner_deux_fiches_la_deuxieme_prend_le_nom_et_le_telephone_de_la_premiere():
    db = _db()
    out = run(c.apply(db, req(from_name="K. Exemple", from_phone="4185550404", to_name="Karen Exemple", to_phone="4185550303"), now=NOW))
    assert out["submissions"] == 1 and names(db)["k3"] == ("Karen Exemple", "4185550303")
    assert db.submissions.rows[2]["client_previous"][0]["phone"] == "4185550404"


def test_le_directeur_corrige_toute_sa_concession_mais_jamais_une_autre():
    db = _db()
    out = run(c.apply(db, req(actor="boss", scope="manager"), now=NOW))
    assert out["submissions"] == 3 and names(db)["j1"][0] == "Paul Conjoint" and names(db)["w1"][0] == "Karen Exemple"


def test_refaire_la_meme_demande_ne_change_plus_rien():
    db = _db()
    run(c.apply(db, req(to_phone="4185550303"), now=NOW))
    again = run(c.apply(db, req(from_name="Paul Conjoint", to_name="Paul Conjoint", to_phone="4185550303"), now=NOW))
    assert again["submissions"] == 0 and len(db.submissions.rows[0]["client_previous"]) == 1   # déjà exact : pas de faux historique


def test_conseiller_inconnu_de_la_concession_refuse():
    with pytest.raises(LinkError) as err:
        run(c.apply(_db(), req(actor="paul"), now=NOW))
    assert err.value.status == 404


def _signed(body, monkeypatch, prefix="client"):
    monkeypatch.setattr(c, "link_secret", lambda: SECRET.encode())
    raw = json.dumps(body).encode()
    stamp = str(int(time.time()))
    return raw, stamp, sign(SECRET.encode(), f"{prefix}:{stamp}:{hashlib.sha256(raw).hexdigest()}")


def test_signature_et_forme(monkeypatch):
    raw, stamp, sig = _signed(req(), monkeypatch)
    assert c.verify_client(raw, stamp, sig)["to_name"] == "Paul Conjoint"
    with pytest.raises(LinkError) as err:
        c.verify_client(raw, stamp, "faux")
    assert err.value.status == 401
    raw, stamp, sig = _signed(req(), monkeypatch, prefix="crm")                       # une signature de relance ne sert pas ici
    with pytest.raises(LinkError):
        c.verify_client(raw, stamp, sig)
    for bad in (req(to_name=""), req(from_name="", from_phone=""), req(scope="tous"), req(dealer="Pas Bon"),
                req(to_name="Karen Exemple", to_phone="")):
        raw, stamp, sig = _signed(bad, monkeypatch)
        with pytest.raises(LinkError) as err:
            c.verify_client(raw, stamp, sig)
        assert err.value.status == 400


def test_deuxieme_nom_inscrit_sans_changer_le_nom_puis_efface():
    db = _db()
    same = req(to_name="Karen Exemple", to_phone="4185550303", second_name="Jean Proprio")
    out = run(c.apply(db, same, now=NOW))
    assert out == {"success": True, "submissions": 2, "contacts": 1}
    k1 = next(r for r in db.submissions.rows if r["id"] == "k1")
    assert k1["client_second_name"] == "Jean Proprio" and k1["client_name"] == "Karen Exemple"
    assert k1["client_phone"] == "418 555-0303" or k1["client_phone"] == "4185550303"
    assert db.contacts.rows[0]["second_name"] == "Jean Proprio"
    assert "client_second_name" not in next(r for r in db.submissions.rows if r["id"] == "j1")   # collègue : rien
    assert run(c.apply(db, same, now=NOW))["contacts"] == 0                                        # déjà fait
    run(c.apply(db, {**same, "second_name": ""}, now=NOW))
    assert db.contacts.rows[0]["second_name"] == ""


def test_deuxieme_nom_accepte_meme_si_le_nom_ne_change_pas(monkeypatch):
    same = req(to_name="Karen Exemple", to_phone="4185550303")
    with pytest.raises(LinkError):
        c.verify_client(*_signed(same, monkeypatch))
    assert c.verify_client(*_signed({**same, "second_name": "  Jean   Proprio "}, monkeypatch))["second_name"] == "Jean Proprio"
