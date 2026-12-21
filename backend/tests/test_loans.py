"""
Page « Loans » : meilleure location par stock. Chiffres de la feuille validée par Daniel
le 18 décembre 2026 (paiement à la semaine avant taxes). Sans réseau ni base de données.
"""
import hashlib
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import loans  # noqa: E402
from services.lease_lookup import find_rate_entry, find_residual_vehicle, residual_candidates  # noqa: E402

RESIDUALS = {"km_adjustments": {"adjustments": {"12000": {"60": 5}, "18000": {"60": 4}}}, "vehicles": [
    {"brand": "Ram", "model_year": 2027, "model_name": "1500", "trim": "Tradesman", "body_style": "Crew Cab SWB 4WD",
     "residual_percentages": {"48": 40, "60": 37}},
    {"brand": "Ram", "model_year": 2027, "model_name": "1500", "trim": "RHO", "body_style": "Crew Cab SWB 4WD",
     "residual_percentages": {"60": 36}},
    {"brand": "Ram", "model_year": 2027, "model_name": "1500", "trim": "TRX", "body_style": "Crew Cab SWB 4WD",
     "residual_percentages": {"60": 36}},
    {"brand": "Fiat", "model_year": 2026, "model_name": "500e", "trim": "POP", "body_style": "2D Hatchback",
     "residual_percentages": {"60": 26}},
]}
RATES = {"vehicles_2027": [
    {"brand": "Ram", "model": "Ram 1500 Tradesman, Express, Warlock", "lease_cash": 0,
     "standard_rates": {"48": 8.99, "60": 8.99}, "alternative_rates": {"48": 3.99, "60": 3.99}},
    {"brand": "Ram", "model": "Ram 1500 RHO", "lease_cash": 5000, "standard_rate_lease_cash": 3000,
     "standard_rates": {"60": 8.99}, "alternative_rates": {"60": 3.99}},
    {"brand": "Ram", "model": "Ram 1500 TRX", "lease_cash": 0, "standard_rates": {"60": 8.99}, "alternative_rates": None},
], "vehicles_2026": [
    {"brand": "Fiat", "model": "500e BEV", "lease_cash": 0, "alt_lease_cash": 8000,
     "standard_rates": {"60": 8.99}, "alternative_rates": {"60": 2.49}},
]}
PROGRAMS = [
    {"id": "tx", "brand": "Ram", "model": "1500", "trim": "Tradesman, Express, Warlock", "year": 2027,
     "special_offers": [{"code": "2618H1", "name": "Bonus Cash", "kind": "loyalty", "tax": "after", "amount": 2000,
                         "condition": "", "sale_types": ["1", "L", "E"], "eligible_customers": ""}]},
    {"id": "rho", "brand": "Ram", "model": "1500", "trim": "RHO", "year": 2027,
     "special_offers": [{"code": "2646N1", "name": "Ram & Jeep Loyalty Bonus Cash", "kind": "loyalty", "tax": "after",
                         "amount": 1500, "condition": "Ram 1500 (DT) (excluding Tradesman, Express Warlock models)",
                         "sale_types": ["1", "L", "E"], "eligible_customers": "Customers that currently own a FCA vehicle"}]},
    {"id": "trx", "brand": "Ram", "model": "1500", "trim": "TRX", "year": 2027, "special_offers": []},
    {"id": "fiat", "brand": "Fiat", "model": "500e", "trim": "BEV", "year": 2026, "special_offers": []},
]


def vehicle(stock, model_trim, program_id, price, **extra):
    brand, model, trim = model_trim
    return {"stock_no": stock, "year": 2027 if brand == "Ram" else 2026, "brand": brand, "model": model, "trim": trim,
            "calc_price": price, "type": "neuf", "status": "disponible", "on_site": True,
            "program_match": {"program_id": program_id}, **extra}


def build(vehicles, rules=()):
    rows = loans.build(vehicles, PROGRAMS, RATES, RESIDUALS, rules)["rows"]
    return {r["stock"]: r for r in rows}


def test_formula_matches_the_validated_sheet():
    # DC-V4538177 (Ram 1500 Black Express) : 72 140 $, alternatif 3,99 %, 60 mois, 12 000 km, résiduel 42 % → 201,77 $
    assert round(loans.weekly_payment(72140, 72140, 0, 3.99, 60, 42, 12000, 0, 0, False)[0], 2) == 201.77
    # 47011 (Ram 2500, camion lourd sans taxe de luxe) : 100 373 $, 5,99 %, 60 mois, 43 % → 305,29 $
    assert round(loans.weekly_payment(100373, 100373, 0, 5.99, 60, 43, 12000, 0, 0, False)[0], 2) == 305.29


