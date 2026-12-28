"""Liste DealerConnect : véhicules en stock, en route et en construction.

Le site de la concession ne montre un véhicule qu'une fois mis en vente. Un camion
arrivé mais pas encore affiché, ou encore en usine, n'avait donc aucune fiche.
"""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from routers import inventory  # noqa: E402
from services import dealerconnect_inventory as dc  # noqa: E402
from services.shared_inventory import SHARED_OWNER, is_dealerconnect_code  # noqa: E402
from vin_utils import calculate_check_digit, validate_vin_checksum  # noqa: E402


def vin(serial: int) -> str:
    """NIV fictif au chiffre de contrôle valide."""
    raw = f"1C6SRFLT0VN{serial:06d}"
    return raw[:8] + calculate_check_digit(raw) + raw[9:]


def entry(serial: int, **over):
    base = {"vin": vin(serial), "year": 2027, "model_code": "DT6X98", "status": "KZX",
            "description": "RAM 1500 REBEL CREW CAB 4X4", "package": "25W", "paint": "PR6", "interior": "X9",
            "paint_name": "ROUGE FONDU", "interior_name": "NOIR"}
    return {**base, **over}


def plan(entries):
    return dc.plan_list(entries, validate_vin_checksum, is_dealerconnect_code)


REFERENCE = {"DT6X98": {"brand": "Ram", "model": "1500", "trim": "Rebel", "cab": "Crew Cab"}}


# ---------- étapes ----------

@pytest.mark.parametrize("code,expected", [
    ("KZX", dc.EN_STOCK), ("kzx ", dc.EN_STOCK),
    ("KZT", dc.EN_ROUTE), ("KZ", dc.EN_ROUTE), ("KZLD", dc.EN_ROUTE), ("JB", dc.EN_ROUTE),
    ("D", dc.EN_CONSTRUCTION), ("E", dc.EN_CONSTRUCTION), ("G", dc.EN_CONSTRUCTION),
    ("BA", dc.COMMANDE), ("C", dc.COMMANDE),
    ("ZA", dc.INCONNU), ("", dc.INCONNU), (None, dc.INCONNU),
])
def test_etape_selon_le_statut(code, expected):
    assert dc.stage(code) == expected


# ---------- validation de la liste ----------

def test_une_entree_valide_est_retenue_avec_son_etape():
    result = plan([entry(1)])
    assert result["refused"] == []
    vehicle = result["vehicles"][0]
    assert vehicle["stage"] == dc.EN_STOCK
    assert dc.color_code(vehicle) == "PR6 X9"
    assert vehicle["paint_name"] == "ROUGE FONDU"


@pytest.mark.parametrize("over,reason", [
    ({"vin": "1C6SRFLT0VN000001"[:-1] + "9"}, "NIV invalide"),
    ({"vin": "ABC"}, "NIV invalide"),
    ({"model_code": "REBEL"}, "code"),
    ({"year": None}, "année"),
    ({"status": "K-1"}, "statut"),
    ({"paint": "ROUGE"}, "peinture"),
    ({"interior": "X"}, "intérieur"),
])
def test_une_entree_douteuse_est_refusee_avec_sa_raison(over, reason):
    result = plan([entry(1, **over)])
    assert result["vehicles"] == []
    assert reason in result["refused"][0]["reason"]


def test_un_niv_repete_est_refuse():
    result = plan([entry(1), entry(1)])
    assert len(result["vehicles"]) == 1
    assert result["refused"][0]["reason"] == "NIV répété"


def test_les_textes_libres_sont_nettoyes():
    vehicle = plan([entry(1, paint_name='<b>ROUGE</b>  "FONDU"\n', description="x" * 500)])["vehicles"][0]
    assert vehicle["paint_name"] == "bROUGE/b FONDU"
    assert len(vehicle["description"]) == 120


# ---------- fiches ----------

def test_un_vehicule_jamais_vu_a_l_inventaire_obtient_une_fiche():
    rows = plan([entry(1), entry(2, status="D", paint="PW7")])["vehicles"]
    cards = dc.cards(rows, [], SHARED_OWNER, REFERENCE)
    assert [c["dc_stage"] for c in cards] == [dc.EN_STOCK, dc.EN_CONSTRUCTION]
    card = cards[0]
    assert card["stock_no"] == f"DC-{vin(1)[-8:]}" and card["stock_pending"] is True
    assert (card["brand"], card["model"], card["trim"]) == ("Ram", "1500", "Rebel")
    assert card["type"] == "neuf" and card["status"] == "disponible"
    assert card["color"] == "PR6 X9" and card["model_code"] == "DT6X98"


