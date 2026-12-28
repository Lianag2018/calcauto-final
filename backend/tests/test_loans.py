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


def built(car, program, price, rebate):
    return build([vehicle("X", car, program, price, rabais_concession=rebate)])["X"]


def test_dealer_rebate_is_automatic_when_only_the_standard_rate_exists():
    # Daniel, 21 déc. 2026 : un seul programme (ex. Wrangler 2 portes, Compass Sport, Cherokee Base) = automatique.
    car = ("Ram", "1500", "TRX")
    base, row = built(car, "trx", 90000, 0), built(car, "trx", 90000, 4552.99)
    assert row["dealer_rebate"] == {"amount": 4552.99, "mode": "auto"} and base["dealer_rebate"] is None
    assert {"label": "Rabais de la concession (site)", "amount": 4552.99, "manual": False} in row["rebates"]
    d = row["details"]
    assert d["rebates_before_tax"] == 4552.99 and d["price"] == 90000
    assert d["cap_cost"] == round(base["details"]["cap_cost"] - 4552.99, 2)
    assert d["residual_value"] == base["details"]["residual_value"]        # le résiduel reste sur le plein prix
    assert row["weekly"] < base["weekly"]
    assert [(p["id"], p["weekly"]) for p in row["possibilities"]] == [("std+", row["weekly"])]


def test_every_possibility_is_ready_when_a_reduced_rate_exists():
    car = ("Ram", "1500", "Express")
    base, row = built(car, "tx", 72140, 0), built(car, "tx", 72140, 4552.99)
    assert base["possibilities"] == [] and row["dealer_rebate"]["mode"] == "ask"
    assert row["weekly"] == base["weekly"]                                  # sans choix, le rabais n'est pas compté
    ready = {p["id"]: p for p in row["possibilities"]}
    assert set(ready) == {"std+", "alt", "alt+", ""} and ready[""]["weekly"] == base["weekly"]
    assert ready["alt"]["weekly"] == base["weekly"] and ready["alt"]["details"]["rebates_before_tax"] == 0
    assert ready["alt+"]["weekly"] < ready["alt"]["weekly"] and ready["alt+"]["rate"] == ready["alt"]["rate"]
    assert ready["std+"]["option"] == "Standard" and ready["std+"]["weekly"] < base["other_option"]["weekly"]
    for p in ready.values():
        assert p["details"]["weekly"] == p["weekly"]
        assert any("concession" in r["label"] for r in p["rebates"]) == p["id"].endswith("+")


def test_loyalty_is_ready_with_and_without_never_by_default():
    row = built(("Ram", "1500", "RHO"), "rho", 90000, 1000)
    key = row["loyalty"][0]["key"]
    ready = {(p["id"], tuple(p["offers"])): p["weekly"] for p in row["possibilities"]}
    assert len(ready) == 8
    for oid in ("std+", "alt", "alt+", ""):
        assert ready[(oid, (key,))] < ready[(oid, ())]
    assert row["weekly"] == ready[("alt", ())] and not any("Loyalty" in r["label"] for r in row["rebates"])


def test_loyalty_can_be_ticked_without_a_dealer_rebate_when_the_pdf_offers_it():
    row = built(("Ram", "1500", "RHO"), "rho", 90000, 0)
    assert [(p["id"], len(p["offers"])) for p in row["possibilities"]] == [("", 0), ("", 1)]
    assert [p["weekly"] for p in row["possibilities"]] == [row["weekly"], row["weekly_with_loyalty"]]
    assert built(("Ram", "1500", "TRX"), "trx", 90000, 0)["possibilities"] == []     # rien au PDF pour ce produit


def test_vehicle_without_a_price_shows_no_payment():
    row = built(("Ram", "1500", "Express"), "tx", 0, 0)
    assert "Prix" in row["issue"] and "weekly" not in row


def test_no_dealer_rebate_or_an_absurd_one_changes_nothing():
    car = ("Ram", "1500", "TRX")
    for amount in (None, "", -500, 90000, 95000):
        assert built(car, "trx", 90000, amount) == built(car, "trx", 90000, 0)