def test_best_of_alternative_and_standard_with_the_other_shown():
    row = build([vehicle("47061", ("Ram", "1500", "Express"), "tx", 72140)])["47061"]
    assert row["option"] == "Alternatif" and row["rate"] == 3.99 and row["term"] == 60 and row["km"] == 12000
    assert row["other_option"]["option"] == "Standard" and row["other_option"]["weekly"] > row["weekly"]


def test_holiday_bonus_applies_to_everyone_and_shows_the_gap():
    row = build([vehicle("47061", ("Ram", "1500", "Express"), "tx", 72140)])["47061"]
    assert any(r["label"].startswith("2618H1") and r["amount"] == 2000 for r in row["rebates"])
    assert row["weekly_without_bonus"] > row["weekly"]
    assert row["loyalty"] == [] and row["weekly_with_loyalty"] is None


def test_loyalty_bonus_is_shown_apart_never_included():
    row = build([vehicle("46095", ("Ram", "1500", "RHO"), "rho", 90000)])["46095"]
    assert not any("2646N1" in r["label"] for r in row["rebates"])
    assert row["loyalty"][0]["amount"] == 1500 and row["weekly_with_loyalty"] < row["weekly"]


def test_offer_condition_excludes_named_versions():
    offer = PROGRAMS[1]["special_offers"][0]
    assert not loans.offer_covers(offer, {"model": "1500", "trim": "Tradesman"})
    assert loans.offer_covers(offer, {"model": "1500", "trim": "Laramie"})


def test_standard_rate_lease_cash_is_listed_line_by_line():
    row = build([vehicle("X1", ("Ram", "1500", "RHO"), "rho", 90000)])["X1"]
    labels = [r["label"] for r in row["rebates"]]
    if row["option"] == "Standard":
        assert "Lease cash" in labels and "Lease cash du taux standard" in labels
    else:
        assert labels == [] or labels[0] == "Lease cash du taux alternatif"


def test_fiat_500e_gets_the_government_subsidy_by_default_like_the_sheet():
    # Feuille validée de décembre : 46287, 42 313 $, 62,53 $/sem. avec 2618H1 et 7 000 $ ; 103,18 $ sans.
    row = build([vehicle("46277", ("Fiat", "500e", "POP"), "fiat", 42313)])["46277"]
    sub = [r for r in row["rebates"] if "Subvention" in r["label"]]
    assert [r["amount"] for r in sub] == [7000]
    assert row["details"]["rebates_after_tax"] >= 7000


def test_a_stored_subsidy_replaces_the_default_never_twice():
    v = [vehicle("46277", ("Fiat", "500e", "POP"), "fiat", 42313)]
    base = build(v)["46277"]
    mine = build(v, [{"brand": "Fiat", "model": "500e", "amount": 5000, "label": "Subvention gouv."}])["46277"]
    assert [r["amount"] for r in mine["rebates"] if "ubvention" in r["label"]] == [5000]
    assert mine["weekly"] > base["weekly"]
    off = build(v, [{"brand": "Fiat", "model": "500e", "amount": 7000, "label": "Subvention gouv.", "active": False}])["46277"]
    assert not [r for r in off["rebates"] if "ubvention" in r["label"]]
    other = build([vehicle("46255", ("Dodge", "Durango", "GT"), "fiat", 60000)])["46255"]
    assert not [r for r in other.get("rebates", []) if "ubvention" in r["label"]]


def test_29q_or_6_2_litre_is_a_trx_and_22y_stays_rho():
    trx = build([vehicle("DC-VN622218", ("Ram", "1500", "RHO"), "rho", 156225, package="29Q")])["DC-VN622218"]
    assert trx["program"].startswith("Ram 1500 TRX") and trx["option"] == "Standard" and trx["luxury_tax"] > 0
    rho = build([vehicle("DT6S98", ("Ram", "1500", "RHO"), "rho", 126590, package="22Y")])["DT6S98"]
    assert "RHO" in rho["program"]


def test_heavy_trucks_pay_no_luxury_tax():
    assert loans.weekly_payment(110000, 110000, 0, 5.99, 60, 43, 12000, 0, 0, False)[1] == 0
    assert loans.weekly_payment(110000, 110000, 0, 5.99, 60, 43, 12000, 0, 0, True)[1] > 0


