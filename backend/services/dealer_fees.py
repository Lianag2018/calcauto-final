"""Frais proposés par le calculateur, réglables par concession (lot 2, 7 déc. 2026).

Les montants étaient écrits en dur dans l'écran (ceux de la première concession). Ils sont
maintenant lus ici : une concession sans réglage garde exactement les mêmes montants, donc
rien ne change tant que personne n'en enregistre d'autres. Le conseiller peut toujours
modifier le montant à la main dans une soumission.
"""
from typing import Any, Dict

DEFAULT_FEES: Dict[str, float] = {"dossier_neuf": 259.95, "dossier_usage": 159.95, "rdprm": 100.0}
MAX_FEE = 5000.0


class FeeError(ValueError):
    pass


def clean_fees(raw: Any) -> Dict[str, float]:
    """Montants valides parmi ceux reçus ; lève FeeError pour un montant qui n'en est pas un."""
    if not isinstance(raw, dict):
        raise FeeError("Frais invalides.")
    out: Dict[str, float] = {}
    for key in DEFAULT_FEES:
        if key not in raw or raw[key] is None:
            continue
        value = raw[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
            raise FeeError("Chaque frais doit être un montant.")
        if value < 0 or value > MAX_FEE:
            raise FeeError(f"Chaque frais doit être entre 0 et {MAX_FEE:.0f} $.")
        out[key] = round(float(value), 2)
    if not out:
        raise FeeError("Aucun frais à enregistrer.")
    return out


def fees_for(setting: Any) -> Dict[str, float]:
    """Frais d'une concession : son réglage par-dessus les montants habituels."""
    fees = dict(DEFAULT_FEES)
    saved = (setting or {}).get("fees") if isinstance(setting, dict) else None
    if isinstance(saved, dict):
        for key in DEFAULT_FEES:
            value = saved.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= MAX_FEE:
                fees[key] = round(float(value), 2)
    return fees
