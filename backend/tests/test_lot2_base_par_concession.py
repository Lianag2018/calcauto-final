"""Lot 2 (7 déc. 2026) : chaque fiche de CalcAuto porte sa concession. Base simulée, aucun réseau."""
import asyncio
import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _name in ("pytesseract", "pdfplumber", "pypdf", "cv2", "numpy", "PIL", "PIL.Image", "openpyxl", "fitz", "pdf2image", "pypdfium2"):  # absents de certains postes ; présents en CI
    try:
        __import__(_name)
    except ImportError:
        sys.modules[_name] = MagicMock()

from services import dealer_stamp as ds  # noqa: E402
from services import dealer_fees as df  # noqa: E402
from services import etv_team  # noqa: E402
from services.etv_link import SHARED_INVENTORY_DEALER  # noqa: E402
from scripts import backfill_dealer_slug as backfill  # noqa: E402

OWNER = "proprio@calcauto.ca"


def _match(row, query):
    for key, want in query.items():
        got = row.get(key)
        if isinstance(want, dict) and "$in" in want:
            if got not in want["$in"]:
                return False
        elif got != want:
            return False
    return True


class Col:
    def __init__(self, rows=()):
        self.rows = [dict(r) for r in rows]

    def find(self, query=None, _proj=None):
        rows = [dict(r) for r in self.rows if _match(r, query or {})]

        class Cursor:
            def sort(self, *_a):
                return self

            async def to_list(self, _n):
                return rows

            def __aiter__(self):
                async def gen():
                    for r in rows:
                        yield r
                return gen()
        return Cursor()

    async def find_one(self, query, *_a, **_k):
        return next((dict(r) for r in self.rows if _match(r, query)), None)

    async def count_documents(self, query):
        return len([r for r in self.rows if _match(r, query)])

    async def insert_one(self, row):
        self.rows.append(dict(row))

    async def delete_many(self, query):
        self.rows = [r for r in self.rows if not _match(r, query)]

    async def update_many(self, query, change):
        hit = [r for r in self.rows if _match(r, query)]
        for r in hit:
            r.update(change["$set"])
        return SimpleNamespace(modified_count=len(hit))

    async def update_one(self, query, change, upsert=False):
        for r in self.rows:
            if _match(r, query):
                for key, value in change["$set"].items():
                    if "." in key:
                        top, sub = key.split(".", 1)
                        r.setdefault(top, {})[sub] = value
                    else:
                        r[key] = value
                return SimpleNamespace(matched_count=1)
        if upsert:
            row = {}
            for key, value in change["$set"].items():
                if "." in key:
                    top, sub = key.split(".", 1)
                    row.setdefault(top, {})[sub] = value
                else:
                    row[key] = value
            self.rows.append(row)
        return SimpleNamespace(matched_count=0)


def run(coro):
    return asyncio.run(coro)


# ---------- l'étiquette ----------

def test_l_etiquette_suit_la_concession_du_compte(monkeypatch):
    monkeypatch.delenv("CALCAUTO_ADMIN_DEALERS", raising=False)
    assert ds.stamp({"id": "c"}, {"id": "u", "dealer_slug": " Weedon "}) == {"id": "c", "dealer_slug": "weedon"}
    # Un compte sans concession n'étiquette rien ; le propriétaire compte pour la sienne.
    assert ds.stamp({"id": "c"}, {"id": "u"}) == {"id": "c"}
    assert ds.stamp({"id": "c"}, {"id": "u", "email": OWNER}, OWNER)["dealer_slug"] == ds.owner_dealer()
    monkeypatch.setenv("CALCAUTO_ADMIN_DEALERS", "thetford,kennebec")
    assert ds.dealer_of({"email": OWNER.upper()}, OWNER) == "thetford"


def test_une_fiche_d_une_autre_concession_ne_suit_pas_son_vendeur():
    assert ds.in_dealer({"dealer_slug": "weedon"}, "weedon")
    assert ds.in_dealer({}, "weedon") and ds.in_dealer({"dealer_slug": ""}, "weedon")  # ancienne fiche
    assert not ds.in_dealer({"dealer_slug": "kennebec"}, "weedon")


def test_vue_d_equipe_ecarte_la_fiche_etiquetee_ailleurs():
    users = [{"id": "u1", "dealer_slug": "weedon", "etv_username": "paul"}]
    subs = [{"id": "s1", "owner_id": "u1", "dealer_slug": "weedon", "submission_date": "2026-12-02"},
            {"id": "s2", "owner_id": "u1", "submission_date": "2026-12-01"},
            {"id": "s3", "owner_id": "u1", "dealer_slug": "kennebec", "submission_date": "2026-12-03"}]
    contacts = [{"id": "c1", "owner_id": "u1", "dealer_slug": "kennebec", "created_at": "2026-12-01"},
                {"id": "c2", "owner_id": "u1", "dealer_slug": "weedon", "created_at": "2026-12-01"}]
    db = SimpleNamespace(users=Col(users), submissions=Col(subs), contacts=Col(contacts))
    out = run(etv_team.team_crm(db, "weedon"))
    assert [s["id"] for s in out["submissions"]] == ["s1", "s2"]
    assert [c["id"] for c in out["contacts"]] == ["c2"]


