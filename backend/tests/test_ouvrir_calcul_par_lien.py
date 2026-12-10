"""Ouvrir un calcul par son lien : le sien, ou ceux de son équipe pour le directeur, jamais une autre concession."""
import asyncio
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services.open_submission import find_openable  # noqa: E402


class Col:
    def __init__(self, rows):
        self.rows = rows

    async def find_one(self, q):
        for r in self.rows:
            if all(r.get(k) == v for k, v in q.items()):
                return dict(r)
        return None


class Db:
    users = Col([
        {"id": "u1", "dealer_slug": "kennebec"},
        {"id": "u2", "dealer_slug": "kennebec"},
        {"id": "u3", "dealer_slug": "weedon"},
    ])
    submissions = Col([
        {"_id": "x", "id": "s1", "owner_id": "u1", "client_name": "A", "submission_date": datetime(2026, 11, 20),
         "calculator_state": {"vehiclePrice": "45000"}},
        {"id": "s3", "owner_id": "u3", "client_name": "B"},
        # Calcul fait pour Weedon par un vendeur passé depuis à Kennebec : il reste à Weedon.
        {"id": "s4", "owner_id": "u1", "client_name": "C", "dealer_slug": "weedon"},
    ])


def run(user, sid):
    return asyncio.run(find_openable(Db(), user, sid))


def test_le_conseiller_ouvre_son_calcul():
    sub = run({"id": "u1", "dealer_slug": "kennebec"}, "s1")
    assert sub["client_name"] == "A" and "_id" not in sub
    assert sub["submission_date"].startswith("2026-11-20")
    assert sub["calculator_state"]["vehiclePrice"] == "45000"


def test_un_collegue_vendeur_ne_l_ouvre_pas():
    assert run({"id": "u2", "dealer_slug": "kennebec", "etv_role": "vendeur"}, "s1") is None


def test_le_directeur_ouvre_ceux_de_son_equipe():
    assert run({"id": "u2", "dealer_slug": "kennebec", "etv_role": "directeur"}, "s1")["id"] == "s1"


def test_jamais_une_autre_concession():
    assert run({"id": "u2", "dealer_slug": "kennebec", "etv_role": "admin"}, "s3") is None
    assert run({"id": "u3", "dealer_slug": "weedon", "etv_role": "directeur"}, "s1") is None


def test_fiche_etiquetee_pour_une_autre_concession():
    assert run({"id": "u2", "dealer_slug": "kennebec", "etv_role": "directeur"}, "s4") is None
    assert run({"id": "u1", "dealer_slug": "kennebec"}, "s4")["id"] == "s4"   # son auteur la rouvre toujours


def test_identifiant_vide_ou_inconnu():
    assert run({"id": "u1", "dealer_slug": "kennebec"}, "") is None
    assert run({"id": "u1", "dealer_slug": "kennebec"}, "nope") is None