def test_stale_hand_entered_card_is_set_aside():
    old = vehicle("OLD1", ("Ram", "1500", "Express"), "tx", 70000, on_site=False, owner_id="me",
                  updated_at=datetime(2026, 5, 28))
    out = loans.build([old], PROGRAMS, RATES, RESIDUALS, [], shared_owner="kennebec", now=datetime(2026, 12, 18))
    assert out["rows"] == [] and out["skipped"][0]["stock"] == "OLD1"


def test_vehicle_without_program_is_listed_with_its_reason():
    row = build([vehicle("Z1", ("Ram", "1500", "Express"), None, 70000)])["Z1"]
    assert "Aucun programme" in row["issue"]


def test_due_one_day_after_deposit_and_on_the_17th():
    deposit = datetime(2026, 12, 2, 14, 0)
    assert loans.due_reason(datetime(2026, 12, 3, 13, 0), deposit, None) is None or "17" in (
        loans.due_reason(datetime(2026, 12, 3, 13, 0), deposit, None) or "")
    assert "dépôt" in loans.due_reason(datetime(2026, 12, 3, 14, 30), deposit, datetime(2026, 12, 2, 20, 0))
    assert loans.due_reason(datetime(2026, 12, 3, 15, 0), deposit, datetime(2026, 12, 3, 14, 31)) is None
    seventeenth = datetime(2026, 12, 17, 12, 0)  # 7 h à Montréal
    assert "17" in loans.due_reason(seventeenth, deposit, datetime(2026, 12, 10))
    assert loans.due_reason(seventeenth + timedelta(hours=2), deposit, seventeenth) is None


def test_lookups_choose_the_same_lines_as_the_calculator():
    rows = RATES["vehicles_2027"]
    assert find_rate_entry(rows, "Ram", "1500", "TRX")["model"] == "Ram 1500 TRX"
    same = [v for v in RESIDUALS["vehicles"] if v["model_year"] == 2027]
    pool = residual_candidates(same, "Ram", "1500", "Tradesman, Express, Warlock")
    assert [v["trim"] for v in pool] == ["Tradesman"]
    assert find_residual_vehicle(same, "Ram", "1500", "RHO", "Crew Cab SWB 4WD")["trim"] == "RHO"


def test_signed_request_from_etradevalue(monkeypatch):
    from services import etv_loans
    from services.etv_link import LinkError, sign
    secret = "x" * 40
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", secret)
    raw = json.dumps({"action": "get", "dealer": "kennebec", "username": "admin"}).encode()
    stamp = str(int(time.time()))
    good = sign(secret.encode(), f"loans:{stamp}:{hashlib.sha256(raw).hexdigest()}")
    assert etv_loans.verify(raw, stamp, good)["dealer"] == "kennebec"
    with pytest.raises(LinkError):
        etv_loans.verify(raw, stamp, good[:-2] + "aa")
    with pytest.raises(LinkError):
        etv_loans.verify(json.dumps({"action": "drop", "dealer": "kennebec"}).encode(), stamp, good)


def test_admin_rules_are_cleaned():
    from services.etv_loans import clean_rules
    out = clean_rules([{"label": "Subvention gouv.", "brand": "Fiat", "model": "500e", "amount": "7000"},
                       {"label": "trop", "amount": 999999}, "pas un dict"])
    assert out == [{"label": "Subvention gouv.", "brand": "Fiat", "model": "500e", "year": "", "amount": 7000.0,
                    "after_tax": True, "active": True}]


def test_every_amount_of_the_chosen_loan_is_listed():
    row = build([vehicle("47061", ("Ram", "1500", "Express"), "tx", 72140)])["47061"]
    d = row["details"]
    assert d["weekly"] == row["weekly"] and d["term"] == row["term"] and d["rate"] == row["rate"]
    assert d["price"] == 72140 and d["fees"] == 259.95 and d["rebates_after_tax"] == 2000
    assert d["cap_cost"] == round(72140 + 259.95 + d["luxury_tax"] - d["lease_cash"], 2)
    assert d["net_cap_cost"] == round(d["cap_cost"] - 2000, 2)
    assert d["residual_value"] == round(72140 * d["residual_pct"] / 100, 2)
    assert d["monthly"] > d["biweekly"] > d["weekly"] > 0


