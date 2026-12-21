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
STEPS = {"commande": 1, "en_construction": 2, "en_route": 3, "en_stock": 4}
_cache: Dict[Tuple[str, str], Tuple[float, Dict[str, Dict[str, Any]]]] = {}


def _positive(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def may_see(user: Dict[str, Any]) -> bool:
    return str(user.get("dealer_slug") or "").strip().lower() == SHARED_INVENTORY_DEALER


async def invoices(user: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    if not may_see(user):
        return {}
    key = (str(user.get("etv_username") or ""), str(user.get("etv_role") or ""))
    kept = _cache.get(key)
    if kept and time.monotonic() - kept[0] < TTL:
        return kept[1]
    found: Dict[str, Dict[str, Any]] = {}
    try:
        request = dossiers_request(user)
        base = (os.environ.get("ETV_API_URL") or "https://kenbot-dashboard-api.onrender.com").rstrip("/")
        async with AsyncClient(timeout=6) as client:
            response = await client.get(f"{base}/api/calcauto/coutants",
                                        params=request["params"], headers=request["headers"])
        raw = response.json().get("vehicles") if response.status_code == 200 else []
        found = {str(r["vin"]).upper(): r for r in raw or []
                 if isinstance(r, dict) and r.get("vin") and _positive(r.get("cost")) and _positive(r.get("msrp"))}
    except (LinkError, NETWORK_ERROR, ValueError, AttributeError):
        found = {}
    # Un refus (compte désactivé) vide aussi ce qui était gardé.
    _cache[key] = (time.monotonic(), found)
    return found


def complete(rows: List[Dict[str, Any]], found: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Liste DealerConnect complétée par les factures : un véhicule à venir absent de la
    liste est ajouté, et le PDSF de la facture prime sur celui de la liste."""
    out = []
    by_end = {vin[-8:]: vin for vin in found}
    for row in rows:
        vin = str(row.get("vin") or "").upper()
        # NIV mal lu dans la liste : mêmes 8 derniers caractères, la facture fait foi.
        vin = vin if vin in found else by_end.get(vin[-8:], vin)
        invoice = found.get(vin)
        if not invoice:
            out.append(row)
            continue
        merged = {**row, "vin": vin, "pdsf": invoice["msrp"]}
        # Un véhicule avance : jamais de recul, et « inconnu » n'efface rien.
        if STEPS.get(invoice.get("stage"), 0) > STEPS.get(row.get("stage"), 0):
            merged.update(stage=invoice["stage"], status=invoice.get("status") or "")
        out.append(merged)
    listed = {str(r.get("vin") or "").upper() for r in out}
    for vin, inv in found.items():
        # Un numéro de stock déjà attribué : le véhicule est ou a été sur le site.
        if vin in listed or inv.get("stock_no"):
            continue
        out.append({"vin": vin, "year": inv.get("year"), "model_code": inv.get("model_code") or "",
                    "description": inv.get("vehicle") or "", "package": inv.get("package") or "",
                    "paint": inv.get("paint") or "", "interior": inv.get("interior") or "",
                    "paint_name": inv.get("paint_name") or "", "interior_name": inv.get("interior_name") or "",
                    "status": inv.get("status") or "", "stage": inv.get("stage") or "inconnu", "pdsf": inv["msrp"]})
    return out


async def attach(vehicles: List[Dict[str, Any]], user: Dict[str, Any]) -> None:
    """Remplit `net_cost` de la réponse, par NIV exact, à venir et en construction compris.
    Une facture numérisée par la personne elle-même garde son propre coût net. Le PDSF du
    site n'est jamais touché."""
    shared = [v for v in vehicles if v.get("owner_id") == SHARED_OWNER and v.get("type") == "neuf"]
    found = await invoices(user) if shared else {}
    for vehicle in shared:
        invoice = found.get(str(vehicle.get("vin") or "").strip().upper(), {})
        vehicle["net_cost"] = invoice.get("cost", 0)
        if invoice.get("model_code"):
            vehicle["invoice_code"] = str(invoice["model_code"]).upper()


async def pdf(user: Dict[str, Any], vin: str) -> bytes:
    """Facture PDF, demandée au clic sur le numéro de stock. Jamais gardée ici."""
    if not may_see(user):
        raise LinkError(403, "Réservé au personnel de Kennebec.")
    request = dossiers_request(user)
    base = (os.environ.get("ETV_API_URL") or "https://kenbot-dashboard-api.onrender.com").rstrip("/")
    try:
        async with AsyncClient(timeout=20) as client:
            response = await client.get(f"{base}/api/calcauto/facture",
                                        params={**request["params"], "vin": vin}, headers=request["headers"])
    except NETWORK_ERROR:
        raise LinkError(502, "eTradeValue ne répond pas.") from None
    if response.status_code != 200 or not response.content.startswith(b"%PDF"):
        raise LinkError(404 if response.status_code == 404 else 502, "Facture PDF indisponible.")
    return response.content