# ---------- options de véhicule ----------

def test_options_rangees_par_concession():
    assert ds.options_scope({"id": "u", "dealer_slug": "Weedon"}) == "weedon"
    assert ds.options_scope({"id": "u"}) == SHARED_INVENTORY_DEALER          # ancien compte, démo
    assert ds.options_scope({"id": "n", "self_registered": True}) == "user:n"  # inscription libre
    assert ds.options_filter({"id": "u", "dealer_slug": "weedon"}, "A100") == {"stock_no": "A100", "dealer_slug": "weedon"}
    shared = ds.options_filter({"id": "k", "dealer_slug": SHARED_INVENTORY_DEALER}, ["A100", "A200"])
    assert shared == {"stock_no": {"$in": ["A100", "A200"]}, "dealer_slug": {"$in": [SHARED_INVENTORY_DEALER, None, ""]}}


def test_meme_numero_de_stock_dans_deux_concessions(monkeypatch):
    from routers import inventory

    options = Col([{"stock_no": "A100", "product_code": "ANCIEN", "order": 0},  # d'avant l'étiquette
                   {"stock_no": "A100", "product_code": "WEEDON", "order": 0, "dealer_slug": "weedon"}])
    monkeypatch.setattr(inventory, "db", SimpleNamespace(vehicle_options=options))
    weedon = {"id": "w", "dealer_slug": "weedon"}
    commun = {"id": "k", "dealer_slug": SHARED_INVENTORY_DEALER}

    def codes(user):
        found = run(inventory._options_by_stock(["A100"], user)).get("A100", [])
        return [o["product_code"] for o in found]

    assert codes(weedon) == ["WEEDON"] and codes(commun) == ["ANCIEN"]
    # Une concession qui réenregistre ses options n'efface pas celles de l'autre.
    run(inventory._save_options("A100", [{"product_code": "NOUVEAU"}], weedon))
    assert codes(weedon) == ["NOUVEAU"] and codes(commun) == ["ANCIEN"]
    run(inventory._save_options("A100", [{"code": "KEN"}], commun))
    assert codes(commun) == ["KEN"] and codes(weedon) == ["NOUVEAU"]
    assert {o.get("dealer_slug") for o in options.rows} == {"weedon", SHARED_INVENTORY_DEALER}


# ---------- onglet Admin ----------

def _admin_db():
    users = [{"id": "a", "dealer_slug": "kennebec", "is_admin": True, "email": "a@k.ca"},
             {"id": "k1", "dealer_slug": "kennebec", "email": "k1@k.ca", "name": "K1"},
             {"id": "w1", "dealer_slug": "weedon", "email": "w1@w.ca", "name": "W1", "is_blocked": True},
             {"id": "o", "email": OWNER, "is_admin": True}]
    return SimpleNamespace(users=Col(users), tokens=Col(),
                           contacts=Col([{"owner_id": "k1"}, {"owner_id": "w1"}, {"owner_id": "w1"}]),
                           submissions=Col([{"owner_id": "k1"}, {"owner_id": "w1"}]),
                           dealer_settings=Col())


@pytest.fixture
def admin(monkeypatch):
    from routers import admin as module

    db = _admin_db()
    monkeypatch.setattr(module, "db", db)
    monkeypatch.setattr(module, "ADMIN_EMAIL", OWNER)

    def as_user(user_id):
        async def fake(_authorization=None):
            return next(u for u in db.users.rows if u["id"] == user_id)
        monkeypatch.setattr(module, "require_admin", fake)
        monkeypatch.setattr(module, "get_current_user", fake)
    return SimpleNamespace(module=module, db=db, as_user=as_user)


def test_admin_de_concession_ne_voit_que_ses_comptes(admin):
    admin.as_user("a")
    assert {u["id"] for u in run(admin.module.get_all_users("t"))} == {"a", "k1"}
    stats = run(admin.module.get_admin_stats("t"))
    assert (stats["total_users"], stats["total_contacts"], stats["total_submissions"]) == (2, 1, 1)
    for action in (admin.module.block_user, admin.module.unblock_user):
        with pytest.raises(admin.module.HTTPException) as err:
            run(action("w1", "t"))
        assert err.value.status_code == 404
    assert next(u for u in admin.db.users.rows if u["id"] == "w1")["is_blocked"] is True


