"""Numéros de stock donnés à la main aux véhicules que DealerConnect liste sans numéro.

Un camion arrivé dans la cour mais pas encore affiché sur le site de la concession n'a
que son NIV : sa fiche porte le repère « DC-<8 derniers du NIV> ». Le numéro de stock
existe pourtant (47038, par exemple). Un administrateur ou un directeur le tape une
fois ; la fiche le prend partout (inventaire, calculateur, Loans) jusqu'à ce que le site
affiche le véhicule, qui remplace alors la fiche DealerConnect (22 déc. 2026, Daniel).

Fonctions pures : aucune lecture ni écriture de base ici.
"""
import re
from typing import Any, Dict, Iterable, List, Optional

# Numéro de stock : lettres et chiffres, tiret permis, 3 à 12 caractères. Jamais « DC-… ».
_STOCK = re.compile(r"[A-Z0-9][A-Z0-9-]{1,10}[A-Z0-9]")


def clean_stock(value: Any) -> Optional[str]:
    """Numéro nettoyé (majuscules, sans « # » ni espaces), ou None s'il n'a pas la bonne forme."""
    text = str(value or "").strip().upper().lstrip("#").replace(" ", "")
    if not _STOCK.fullmatch(text) or text.startswith("DC-"):
        return None
    return text


def check(vin: str, stock: str, pending_vins: Iterable[str], used: Dict[str, str]) -> Optional[str]:
    """Raison du refus, ou None si le numéro peut être donné à ce NIV.

    `pending_vins` : NIV des fiches DealerConnect sans numéro. `used` : numéro -> NIV
    de tout ce qui en porte déjà un (site, saisie précédente)."""
    if vin not in {str(v).upper() for v in pending_vins}:
        return "Ce NIV n'est pas un véhicule DealerConnect sans numéro de stock."
    other = used.get(stock)
    if other and other.upper() != vin:
        return f"Le numéro {stock} est déjà pris (NIV …{other[-8:]})."
    return None


def _by_end(assigned: Dict[str, str]) -> Dict[str, str]:
    """8 derniers caractères du NIV -> numéro, seulement quand une seule saisie finit ainsi."""
    ends: Dict[str, List[str]] = {}
    for vin, stock in assigned.items():
        if len(vin) == 17:
            ends.setdefault(vin[-8:], []).append(stock)
    return {end: stocks[0] for end, stocks in ends.items() if len(stocks) == 1}


def apply(cards: List[Dict[str, Any]], assigned: Dict[str, str]) -> None:
    """Donne à chaque fiche DealerConnect le numéro saisi pour son NIV.

    Le jumelage tient même si le NIV de la fiche change d'écriture entre deux lectures (NIV mal lu
    dans la liste, puis corrigé par la facture) : mêmes 8 derniers caractères, une seule saisie
    possible (Daniel, 28 déc. 2026 : « que ça reste stable »)."""
    assigned = {str(vin or "").upper(): stock for vin, stock in assigned.items() if stock}
    by_end = _by_end(assigned)
    for card in cards:
        vin = str(card.get("vin") or "").upper()
        stock = assigned.get(vin) or (by_end.get(vin[-8:]) if len(vin) == 17 else None)
        if stock and card.get("stock_pending"):
            card["stock_no"] = stock
            card["stock_pending"] = False
            card["stock_assigned"] = True  # donné à la main, pas encore sur le site


def without_taken(cards: List[Dict[str, Any]], site_stocks: Iterable[Any]) -> List[Dict[str, Any]]:
    """Retire la fiche DealerConnect dont le numéro tapé est maintenant porté par une fiche du site :
    le site a pris le relais (même si son NIV est absent ou mal lu), jamais deux fiches du même numéro."""
    taken = {str(s or "").strip().upper() for s in site_stocks} - {""}
    return [c for c in cards if not (c.get("stock_assigned") and str(c.get("stock_no") or "").upper() in taken)]
