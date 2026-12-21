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
            "asking_price": price, "msrp": pdsf, "pdsf": pdsf,
            "rabais_concession": _number(row.get("rabais_concession")), "km": int(_number(row.get("km"))),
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


# ---------- Lot 3 (7 déc. 2026) : la première concession par la même source ----------
#
# Son inventaire arrivait par une recopie à part (le serveur d'eTradeValue écrit directement
# dans la base de CalcAuto, sous le propriétaire commun). Interrupteur ouvert, CalcAuto le lit
# par la même route signée que les autres concessions. Les fiches gardent le propriétaire
# commun : corrections de code, liste DealerConnect, coûtants et jumelage des programmes
# marchent comme avant. Interrupteur fermé (défaut) : rien ne change.

import os  # noqa: E402

SWITCH = "CALCAUTO_SHARED_INVENTORY_SOURCE"


def shared_from_site() -> bool:
    """Vrai quand l'inventaire commun doit être lu dans eTradeValue plutôt que dans la recopie."""
    return (os.environ.get(SWITCH) or "").strip().lower() == SOURCE


def last_known(dealer: str) -> Optional[Dict[str, Any]]:
    """Dernière réponse d'eTradeValue gardée pour cette concession (compte non relié, tâche sans session)."""
    cached = _cache.get(str(dealer or "").strip().lower())
    return cached["payload"] if cached else None


def to_shared(payload: Dict[str, Any], shared_owner: str) -> List[Dict[str, Any]]:
    """Fiches de l'inventaire commun, au même format que la recopie."""
    synced = _parse(payload.get("updated_at"))
    vehicles = []
    for row in payload.get("vehicles") or []:
        if not isinstance(row, dict) or not str(row.get("stock") or "").strip():
            continue
        price, pdsf = _number(row.get("price")), _number(row.get("pdsf"))
        seen = _parse(row.get("last_seen")) or synced
        vehicles.append({
            "owner_id": shared_owner, "source": SOURCE,
            "stock_no": str(row["stock"]).strip()[:40], "vin": str(row.get("vin") or "")[:17],
            "brand": str(row.get("brand") or ""), "model": str(row.get("model") or ""),
            "trim": str(row.get("trim") or ""), "body_style": str(row.get("body_style") or ""),
            "model_code": str(row.get("model_code") or "").upper().strip() or None,
            "year": _year(row.get("year")), "type": "neuf" if row.get("type") == "neuf" else "occasion",
            "status": "disponible", "km": int(_number(row.get("km"))),
            "asking_price": price, "msrp": pdsf or price, "pdsf": pdsf, "rabais": _number(row.get("rabais")),
            "rabais_concession": _number(row.get("rabais_concession")),
            "pdco": 0, "ep_cost": 0, "holdback": 0, "net_cost": 0, "sold_price": None, "color": "",
            "source_url": str(row.get("url") or ""), "title_scraped": str(row.get("title") or ""),
            "last_synced_at": seen.replace(tzinfo=None) if seen else None,
        })
    return vehicles


COMPARED = ("type", "year", "asking_price", "pdsf", "model_code", "vin")
MAX_DIFFS = 200


def _same(field: str, a: Any, b: Any) -> bool:
    if field in ("asking_price", "pdsf", "year"):
        return round(_number(a)) == round(_number(b))
    return str(a or "").strip().upper() == str(b or "").strip().upper()


def compare(copy_rows: List[Dict[str, Any]], site_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Écarts entre la recopie et la lecture d'eTradeValue, à regarder AVANT d'ouvrir l'interrupteur."""
    copy = {str(v.get("stock_no")): v for v in copy_rows if v.get("stock_no")}
    site = {str(v.get("stock_no")): v for v in site_rows if v.get("stock_no")}
    diffs = []
    for stock in sorted(set(copy) & set(site)):
        changed = {f: {"recopie": copy[stock].get(f), "etradevalue": site[stock].get(f)}
                   for f in COMPARED if not _same(f, copy[stock].get(f), site[stock].get(f))}
        if changed:
            diffs.append({"stock_no": stock, "ecarts": changed})
    return {"recopie": len(copy), "etradevalue": len(site), "identiques": len(set(copy) & set(site)) - len(diffs),
            "seulement_recopie": sorted(set(copy) - set(site))[:MAX_DIFFS],
            "seulement_etradevalue": sorted(set(site) - set(copy))[:MAX_DIFFS],
            "ecarts": diffs[:MAX_DIFFS], "ecarts_total": len(diffs)}
