"""Résiduels relevés dans TAQ Auto, posés par-dessus le guide SCI du mois.

Le fichier `data/residual_overrides_taq.json` (hors des fichiers gardés en base) liste, pour un mois
précis (« effective_from »), les versions dont TAQ donne un résiduel différent du guide SCI.
Il ne s'applique qu'au guide du même mois : le guide suivant repart de ses propres chiffres.
Il vaut aussi pour un guide recopié de ce mois-là (« Janvier 2027 (copié de Décembre 2026) »).
Une version que TAQ offre et que le guide PDF n'a pas porte `taq_only` : elle est ajoutée au guide servi.
Sans cette marque, une ligne qui ne correspond à aucune version du guide est ignorée. Ne lève jamais.
"""
import json
import logging
import re
from pathlib import Path

FILENAME = "residual_overrides_taq.json"
_log = logging.getLogger(__name__)


def _key(row):
    return (row.get("brand"), int(row.get("model_year", 0)), str(row.get("model_name", "")).strip(),
            str(row.get("trim", "")).strip(), str(row.get("body_style", "")).strip())


_MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
           "septembre", "octobre", "novembre", "décembre"]


def _guide_months(data):
    """Mois « AAAA-MM » dont le relevé TAQ vaut pour ce guide : le sien, et celui dont il est la copie."""
    months = {str(data.get("effective_from", ""))[:7]}
    copied = re.search(r"copié de (\w+) (\d{4})", str(data.get("source", "")), re.IGNORECASE)
    if copied and copied.group(1).lower() in _MONTHS:
        months.add(f"{copied.group(2)}-{_MONTHS.index(copied.group(1).lower()) + 1:02d}")
    return months - {""}


def apply_overrides(data, data_dir):
    try:
        path = Path(data_dir) / FILENAME
        if not path.is_file() or not isinstance(data, dict):
            return data
        overrides = json.loads(path.read_text(encoding="utf-8"))
        if str(overrides.get("effective_from", ""))[:7] not in _guide_months(data):
            return data
        wanted = {_key(row): row.get("residual_percentages") or {} for row in overrides.get("vehicles", [])}
        applied = 0
        for vehicle in data.get("vehicles", []):
            values = wanted.get(_key(vehicle))
            if values:
                vehicle["residual_percentages"] = {**vehicle.get("residual_percentages", {}), **values}
                applied += 1
        known = {_key(vehicle) for vehicle in data.get("vehicles", [])}
        added = [{**{k: row[k] for k in ("brand", "model_year", "model_name", "trim", "body_style")},
                  "residual_percentages": dict(row["residual_percentages"]), "taq_only": True}
                 for row in overrides.get("vehicles", [])
                 if row.get("taq_only") and _key(row) not in known
                 and sorted(row.get("residual_percentages") or {}) == sorted(TERMS)]
        if added:
            data["vehicles"] = data.get("vehicles", []) + added
        if applied or added:
            data["residual_overrides"] = {"source": overrides.get("source", "TAQ Auto"), "versions": applied,
                                          "added": len(added)}
    except Exception as error:  # le guide du mois reste servi tel quel
        _log.warning("[Residuals] ajustements TAQ ignorés: %s", error)
    return data


# ───────── Mise à jour automatique (relevé TAQ envoyé par le programme du Mac) ─────────
TERMS = ["24", "27", "36", "39", "42", "48", "51", "54", "60"]
MAX_DEVIATION = 6.0      # points d'écart permis avec le guide : au-delà, c'est probablement une mauvaise lecture
MIN_VERSIONS = 20        # un relevé plus petit n'est pas un relevé complet
MAX_ADDED = 40           # versions hors guide : au-delà, les noms de TAQ ou du guide ont sûrement changé
SHRINK_LIMIT = 0.5       # un relevé qui retire plus de la moitié des versions déjà ajustées est refusé


def _key5(row):
    return (row.get("brand"), int(row.get("model_year", 0)), str(row.get("model_name", "")).strip(),
            str(row.get("trim", "")).strip(), str(row.get("body_style", "")).strip())