def test_un_vehicule_deja_passe_a_l_inventaire_n_a_pas_de_seconde_fiche():
    rows = plan([entry(1), entry(2)])["vehicles"]
    cards = dc.cards(rows, [vin(1).lower()], SHARED_OWNER, REFERENCE)
    assert [c["vin"] for c in cards] == [vin(2)]


def test_la_fiche_du_site_recoit_l_etape_et_le_nom_de_la_couleur():
    rows = {r["vin"]: r for r in plan([entry(1)])["vehicles"]}
    site = [{"stock_no": "47043", "vin": vin(1), "color": "PAU X9", "model_code": "DT6X98"},
            {"stock_no": "47050", "vin": vin(9), "color": ""}]
    dc.attach(site, rows)
    assert site[0]["dc_stage"] == dc.EN_STOCK and site[0]["paint_name"] == "ROUGE FONDU"
    assert site[0]["color"] == "PAU X9"  # une couleur déjà sur la fiche n'est pas écrasée
    assert "dc_stage" not in site[1]


def test_la_fiche_sans_couleur_ni_code_les_recoit():
    rows = {r["vin"]: r for r in plan([entry(1)])["vehicles"]}
    site = [{"stock_no": "47043", "vin": vin(1), "color": "", "model_code": ""}]
    dc.attach(site, rows)
    assert site[0]["color"] == "PR6 X9" and site[0]["model_code"] == "DT6X98"


# ---------- routes ----------

class _Cursor:
    def __init__(self, docs):
        self.docs = docs

    async def to_list(self, _limit):
        return list(self.docs)

    def __aiter__(self):
        async def walk():
            for doc in self.docs:
                yield doc
        return walk()


class _Collection:
    def __init__(self, docs=None):
        self.docs = list(docs or [])
        self.deleted = 0

    def find(self, *_args, **_kwargs):
        return _Cursor(self.docs)

    async def count_documents(self, _query):
        return len(self.docs)

    async def delete_many(self, _query):
        self.deleted += 1
        self.docs = []

    async def insert_many(self, documents):
        self.docs.extend(documents)

    async def update_one(self, query, update, upsert=False):
        self.docs = [d for d in self.docs if d.get("vin") != query.get("vin")]
        self.docs.append(dict(update["$set"]))


class _Db:
    def __init__(self, dealerconnect=None, site=None, numbers=None):
        self.dealerconnect_vehicles = _Collection(dealerconnect)
        self.inventory = _Collection(site)
        self.stock_numbers = _Collection(numbers)


@pytest.fixture
def base(monkeypatch):
    db = _Db()
    monkeypatch.setattr(inventory, "db", db)

    async def allowed(*_args):
        return None

    import routers.sci as sci
    monkeypatch.setattr(sci, "_require_veille", allowed)
    return db


def send(entries, dry_run=False):
    return asyncio.run(inventory.replace_dealerconnect_list(
        payload={"vehicles": entries}, dry_run=dry_run, authorization=None, x_admin_password="", x_veille_key="k"))


def test_la_liste_complete_remplace_la_precedente(base):
    base.dealerconnect_vehicles.docs = [{"vin": "ANCIEN", "owner_id": SHARED_OWNER}]
    result = send([entry(i, status="KZX" if i % 2 else "D") for i in range(1, 31)])
    assert result["ok"] and result["written"] and result["vehicles"] == 30 and result["previous_vehicles"] == 1
    assert result["stages"] == {dc.EN_STOCK: 15, dc.EN_CONSTRUCTION: 15}
    assert len(base.dealerconnect_vehicles.docs) == 30
    assert all(d["owner_id"] == SHARED_OWNER for d in base.dealerconnect_vehicles.docs)


def test_l_essai_a_blanc_n_ecrit_rien(base):
    result = send([entry(i) for i in range(1, 31)], dry_run=True)
    assert result["ok"] and not result["written"]
    assert base.dealerconnect_vehicles.docs == [] and base.dealerconnect_vehicles.deleted == 0


def test_une_seule_entree_douteuse_fait_refuser_toute_la_liste(base):
    base.dealerconnect_vehicles.docs = [{"vin": "ANCIEN"}]
    result = send([entry(i) for i in range(1, 31)] + [entry(99, model_code="???")])
    assert not result["ok"] and not result["written"] and result["reason"] == "entrées refusées"
    assert base.dealerconnect_vehicles.docs == [{"vin": "ANCIEN"}]