def test_choice_is_cleaned_and_forgotten_next_month():
    from services import etv_loans
    ok = etv_loans.clean_choice({"stock": "46119", "amount": "6202.99", "option": "std+", "x": 1})
    assert ok == {"stock": "46119", "amount": 6202.99, "option": "std+"}
    for bad in (None, {}, {"stock": "$x", "option": "alt"}, {"stock": "1", "amount": "abc", "option": "alt"},
                {"stock": "1", "amount": 5, "option": "autre"}, {"stock": "1", "amount": 5}):
        assert etv_loans.clean_choice(bad) is None
    settings = {"choices": [{**ok, "period": "2026-12"}]}
    assert etv_loans.choices_for(settings, 12, 2026)["46119"]["option"] == "std+"
    assert etv_loans.choices_for(settings, 1, 2027) == {}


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


def test_vin_list_certificate_is_conditional_and_all_customers_is_not():
    # Décembre 2026, page 12 : 2634N1, « Eligible Customers All » mais seulement les NIV de la liste, cuir.
    assert loans.is_loyalty({"name": "Targeted Inventory Clear-Out Cash", "eligible_customers": "All", "vin_list": True})
    assert loans.is_loyalty({"name": "Ram & Jeep Loyalty Bonus Cash", "eligible_customers": ""})
    assert not loans.is_loyalty({"name": "Holiday Bonus Cash", "eligible_customers": "All", "vin_list": False})


# === Ram HD et lignes équivalentes : plus de « Aucun programme » (21 déc. 2026) ===

HD = [{"id": k, "brand": "Ram", "model": "2500/3500", "trim": f"{n} Models (excl Chassis Cab Models)", "year": 2026}
      for k, n in (("gas", "Gas"), ("dsl", "Diesel"))]


@pytest.mark.parametrize("letter,expected", [("L", "dsl"), ("J", "gas"), ("X", None)])
def test_heavy_ram_engine_is_read_in_the_vin_never_guessed(letter, expected):
    from services.program_matching import describe_vehicle, match_program
    car = describe_vehicle(brand="Ram", model="3500", trim="Big Horn", year=2026, body_style="Pickup",
                           vin="3C63RRH" + letter + "0TG000000")
    assert (match_program(car, HD)["program"] or {}).get("id") == expected


def test_engine_in_the_vin_is_only_for_heavy_ram():
    from services.program_matching import heavy_ram_engine
    vin = "3C63RRHL0TG000000"
    assert heavy_ram_engine(vin, "3500") and not heavy_ram_engine(vin, "1500")
    assert not heavy_ram_engine(vin, "ProMaster Cargo Van 2500") and not heavy_ram_engine("3C63RRHL", "3500")


def test_3500_uses_its_own_residual_and_its_cab():
    lines = [("2500", "Crew Cab LWB 4WD", 36), ("3500", "Crew Cab SWB 4WD", 35), ("3500", "Crew Cab LWB 4WD", 37)]
    residuals = {"vehicles": [{"brand": "Ram", "model_year": 2026, "model_name": m, "trim": "Big Horn", "body_style": b,
                               "residual_percentages": {"60": n}} for m, b, n in lines]}
    rates = {"vehicles_2026": [{"brand": "Ram", "model": "Ram 2500/3500 Diesel Models (excl Chassis Cab Models)",
                                "lease_cash": 11000, "standard_rates": {"60": 8.99}, "alternative_rates": None}]}
    body = loans.hd_residual_body("Crew Cab", "4WD/4-Wheel Drive/4x4", "Long")
    assert body == "Crew Cab LWB 4WD" and loans.hd_residual_body("Mega", "4x2") == "Mega Cab 2WD"
    assert loans.hd_residual_body("Crew Cab", "4x4", "Short") == "Crew Cab SWB 4WD"
    assert loans.hd_residual_body("Crew Cab", "4x4") == "" and loans.hd_residual_body(None, None) == ""
    car = vehicle("H1", ("Ram", "3500", "Big Horn"), "dsl", 110568, body_style="Pickup", residual_body=body)
    row = loans.build([car], HD, rates, residuals, ())["rows"][0]
    assert row["residual_line"] == "3500 Big Horn Crew Cab LWB 4WD" and row["weekly"] > 0


