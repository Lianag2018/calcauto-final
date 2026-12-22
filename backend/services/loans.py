"""Page « Loans » : la location la moins chère de chaque véhicule neuf de l'inventaire.

Pour chaque véhicule : la ligne de programme déjà associée par l'inventaire, la ligne de
location et la ligne du guide résiduel (mêmes choix que le calculateur, voir
lease_lookup.py), puis tous les termes et kilométrages de la fiche résiduelle, au taux
alternatif et au taux standard avec Lease Cash. Le paiement à la semaine avant taxes le
plus bas est gardé ; le paiement de l'autre option est donné pour comparer.

Rabais :
- Lease Cash de la ligne de location (taux standard : Lease Cash + Lease Cash du taux
  standard ; taux alternatif : Alternative Lease Cash).
- Offres spéciales du programme permises en location (type de vente « L ») et dont la
  condition couvre le véhicule. Une offre de fidélité (clientèle visée) est montrée à part,
  jamais incluse : le conseiller la coche seulement si le client y a droit. Une offre sans
  clientèle visée (ex. 2618H1, boni des Fêtes) s'applique à tous.
- Rabais ajoutés par l'admin (ex. subvention gouvernementale), par marque, modèle et année.
- Rabais mis par la concession elle-même sur son site (`rabais_concession`, 21 déc. 2026) : avant
  taxes, en plus du lease cash, comme le site le fait en location. Les rabais du fabricant affichés
  sur le site n'y sont pas : ils viennent déjà du programme.
- Jamais le crédit de livraison (Delivery Credit).

Taxe de luxe : sauf camions lourds (2500 à 5500, châssis-cabine), base = prix + frais de
dossier + 77,65 $ (frais TAQ) − lease cash, comme la feuille validée le 18 déc. 2026.

Fonctions pures : aucune lecture ni écriture de base ici.
"""
import re
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from services.lease_lookup import (find_rate_entry, find_residual_vehicle, is_luxury_tax_exempt, km_adjustment,
                                   lease_cash_for, luxury_tax, residual_candidates)
from services.lease_math import pmt_advance

FRAIS_DOSSIER = 259.95
TAQ_FEE_IN_LUX_BASE = 77.65
KM_OPTIONS = (12000, 18000, 24000)
STAGE_LABELS = {"en_stock": "En stock (DealerConnect)", "en_route": "En transit",
                "en_construction": "En construction", "commande": "Commandé (planifié)"}
# Une fiche entrée à la main et pas touchée depuis ce nombre de jours n'est plus crue.
MANUAL_STALE_DAYS = 45
DAY_OF_MONTH = 17
DELAY_AFTER_DEPOSIT = timedelta(days=1)
# Prix et rabais du site changent sans dépôt de PDF : au moins un calcul par jour (21 déc. 2026).
MAX_AGE = timedelta(days=1)


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _low(value: Any) -> str:
    return str(value or "").lower()


# === Offres spéciales ===

def is_loyalty(offer: Dict[str, Any]) -> bool:
    """Offre sous condition, jamais incluse d'office : clientèle (fidélité, conquête) ou véhicule sur la
    liste de NIV du concessionnaire (ex. 2634N1, Ram 1500 Sport ou Rebel à sièges en cuir)."""
    return (_low(offer.get("eligible_customers")).strip() not in ("", "all") or bool(offer.get("vin_list"))
            or "loyalty" in _low(offer.get("name")))


def _allows_lease(offer: Dict[str, Any]) -> bool:
    types = [str(t).upper() for t in (offer.get("sale_types") or [])]
    return not types or "L" in types


def _excluded_words(condition: str) -> List[str]:
    found = re.search(r"\b(?:excluding|excludes|excl\.?|non)\s+([^)]*)", _low(condition))
    if not found:
        return []
    return [w for w in re.split(r"[^a-z0-9]+", found.group(1)) if len(w) > 2 and w not in {"models", "model", "and"}]