def test_une_liste_trop_courte_ne_remplace_rien(base):
    base.dealerconnect_vehicles.docs = [{"vin": "ANCIEN"}]
    result = send([entry(i) for i in range(1, 6)])
    assert not result["ok"] and "lecture douteuse" in result["reason"]
    assert base.dealerconnect_vehicles.docs == [{"vin": "ANCIEN"}]


def test_sans_cle_la_liste_est_refusee(monkeypatch):
    monkeypatch.setattr(inventory, "db", _Db())
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as refused:
        asyncio.run(inventory.replace_dealerconnect_list(
            payload={"vehicles": [entry(1)]}, dry_run=True, authorization=None, x_admin_password="", x_veille_key=""))
    assert refused.value.status_code in (401, 403)


def _add(monkeypatch, user_sees, site, **filters):
    rows = plan([entry(1), entry(2, status="D")])["vehicles"]
    db = _Db(dealerconnect=[{**r, "owner_id": SHARED_OWNER} for r in rows], site=[{"vin": v} for v in site])
    monkeypatch.setattr(inventory, "db", db)
    monkeypatch.setattr(inventory, "sees_shared_inventory", lambda _user: user_sees)

    async def reference():
        return REFERENCE

    monkeypatch.setattr(inventory, "_reference_codes", reference)
    vehicles = [{"stock_no": "47043", "vin": vin(1), "owner_id": SHARED_OWNER}] if vin(1) in site else []
    args = {"type": None, "status": None, "year": None, "brand": None, **filters}
    asyncio.run(inventory._add_dealerconnect(vehicles, {"id": "u1"}, **args))
    return vehicles


def test_l_inventaire_recoit_les_vehicules_absents_du_site(monkeypatch):
    vehicles = _add(monkeypatch, True, site=[vin(1)])
    assert [v["stock_no"] for v in vehicles] == ["47043", f"DC-{vin(2)[-8:]}"]
    assert vehicles[0]["dc_stage"] == dc.EN_STOCK and vehicles[1]["dc_stage"] == dc.EN_CONSTRUCTION


def test_une_autre_concession_ne_recoit_rien(monkeypatch):
    assert _add(monkeypatch, False, site=[]) == []


@pytest.mark.parametrize("filters", [{"type": "occasion"}, {"status": "vendu"}, {"year": 2026}, {"brand": "Jeep"}])
def test_les_filtres_de_la_demande_sont_respectes(monkeypatch, filters):
    assert _add(monkeypatch, True, site=[], **filters) == []


# ---------- le site donne le numéro de stock ----------

def test_des_que_le_site_affiche_le_vehicule_sa_fiche_prend_le_numero_de_stock(monkeypatch):
    """Règle de Daniel (20 nov. 2026) : une fiche sans numéro de stock dont le NIV apparaît
    sur le site avec un numéro de stock est remplacée par la fiche du site, le jour même.
    La recopie de nuit du site écrit le véhicule dans `inventory` ; rien d'autre à faire."""
    rows = plan([entry(1), entry(2)])["vehicles"]
    documents = [{**r, "owner_id": SHARED_OWNER} for r in rows]

    async def reference():
        return REFERENCE

    monkeypatch.setattr(inventory, "sees_shared_inventory", lambda _user: True)
    monkeypatch.setattr(inventory, "_reference_codes", reference)
    filters = {"type": None, "status": None, "year": None, "brand": None}

    # Avant : le site ne connaît pas le véhicule 2.
    monkeypatch.setattr(inventory, "db", _Db(dealerconnect=documents, site=[{"vin": vin(1)}]))
    before = [{"stock_no": "47043", "vin": vin(1), "owner_id": SHARED_OWNER}]
    asyncio.run(inventory._add_dealerconnect(before, {"id": "u1"}, **filters))
    assert [v["stock_no"] for v in before] == ["47043", f"DC-{vin(2)[-8:]}"]

    # Après la recopie du site : même NIV (écrit en minuscules, avec un espace), numéro 47045.
    scraped = f" {vin(2).lower()} "
    monkeypatch.setattr(inventory, "db", _Db(dealerconnect=documents, site=[{"vin": vin(1)}, {"vin": scraped}]))
    after = [{"stock_no": "47043", "vin": vin(1), "owner_id": SHARED_OWNER},
             {"stock_no": "47045", "vin": scraped, "owner_id": SHARED_OWNER, "color": ""}]
    asyncio.run(inventory._add_dealerconnect(after, {"id": "u1"}, **filters))
    assert [v["stock_no"] for v in after] == ["47043", "47045"]
    assert after[1]["dc_stage"] == dc.EN_STOCK and after[1]["color"] == "PR6 X9"
    assert not after[1].get("stock_pending")


