"""Courriel de soumission d'eTradeValue. Fonctions pures : aucune lecture ni envoi ici.

Tableaux et styles en ligne seulement : Outlook et Gmail ignorent le reste.
Tout texte reçu est échappé.
"""
import html
from typing import Any, Dict, List, Optional

from services.etv_link import image_url
from services.submission_sheet import listing_link_html
from services.window_sticker import generate_window_sticker_html

LOGO_CID = "etradevalue"
NAVY, GOLD, INK, MUTED, LINE, SOFT, GREEN = "#0a0f1c", "#c9a227", "#151b2b", "#6b7280", "#e7e3d8", "#faf8f2", "#0b6b43"
FONT = "font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;"
SERIF = "font-family:Georgia,'Times New Roman',serif;"
NBSP = " "
NOTICE = ("Les montants de paiements présentés dans cette soumission sont fournis à titre indicatif seulement et ne "
          "constituent en aucun cas une offre de financement ou de location officielle. Les versements réels peuvent "
          "différer en fonction de l'évaluation de crédit, des programmes en vigueur au moment de la transaction, des "
          "ajustements de résiduel et des frais applicables. Le concessionnaire et ses représentants ne peuvent être tenus "
          "responsables de toute erreur de calcul ou d'écart entre la présente estimation et les conditions finales du "
          "contrat. Toute transaction est sujette à l'approbation du crédit par l'institution financière.")


def esc(value: Any) -> str:
    return html.escape(str(value if value is not None else "").strip(), quote=True)


def num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def money(value: Any, digits: int = 0) -> str:
    return f"{num(value):,.{digits}f}".replace(",", NBSP).replace(".", ",") + f"{NBSP}$"


def rate(value: Any) -> str:
    return f"{num(value):g}".replace(".", ",") + f"{NBSP}%"


def row(label: str, value: str, strong: bool = False, good: bool = False) -> str:
    weight = "700" if strong else "500"
    color = GREEN if good else INK
    return (f'<tr><td style="{FONT}padding:9px 0;border-bottom:1px solid {LINE};font-size:14px;color:{MUTED};">{label}</td>'
            f'<td align="right" style="{FONT}padding:9px 0;border-bottom:1px solid {LINE};font-size:14px;'
            f'font-weight:{weight};color:{color};white-space:nowrap;">{value}</td></tr>')


def section(title: str, body: str) -> str:
    if not body:
        return ""
    return (f'<tr><td style="padding:28px 32px 0;"><div style="{FONT}font-size:11px;letter-spacing:2px;'
            f'text-transform:uppercase;color:{GOLD};font-weight:700;padding-bottom:8px;">{title}</div>{body}</td></tr>')


def table(rows: List[str]) -> str:
    rows = [r for r in rows if r]
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(rows)}</table>'
            if rows else "")


def trade_rows(trade: Dict[str, Any], vehicle: Optional[Dict[str, Any]]) -> List[str]:
    """L'échange : le véhicule de l'évaluation, puis les montants. Rien sans valeur ni solde."""
    value, owed = num(trade.get("valeur_echange")), num(trade.get("montant_du"))
    if value <= 0 and owed <= 0:
        return []
    v = vehicle if isinstance(vehicle, dict) else {}
    name = " ".join(x for x in (esc(v.get(k)) for k in ("year", "make", "model", "trim")) if x)
    km = num(v.get("km"))
    return [row("Votre véhicule", name, strong=True) if name else "",
            row("Numéro de série", esc(v.get("vin"))) if v.get("vin") else "",
            row("Couleur", esc(v.get("color"))) if v.get("color") else "",
            row("Kilométrage", money(km).replace("$", "km")) if km > 0 else "",
            row("Valeur accordée", money(value), strong=True, good=True) if value > 0 else "",
            row("Solde dû, ajouté au financement", money(owed, 2)) if owed > 0 else ""]


def card(title: str, subtitle: str, amount: str, lines: List[str], best: bool) -> str:
    border = GOLD if best else LINE
    badge = (f'<span style="{FONT}font-size:10px;font-weight:700;letter-spacing:1px;color:{NAVY};background:{GOLD};'
             f'padding:3px 8px;border-radius:10px;">AVANTAGEUX</span>') if best else "&nbsp;"
    return (f'<td class="col" width="50%" valign="top" style="padding:6px;"><table role="presentation" width="100%" '
            f'cellpadding="0" cellspacing="0" style="border:1px solid {border};border-radius:10px;background:'
            f'{SOFT if best else "#ffffff"};"><tr><td style="padding:16px;{FONT}">'
            f'<div style="font-size:15px;font-weight:700;color:{INK};">{title}</div>'
            f'<div style="font-size:12px;color:{MUTED};padding-bottom:6px;">{subtitle}</div><div>{badge}</div>'
            f'<div style="{SERIF}font-size:27px;color:{INK};padding:10px 0 4px;white-space:nowrap;">{amount}</div>'
            + "".join(f'<div style="font-size:13px;color:{MUTED};line-height:20px;">{x}</div>' for x in lines if x)
            + "</td></tr></table></td>")