def test_le_proprietaire_voit_toutes_les_concessions(admin):
    admin.as_user("o")
    assert {u["id"] for u in run(admin.module.get_all_users("t"))} == {"a", "k1", "w1", "o"}
    stats = run(admin.module.get_admin_stats("t"))
    assert (stats["total_users"], stats["blocked_users"], stats["total_contacts"]) == (4, 1, 3)
    run(admin.module.unblock_user("w1", "t"))
    assert next(u for u in admin.db.users.rows if u["id"] == "w1")["is_blocked"] is False


# ---------- frais par concession ----------

def test_frais_habituels_sans_reglage_puis_ceux_de_la_concession(admin):
    admin.as_user("k1")
    assert run(admin.module.get_dealer_fees("t")) == {"dealer": "kennebec", "fees": df.DEFAULT_FEES}
    admin.as_user("o")
    saved = run(admin.module.set_dealer_fees("Weedon", {"fees": {"dossier_neuf": 399, "rdprm": 0}}, "t"))
    assert saved["fees"] == {"dossier_neuf": 399.0, "dossier_usage": 159.95, "rdprm": 0.0}
    admin.as_user("w1")
    assert run(admin.module.get_dealer_fees("t"))["fees"]["dossier_neuf"] == 399.0
    admin.as_user("k1")  # l'autre concession garde les siens
    assert run(admin.module.get_dealer_fees("t"))["fees"] == df.DEFAULT_FEES


def test_un_admin_ne_regle_que_sa_concession(admin):
    admin.as_user("a")
    with pytest.raises(admin.module.HTTPException) as err:
        run(admin.module.set_dealer_fees("weedon", {"fees": {"rdprm": 50}}, "t"))
    assert err.value.status_code == 403
    assert run(admin.module.set_dealer_fees("kennebec", {"fees": {"rdprm": 50}}, "t"))["fees"]["rdprm"] == 50.0
    for bad in ({"fees": {"rdprm": -1}}, {"fees": {"rdprm": "100"}}, {"fees": {"rdprm": True}}, {"fees": {}}, {}):
        with pytest.raises(admin.module.HTTPException) as err:
            run(admin.module.set_dealer_fees("kennebec", bad, "t"))
        assert err.value.status_code == 400
    with pytest.raises(admin.module.HTTPException) as err:
        run(admin.module.set_dealer_fees("../x", {"fees": {"rdprm": 1}}, "t"))
    assert err.value.status_code == 400


def test_reglage_abime_retombe_sur_les_frais_habituels():
    assert df.fees_for({"fees": {"dossier_neuf": "x", "rdprm": 99999, "dossier_usage": 120}}) == {
        "dossier_neuf": 259.95, "dossier_usage": 120.0, "rdprm": 100.0}
    assert df.fees_for(None) == df.DEFAULT_FEES


# ---------- rattrapage ----------

def _old_db():
    users = [{"id": "k1", "dealer_slug": "kennebec"}, {"id": "w1", "dealer_slug": "weedon"},
             {"id": "libre"}, {"id": "o", "email": OWNER}]
    rows = [{"id": "1", "owner_id": "k1"}, {"id": "2", "owner_id": "w1", "dealer_slug": ""},
            {"id": "3", "owner_id": "w1", "dealer_slug": "kennebec"},  # déjà étiquetée : jamais touchée
            {"id": "4", "owner_id": "libre"}, {"id": "5", "owner_id": "o"}]
    return SimpleNamespace(users=Col(users), contacts=Col(rows), submissions=Col(rows[:1]),
                           better_offers=Col(), inventory=Col(),
                           vehicle_options=Col([{"stock_no": "A"}, {"stock_no": "B", "dealer_slug": "weedon"}]))


def test_rattrapage_compte_sans_ecrire_puis_ecrit(monkeypatch):
    monkeypatch.delenv("CALCAUTO_ADMIN_DEALERS", raising=False)
    db = _old_db()
    todo = run(backfill.run(db, OWNER))
    assert todo["kennebec.contacts"] == 2 and todo["weedon.contacts"] == 1 and todo["options"] == 1
    assert all("dealer_slug" not in r or r["id"] in ("2", "3") for r in db.contacts.rows)  # rien d'écrit

    done = run(backfill.run(db, OWNER, apply=True))
    assert done == todo
    tags = {r["id"]: r.get("dealer_slug") for r in db.contacts.rows}
    assert tags == {"1": "kennebec", "2": "weedon", "3": "kennebec", "4": None, "5": "kennebec"}
    assert [o.get("dealer_slug") for o in db.vehicle_options.rows] == [SHARED_INVENTORY_DEALER, "weedon"]
    again = run(backfill.run(db, OWNER, apply=True))
    assert not any(again.values())  # relancer ne change rien
