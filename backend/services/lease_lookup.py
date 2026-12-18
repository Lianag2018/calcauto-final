"""Choix de la ligne de taux de location et de la ligne du guide résiduel d'un programme.

Copie fidèle, en Python, des fonctions du calculateur (frontend/utils/leaseCalculator.ts) :
residualCandidates, findResidualVehicle, matchRateEntry, findRateEntry, getKmAdjustment et
leaseCashFor. Le serveur s'en sert pour la page « Loans » (meilleure location par stock),
qui doit choisir exactement les mêmes lignes que le calculateur à l'écran.

Fonctions pures : aucune lecture ni écriture de base.
"""
import re
from typing import Any, Dict, List, Optional, Set


def _low(value: Any) -> str:
    return str(value or "").lower()


# === Guide résiduel ===

def _version_words(text: str) -> List[str]:
    """Mots d'une version, en minuscules, « R/T » gardé en un seul mot."""
    return [w for w in re.split(r"[^a-z0-9]+", _low(text).replace("r/t", "rt")) if w]


def _same_word(a: str, b: str) -> bool:
    return a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)))


_FILLER = {"models", "model", "all", "and", "with", "the", "door", "engine", "package", "w", "v"}


def _names(text: str) -> List[str]:
    return [w for w in _version_words(text)
            if (re.fullmatch(r"[a-z]+", w) or re.fullmatch(r"\d{3}", w) or w == "85th") and w not in _FILLER]


def _plain(text: Any) -> str:
    return re.sub(r"[^a-z0-9/]+", " ", _low(text)).strip()


def residual_candidates(vehicles: List[Dict[str, Any]], brand: str, model: str, trim: str) -> List[Dict[str, Any]]:
    """Lignes du guide résiduel qu'un programme peut couvrir (versions nommées, exclues, portes)."""
    brand_lower = _low(brand)
    text = _low(trim)
    models = [m.strip() for m in _plain(model).split("/") if m.strip()]
    of_brand = [v for v in (vehicles or []) if _low(v.get("brand")) == brand_lower]

    of_model: List[Dict[str, Any]] = []
    long_name = ""
    for m in models:
        exact = [v for v in of_brand if _plain(v.get("model_name")) == m]
        longer = [v for v in of_brand if _plain(v.get("model_name")).startswith(m + " ")]
        named = []
        for v in longer:
            first = " ".join(_plain(v.get("model_name")).split(" ")[:len(m.split(" ")) + 1])
            if not _plain(text).startswith(first):
                continue
            long_name = first
            named.append(v)
        if named:
            alone = _plain(re.sub(r"\([^)]*\)", " ", text)) == long_name
            of_model += (exact + named) if alone else named
        else:
            of_model += exact if exact else longer
    if not of_model:
        return []

    found_at = re.search(r"\b(?:excluding|excludes|excl\.?|non)\s", text)
    at = found_at.start() if found_at else -1
    excluded: List[str] = []
    if at >= 0:
        rest = re.sub(r"^\S+\s", "", text[at:], count=1)
        for part in rest.split(","):
            if "w/" in part:
                continue
            excluded += _names(re.sub(r"\([^)]*\)?", " ", part))
    included = (text if at < 0 else text[:at]).replace(long_name, " ", 1)
    kept = [v for v in of_model if not any(w in excluded for w in _names(v.get("trim")))]

    doors = list(dict.fromkeys(d[0] for d in re.findall(r"\b[24]-door\b", included)))
    if len(doors) == 1:
        by_doors = [v for v in kept if _low(v.get("body_style")).startswith(doors[0] + "d")]
        if by_doors:
            kept = by_doors

    cleaned = re.sub(r"\b[24]-door\b", " ", re.sub(r"\([^)]*\)?", " ", included.replace("r/t", "rt")))
    variants = [words for words in (_names(p) for p in re.split(r"[,/&]", cleaned)) if words]
    matched: Set[int] = set()
    for words in variants:
        def has(v, w):
            return any(_same_word(w, x) for x in _names(v.get("trim")))
        tiers = [
            lambda v: len(_names(v.get("trim"))) == len(words) and all(has(v, w) for w in words),
            lambda v: all(has(v, w) for w in words),
            lambda v: any(has(v, w) for w in words),
        ]
        for tier in tiers:
            found = [v for v in kept if tier(v)]
            if found:
                matched.update(id(v) for v in found)
                break
    return [v for v in kept if id(v) in matched] if matched else kept


_SKIP_WORDS = {"cpos", "grand", "cherokee", "ram", "dodge", "jeep", "chrysler", "fiat", "all", "new", "model",
               "models", "excl", "excludes", "excluding", "with", "plus"}


