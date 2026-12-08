"""Programmes selon la marque de la concession (lot 4, 7 déc. 2026).

eTradeValue met dans le billet signé les marques dont la concession vend du neuf
(`etv_brands` sur le compte). CalcAuto ne montre alors que les programmes de ces marques :
une concession Kia ne voit plus les programmes Chrysler, et verra les siens dès qu'ils
seront importés avec `brand = Kia`. Aucune marque n'est nommée ici.

Marques inconnues (ancien compte, compte propriétaire, billet d'avant le lot 4, appel sans
session comme les écrans de gestion) : rien n'est filtré, comme avant.
"""
import re
from typing import Any, Dict, List, Optional

BRANDS_MAX = 12


def clean_brands(value: Any) -> List[str]:
    """Liste de marques en minuscules, sans doublon ; autre chose qu'une liste de noms donne []."""
    if not isinstance(value, (list, tuple)):
        return []
    seen: List[str] = []
    for item in value:
        name = re.sub(r"\s+", " ", item).strip().lower()[:30] if isinstance(item, str) else ""
        if name and re.fullmatch(r"[a-z0-9][a-z0-9 \-]*", name) and name not in seen:
            seen.append(name)
    return seen[:BRANDS_MAX]


def brands_of(user: Optional[Dict[str, Any]]) -> List[str]:
    """Marques de la concession du compte ; [] si on ne les connaît pas."""
    return clean_brands((user or {}).get("etv_brands"))


def brand_query(user: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Filtre Mongo à ajouter à une lecture de `programs` ; {} quand rien n'est à filtrer."""
    brands = brands_of(user)
    if not brands:
        return {}
    names = "|".join(re.escape(b).replace(r"\ ", r"\s+") for b in brands)
    return {"brand": {"$regex": rf"^\s*({names})\s*$", "$options": "i"}}