def cards(items: List[str]) -> str:
    items = [i for i in items if i]
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{"".join(items)}</tr></table>'
            if items else "")


def pay(option: Optional[Dict[str, Any]], freq: str, prefix: str = "", suffix: str = "") -> float:
    key = freq if freq in ("weekly", "biweekly") else "monthly"
    return num((option or {}).get(prefix + key + suffix))


def before_tax(payment: float, principal: Any, taxes: Any) -> float:
    """Versement de financement sans les taxes financées (2 déc. 2026) : proportionnel au capital."""
    cap, tax = num(principal), max(0.0, num(taxes))
    if payment <= 0 or cap <= 0 or tax <= 0:
        return payment
    return payment * max(0.0, cap - tax) / cap


def tax_line(before: float, included: float) -> str:
    """« Taxes incluses » sous le montant avant taxes ; rien si le montant sans taxes est inconnu."""
    return f"Taxes incluses {money(included, 2)}" if abs(before - included) >= 0.005 else ""


def lease_html(lease: Optional[Dict[str, Any]], freq: str, label: str) -> str:
    if not lease or not (lease.get("standard") or lease.get("alternative")):
        return ""
    both = bool(lease.get("standard") and lease.get("alternative"))

    def one(key, title):
        option = lease.get(key)
        if not option:
            return ""
        cash = num(option.get("lease_cash"))
        # Le montant en gros est avant taxes quand l'appli l'envoie (2 déc. 2026).
        included = pay(option, freq)
        before = pay(option, freq, suffix="_before_tax") or included
        return card(title, label + (", avant taxes" if before != included else ""), money(before, 2),
                    [tax_line(before, included), f"Taux {rate(option.get('rate'))}", f"Rabais location {money(cash)}" if cash > 0 else "",
                     f"Total {money(option.get('total'))}"], both and lease.get("best_lease") == key)

    residual = rate(lease.get("residual_pct"))
    adjust = num(lease.get("km_adjustment"))
    return table([row("Terme", f"{int(num(lease.get('term')))} mois"),
                  row("Kilométrage par an", money(lease.get("km_per_year")).replace("$", "km")),
                  row("Valeur résiduelle", f"{residual}{f' (+{rate(adjust)})' if adjust > 0 else ''} · {money(lease.get('residual_value'))}")]) + \
        cards([one("standard", "Taux standard"), one("alternative", "Taux alternatif")])


def rates_html(rates: Dict[str, Any], term: int, has_option1: bool, has_option2: bool) -> str:
    columns = [(n, (rates or {}).get(f"option{n}_rates") or {}) for n, shown in ((1, has_option1), (2, has_option2)) if shown]
    columns = [(n, values) for n, values in columns if values]
    if not columns:
        return ""
    head = "".join(f'<td align="right" style="{FONT}font-size:12px;color:{MUTED};padding:6px 10px;">Option {n}</td>' for n, _ in columns)
    out = [f'<tr><td style="{FONT}font-size:12px;color:{MUTED};padding:6px 10px;">Terme</td>{head}</tr>']
    for months in (36, 48, 60, 72, 84, 96):
        values = [v.get(f"rate_{months}") for _, v in columns]
        if all(v is None for v in values):
            continue
        chosen = months == term
        style = f"{FONT}font-size:14px;padding:8px 10px;border-top:1px solid {LINE};color:{INK};" + \
            (f"background:{SOFT};font-weight:700;" if chosen else "")
        out.append(f'<tr><td style="{style}">{months} mois</td>' + "".join(
            f'<td align="right" style="{style}">{rate(v) if v is not None else "–"}</td>' for v in values) + "</tr>")
    return table(out)