def find_residual_vehicle(vehicles: List[Dict[str, Any]], brand: str, model: str, trim: str,
                          body_style: str = "") -> Optional[Dict[str, Any]]:
    """Ligne du guide résiduel la plus proche (mêmes priorités P0 à P10 que le calculateur)."""
    brand_lower, model_lower, trim_lower, body_lower = _low(brand), _low(model), _low(trim), _low(body_style)

    effective = model_lower
    if trim_lower.startswith(model_lower + " "):
        extra = re.split(r"[\s(]", trim_lower[len(model_lower):].strip())[0]
        if 1 <= len(extra) <= 5:
            effective = model_lower + " " + extra

    combined = re.sub(r"[()]", " ", trim_lower + " " + model_lower)
    keywords = [w for w in re.split(r"[\s,/]+", combined) if len(w) > 3 and w not in _SKIP_WORDS]
    variants = [t.strip() for t in re.split(r"[,/]", trim_lower) if t.strip()]
    primary = variants[0] if variants else trim_lower

    def vm(v):
        return _low(v.get("model_name")).strip()

    def vt(v):
        return _low(v.get("trim"))

    def brand_ok(v):
        return _low(v.get("brand")) == brand_lower

    def model_exact(v):
        return vm(v) == effective

    def model_loose(v):
        return vm(v).startswith(effective) or effective.startswith(vm(v))

    def model_base(v):
        return vm(v) == model_lower or vm(v).startswith(model_lower) or model_lower.startswith(vm(v))

    def trim_exact(v):
        return (not trim_lower) or trim_lower in vt(v) or vt(v) in trim_lower

    def trim_primary(v):
        return (not primary) or vt(v) == primary or primary in vt(v) or vt(v) in primary

    def trim_keyword(v):
        target = vt(v) + " " + _low(v.get("model_name"))
        return any(k in target for k in keywords)

    def body_ok(v):
        return _low(v.get("body_style")) == body_lower

    def first(test):
        return next((v for v in vehicles if test(v)), None)

    steps = []
    if body_lower and len(variants) > 1:
        steps.append(lambda v: brand_ok(v) and model_exact(v) and trim_primary(v) and body_ok(v))
    if body_lower:
        steps.append(lambda v: brand_ok(v) and model_exact(v) and trim_exact(v) and body_ok(v))
    if len(variants) > 1:
        steps.append(lambda v: brand_ok(v) and model_exact(v) and trim_primary(v))
    steps += [
        lambda v: brand_ok(v) and model_exact(v) and trim_exact(v),
        lambda v: brand_ok(v) and model_loose(v) and trim_exact(v),
        lambda v: brand_ok(v) and model_exact(v) and trim_keyword(v),
        lambda v: brand_ok(v) and model_loose(v) and trim_keyword(v),
        lambda v: brand_ok(v) and model_exact(v),
        lambda v: brand_ok(v) and model_loose(v),
        lambda v: brand_ok(v) and model_base(v) and trim_exact(v),
        lambda v: brand_ok(v) and model_base(v) and trim_keyword(v),
        lambda v: brand_ok(v) and model_base(v),
    ]
    for step in steps:
        found = first(step)
        if found:
            return found
    return None


# === Ligne de taux de location ===

_RATE_STOPWORDS = {"models", "model", "all", "and", "with", "w", "the", "engine", "cpos", "jl", "new"}


def _rate_tokens(text: str) -> List[str]:
    return [t for t in re.split(r"\s+", re.sub(r"[()/,&]", " ", _low(text))) if t and t not in _RATE_STOPWORDS]


def _rate_conditions(text: str) -> Dict[str, Any]:
    """Sépare ce qu'une ligne couvre de ce qu'elle exclut : « (excludes X, Y) », « (excl …) », « (non …) »."""
    positive = ""
    excluded: List[List[str]] = []
    i = 0
    while i < len(text):
        if text[i] == "(":
            depth, j = 1, i + 1
            while j < len(text) and depth > 0:
                if text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                j += 1
            inner = text[i + 1:(j - 1 if depth == 0 else j)]
            keyword = re.match(r"^\s*(excludes|excluding|excl\.?|non)\s+", inner, re.I)
            if keyword:
                items, level, current = [], 0, ""
                body = inner[keyword.end():]
                k = 0
                while k < len(body):
                    ch = body[k]
                    if ch == "(":
                        level += 1
                    if ch == ")":
                        level -= 1
                    is_and = level == 0 and body[k:k + 5].lower() == " and "
                    if level == 0 and (ch == "," or is_and):
                        items.append(current)
                        current = ""
                        if is_and:
                            k += 4
                    else:
                        current += ch
                    k += 1
                items.append(current)
                excluded += [tokens for tokens in (_rate_tokens(x) for x in items) if tokens]
            else:
                positive += "(" + inner + ")"
            i = j
        else:
            positive += text[i]
            i += 1
    return {"positive": set(_rate_tokens(positive)), "excluded": excluded,
            "positive_text": re.sub(r"\s+", " ", positive).strip()}


