"""Factures DealerConnect par véhicule : coûtant, détail et PDF. Admin et directeur seulement."""
from datetime import datetime
from typing import Any, Dict, List, Optional

from bson.binary import Binary
from fastapi import APIRouter, File, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from database import ADMIN_EMAIL, db
from dependencies import get_current_user
from services import dealer_invoices as di
from services.etv_link import can_edit_vehicle_identity, sees_shared_inventory
from services.shared_inventory import SHARED_OWNER, is_dealerconnect_code, plan_code_updates
from vin_utils import validate_vin_checksum

router = APIRouter()


def can_see_cost(user: Dict[str, Any]) -> bool:
    return can_edit_vehicle_identity(user, ADMIN_EMAIL) and sees_shared_inventory(user)


async def _director(authorization: Optional[str]) -> Dict[str, Any]:
    user = await get_current_user(authorization)
    if not can_see_cost(user):
        raise HTTPException(status_code=403, detail="Réservé à l'administrateur et au directeur")
    return user


async def attach_costs(vehicles: List[Dict[str, Any]], user: Dict[str, Any]) -> None:
    """Ajoute `invoice` aux fiches, pour l'admin et le directeur seulement. Le calcul du
    paiement n'en dépend pas : il part toujours du PDSF."""
    if not can_see_cost(user):
        return
    found = {i["vin"]: i async for i in db.dealer_invoices.find(
        {"owner_id": SHARED_OWNER}, {"_id": 0, "vin": 1, "cost": 1, "msrp": 1, "printed_at": 1})}
    for vehicle in vehicles:
        invoice = found.get(str(vehicle.get("vin") or "").strip().upper())
        if invoice:
            vehicle["invoice"] = di.summary(invoice)


@router.post("/dealer-invoices")
async def import_invoices(files: List[UploadFile] = File(...), dry_run: bool = False,
                          authorization: Optional[str] = Header(None)):
    user = await _director(authorization)
    contents, size = [], 0
    for upload in files[:di.MAX_PDFS]:
        data = await upload.read(di.MAX_FILE + 1)
        size += len(data)
        if size > di.MAX_FILE:
            raise HTTPException(status_code=413, detail="Trop gros : 15 Mo au maximum")
        contents.append((upload.filename or "fichier", data))
    result = await run_in_threadpool(di.read, contents, validate_vin_checksum)
    invoices = result["invoices"]

    shared = await db.inventory.find({"owner_id": SHARED_OWNER}, {"_id": 0}).to_list(5000)
    overrides = {o["stock_no"]: o async for o in db.inventory_overrides.find({}, {"_id": 0})}
    for vehicle in shared:
        override = overrides.get(vehicle.get("stock_no")) or {}
        if override and override.get("vin") in (None, "", vehicle.get("vin")):
            vehicle.update({k: v for k, v in (override.get("fields") or {}).items() if k in ("model_code", "color") and v})
    entries = di.code_entries(invoices, shared)
    plan = plan_code_updates(shared, entries, is_dealerconnect_code) if entries else {"changes": [], "refused": []}
    if not dry_run:
        now = datetime.utcnow()
        for invoice in invoices:
            current = await db.dealer_invoices.find_one(
                {"owner_id": SHARED_OWNER, "vin": invoice["vin"]}, {"_id": 0, "printed_at": 1})
            # Une vieille impression ne remplace jamais une plus récente.
            if current and current.get("printed_at", "") > invoice["printed_at"]:
                result["refused"].append({"file": invoice["vin"][-8:], "reason": "plus ancienne que celle déjà rangée"})
                continue
            await db.dealer_invoices.update_one(
                {"owner_id": SHARED_OWNER, "vin": invoice["vin"]},
                {"$set": {**invoice, "pdf": Binary(invoice["pdf"]), "owner_id": SHARED_OWNER,
                          "uploaded_by": user["id"], "updated_at": now}}, upsert=True)
        for change in plan["changes"]:
            await db.inventory.update_one({"stock_no": change["stock_no"], "owner_id": SHARED_OWNER},
                                          {"$set": {change["field"]: change["new"], "updated_at": now}})
            await db.inventory_overrides.update_one(
                {"stock_no": change["stock_no"]},
                {"$set": {"stock_no": change["stock_no"], "vin": change["vin"],
                          f"fields.{change['field']}": change["new"],
                          "updated_by": "facture DealerConnect", "updated_at": now}}, upsert=True)
    vins = {i["vin"] for i in invoices}
    matched = {str(v.get("vin") or "").upper() for v in shared} & vins
    return {"ok": True, "written": not dry_run, "read": len(invoices), "with_stock": len(matched),
            "without_stock": len(vins) - len(matched), "corrections": plan["changes"][:200],
            "corrections_refused": plan["refused"][:200], "refused": result["refused"][:200]}


@router.get("/dealer-invoices/{vin}")
async def get_invoice(vin: str, authorization: Optional[str] = Header(None)):
    await _director(authorization)
    invoice = await db.dealer_invoices.find_one(
        {"owner_id": SHARED_OWNER, "vin": vin.upper()}, {"_id": 0, "pdf": 0, "uploaded_by": 0})
    if not invoice:
        raise HTTPException(status_code=404, detail="Aucune facture pour ce véhicule")
    return invoice


@router.get("/dealer-invoices/{vin}/pdf")
async def get_invoice_pdf(vin: str, authorization: Optional[str] = Header(None)):
    await _director(authorization)
    invoice = await db.dealer_invoices.find_one({"owner_id": SHARED_OWNER, "vin": vin.upper()}, {"pdf": 1})
    if not invoice or not invoice.get("pdf"):
        raise HTTPException(status_code=404, detail="Aucun PDF pour ce véhicule")
    return Response(bytes(invoice["pdf"]), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="POC-{vin.upper()[-8:]}.pdf"',
                             "Cache-Control": "private, no-store"})