def identity_html(sender: Dict[str, Any]) -> str:
    """En-tête : logo de la concession à gauche, photo et coordonnées du conseiller à droite."""
    dealer, name = esc(sender.get("dealer")), esc(sender.get("name"))
    logo, photo = esc(image_url(sender.get("logo"))), esc(image_url(sender.get("photo")))
    phone, mail = esc(sender.get("phone")), esc(sender.get("email"))
    left = (f'<img src="{logo}" width="150" alt="{dealer}" style="display:block;width:100%;max-width:150px;height:auto;'
            f'border:0;{SERIF}font-size:17px;color:{INK};">' if logo
            else f'<div style="{SERIF}font-size:18px;color:{INK};">{dealer}</div>')
    link = f"color:{MUTED};text-decoration:none;"
    digits = "".join(c for c in str(sender.get("phone") or "") if c.isdigit() or c == "+")
    lines = [f'<div style="font-size:14px;font-weight:700;color:{INK};">{name}</div>' if name else "",
             f'<div><a href="tel:{digits}" style="{link}">{phone}</a></div>' if digits else "",
             f'<div style="word-break:break-all;"><a href="mailto:{mail}" style="{link}">{mail}</a></div>' if mail else ""]
    picture = (f'<td width="56" valign="middle" style="padding-left:10px;"><img src="{photo}" width="56" height="56" alt="" '
               f'style="display:block;width:56px;height:56px;border-radius:28px;border:2px solid {GOLD};object-fit:cover;"></td>'
               if photo else "")
    if not dealer and not logo and not any(lines):
        return ""
    return (f'<tr><td style="padding:16px 18px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
            f'<td width="38%" valign="middle">{left}</td><td align="right" valign="middle" style="padding-left:8px;{FONT}'
            f'font-size:12px;line-height:18px;color:{MUTED};">{"".join(lines)}</td>{picture}</tr></table></td></tr>')