def _rate_key(text: str) -> str:
    return re.sub(r"[^a-z0-9*]", "", _low(text))


def match_rate_entry(rows: List[Dict[str, Any]], brand: str, model: str, trim: str) -> Optional[Dict[str, Any]]:
    """Ligne de location d'un programme d'achat, en respectant les exclusions des deux noms."""
    brand_lower = _low(brand)

    def strip_brand(name):
        name = str(name or "")
        return name[len(brand_lower) + 1:] if name.lower().startswith(brand_lower + " ") else name

    mine = [v for v in (rows or []) if _low(v.get("brand")) == brand_lower]
    wanted = f"{strip_brand(model)} {trim or ''}"
    for row in mine:
        if _rate_key(strip_brand(row.get("model"))) == _rate_key(wanted):
            return row
    program = _rate_conditions(wanted)
    model_tokens = _rate_tokens(strip_brand(model))

    def covers(item, positive):
        return all(token in positive for token in item)

    best, best_score = None, 0.0
    for row in mine:
        candidate = _rate_conditions(strip_brand(row.get("model")))
        if not all(t in candidate["positive"] for t in model_tokens):
            continue
        if any(covers(item, candidate["positive"]) for item in program["excluded"]):
            continue
        if any(covers(item, program["positive"]) for item in candidate["excluded"]):
            continue
        shared = sum(1 for t in program["positive"] if t in candidate["positive"])
        score = shared - len(candidate["positive"]) * 0.01
        if score > best_score:
            best, best_score = row, score
    return best


def find_rate_entry(rows: List[Dict[str, Any]], brand: str, model: str, trim: str) -> Optional[Dict[str, Any]]:
    matched = match_rate_entry(rows, brand, model, trim)
    if matched:
        return matched
    brand_lower, model_lower, trim_lower = _low(brand), _low(model), _low(trim)

    def has_model(v):
        v_model = _rate_conditions(str(v.get("model") or ""))["positive_text"].lower()
        return v_model, (model_lower in v_model or _low(v.get("model")) in model_lower)

    for v in rows or []:
        if _low(v.get("brand")) != brand_lower:
            continue
        v_model, ok = has_model(v)
        if not ok:
            continue
        if not trim_lower or trim_lower in v_model or any(t.strip() in v_model for t in trim_lower.split(",")):
            return v
    for v in rows or []:
        if _low(v.get("brand")) == brand_lower and has_model(v)[1]:
            return v
    return None


def km_adjustment(adjustments: Optional[Dict[str, Any]], km_per_year: int, term: int) -> float:
    if km_per_year == 24000 or not adjustments:
        return 0
    return (adjustments.get(str(km_per_year)) or {}).get(str(term)) or 0


def lease_cash_for(rate_entry: Optional[Dict[str, Any]], option: str, with_standard_rate_cash: bool = True) -> float:
    """Taux standard = Lease Cash + Lease Cash du taux standard ; taux alternatif = Alternative Lease Cash."""
    if not rate_entry:
        return 0
    if option == "alternative":
        return rate_entry.get("alt_lease_cash") or rate_entry.get("alternative_lease_cash") or 0
    return (rate_entry.get("lease_cash") or 0) + ((rate_entry.get("standard_rate_lease_cash") or 0)
                                                  if with_standard_rate_cash else 0)


# === Taxe de luxe (même règle que frontend/utils/luxuryTax.ts) ===

LUXURY_TAX_THRESHOLD = 100000


def is_luxury_tax_exempt(*models: Any) -> bool:
    """Vrai pour un camion lourd exempté (2500 à 5500, châssis-cabine)."""
    return any(re.search(r"\b(2500|3500|4500|5500)\b", str(m or "")) or re.search(r"chassis", str(m or ""), re.I)
               for m in models)


def luxury_tax(total_price: float) -> float:
    if not total_price > LUXURY_TAX_THRESHOLD:
        return 0.0
    return round(min(total_price * 0.1, (total_price - LUXURY_TAX_THRESHOLD) * 0.2), 2)