def test_dealer_rebate_from_the_site_lowers_the_lease_before_tax():
    # Règle de Daniel, 21 déc. 2026 : le rabais mis par la concession sur son site compte dans la location.
    base = build([vehicle("X", ("Ram", "1500", "TRX"), "trx", 90000)])["X"]        # taux standard seulement
    row = build([vehicle("X", ("Ram", "1500", "TRX"), "trx", 90000, rabais_concession_approuve=True, rabais_concession=4552.99)])["X"]
    assert {"label": "Rabais de la concession (site)", "amount": 4552.99, "manual": False} in row["rebates"]
    d = row["details"]
    assert d["rebates_before_tax"] == 4552.99 and d["price"] == 90000
    assert d["cap_cost"] == round(base["details"]["cap_cost"] - 4552.99, 2)
    assert d["residual_value"] == base["details"]["residual_value"]        # le résiduel reste sur le plein prix
    assert row["weekly"] < base["weekly"]


def test_dealer_rebate_never_goes_with_the_reduced_rate():
    # Règle de Daniel, 21 déc. 2026 : avec le rabais de la concession, pas d'accès au taux réduit.
    car = ("Ram", "1500", "Express")
    base = build([vehicle("X", car, "tx", 72140)])["X"]
    small = build([vehicle("X", car, "tx", 72140, rabais_concession_approuve=True, rabais_concession=1000)])["X"]
    assert small["option"] == "Alternatif" and small["weekly"] == base["weekly"]   # taux réduit, sans le rabais
    assert small["details"]["rebates_before_tax"] == 0
    assert not any("concession" in r["label"] for r in small["rebates"])
    assert small["other_option"]["weekly"] < base["other_option"]["weekly"]        # standard, avec le rabais
    big = build([vehicle("X", car, "tx", 72140, rabais_concession_approuve=True, rabais_concession=20000)])["X"]
    assert big["option"] == "Standard" and big["rate"] == 8.99
    assert big["details"]["rebates_before_tax"] == 20000 and big["details"]["weekly"] == big["weekly"]
    assert big["other_option"]["option"] == "Alternatif" and big["other_option"]["weekly"] == base["weekly"]


def test_no_dealer_rebate_or_an_absurd_one_changes_nothing():
    base = build([vehicle("X", ("Ram", "1500", "Express"), "tx", 72140)])["X"]
    for amount in (0, None, "", -500, 72140, 90000):
        assert build([vehicle("X", ("Ram", "1500", "Express"), "tx", 72140, rabais_concession_approuve=True, rabais_concession=amount)])["X"] == base


def test_dealer_rebate_waits_for_daniels_approval():
    car = ("Ram", "1500", "TRX")
    base = build([vehicle("X", car, "trx", 90000)])["X"]
    for ok in ({}, {"rabais_concession_approuve": False}, {"rabais_concession_approuve": "oui"}):
        assert build([vehicle("X", car, "trx", 90000, rabais_concession=4552.99, **ok)])["X"] == base


def test_recomputed_every_day_for_site_rebates():
    deposit, last = datetime(2026, 12, 2, 14, 0), datetime(2026, 12, 20, 15, 0)
    assert loans.due_reason(datetime(2026, 12, 21, 14, 0), deposit, last) is None
    assert "site" in loans.due_reason(datetime(2026, 12, 21, 15, 0), deposit, last)


def test_dealer_rebate_travels_from_etradevalue_and_follows_a_personal_card():
    from services import etv_inventory
    row = {"stock": "46174", "type": "neuf", "brand": "Jeep", "price": 51900, "pdsf": 68193, "rabais_concession": 4552.99}
    assert etv_inventory.to_shared({"vehicles": [row]}, "S")[0]["rabais_concession"] == 4552.99
    assert etv_inventory.to_vehicles({"vehicles": [row], "stellantis": True}, "autre")[0]["rabais_concession"] == 4552.99
    assert etv_inventory.to_shared({"vehicles": [{**row, "rabais_concession": None}]}, "S")[0]["rabais_concession"] == 0
    inventory = pytest.importorskip("routers.inventory")
    kept = inventory._dedupe_by_stock([
        {"stock_no": "46174", "owner_id": inventory.SHARED_OWNER, "rabais_concession": 4552.99},
        {"stock_no": "46174", "owner_id": "moi", "net_cost": 60000}], "moi")
    assert kept == [{"stock_no": "46174", "owner_id": "moi", "net_cost": 60000, "rabais_concession": 4552.99}]