def build(request: Any, sender: Dict[str, Any], vin: str = "", sticker_images: Optional[list] = None,
          sticker_url: Optional[str] = None, sticker_pdf: Optional[bytes] = None) -> str:
    vehicle, calc, fees = request.vehicle_info or {}, request.calculation_results or {}, request.fees or {}
    term, freq = request.selected_term, request.payment_frequency
    label = {"weekly": "Par semaine", "biweekly": "Aux 2 semaines"}.get(freq, "Par mois")
    comparisons = calc.get("comparisons") or [{}]
    comp = next((c for c in comparisons if c.get("term_months") == term), comparisons[0]) or {}
    cash, alt_cash = num(calc.get("consumer_cash")), num(calc.get("alternative_consumer_cash"))
    pay1, pay2 = pay(comp, freq, "option1_"), pay(comp, freq, "option2_")
    has1 = pay1 > 0
    has2 = comp.get("option2_rate") is not None and pay2 > 0
    best = str(comp.get("best_option") or "1") if has1 and has2 else ("2" if has2 else "1")
    chosen = request.selected_option if (request.selected_option == "2" and has2) or (request.selected_option == "1" and has1) else best
    main, main_rate = (pay2, comp.get("option2_rate")) if chosen == "2" else (pay1, comp.get("option1_rate"))
    # Avant taxes en gros, taxes incluses dessous (2 déc. 2026) ; sans les taxes envoyées, comme avant.
    bt1 = before_tax(pay1, comp.get("principal_option1"), comp.get("option1_taxes"))
    bt2 = before_tax(pay2, comp.get("principal_option2"), comp.get("option2_taxes"))
    main_bt = bt2 if chosen == "2" else bt1

    def rebates(key, fallback):
        return [(esc(r.get("label") or fallback), num(r.get("amount"))) for r in calc.get(key) or [] if num(r.get("amount")) > 0]

    before, after = rebates("before_tax_rebates", "Rabais"), rebates("after_tax_rebates", "Bonus Cash")
    if not after and num(calc.get("bonus_cash")) > 0:
        after = [("Bonus Cash", num(calc.get("bonus_cash")))]
    fee = lambda key, text: row(text, money(fees.get(key), 2)) if num(fees.get(key)) > 0 else ""
    program_cash = alt_cash if chosen == "2" else cash
    details = table([
        row("Prix du véhicule", money(request.vehicle_price), strong=True),
        row("Rabais (avant taxes)", "−" + money(program_cash), good=True) if program_cash > 0 else "",
        *[row(f"{t} (avant taxes)", "−" + money(a), good=True) for t, a in before],
        *[row(f"{t} (après taxes)", "−" + money(a), good=True) for t, a in after],
        fee("frais_dossier", "Frais de dossier"), fee("taxe_pneus", "Taxe sur les pneus"), fee("frais_rdprm", "RDPRM"),
        fee("assurance_pare_brise", "Assurance pare-brise"), fee("frais_divers", "Frais divers"),
        row("Terme", f"{term} mois", strong=True)])
    options = cards([
        card("Option 1", "Rabais et taux standard", money(bt1, 2),
             [label + (", avant taxes" if bt1 != pay1 else ""), tax_line(bt1, pay1), f"Taux {rate(comp.get('option1_rate'))}", f"Capital financé {money(comp.get('principal_option1'))}",
              f"Total {money(comp.get('option1_total'))}"], has2 and best == "1") if has1 else "",
        card("Option 2", "Rabais et taux réduit" if alt_cash > 0 else "Taux réduit", money(bt2, 2),
             [label + (", avant taxes" if bt2 != pay2 else ""), tax_line(bt2, pay2), f"Taux {rate(comp.get('option2_rate'))}", f"Capital financé {money(comp.get('principal_option2'))}",
              f"Total {money(comp.get('option2_total'))}"], has1 and best == "2") if has2 else ""])
    savings = num(comp.get("savings"))
    if has1 and has2 and savings > 0:
        options += (f'<div style="{FONT}font-size:13px;color:{GREEN};padding:8px 6px 0;">L\'option {best} vous fait économiser '
                    f'<b>{money(savings)}</b> sur le coût total.</div>')

    dealer, advisor, phone = esc(sender.get("dealer")), esc(sender.get("name")), esc(sender.get("phone"))
    title = " ".join(x for x in (esc(vehicle.get(k)) for k in ("year", "brand", "model")) if x)
    trim = esc(vehicle.get("trim"))
    ids = " · ".join(x for x in (f"Inventaire {esc(vehicle.get('stock_no'))}" if vehicle.get("stock_no") else "",
                                 f"NIV {esc(vin)}" if vin else "") if x)
    first = esc((request.client_name or "").split(" ")[0] if (request.client_name or "").strip() else "")
    contact = " · ".join(x for x in (dealer, phone) if x)
    links = listing_link_html(request.listing_url)
    sticker = generate_window_sticker_html(esc(vin), sticker_images or [], esc(sticker_url), sticker_pdf) if vin else ""
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light"><title>Votre soumission</title>
<style>@media only screen and (max-width:520px){{.col{{display:block!important;width:100%!important;box-sizing:border-box}}}}</style></head>
<body style="margin:0;padding:0;background:#eceae4;">
<div style="display:none;max-height:0;overflow:hidden;">{title} · {money(main_bt, 2)} {label.lower()}{' avant taxes' if main_bt != main else ''}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eceae4;"><tr><td align="center" style="padding:24px 10px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:620px;background:#ffffff;border-radius:14px;overflow:hidden;">
{identity_html(sender)}
<tr><td align="center" style="background:{NAVY};"><img src="cid:{LOGO_CID}" width="620" alt="eTradeValue" style="display:block;width:100%;max-width:620px;height:auto;border:0;color:{GOLD};{SERIF}font-size:24px;"></td></tr>
<tr><td style="background:{NAVY};border-top:3px solid {GOLD};padding:34px 32px;" align="center">
<div style="{FONT}font-size:11px;letter-spacing:3px;color:{GOLD};text-transform:uppercase;">Votre soumission</div>
<div style="{SERIF}font-size:30px;line-height:38px;color:#ffffff;padding-top:12px;">{title}</div>
{f'<div style="{FONT}font-size:15px;color:#d7d3c6;padding-top:4px;">{trim}</div>' if trim else ''}
{f'<div style="{FONT}font-size:12px;color:#9aa3b1;padding-top:8px;">{ids}</div>' if ids else ''}
<div style="{SERIF}font-size:42px;color:{GOLD};padding-top:22px;">{money(main_bt, 2)}</div>
<div style="{FONT}font-size:14px;color:#d7d3c6;">{label}{', avant taxes' if main_bt != main else ''} · {term} mois · {rate(main_rate)}</div>
{f'<div style="{FONT}font-size:14px;font-weight:700;color:#ffffff;padding-top:4px;">Taxes incluses : {money(main, 2)}</div>' if main_bt != main else ''}</td></tr>
<tr><td style="padding:28px 32px 0;{FONT}font-size:15px;line-height:24px;color:{INK};">Bonjour{' ' + first if first else ''},<br>
Merci de votre confiance. Voici la soumission préparée pour vous{' par <b>' + advisor + '</b>' if advisor else ''}.</td></tr>
{section("Votre échange", table(trade_rows(request.trade_in or {}, request.trade_vehicle)))}
{section("Le détail", details)}
{section("Vos options de financement", options)}
{section("Location", lease_html(request.lease_data, freq, label))}
{section("Taux selon le terme", rates_html(request.rates_table, term, has1, has2))}
<tr><td style="padding:20px 32px 0;">{links}{sticker}</td></tr>
<tr><td align="center" style="padding:30px 32px 26px;"><div style="{SERIF}font-size:19px;color:{INK};">{advisor or dealer or 'eTradeValue'}</div>
<div style="{FONT}font-size:13px;color:{MUTED};padding-top:4px;">{contact if advisor else phone}</div></td></tr>
<tr><td style="background:{NAVY};padding:22px 32px;{FONT}font-size:11px;line-height:17px;color:#9aa3b1;"><b style="color:#d7d3c6;">Avis important.</b> {NOTICE}
<div style="color:{GOLD};padding-top:12px;text-align:center;">CalcAuto, par eTradeValue</div></td></tr>
</table></td></tr></table></body></html>"""
