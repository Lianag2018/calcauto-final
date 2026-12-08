"""Lot 1 « fuites » (7 déc. 2026) : un compte créé par l'inscription libre ne voit pas
l'inventaire partagé de Kennebec ; les anciens comptes et la Démo le gardent."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from services.etv_link import inventory_owners, sees_shared_inventory

SHARED = "SHARED_KENNEBEC"


def test_inscription_libre_ne_voit_pas_kennebec():
    nouveau = {"id": "n1", "self_registered": True}
    assert not sees_shared_inventory(nouveau)
    assert inventory_owners(nouveau, SHARED) == ["n1"]


def test_relie_a_kennebec_par_etradevalue_retrouve_l_inventaire():
    relie = {"id": "n1", "self_registered": True, "dealer_slug": "kennebec"}
    assert inventory_owners(relie, SHARED) == ["n1", SHARED]
    ailleurs = {"id": "n2", "self_registered": True, "dealer_slug": "weedon"}
    assert inventory_owners(ailleurs, SHARED) == ["n2"]


def test_anciens_comptes_et_demo_inchanges():
    assert sees_shared_inventory({"id": "ancien"})
    assert sees_shared_inventory({"id": "k", "dealer_slug": "Kennebec"})
    assert not sees_shared_inventory({"id": "w", "dealer_slug": "weedon"})


def test_l_inscription_pose_la_marque(monkeypatch):
    import routers.auth as auth

    class Coll:
        def __init__(self):
            self.docs = []

        async def find_one(self, _q):
            return None

        async def insert_one(self, doc):
            self.docs.append(doc)

    class Db:
        users, tokens = Coll(), Coll()

    monkeypatch.setattr(auth, "db", Db)
    data = auth.UserRegister(name="Essai", email="essai-lot1@example.invalid", password="motdepasse-essai")
    result = asyncio.run(auth.register_user(data))
    assert result["success"] and Db.users.docs[0]["self_registered"] is True
    assert not sees_shared_inventory(Db.users.docs[0])