def test_hd_body_comes_from_the_invoice_code():
    got = [loans.hd_body_from_code(c) for c in ("D28H92", "DJ7M81", "DJ7X91", "DJ2L62", "DT6H98", "", None)]
    assert got == ["Crew Cab LWB 4WD", "Mega Cab 4WD", "Crew Cab SWB 4WD", "Reg Cab 2WD", "", "", ""]


def _compass(altitude_cash):
    names = ("North", "North w/ Altitude Package (ADZ)")
    programs = [{"id": n, "brand": "Jeep", "model": "Compass", "trim": n, "year": 2026} for n in names]
    rates = {"vehicles_2026": [{"brand": "Jeep", "model": f"Compass {n}", "lease_cash": c, "standard_rates": {"60": 8.99},
                                "alternative_rates": None} for n, c in zip(names, (6000, altitude_cash))]}
    residuals = {"vehicles": [{"brand": "Jeep", "model_year": 2026, "model_name": "Compass", "trim": "North",
                               "body_style": "4D Utility 4WD", "residual_percentages": {"60": 30}}]}
    car = vehicle("C1", ("Jeep", "Compass", "North"), None, 48408)
    car["program_match"]["candidate_ids"] = list(reversed(names))
    return loans.build([car], programs, rates, residuals, ())["rows"][0]


def test_two_equivalent_lines_are_not_a_missing_program():
    row = _compass(6000)
    assert row["weekly"] > 0 and row["program"] == "Jeep Compass North 2026"


def test_two_different_lines_are_named_never_chosen():
    row = _compass(7500)
    assert "weekly" not in row and row["issue"].startswith("Plusieurs programmes possibles") and "Altitude" in row["issue"]


def test_invoice_code_wins_over_the_site_code():
    from routers.inventory import _vehicle_for_matching
    car = {"brand": "Jeep", "model": "Wrangler 4-Door", "trim": "Sport S", "year": 2026, "model_code": "JLJL72"}
    assert _vehicle_for_matching(car, [])["code"] == "JLJL72"
    assert _vehicle_for_matching({**car, "invoice_code": "JLJL74"}, [])["code"] == "JLJL74"


# === Vrais noms et numéros de programme (Daniel, 22 déc. 2026) ===

def _named_build(rate_extra=None, program_extra=None):
    rates = json.loads(json.dumps(RATES))
    rates["vehicles_2027"][2].update({"lease_cash": 2500, **(rate_extra or {})})
    programs = json.loads(json.dumps(PROGRAMS))
    programs[2].update({"bonus_cash": 2000, **(program_extra or {})})
    rows = loans.build([vehicle("46102", ("Ram", "1500", "TRX"), "trx", 90000)], programs, rates, RESIDUALS, ())["rows"]
    return rows[0]


def test_rebates_carry_the_program_number_and_name_of_the_pdf():
    row = _named_build({"lease_cash_program": {"code": "262QLB", "name": "Lease Cash"}},
                       {"bonus_cash_program": {"code": "2618H1", "name": "Holiday Bonus Cash"}})
    assert [(r["label"], r["amount"]) for r in row["rebates"]] == [
        ("262QLB Lease Cash", 2500), ("2618H1 Holiday Bonus Cash", 2000)]
    d = row["details"]
    assert d["lease_cash_lines"] == [{"label": "262QLB Lease Cash", "amount": 2500}]
    assert d["after_tax_lines"] == [{"label": "2618H1 Holiday Bonus Cash", "amount": 2000}]
    assert d["before_tax_lines"] == []
    assert sum(x["amount"] for x in d["after_tax_lines"]) == d["rebates_after_tax"]
    assert sum(x["amount"] for x in d["lease_cash_lines"]) == d["lease_cash"]
    assert d["without_code"] == []


def test_a_pdf_rebate_without_its_number_is_flagged_never_silent():
    d = _named_build()["details"]
    assert d["without_code"] == ["Lease cash", "Bonus Cash du programme"]
    half = _named_build({"lease_cash_program": {"code": "262QLB", "name": "Lease Cash"}})["details"]
    assert half["without_code"] == ["Bonus Cash du programme"]
    # Un rabais ajouté par l'admin (subvention) n'a pas de numéro de programme : ce n'est pas un oubli.
    fiat = build([vehicle("F1", ("Fiat", "500e", "BEV"), "fiat", 42000)])["F1"]["details"]
    assert fiat["after_tax_lines"] and all("ubvention" not in x for x in fiat["without_code"])