def offer_covers(offer: Dict[str, Any], vehicle: Dict[str, Any]) -> bool:
    """La condition écrite de l'offre exclut-elle cette version ? (ex. « excluding Tradesman »)."""
    words = set(re.split(r"[^a-z0-9]+", _low(f"{vehicle.get('trim')} {vehicle.get('model')}")))
    return not any(w in words for w in _excluded_words(offer.get("condition") or ""))


def program_offers(program: Dict[str, Any], vehicle: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    out = {"all": [], "loyalty": []}
    for offer in program.get("special_offers") or []:
        amount = _num(offer.get("amount"))
        if amount <= 0 or not _allows_lease(offer) or not offer_covers(offer, vehicle):
            continue
        item = {"code": str(offer.get("code") or ""), "label": str(offer.get("name") or "Rabais"), "amount": amount,
                "after_tax": str(offer.get("tax") or "after").lower() != "before",
                "condition": str(offer.get("eligible_customers") or offer.get("condition") or "")[:240], "pdf": True}
        out["loyalty" if is_loyalty(offer) else "all"].append(item)
    return out


# Rabais connus appliqués d'office (18 déc. 2026, Daniel : « pas les bons chiffres » — la page
# oubliait la subvention que la feuille de décembre comptait). Une règle enregistrée avec le même
# libellé, ou une « subvention » enregistrée pour la même marque et le même modèle, la remplace
# (montant changé ou désactivée dans « Rabais ajoutés ») : jamais deux fois.
DEFAULT_RULES = (
    {"label": "Subvention gouvernementale (véhicule électrique)", "brand": "Fiat", "model": "500e", "year": "",
     "amount": 7000.0, "after_tax": True, "active": True},
)


def with_default_rules(rules: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    stored = list(rules or [])
    taken = {(_low(r.get("brand")), _low(r.get("model"))) for r in stored if isinstance(r, dict)
             and ("subvention" in _low(r.get("label")) or _low(r.get("label")) in {_low(d["label"]) for d in DEFAULT_RULES})}
    return stored + [dict(r) for r in DEFAULT_RULES if (_low(r["brand"]), _low(r["model"])) not in taken]


def manual_rebates(rules: Iterable[Dict[str, Any]], vehicle: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Rabais ajoutés par l'admin (subvention, etc.) : marque, modèle (contenu), année facultative."""
    out = []
    for rule in rules or []:
        if not rule.get("active", True) or _num(rule.get("amount")) <= 0:
            continue
        if rule.get("brand") and _low(rule["brand"]) != _low(vehicle.get("brand")):
            continue
        if rule.get("model") and _low(rule["model"]) not in _low(f"{vehicle.get('model')} {vehicle.get('trim')}"):
            continue
        if rule.get("year") and str(rule["year"]) != str(vehicle.get("year")):
            continue
        out.append({"code": "", "label": str(rule.get("label") or "Rabais ajouté"), "amount": _num(rule["amount"]),
                    "after_tax": rule.get("after_tax", True) is not False, "manual": True})
    return out


def site_rebate(vehicle: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Rabais additionnel de la concession affiché sur son site (jamais plus que le prix)."""
    amount = _num(vehicle.get("rabais_concession"))
    if amount <= 0 or amount >= max(_num(vehicle.get("calc_price")), _num(vehicle.get("pdsf"))):
        return []
    return [{"code": "", "label": "Rabais de la concession (site)", "amount": round(amount, 2), "after_tax": False}]


def has_rates(rates: Any) -> bool:
    return any(x is not None for x in (rates or {}).values())


def offer_key(offer: Dict[str, Any]) -> str:
    return f"{offer['code']}|{offer['label']}|{offer['amount']:g}"[:160]


def dealer_rebate_plan(amount: float, rate: Dict[str, Any]) -> Dict[str, Any]:
    """Comment compter le rabais de la concession (règles de Daniel, 21 déc. 2026).

    Taux standard seulement au programme : compté d'office. Dès qu'un taux réduit existe : la fiche
    montre chaque possibilité déjà calculée et l'admin coche la bonne ; sans choix, il n'est pas compté.
    `options` : (identifiant, plan, rabais de la concession compté) ; "" = rien de coché."""
    std, alt = has_rates(rate.get("standard_rates")), has_rates(rate.get("alternative_rates"))
    options = ([("std+", "Std", True)] if std else []) + ([("alt", "Alt", False), ("alt+", "Alt", True), ("", None, False)] if alt else [])
    return {"amount": amount, "mode": "ask" if alt else "auto", "options": options}


# === Calcul ===

def weekly_payment(price: float, pdsf: float, lease_cash: float, rate: float, term: int, residual_pct: float,
                   km: int, bonus_after_tax: float, rebate_before_tax: float, lux_applies: bool) -> Tuple[float, float]:
    """(paiement à la semaine avant taxes, taxe de luxe) — même formule que le calculateur."""
    lux = luxury_tax(price - rebate_before_tax + FRAIS_DOSSIER + TAQ_FEE_IN_LUX_BASE - lease_cash) if lux_applies else 0.0
    cap = price - rebate_before_tax + FRAIS_DOSSIER + lux - lease_cash
    net = cap - bonus_after_tax
    residual = pdsf * residual_pct / 100 - max(0, km - 24000) * (term / 12) * 0.12
    return max(0.0, pmt_advance(net, residual, rate, term, 52)), lux


def lease_breakdown(price: float, lease_cash: float, rate: float, term: int, residual_pct: float, km: int,
                    bonus_after_tax: float, rebate_before_tax: float, lux_applies: bool) -> Dict[str, float]:
    """Tous les montants du loan retenu, ligne par ligne (demande de Daniel, 18 déc. 2026)."""
    lux = luxury_tax(price - rebate_before_tax + FRAIS_DOSSIER + TAQ_FEE_IN_LUX_BASE - lease_cash) if lux_applies else 0.0
    cap = price - rebate_before_tax + FRAIS_DOSSIER + lux - lease_cash
    net = cap - bonus_after_tax
    residual = price * residual_pct / 100 - max(0, km - 24000) * (term / 12) * 0.12
    r2 = lambda x: round(x, 2)
    return {"price": r2(price), "rebates_before_tax": r2(rebate_before_tax), "fees": FRAIS_DOSSIER,
            "luxury_tax": r2(lux), "lease_cash": r2(lease_cash), "cap_cost": r2(cap),
            "rebates_after_tax": r2(bonus_after_tax), "net_cap_cost": r2(net),
            "residual_pct": residual_pct, "residual_value": r2(residual), "rate": rate, "term": term, "km": km,
            "monthly": r2(max(0.0, pmt_advance(net, residual, rate, term, 12))),
            "biweekly": r2(max(0.0, pmt_advance(net, residual, rate, term, 26))),
            "weekly": r2(max(0.0, pmt_advance(net, residual, rate, term, 52)))}


def _best(ctx: Dict[str, Any], bonus: float, before: float, option: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """`before` ne contient pas le rabais de la concession : `ctx["dealer"]` le donne plan par plan."""
    best = None
    for km in KM_OPTIONS:
        for term_key, pct in (ctx["residual"].get("residual_percentages") or {}).items():
            term = int(term_key)
            if not pct:
                continue
            adj = pct + km_adjustment(ctx["km_adj"], km, term)
            for name, rates, cash in (("Alt", ctx["rate"].get("alternative_rates"), ctx["alt_cash"]),
                                      ("Std", ctx["rate"].get("standard_rates"), ctx["std_cash"])):
                if option and name != option:
                    continue
                rate = (rates or {}).get(str(term))
                if rate is None:
                    continue
                rebate = before + ctx["dealer"][name]
                pay, lux = weekly_payment(ctx["price"], ctx["price"], cash, rate, term, adj, km, bonus, rebate,
                                          ctx["lux_applies"])
                if best is None or pay < best["weekly"] - 1e-9:
                    best = {"weekly": round(pay, 2), "option": name, "rate": rate, "term": term, "km": km,
                            "residual_pct": adj, "lease_cash": cash, "luxury_tax": lux, "before": rebate}
    return best


def _subsets(offers: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Avec et sans chaque rabais sous condition (3 au plus, pour garder la fiche légère)."""
    out: List[List[Dict[str, Any]]] = [[]]
    for offer in offers[:3]:
        out += [picked + [offer] for picked in out]
    return out


def program_label(program: Any, fallback: str) -> str:
    """« 262QLB Lease Cash » : numéro et nom du programme lus dans le PDF ; `fallback` quand un ancien
    dépôt ne les a pas retenus."""
    program = program if isinstance(program, dict) else {}
    code, name = str(program.get("code") or "").strip(), str(program.get("name") or "").strip()
    return f"{code} {name}".strip() if code or name else fallback


def _result(ctx: Dict[str, Any], bonuses: List[Dict[str, Any]], dealer: List[Dict[str, Any]],
            option: Optional[str] = None) -> Dict[str, Any]:
    """Meilleur paiement, ses rabais ligne par ligne et le détail complet du loan."""
    after = sum(o["amount"] for o in bonuses if o["after_tax"])
    before = sum(o["amount"] for o in bonuses if not o["after_tax"])
    best = _best(ctx, after, before, option)
    if not best:
        return {"weekly": None}
    rate, rebates = ctx["rate"], []
    if best["option"] == "Std":
        if rate.get("lease_cash"):
            rebates.append({"label": program_label(rate.get("lease_cash_program"), "Lease cash"),
                            "amount": _num(rate.get("lease_cash"))})
        if rate.get("standard_rate_lease_cash"):
            rebates.append({"label": program_label(rate.get("standard_rate_lease_cash_program"), "Lease cash du taux standard"),
                            "amount": _num(rate.get("standard_rate_lease_cash"))})
    elif best["lease_cash"]:
        rebates.append({"label": program_label(rate.get("alt_lease_cash_program"), "Lease cash du taux alternatif"),
                        "amount": best["lease_cash"]})
    lease_lines = [dict(r) for r in rebates]
    lease_programs = (("lease_cash_program", "standard_rate_lease_cash_program") if best["option"] == "Std"
                      else ("alt_lease_cash_program",))
    lease_coded = [bool((rate.get(k) or {}).get("code")) for k in lease_programs
                   if _num(rate.get(k[:-len("_program")]))]
    counted = (dealer if ctx["dealer"][best["option"]] else []) + bonuses
    named = [{"label": (o["code"] + " " if o["code"] else "") + o["label"], "amount": o["amount"],
              "manual": bool(o.get("manual")), "after_tax": bool(o["after_tax"])} for o in counted]
    rebates += [{k: x for k, x in r.items() if k != "after_tax"} for r in named]
    details = lease_breakdown(ctx["price"], best["lease_cash"], best["rate"], best["term"],
                              best["residual_pct"], best["km"], after, best["before"], ctx["lux_applies"])
    # Chaque montant du détail porte le nom et le numéro de son programme (Daniel, 22 déc. 2026).
    details["lease_cash_lines"] = lease_lines
    details["before_tax_lines"] = [{"label": r["label"], "amount": r["amount"]} for r in named if not r["after_tax"]]
    details["after_tax_lines"] = [{"label": r["label"], "amount": r["amount"]} for r in named if r["after_tax"]]
    # Rabais du PDF resté sans numéro de programme : jamais passé sous silence, la fiche le signale.
    details["without_code"] = ([r["label"] for r, ok in zip(lease_lines, lease_coded) if not ok]
                               + [o["label"] for o in counted if o.get("pdf") and not o["code"]])
    return {"weekly": best["weekly"], "option": "Alternatif" if best["option"] == "Alt" else "Standard",
            "rate": best["rate"], "term": best["term"], "km": best["km"], "residual_pct": best["residual_pct"],
            "luxury_tax": best["luxury_tax"], "rebates": rebates, "details": details,
            "rebates_total": round(sum(r["amount"] for r in rebates), 2)}


def vehicle_status(vehicle: Dict[str, Any]) -> str:
    if vehicle.get("source") == "dealerconnect":
        return vehicle.get("dc_stage") or "inconnu"
    return "stock"


def _is_stale_manual(vehicle: Dict[str, Any], shared_owner: str, now: datetime) -> bool:
    if vehicle.get("source") == "dealerconnect" or vehicle.get("owner_id") == shared_owner or vehicle.get("on_site"):
        return False
    when = vehicle.get("updated_at") or vehicle.get("created_at")
    if isinstance(when, str):
        try:
            when = datetime.fromisoformat(when.replace("Z", ""))
        except ValueError:
            return False
    return isinstance(when, datetime) and now - when > timedelta(days=MANUAL_STALE_DAYS)


def _trx_program(vehicle: Dict[str, Any], program: Dict[str, Any], programs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Ram 1500 avec l'ensemble 29Q ou le V8 6,2 L suralimenté (ESD) : programme TRX, pas RHO.
    L'ensemble 22Y (Hurricane HO) reste un RHO."""
    text = " ".join(str(vehicle.get(k) or "") for k in ("package", "description", "trim", "options_text")).upper()
    if "1500" not in str(vehicle.get("model") or "") or not re.search(r"\b29Q\b|\bESD\b|6[.,]2\s*L|\bTRX\b", text):
        return program
    trx = next((p for p in programs if p.get("brand") == program.get("brand") and str(p.get("year")) == str(
        vehicle.get("year")) and "TRX" in str(p.get("trim") or "").upper()), None)
    return trx or program


def _same_result(row: Dict[str, Any]) -> Dict[str, Any]:
    return {k: x for k, x in row.items() if k not in ("program", "rate_line", "residual_line")}


def hd_residual_body(cab: Any, drive: Any, bed: Any = "") -> str:
    """Carrosserie du guide résiduel d'un Ram 2500/3500, d'après le NIV décodé (« Crew Cab », « 4x4 », « Long »)."""
    cab, drive, bed = _low(cab), _low(drive), _low(bed)
    name = ("Mega Cab" if "mega" in cab else "Reg Cab" if "reg" in cab
            else f"Crew Cab {'LWB' if 'long' in bed else 'SWB'}" if "crew" in cab and bed in ("long", "short") else "")
    wheels = "4WD" if "4x4" in drive or "4wd" in drive else "2WD" if "4x2" in drive else ""
    return f"{name} {wheels}" if name and wheels else ""


def hd_body_from_code(code: Any) -> str:
    """Même carrosserie, lue dans le code de la facture : DJ7/D28 = 4x4, 91 = boîte courte, 92 = longue, 81 = Mega."""
    code = str(code or "").upper().strip()
    wheels = {"DJ7": "4WD", "D28": "4WD", "DJ2": "2WD", "D23": "2WD"}.get(code[:3], "")
    name = {"91": "Crew Cab SWB", "92": "Crew Cab LWB", "81": "Mega Cab", "62": "Reg Cab"}.get(code[4:], "")
    return f"{name} {wheels}" if name and wheels and len(code) == 6 else ""


def _program_row(v: Dict[str, Any], base: Dict[str, Any], program: Dict[str, Any], lease_rates: Dict[str, Any],
                 residuals: Dict[str, Any], km_adj: Any, rules: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Résultat d'un véhicule pour une ligne de programme."""
    year = program.get("year")
    rate = find_rate_entry(lease_rates.get(f"vehicles_{year}") or [], program.get("brand", ""),
                           program.get("model", ""), program.get("trim") or "")
    if not rate:
        return {**base, "program": _program_name(program), "issue": "Pas de taux de location SCI"}
    same_year = [r for r in residuals.get("vehicles") or [] if str(r.get("model_year")) == str(year)]
    pool = residual_candidates(same_year, program.get("brand", ""), program.get("model", ""),
                               program.get("trim") or "")
    if not pool:
        return {**base, "program": _program_name(program), "issue": "Pas de valeur résiduelle"}
    # La ligne « 2500/3500 » couvre deux camions : le résiduel du 3500 n'est pas celui du 2500.
    own = [r for r in pool if _low(r.get("model_name")).strip() == _low(v.get("model")).strip()]
    if own and _low(program.get("model")).strip() == "2500/3500":
        pool = own
    for test in (lambda r: _low(r.get("trim")) == _low(v.get("trim")).strip(),
                 lambda r: _low(r.get("body_style")) == _low(v.get("residual_body") or v.get("body_style"))):
        narrowed = [r for r in pool if test(r)]
        if narrowed and (v.get("trim") or v.get("body_style") or v.get("residual_body")):
            pool = narrowed
    residual = find_residual_vehicle(pool, program.get("brand", ""), program.get("model", ""),
                                     program.get("trim") or "",
                                     v.get("residual_body") or v.get("body_style") or "") or pool[0]
    offers = program_offers(program, v)
    extra = manual_rebates(with_default_rules(rules), v)
    dealer = site_rebate(v)
    plan = dealer_rebate_plan(dealer[0]["amount"], rate) if dealer else None
    bonuses = offers["all"] + extra
    program_bonus = _num(program.get("bonus_cash"))
    if program_bonus:
        # Nom et numéro du programme lus à l'import (« 2618… Holiday Bonus Cash »), sinon le nom général.
        named = next((p for p in (program.get("bonus_cash_program"), rate.get("bonus_cash_program"))
                      if isinstance(p, dict) and (p.get("code") or p.get("name"))), {})
        bonuses.append({"code": str(named.get("code") or "").strip(),
                        "label": str(named.get("name") or "").strip() or "Bonus Cash du programme",
                        "amount": program_bonus, "after_tax": True, "pdf": True})
    after = sum(o["amount"] for o in bonuses if o["after_tax"])
    before = sum(o["amount"] for o in bonuses if not o["after_tax"])
    ctx = {"price": base["price"], "rate": rate, "residual": residual, "km_adj": km_adj,
           "dealer": {"Std": plan["amount"] if plan and plan["mode"] == "auto" else 0, "Alt": 0},
           "alt_cash": lease_cash_for(rate, "alternative"), "std_cash": lease_cash_for(rate, "standard"),
           "lux_applies": not is_luxury_tax_exempt(v.get("model"), v.get("trim"), program.get("model"),
                                                   program.get("trim"))}
    best = _best(ctx, after, before)
    if not best:
        return {**base, "program": _program_name(program), "issue": "Aucun terme offert en location"}
    other = _best(ctx, after, before, "Std" if best["option"] == "Alt" else "Alt")
    # Sans les bonis ni la subvention ; le rabais de la concession reste.
    without = _best(ctx, 0, 0) if bonuses else None
    loyalty = offers["loyalty"]
    with_loyalty = _best(ctx, after + sum(o["amount"] for o in loyalty if o["after_tax"]),
                         before + sum(o["amount"] for o in loyalty if not o["after_tax"])) if loyalty else None
    # Sans rabais de la concession : seulement avec et sans les rabais sous condition du PDF pour ce produit.
    options = plan["options"] if plan else [("", None, False)] if loyalty else []
    possibilities = [
        {"id": oid, "offers": [offer_key(o) for o in picked], **_result(
            {**ctx, "dealer": {"Std": 0, "Alt": 0, **({name: plan["amount"]} if counted else {})}},
            bonuses + picked, dealer, name)}
        for oid, name, counted in options for picked in _subsets(loyalty)]
    return {**base, "program": _program_name(program), "rate_line": rate.get("model") or "",
            "residual_line": " ".join(str(residual.get(k) or "") for k in ("model_name", "trim", "body_style")).strip(),
            **_result(ctx, bonuses, dealer),
            "other_option": other and {"option": "Standard" if other["option"] == "Std" else "Alternatif",
                                       "weekly": other["weekly"], "rate": other["rate"], "term": other["term"],
                                       "km": other["km"]},
            "weekly_without_bonus": without["weekly"] if without else None,
            "loyalty": [{"label": (o["code"] + " " if o["code"] else "") + o["label"], "amount": o["amount"],
                         "condition": o["condition"], "key": offer_key(o)} for o in loyalty],
            "dealer_rebate": plan and {"amount": plan["amount"], "mode": plan["mode"]},
            "possibilities": possibilities,
            "weekly_with_loyalty": with_loyalty["weekly"] if with_loyalty else None}


def build(vehicles: List[Dict[str, Any]], programs: List[Dict[str, Any]], lease_rates: Dict[str, Any],
          residuals: Dict[str, Any], rules: Iterable[Dict[str, Any]], *, shared_owner: str = "",
          now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or datetime.utcnow()
    by_id = {p.get("id"): p for p in programs}
    km_adj = (residuals.get("km_adjustments") or {}).get("adjustments")
    rows, skipped = [], []
    seen = set()
    for v in vehicles:
        if _low(v.get("type") or "neuf") != "neuf" or _low(v.get("status") or "disponible") != "disponible":
            continue
        stock = str(v.get("stock_no") or "")
        if not stock or stock in seen:
            continue
        seen.add(stock)
        base = {"stock": stock, "year": v.get("year"), "brand": v.get("brand") or "", "model": v.get("model") or "",
                "trim": v.get("trim") or "", "vin": v.get("vin") or "", "status": vehicle_status(v),
                "status_label": STAGE_LABELS.get(vehicle_status(v), ""), "price": _num(v.get("calc_price")) or max(
                    _num(v.get("msrp")), _num(v.get("asking_price")), _num(v.get("pdsf"))),
                "price_confirmed": bool(v.get("pdsf_confirmed", True)), "photo": v.get("photo") or ""}
        if _is_stale_manual(v, shared_owner, now):
            skipped.append({**base, "reason": "Fiche entrée à la main, absente du site et de DealerConnect"})
            continue
        if base["price"] <= 0:                  # jamais « 0,00 $ / semaine » (capture de Daniel, 21 déc. 2026)
            rows.append({**base, "issue": "Prix du véhicule manquant : aucun paiement calculé"})
            continue
        match = v.get("program_match") or {}
        found = [by_id[i] for i in [match.get("program_id")] if i in by_id] or [
            by_id[i] for i in match.get("candidate_ids") or [] if i in by_id]
        if not found:
            rows.append({**base, "issue": "Aucun programme de location trouvé pour ce véhicule"})
            continue
        found.sort(key=lambda p: len(str(p.get("trim") or "")))
        results = [_program_row(v, base, _trx_program(v, p, programs), lease_rates, residuals, km_adj, rules)
                   for p in found]
        # Plusieurs lignes possibles (Compass North, avec ou sans Altitude) : sans importance si le
        # calcul est le même partout ; sinon rien n'est choisi et les lignes sont nommées.
        if any(_same_result(r) != _same_result(results[0]) for r in results[1:]):
            rows.append({**base, "issue": "Plusieurs programmes possibles, à préciser : "
                         + " ou ".join(_program_name(p) for p in found[:3])})
            continue
        rows.append(results[0])
    rows.sort(key=lambda r: (r.get("weekly") is None, r.get("weekly") or 0, r["stock"]))
    return {"rows": rows, "skipped": skipped, "count": len(rows)}


def _program_name(program: Dict[str, Any]) -> str:
    return " ".join(str(program.get(k) or "") for k in ("brand", "model", "trim", "year")).strip()


# === Quand recalculer ===

def due_reason(now: datetime, last_deposit: Optional[datetime], last_run: Optional[datetime]) -> Optional[str]:
    """Raison de recalculer maintenant, sinon None. Heures en UTC ; le 17 se compte à l'heure de Montréal (UTC−5)."""
    if last_deposit and now >= last_deposit + DELAY_AFTER_DEPOSIT and (
            last_run is None or last_run < last_deposit + DELAY_AFTER_DEPOSIT):
        return "1 jour après le dépôt des PDF de promo"
    local = now - timedelta(hours=5)
    if local.day == DAY_OF_MONTH and local.hour >= 6:
        start = local.replace(hour=6, minute=0, second=0, microsecond=0) + timedelta(hours=5)
        if last_run is None or last_run < start:
            return f"Vérification du {DAY_OF_MONTH} du mois"
    if last_run and now - last_run >= MAX_AGE:
        return "Mise à jour du jour (prix et rabais du site)"
    return None
