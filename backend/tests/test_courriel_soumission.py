"""Courriel de soumission : échange, montants, rien d'injecté, et jamais la facture DealerConnect."""
import os
import re
import sys
from types import SimpleNamespace

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
from services import quote_email as q  # noqa: E402

TRADE = {"client": "Client Essai", "year": "2020", "make": "Ram", "model": "1500", "trim": "Sport",
         "vin": "1C6SRFLT0LN000000", "color": "Gris granit", "km": 85000}
SENDER = {"dealer": "Concession Essai", "name": "Conseiller Essai", "phone": "418 555-0100"}


def request(**over):
    comp = {"term_months": 72, "option1_rate": 6.99, "option1_biweekly": 512.34, "option1_total": 79925,
            "principal_option1": 65000, "option2_rate": 1.99, "option2_biweekly": 498.1, "option2_total": 77704,
            "principal_option2": 70500, "best_option": "2", "savings": 2221}
    base = dict(client_name="Client Essai", vehicle_price=74685, selected_term=72, selected_option="2",
                payment_frequency="biweekly", listing_url="https://www.exemple.test/fiche",
                vehicle_info={"brand": "Ram", "model": "1500", "trim": "Big Horn Crew Cab 4x4", "year": 2027, "stock_no": "47008"},
                calculation_results={"consumer_cash": 5000, "after_tax_rebates": [{"label": "Fidélité", "amount": 1000}],
                                     "comparisons": [comp]},
                fees={"frais_dossier": 259.95, "taxe_pneus": 15}, trade_in={"valeur_echange": 28500, "montant_du": 12450},
                trade_vehicle=TRADE, lease_data={"term": 48, "km_per_year": 18000, "residual_pct": 52, "residual_value": 38836,
                "km_adjustment": 2, "best_lease": "standard", "standard": {"rate": 4.99, "lease_cash": 1500, "biweekly": 389.5, "total": 40508},
                "alternative": {"rate": 2.99, "lease_cash": 0, "biweekly": 401.2, "total": 41725}},
                rates_table={"option1_rates": {"rate_60": 6.49, "rate_72": 6.99}, "option2_rates": {"rate_60": 0.99, "rate_72": 1.99}})
    return SimpleNamespace(**{**base, **over})


def text(**over):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", q.build(request(**over), SENDER)).replace(" ", " "))


def test_echange_complet():
    got = text()
    for part in ("2020 Ram 1500 Sport", "1C6SRFLT0LN000000", "Gris granit", "85 000 km", "28 500 $", "12 450,00 $"):
        assert part in got, part


def test_sans_echange_rien():
    assert "Votre échange" not in text(trade_in={}, trade_vehicle=TRADE)


def test_valeur_entree_a_la_main_sans_vehicule():
    got = text(trade_vehicle=None)
    assert "Votre échange" in got and "28 500 $" in got and "Numéro de série" not in got


def test_paiement_de_l_option_choisie():
    assert re.search(r"498,10 \$ Aux 2 semaines · 72 mois · 1,99 %", text())
    assert re.search(r"512,34 \$ Aux 2 semaines · 72 mois · 6,99 %", text(selected_option="1"))


def test_une_seule_option_et_pas_de_location():
    r = request(lease_data=None)
    r.calculation_results["comparisons"][0].update(option2_rate=None, option2_biweekly=None)
    got = q.build(r, SENDER)
    assert "Option 2" not in got and "Location" not in got and "AVANTAGEUX" not in got


def test_champs_vides_sans_erreur():
    assert "eTradeValue" in q.build(request(client_name="", calculation_results={}, fees={}, trade_in={}, trade_vehicle=None,
                                            lease_data=None, rates_table={}, listing_url=""), {})


def test_texte_recu_echappe():
    bad = "<script>x</script>"
    html = q.build(request(client_name=bad, trade_vehicle={k: bad for k in TRADE},
                           vehicle_info={k: bad for k in ("brand", "model", "trim", "year", "stock_no")}),
                   {k: bad for k in SENDER}, vin="x")
    assert "<script>" not in html


def test_logo_joint():
    assert f"cid:{q.LOGO_CID}" in q.build(request(), SENDER)
    with open(os.path.join(BACKEND, "assets", "etradevalue.jpg"), "rb") as f:
        assert f.read(3) == b"\xff\xd8\xff"


def test_la_facture_dealerconnect_ne_part_jamais_au_client():
    for path in ("services/quote_email.py", "routers/email.py", "services/submission_sheet.py", "services/window_sticker.py"):
        with open(os.path.join(BACKEND, path), encoding="utf-8") as f:
            source = f.read()
        assert "dealer_invoice" not in source and "dealer-invoice" not in source, path
    got = q.build(request(vehicle_info={"brand": "Ram", "invoice": {"cost": 91724}, "net_cost": 91724}), SENDER)
    assert "91" + " " + "724" not in got and "91724" not in got


FULL = {**SENDER, "email": "conseiller@exemple.test", "photo": "https://img.test/p.jpg", "logo": "https://img.test/l.png"}


def test_logo_a_gauche_conseiller_a_droite_avant_la_banniere():
    got = q.build(request(), FULL)
    marks = ["https://img.test/l.png", "Conseiller Essai", 'href="tel:4185550100"',
             'href="mailto:conseiller@exemple.test"', "https://img.test/p.jpg", f"cid:{q.LOGO_CID}"]
    places = [got.index(m) for m in marks]
    assert places == sorted(places)


def test_sans_photo_ni_logo_le_nom_de_la_concession():
    got = q.identity_html(SENDER)
    assert "<img" not in got and "Concession Essai" in got
    assert q.identity_html({}) == ""


def test_image_douteuse_refusee():
    for bad in ("http://x.test/a.jpg", "javascript:alert(1)", 'https://x.test/"onerror="a', "https://a@x.test/a"):
        assert "<img" not in q.identity_html({**FULL, "photo": bad, "logo": bad}), bad


def test_avant_taxes_en_gros_taxes_incluses_dessous():
    """2 déc. 2026 : le montant annoncé en gros est avant taxes, au financement comme à la location."""
    r = request(selected_option="1")
    r.calculation_results["comparisons"][0].update(option1_taxes=13000, option2_taxes=14100)
    r.lease_data["standard"]["biweekly_before_tax"] = 338.77
    got = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", q.build(r, SENDER)).replace(" ", " "))
    # 512,34 $ × (65 000 − 13 000) ÷ 65 000 = 409,87 $
    assert re.search(r"409,87 \$ Aux 2 semaines, avant taxes · 72 mois · 6,99 % Taxes incluses : 512,34 \$", got)
    assert "Taxes incluses 512,34 $" in got and "Taxes incluses 498,10 $" in got
    assert re.search(r"338,77 \$ Taxes incluses 389,50 \$", got)
