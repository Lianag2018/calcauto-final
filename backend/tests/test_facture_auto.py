"""Fiche hors site : PDSF de la facture affiché, et Loans recalculé seul après un numéro de stock."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services import dealerconnect_inventory as dc  # noqa: E402
from services import invoice_costs  # noqa: E402
from services.shared_inventory import SHARED_OWNER, calc_price  # noqa: E402

VIN = "1FICTIF0000557837"


def test_le_pdsf_de_la_facture_s_affiche_sur_la_fiche_hors_site():
    rows = invoice_costs.complete([{"vin": VIN, "year": 2027, "model_code": "WDEX75", "stage": "en_stock", "pdsf": 0}],
                                  {VIN: {"vin": VIN, "msrp": 99000, "cost": 1, "stage": "en_stock"}})
    card = dc.cards(rows, [], SHARED_OWNER, {})[0]
    assert card["pdsf"] == 99000 and card["msrp"] == 99000 and card["asking_price"] == 0
    assert calc_price(card) == {"calc_price": 99000, "pdsf_confirmed": True}


def test_sans_facture_ni_pdsf_la_fiche_reste_a_zero():
    card = dc.cards([{"vin": VIN, "stage": "en_route"}], [], SHARED_OWNER, {})[0]
    assert card["msrp"] == 0 and card["pdsf"] == 0


def test_un_numero_donne_relance_loans_pour_la_concession(monkeypatch):
    import routers.inventory as inventory
    from services import etv_loans
    seen = []
    monkeypatch.setattr(etv_loans, "start", lambda db, dealer, reason: seen.append((dealer, reason)) or True)
    assert inventory._recalculer_loans({"dealer_slug": "Kennebec"}) is True
    assert seen == [("kennebec", "Numéro de stock donné")]
    assert inventory._recalculer_loans({}) is False and len(seen) == 1


def test_une_panne_du_recalcul_n_annule_pas_le_numero(monkeypatch):
    import routers.inventory as inventory
    from services import etv_loans

    def boom(*a):
        raise RuntimeError("x")

    monkeypatch.setattr(etv_loans, "start", boom)
    assert inventory._recalculer_loans({"dealer_slug": "kennebec"}) is False


def test_le_recalcul_est_lance_apres_chaque_ecriture():
    import inspect
    import routers.inventory as inventory
    src = inspect.getsource(inventory.assign_stock_number)
    assert src.count("_recalculer_loans(user)") == 2
    assert src.index("update_one") < src.rindex("_recalculer_loans(user)")


def test_un_code_propre_a_l_annee_donne_marque_et_version():
    card = dc.cards([{"vin": VIN, "year": 2027, "model_code": "WDEX75", "description": "DURANGO",
                      "stage": "en_stock"}], [], SHARED_OWNER, {})[0]
    assert (card["brand"], card["model"], card["trim"]) == ("Dodge", "Durango", "R/T 392")


def test_le_forfait_precise_la_version():
    card = dc.cards([{"vin": VIN, "year": 2027, "model_code": "WDEH75", "package": "2BH", "stage": "en_stock"}],
                    [], SHARED_OWNER, {})[0]
    assert card["trim"] == "GT Plus"


def test_un_code_inconnu_garde_le_referentiel_de_base():
    card = dc.cards([{"vin": VIN, "year": 2026, "model_code": "ZZZZ99", "description": "TRUC", "stage": "en_stock"}],
                    [], SHARED_OWNER, {"ZZZZ99": {"brand": "Ram", "model": "Truc", "trim": "X"}})[0]
    assert (card["brand"], card["model"], card["trim"]) == ("Ram", "Truc", "X")


def test_le_durango_wdex75_trouve_sa_ligne_de_programme():
    import routers.inventory as inventory
    from services.program_matching import match_program
    lines = [{"brand": "Dodge", "year": 2027, "model": "Durango", "trim": t} for t in (
        "GT Hemi Plus, GT Hemi Premium", "R/T 392 Plus, R/T 392 Premium", "SRT Hellcat", "SXT, GT, GT Plus")]
    card = dc.cards([{"vin": VIN, "year": 2027, "model_code": "WDEX75", "description": "DURANGO",
                      "package": "29C", "stage": "en_stock"}], [], SHARED_OWNER, {})[0]
    assert card["trim"] == "R/T 392 Plus"
    found = match_program(inventory._vehicle_for_matching(card, []), lines)
    assert found["certain"] and found["program"]["trim"] == "R/T 392 Plus, R/T 392 Premium"
    before = dict(card, brand="", model="DURANGO", trim="")
    assert match_program(inventory._vehicle_for_matching(before, []), lines)["program"] is None