# ---------- « Commandé pour » (22 déc.) ----------

def test_le_nom_du_client_est_garde_sans_retirer_le_vehicule():
    rows = plan([entry(1, ordered_for="  Tremblay   <b>Jean</b> "), entry(2)])["vehicles"]
    assert rows[0]["ordered_for"] == "Tremblay bJean/b"  # texte nettoyé, jamais de balise
    assert rows[1]["ordered_for"] == ""
    cards = dc.cards(rows, [], SHARED_OWNER, REFERENCE)
    # Un nom de client ne fait pas disparaître la fiche : la vente tombe souvent.
    assert [c["status"] for c in cards] == ["disponible", "disponible"]
    assert cards[0]["ordered_for"] == "Tremblay bJean/b" and cards[1]["ordered_for"] == ""


def test_la_fiche_du_site_recoit_le_nom_et_le_perd_quand_dealerconnect_l_enleve():
    site = [{"stock_no": "47038", "vin": vin(1), "color": "PR6 X9"}]
    dc.attach(site, {r["vin"]: r for r in plan([entry(1, ordered_for="Gagnon")])["vehicles"]})
    assert site[0]["ordered_for"] == "Gagnon"
    dc.attach(site, {r["vin"]: r for r in plan([entry(1)])["vehicles"]})
    assert site[0]["ordered_for"] == ""


def test_un_nom_trop_long_est_coupe():
    rows = plan([entry(1, ordered_for="X" * 200)])["vehicles"]
    assert len(rows[0]["ordered_for"]) == 60


# ---------- numéro de stock tapé à la main (22 déc.) ----------

from services import stock_numbers  # noqa: E402
from fastapi import HTTPException as _HTTP  # noqa: E402


@pytest.mark.parametrize("raw, expected", [("47038", "47038"), (" #47040 ", "47040"), ("ab-12", "AB-12"),
                                           ("", None), ("12", None), ("DC-VG417099", None), ("47 038", "47038"),
                                           ("4703<8", None)])
def test_le_numero_tape_est_nettoye_ou_refuse(raw, expected):
    assert stock_numbers.clean_stock(raw) == expected


def test_un_numero_deja_pris_ou_un_niv_inconnu_est_refuse():
    pending = [vin(1), vin(2)]
    assert stock_numbers.check(vin(1), "47038", pending, {}) is None
    assert "déjà pris" in stock_numbers.check(vin(2), "47038", pending, {"47038": vin(1)})
    assert stock_numbers.check(vin(1), "47038", pending, {"47038": vin(1)}) is None  # le même, corrigé
    assert "pas un véhicule DealerConnect" in stock_numbers.check(vin(9), "47099", pending, {})


def test_la_fiche_dealerconnect_prend_le_numero_tape(monkeypatch):
    rows = plan([entry(1), entry(2)])["vehicles"]
    db = _Db(dealerconnect=[{**r, "owner_id": SHARED_OWNER} for r in rows],
             numbers=[{"owner_id": SHARED_OWNER, "vin": vin(1), "stock_no": "47038"}])
    monkeypatch.setattr(inventory, "db", db)
    monkeypatch.setattr(inventory, "sees_shared_inventory", lambda _user: True)

    async def reference():
        return REFERENCE

    monkeypatch.setattr(inventory, "_reference_codes", reference)
    vehicles = []
    asyncio.run(inventory._add_dealerconnect(vehicles, {"id": "u1"}, type=None, status=None, year=None, brand=None))
    first, second = vehicles
    assert first["stock_no"] == "47038" and first["stock_pending"] is False and first["stock_assigned"] is True
    assert second["stock_no"] == f"DC-{vin(2)[-8:]}" and second["stock_pending"] is True


def _route(monkeypatch, cards, role="directeur", numbers=None):
    db = _Db(numbers=numbers)
    monkeypatch.setattr(inventory, "db", db)

    async def user(_auth):
        return {"id": "u1", "email": "d@x", "etv_role": role, "dealer_slug": "kennebec"}

    async def listing(_user, type=None, **_kw):
        return [dict(c) for c in cards]

    monkeypatch.setattr(inventory, "get_current_user", user)
    monkeypatch.setattr(inventory, "inventory_for", listing)
    monkeypatch.setattr(inventory, "sees_shared_inventory", lambda _u: True)
    return db


CARDS = [{"vin": vin(1), "stock_no": f"DC-{vin(1)[-8:]}", "stock_pending": True, "source": "dealerconnect",
          "dc_stage": "en_stock", "model": "2500", "ordered_for": "LESSARD"},
         {"vin": vin(2), "stock_no": "47038", "stock_pending": False, "stock_assigned": True,
          "source": "dealerconnect", "dc_stage": "en_stock", "model": "2500"},
         {"vin": vin(3), "stock_no": "47041", "source": "site"}]