def test_bonus_name_can_come_from_the_lease_line_and_old_deposits_keep_the_general_name():
    row = _named_build({"bonus_cash_program": {"code": "2618H1", "name": "Holiday Bonus Cash"}})
    assert row["rebates"][-1]["label"] == "2618H1 Holiday Bonus Cash"
    old = _named_build()
    assert [r["label"] for r in old["rebates"]] == ["Lease cash", "Bonus Cash du programme"]
    assert loans.program_label({"code": "26AQLB", "name": ""}, "x") == "26AQLB"
    assert loans.program_label(None, "Lease cash") == "Lease cash"


def test_program_number_is_read_above_its_own_column():
    from services.landscape_reader import _money_columns

    def word(text, x, top):
        return {"text": text, "x0": x, "x1": x + 10, "top": top}

    groups = {"kind": "lease", "top": 115, "standard": [270.0, 440.0], "alternative": [510.0, 680.0]}
    words = [word("262QLB", 336, 49),                       # titre de la page : loin de toute colonne
             word("262QLB", 180.6, 82.6), word("261QLB", 231.7, 82.6), word("26AQLB", 473.3, 82.6),
             word("2618", 706, 82.6), word("Bonus", 698, 69), word("Cash*", 708, 69),
             word("BEFORE", 176.8, 131.6), word("BEFORE", 227.9, 131.6), word("BEFORE", 469.7, 131.6),
             word("AFTER", 699.7, 131.6)]
    columns = {c["field"]: c.get("code") for c in _money_columns(words, groups)}
    assert columns == {"lease_cash": "262QLB", "standard_rate_lease_cash": "261QLB",
                       "alt_lease_cash": "26AQLB", "bonus_cash": None}


def test_daily_run_reads_the_invoices_so_a_truck_not_yet_on_the_site_has_its_price(monkeypatch):
    """Stock 47038 (Daniel, 28 déc. 2026) : numéro tapé à la main, pas encore sur le site, « Prix 0 $ ».
    Le calcul du jour tournait sans nom de compte : la lecture des factures était refusée sans bruit."""
    import asyncio
    from services import dealerconnect_inventory as dc, etv_link, etv_loans, invoice_costs, stock_numbers
    from services.shared_inventory import SHARED_OWNER, calc_price

    class Users:
        async def find_one(self, *_a, **_k):
            return None

    class Db:
        users = Users()

    monkeypatch.setenv("CALCAUTO_LINK_SECRET", "s" * 40)
    for settings in ({"_id": "kennebec"}, {"_id": "kennebec", "username": "martin"}):
        user = asyncio.run(etv_loans._user_for(Db(), settings))
        assert user["etv_username"] == (settings.get("username") or "admin") and user["etv_role"] == "admin"
        assert etv_link.dossiers_request(user)["params"]["dealer"] == "kennebec"   # plus de refus silencieux
        assert invoice_costs.may_see(user)

    vin = "3C6UR5TL0VG417099"
    found = {vin: {"vin": vin, "msrp": 128095, "cost": 1, "year": 2027, "model_code": "DJ7X91", "stage": "en_stock"}}
    rows = invoice_costs.complete([{"vin": vin, "year": 2027, "model_code": "DJ7X91", "stage": "en_stock"}], found)
    cards = dc.cards(rows, [], SHARED_OWNER, {})
    stock_numbers.apply(cards, {vin: "47038"})
    card = {**cards[0], **calc_price(cards[0])}
    row = loans.build([card], PROGRAMS, RATES, RESIDUALS, (), shared_owner=SHARED_OWNER)["rows"][0]
    assert (row["stock"], row["price"], row["price_confirmed"]) == ("47038", 128095, True)
    assert "Prix du véhicule manquant" not in (row.get("issue") or "")

    without = dc.cards(invoice_costs.complete([{"vin": vin, "year": 2027}], {}), [], SHARED_OWNER, {})
    assert without[0]["pdsf"] == 0      # sans la facture, c'était bien 0 $