def _added_problem(key, series, guide):
    """Raison d'écarter une version que TAQ offre et que le guide n'a pas, sinon None."""
    if not all(str(part).strip() for part in key):
        return "nom incomplet"
    same = [v["residual_percentages"] for v in guide.get("vehicles", [])
            if (v.get("brand"), int(v.get("model_year", 0)), str(v.get("model_name", "")).strip()) == key[:3]]
    for term, value in zip(TERMS, series):
        around = [float(p[term]) for p in same if term in p]
        if around and not min(around) - MAX_DEVIATION <= value <= max(around) + MAX_DEVIATION:
            return f"résiduel de {value:g} % à {term} mois loin des autres versions du modèle"
    return None


def validate_update(update, guide, previous=None):
    """Garde-fous du relevé TAQ. -> (fichier propre à écrire ou None, liste des problèmes, résumé).

    Tout ou rien : un seul problème et rien n'est écrit. Le guide du MÊME mois sert de référence.
    Une version marquée `taq_only` (offerte par TAQ, absente du guide) est ajoutée ; si elle est douteuse,
    elle seule est laissée de côté (`added_refused`) pour ne pas bloquer les corrections du mois.
    """
    problems = []
    if not isinstance(update, dict) or not isinstance(update.get("vehicles"), list):
        return None, ["Format invalide : « vehicles » attendu."], {}
    month = str(update.get("effective_from", ""))[:7]
    if not month or month != str(guide.get("effective_from", ""))[:7]:
        return None, [f"Le mois du relevé ({month or '?'}) n'est pas celui du guide ({str(guide.get('effective_from',''))[:7]})."], {}
    if len(update["vehicles"]) < MIN_VERSIONS:
        problems.append(f"Relevé trop petit ({len(update['vehicles'])} versions, minimum {MIN_VERSIONS}).")
    by_guide = {_key5(v): v for v in guide.get("vehicles", [])}
    clean, seen, worst = [], set(), 0.0
    added, refused = [], []
    for row in update["vehicles"]:
        try:
            key = _key5(row)
        except Exception:
            problems.append("Une ligne est illisible.")
            continue
        label = " ".join(str(x) for x in key[:5])
        if key in seen:
            problems.append(f"Doublon : {label}")
            continue
        seen.add(key)
        base = by_guide.get(key)
        extra = base is None and row.get("taq_only") is True
        if base is None and not extra:
            problems.append(f"Absente du guide du mois : {label}")
            continue
        pct = row.get("residual_percentages")
        reason, series = None, []
        if not isinstance(pct, dict) or sorted(pct) != sorted(TERMS):
            reason = "Termes incomplets"
        else:
            try:
                series = [float(pct[t]) for t in TERMS]
            except (TypeError, ValueError):
                reason = "Valeur non numérique"
            else:
                if any(not 0 < v < 100 for v in series) or any(a < b for a, b in zip(series, series[1:])):
                    reason = "Résiduels incohérents (hors limites ou qui montent avec le terme)"
        if extra:
            reason = reason or _added_problem(key, series, guide)
            if reason:
                refused.append(f"{label} : {reason}")
                continue
            added.append(label)
        elif reason:
            problems.append(f"{reason} : {label}")
            continue
        else:
            gap = max(abs(float(pct[t]) - float(base["residual_percentages"].get(t, pct[t]))) for t in TERMS)
            worst = max(worst, gap)
            if gap > MAX_DEVIATION:
                problems.append(f"Écart de {gap:.0f} points avec le guide (max {MAX_DEVIATION:.0f}) : {label}")
                continue
        clean.append({"brand": key[0], "model_year": key[1], "model_name": key[2], "trim": key[3], "body_style": key[4],
                      "residual_percentages": {t: (int(float(pct[t])) if float(pct[t]).is_integer() else float(pct[t])) for t in TERMS},
                      **({"taq_only": True} if extra else {})})
    if len(added) > MAX_ADDED:
        problems.append(f"Trop de versions absentes du guide ({len(added)}, maximum {MAX_ADDED}).")
    old = len((previous or {}).get("vehicles", [])) if (previous or {}).get("effective_from", "")[:7] == month else 0
    if old and len(clean) < old * SHRINK_LIMIT:
        problems.append(f"Le relevé retire trop de versions ({len(clean)} contre {old} déjà ajustées).")
    summary = {"versions": len(clean), "previous_versions": old, "max_gap_points": round(worst, 1),
               "added": added, "added_refused": refused}
    if problems:
        return None, problems, summary
    out = {"effective_from": str(update.get("effective_from"))[:10], "source": str(update.get("source") or "TAQ Auto")[:200],
           "vehicles": clean}
    return out, [], summary