def test_la_liste_montre_les_niv_a_numeroter(monkeypatch):
    _route(monkeypatch, CARDS)
    out = asyncio.run(inventory.list_stock_numbers(authorization="t"))
    assert [r["vin"] for r in out["vehicles"]] == [vin(1), vin(2)]
    assert out["vehicles"][0]["stock_no"] == "" and out["vehicles"][1]["stock_no"] == "47038"
    assert out["vehicles"][0]["ordered_for"] == "LESSARD" and out["to_fill"] == 1


def test_un_vendeur_ne_peut_pas_donner_de_numero(monkeypatch):
    _route(monkeypatch, CARDS, role="vendeur")
    with pytest.raises(_HTTP) as refused:
        asyncio.run(inventory.list_stock_numbers(authorization="t"))
    assert refused.value.status_code == 403


def test_le_numero_est_enregistre_puis_retire(monkeypatch):
    db = _route(monkeypatch, CARDS)
    out = asyncio.run(inventory.set_stock_number(payload={"vin": vin(1).lower(), "stock_no": "#47040"}, authorization="t"))
    assert out == {"ok": True, "vin": vin(1), "stock_no": "47040"}
    assert db.stock_numbers.docs[0]["stock_no"] == "47040"
    asyncio.run(inventory.set_stock_number(payload={"vin": vin(1), "stock_no": ""}, authorization="t"))
    assert db.stock_numbers.docs == []


@pytest.mark.parametrize("stock, code", [("47041", 409), ("47038", 409), ("x", 422)])
def test_un_numero_pris_ou_invalide_est_refuse(monkeypatch, stock, code):
    _route(monkeypatch, CARDS)
    with pytest.raises(_HTTP) as refused:
        asyncio.run(inventory.set_stock_number(payload={"vin": vin(1), "stock_no": stock}, authorization="t"))
    assert refused.value.status_code == code


def test_le_jumelage_numero_de_stock_et_niv_reste_stable():
    """Daniel, 28 déc. 2026 : « quand je jumelle un numéro de stock avec un NIV, que ça reste stable »."""
    from services import stock_numbers
    vin, mal_lu = "3C6UR5TL0VG417099", "3C6UR5TLOVG417099"   # zéro lu comme la lettre O dans la liste

    def fiche(niv):
        return {"vin": niv, "stock_no": f"DC-{niv[-8:]}", "stock_pending": True}

    # Relu autant de fois qu'on veut : même numéro, même fiche.
    for _ in range(3):
        cards = [fiche(vin)]
        stock_numbers.apply(cards, {vin: "47038"})
        assert (cards[0]["stock_no"], cards[0]["stock_pending"], cards[0]["stock_assigned"]) == ("47038", False, True)
    # Le NIV change d'écriture entre la saisie et la lecture suivante : le numéro suit quand même.
    for saisi, lu in ((mal_lu, vin), (vin, mal_lu), (vin.lower(), vin)):
        cards = [fiche(lu)]
        stock_numbers.apply(cards, {saisi: "47038"})
        assert cards[0]["stock_no"] == "47038"
    # Deux saisies qui finissent pareil : on ne devine pas, le NIV exact seulement.
    autre = "1C6UR5TL0VG417099"
    cards = [fiche("2C6UR5TL0VG417099")]
    stock_numbers.apply(cards, {vin: "47038", autre: "47039"})
    assert cards[0]["stock_pending"] is True
    cards = [fiche(autre)]
    stock_numbers.apply(cards, {vin: "47038", autre: "47039"})
    assert cards[0]["stock_no"] == "47039"
    # Un autre camion ne prend jamais le numéro.
    cards = [fiche("3C6UR5TL0VG417104")]
    stock_numbers.apply(cards, {vin: "47038"})
    assert cards[0]["stock_no"] == "DC-VG417104" and cards[0]["stock_pending"] is True
    # Le site affiche maintenant le 47038 : sa fiche remplace celle de DealerConnect, jamais deux fois le numéro.
    cards = [fiche(vin), fiche("3C6UR5TL0VG417104")]
    stock_numbers.apply(cards, {vin: "47038"})
    assert [c["stock_no"] for c in stock_numbers.without_taken(cards, ["47038", None, "46096"])] == ["DC-VG417104"]
    assert len(stock_numbers.without_taken(cards, ["46096"])) == 2
