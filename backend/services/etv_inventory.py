"""Inventaire du site d'une concession autre que Kennebec, lu dans eTradeValue (7 déc. 2026).

Règle de Daniel : jamais l'inventaire de Kennebec dans une autre concession, mais le
sien à elle. Les programmes de CalcAuto sont ceux de Stellantis : une concession d'une
autre marque (Kia…) ne reçoit que ses usagés. eTradeValue fait ce tri et dit quand le site
a été lu la dernière fois ; passé 36 h, l'écran avertit que l'inventaire n'est pas à jour
au lieu de le cacher.

Ces véhicules ne sont pas copiés dans la base de CalcAuto : ils sont en lecture seule
(statut, suppression et code se changent sur le site de la concession).
"""
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from services.etv_link import dossiers_request, sees_shared_inventory

SOURCE = "etradevalue"
CACHE_SECONDS = 600
STALE_AFTER = timedelta(hours=36)
_cache: Dict[str, Dict[str, Any]] = {}


def owner_for(dealer: str) -> str:
    return f"ETV:{dealer}"


def reads_site_inventory(user: Dict[str, Any]) -> bool:
    """Un compte d'une autre concession que Kennebec, relié à eTradeValue."""
    return bool(str(user.get("dealer_slug") or "").strip()) and not sees_shared_inventory(user)


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _year(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def to_vehicles(payload: Dict[str, Any], dealer: str) -> List[Dict[str, Any]]:
    """Fiches au format de l'inventaire CalcAuto. Les neufs d'une marque hors Stellantis
    sont retirés ici aussi, même si eTradeValue en envoyait."""
    stellantis = payload.get("stellantis") is True
    vehicles = []
    for row in payload.get("vehicles") or []:
        if not isinstance(row, dict) or not str(row.get("stock") or "").strip():
            continue
        kind = "neuf" if row.get("type") == "neuf" else "occasion"
        if kind == "neuf" and not stellantis:
            continue
        price, pdsf = _number(row.get("price")), _number(row.get("pdsf"))
        vehicles.append({
            "owner_id": owner_for(dealer), "source": SOURCE, "read_only": True, "shared": False,
            "stock_no": str(row["stock"]).strip()[:40], "vin": str(row.get("vin") or "")[:17],
            "brand": str(row.get("brand") or ""), "model": str(row.get("model") or ""),
            "trim": str(row.get("trim") or ""), "year": _year(row.get("year")), "type": kind,
            "asking_price": price, "msrp": pdsf, "pdsf": pdsf, "km": int(_number(row.get("km"))),
            "status": "disponible", "color": "", "model_code": "",
            "pdco": 0, "ep_cost": 0, "holdback": 0, "net_cost": 0, "sold_price": None,
            "listing_url": str(row.get("url") or ""), "photo": str(row.get("photo") or ""),
            "source_label": "Site de la concession",
        })
    return vehicles


def _parse(moment: Any) -> Optional[datetime]:
    try:
        parsed = datetime.fromisoformat(str(moment).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def summary(payload: Dict[str, Any], count: int, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Ce que l'écran dit au-dessus de la liste : d'où vient l'inventaire, de quand, et s'il date."""
    updated = _parse(payload.get("updated_at"))
    now = now or datetime.now(timezone.utc)
    return {"source": SOURCE, "dealer": payload.get("dealer") or "", "stellantis": payload.get("stellantis") is True,
            "updated_at": updated.isoformat() if updated else "", "count": count,
            "stale": updated is None or now - updated > STALE_AFTER, "available": True}


async def fetch(user: Dict[str, Any], get: Callable, base_url: str, now: Optional[float] = None) -> Dict[str, Any]:
    """Réponse d'eTradeValue pour la concession du compte (gardée 10 minutes par concession).
    Si eTradeValue ne répond pas : la dernière réponse connue, sinon rien (marquée indisponible)."""
    dealer = str(user.get("dealer_slug") or "").strip().lower()
    moment = now if now is not None else time.time()
    cached = _cache.get(dealer)
    if cached and moment - cached["at"] < CACHE_SECONDS:
        return cached["payload"]
    try:
        request = dossiers_request(user, moment)
        response = await get(f"{base_url}/api/calcauto/inventaire", params=request["params"], headers=request["headers"])
        payload = response.json() if response.status_code == 200 else None
    except Exception:  # réseau, signature refusée, réponse illisible : jamais bloquant
        payload = None
    if not isinstance(payload, dict) or str(payload.get("dealer") or "").lower() != dealer:
        return cached["payload"] if cached else {"dealer": dealer, "vehicles": [], "unavailable": True}
    _cache[dealer] = {"at": moment, "payload": payload}
    return payload
