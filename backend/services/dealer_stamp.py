"""Étiquette de concession sur chaque fiche de CalcAuto (lot 2, 7 déc. 2026).

Une seule base, filtrée par concession : chaque client, soumission, offre, véhicule et
option porte `dealer_slug`, la concession du compte qui l'a créé. Aucune concession n'est
nommée ici.

  - À l'écriture : `stamp(doc, user)` pose l'étiquette.
  - Vues d'équipe (directeur, « Mon équipe » d'eTradeValue) : `in_dealer(row, dealer)`
    écarte une fiche étiquetée pour une AUTRE concession, même si son vendeur est
    aujourd'hui dans celle-ci. Une ancienne fiche sans étiquette suit son vendeur, comme avant.
  - Vues personnelles : inchangées, par `owner_id`. Un compte appartient à une seule
    concession ; filtrer en plus par étiquette cacherait à quelqu'un ses propres clients
    si le nom de sa concession changeait.
  - Options de véhicule : rangées par concession (`options_filter`), plus seulement par
    numéro de stock — deux concessions peuvent avoir le même numéro.
  - Onglet Admin : `admin_dealer(user)` limite un admin de concession à ses comptes.
"""
import os
from typing import Any, Dict, Optional

from services.etv_link import SHARED_INVENTORY_DEALER, is_import_owner


def _slug(value: Any) -> str:
    return str(value or "").strip().lower()


def owner_dealer() -> str:
    """Concession du propriétaire de CalcAuto : la première de CALCAUTO_ADMIN_DEALERS."""
    for d in (os.environ.get("CALCAUTO_ADMIN_DEALERS") or SHARED_INVENTORY_DEALER).split(","):
        if d.strip():
            return d.strip().lower()
    return ""


def dealer_of(user: Optional[Dict[str, Any]], admin_email: str = "") -> str:
    """Concession d'un compte ; '' s'il n'en a pas (ancien compte, démo, inscription libre).
    Le compte propriétaire sans concession compte pour la sienne (`owner_dealer`)."""
    user = user or {}
    dealer = _slug(user.get("dealer_slug"))
    if dealer:
        return dealer
    if admin_email and _slug(user.get("email")) == _slug(admin_email):
        return owner_dealer()
    return ""


def stamp(doc: Dict[str, Any], user: Optional[Dict[str, Any]], admin_email: str = "") -> Dict[str, Any]:
    """Pose la concession du compte sur une fiche qu'on va écrire. Sans concession : rien."""
    dealer = dealer_of(user, admin_email)
    if dealer:
        doc["dealer_slug"] = dealer
    return doc


def in_dealer(row: Optional[Dict[str, Any]], dealer: str) -> bool:
    """Faux seulement si la fiche est étiquetée pour une autre concession."""
    tagged = _slug((row or {}).get("dealer_slug"))
    return not tagged or tagged == _slug(dealer)


def options_scope(user: Optional[Dict[str, Any]]) -> str:
    """Groupe qui partage les options d'un véhicule : la concession du compte. Un ancien
    compte sans concession partage celles de l'inventaire commun, qu'il voit déjà ; un
    compte d'inscription libre n'a que les siennes."""
    user = user or {}
    dealer = _slug(user.get("dealer_slug"))
    if dealer:
        return dealer
    if user.get("self_registered"):
        return f"user:{user.get('id')}"
    return SHARED_INVENTORY_DEALER


def options_filter(user: Optional[Dict[str, Any]], stock: Any) -> Dict[str, Any]:
    """Requête des options d'un ou de plusieurs numéros de stock, pour ce compte seulement.
    Les options d'avant l'étiquette (sans `dealer_slug`) restent à l'inventaire commun."""
    scope = options_scope(user)
    wanted: Any = {"$in": [scope, None, ""]} if scope == SHARED_INVENTORY_DEALER else scope
    return {"stock_no": {"$in": list(stock)} if isinstance(stock, (list, tuple, set)) else stock,
            "dealer_slug": wanted}


def admin_dealer(user: Optional[Dict[str, Any]], admin_email: str = "") -> str:
    """Concession à laquelle l'onglet Admin de ce compte est limité ; '' = tout voir.
    Seul le propriétaire (et un ancien admin sans concession) voit toutes les concessions."""
    user = user or {}
    if is_import_owner(user, admin_email):
        return ""
    return _slug(user.get("dealer_slug"))
