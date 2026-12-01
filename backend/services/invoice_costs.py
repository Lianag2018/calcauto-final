"""Coûtant des véhicules neufs, lu dans eTradeValue par le lien signé et jamais rangé ici.

Seulement un compte de Kennebec relié à eTradeValue (admin, directeur, conseiller). Le
serveur d'eTradeValue revérifie le compte. Sans réponse, l'inventaire s'affiche sans coûtant.
"""
import os
import time
from typing import Any, Dict, List, Tuple

from httpx import AsyncClient, HTTPError as NETWORK_ERROR

from services.etv_link import SHARED_INVENTORY_DEALER, LinkError, dossiers_request
from services.shared_inventory import SHARED_OWNER

TTL = 300
_cache: Dict[Tuple[str, str], Tuple[float, Dict[str, float]]] = {}


def may_see(user: Dict[str, Any]) -> bool:
    return str(user.get("dealer_slug") or "").strip().lower() == SHARED_INVENTORY_DEALER


async def costs(user: Dict[str, Any]) -> Dict[str, float]:
    if not may_see(user):
        return {}
    key = (str(user.get("etv_username") or ""), str(user.get("etv_role") or ""))
    kept = _cache.get(key)
    if kept and time.monotonic() - kept[0] < TTL:
        return kept[1]
    found: Dict[str, float] = {}
    try:
        request = dossiers_request(user)
        base = (os.environ.get("ETV_API_URL") or "https://kenbot-dashboard-api.onrender.com").rstrip("/")
        async with AsyncClient(timeout=6) as client:
            response = await client.get(f"{base}/api/calcauto/coutants",
                                        params=request["params"], headers=request["headers"])
        raw = response.json().get("costs") if response.status_code == 200 else {}
        found = {str(v).upper(): float(c) for v, c in (raw or {}).items()
                 if isinstance(c, (int, float)) and not isinstance(c, bool) and c > 0}
    except (LinkError, NETWORK_ERROR, ValueError, AttributeError):
        found = {}
    # Un refus (compte désactivé) vide aussi ce qui était gardé.
    _cache[key] = (time.monotonic(), found)
    return found


async def attach(vehicles: List[Dict[str, Any]], user: Dict[str, Any]) -> None:
    """Remplit `net_cost` de la réponse, par NIV exact. Une facture numérisée par la
    personne elle-même garde son propre coût net."""
    shared = [v for v in vehicles if v.get("owner_id") == SHARED_OWNER and v.get("type") == "neuf"]
    by_vin = await costs(user) if shared else {}
    for vehicle in shared:
        vehicle["net_cost"] = by_vin.get(str(vehicle.get("vin") or "").strip().upper(), 0)
