"""Connexion par eTradeValue et dossiers d'évaluation (client, reprise, véhicule convoité)."""
import asyncio
import os
import secrets
import uuid
from datetime import datetime
from typing import Optional

import httpx
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from database import db, ADMIN_EMAIL
from dependencies import generate_token, get_current_user, hash_password
from services.etv_link import (ETV_PROFILE_KEYS, LinkError, desired_request, account_email, etv_profile_fields, browser_key_hash, calendar_feed,
                               dossiers_request, effective_desired, is_calcauto_admin,
                               is_etv_only_account, is_import_owner, link_refusal, listing_request, pairing,
                               safe_listing_url, same_browser, trade_summary, verify_ticket)

from services import etv_client, etv_crm, etv_loans, etv_stock_numbers, etv_sync, etv_team, etv_transfer

router = APIRouter()


class TicketLogin(BaseModel):
    ticket: str
    client: str = ""


class AccountLink(BaseModel):
    email: str
    password: str


class DossierNote(BaseModel):
    note: str = ""


class DesiredPairing(BaseModel):
    stock: str = ""
    label: str = ""
    price: Optional[float] = None


def _etv_api_url() -> str:
    return (os.environ.get("ETV_API_URL") or "https://kenbot-dashboard-api.onrender.com").rstrip("/")


def _http_error(err: LinkError) -> HTTPException:
    return HTTPException(status_code=err.status, detail=err.detail)


@router.post("/auth/etv-login")
async def etv_login(body: TicketLogin):
    """Échange un billet d'eTradeValue contre une session au nom du conseiller."""
    try:
        identity = verify_ticket(body.ticket)
    except LinkError as err:
        raise _http_error(err) from None

    email = account_email(identity["username"], identity["dealer_slug"])
    admin = is_calcauto_admin(identity["role"], identity["dealer_slug"]) or identity.get("super") is True
    etv_fields = etv_profile_fields(identity)
    # Compte CalcAuto que cette personne a relié elle-même (son mot de passe à l'appui) :
    # elle y retrouve ses contacts et ses soumissions, avec ses dossiers d'évaluation.
    linked = await db.users.find_one({"etv_link_key": email})
    if linked:
        public_user = {"name": linked.get("name") or identity["name"], "email": linked["email"],
                       "is_admin": bool(linked.get("is_admin")) or linked["email"] == ADMIN_EMAIL or etv_fields["etv_super"],
                       "can_import": is_import_owner({**linked, **etv_fields}, ADMIN_EMAIL), **etv_fields}
    else:
        public_user = {"name": identity["name"], "email": email, "is_admin": admin,
                       "can_import": is_import_owner({"email": email, **etv_fields}, ADMIN_EMAIL), **etv_fields}

    # Un billet ne sert qu'une fois : son numéro est retenu jusqu'à son expiration.
    # Seule exception : le même navigateur qui le représente (page rechargée pendant
    # le réveil du serveur) retrouve la session déjà ouverte, sans en créer une autre.
    used = await db.etv_nonces.find_one({"nonce": identity["nonce"]})
    if used:
        if not same_browser(used.get("client_hash"), body.client):
            raise HTTPException(status_code=401, detail="Billet déjà utilisé. Rouvrez le calculateur à partir d'eTradeValue.")
        for _ in range(20):
            session = await db.tokens.find_one({"token": used.get("token")})
            if session:
                return {"success": True, "token": session["token"], "user": {"id": session["user_id"], **public_user}}
            await asyncio.sleep(0.25)
        raise HTTPException(status_code=401, detail="Billet déjà utilisé. Rouvrez le calculateur à partir d'eTradeValue.")
    token = generate_token()
    await db.etv_nonces.insert_one({"nonce": identity["nonce"], "token": token,
                                    "client_hash": browser_key_hash(body.client),
                                    "expires_at": datetime.utcfromtimestamp(identity["expires"])})
    await db.etv_nonces.delete_many({"expires_at": {"$lt": datetime.utcnow()}})

    profile = {"name": identity["name"], **etv_fields, "is_admin": admin, "last_login": datetime.utcnow()}
    user = linked or await db.users.find_one({"email": email})
    if user and user.get("is_blocked"):
        raise HTTPException(status_code=403, detail="Compte bloqué.")
    if linked:
        # Le nom et les droits du compte personnel ne sont pas touchés.
        await db.users.update_one({"id": linked["id"]}, {"$set": {**etv_fields, "last_login": datetime.utcnow()}})
        user_id = linked["id"]
    elif user:
        await db.users.update_one({"email": email}, {"$set": profile})
        user_id = user["id"]
    else:
        user_id = str(uuid.uuid4())
        # Aucun mot de passe utilisable : ce compte n'entre que par eTradeValue.
        await db.users.insert_one({"id": user_id, "email": email, "password_hash": "", "is_blocked": False,
                                   "created_at": datetime.utcnow(), **profile})

    await db.tokens.insert_one({"user_id": user_id, "token": token, "created_at": datetime.utcnow()})
    return {"success": True, "token": token, "user": {"id": user_id, **public_user}}


async def _fetch_dossiers(user: dict) -> list:
    try:
        request = dossiers_request(user)
    except LinkError as err:
        raise _http_error(err) from None
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(f"{_etv_api_url()}/api/calcauto/dossiers",
                                        params=request["params"], headers=request["headers"])
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="eTradeValue ne répond pas. Réessayez dans un instant.") from None
    if response.status_code in (401, 403):
        raise HTTPException(status_code=403, detail="eTradeValue refuse l'accès à ces dossiers.")
    if response.status_code != 200:
        raise HTTPException(status_code=502, detail="eTradeValue ne répond pas. Réessayez dans un instant.")
    data = response.json()
    return data.get("dossiers") if isinstance(data, dict) and isinstance(data.get("dossiers"), list) else []


@router.post("/etv/sync")
async def sync_dossiers(authorization: Optional[str] = Header(None)):
    """Recopie dans les contacts du conseiller les évaluations qu'il a le droit de voir."""
    user = await get_current_user(authorization)
    result = await etv_sync.apply_dossiers(db, user, await _fetch_dossiers(user))
    return {"success": True, **result}


# Recopie demandée par eTradeValue (reprise créée, puis à intervalle régulier) : une seule à la fois.
_sync_pending = etv_sync.Pending()
_sync_tasks = set()


async def _run_dealer_sync(dealer):
    while dealer is not None:
        try:
            await etv_sync.sync_all(db, dealer, _fetch_dossiers)
        except Exception:
            pass
        dealer = _sync_pending.finish()


@router.post("/etv/sync-dealer")
async def sync_dealer(request: Request, x_calcauto_timestamp: str = Header(default=""),
                      x_calcauto_signature: str = Header(default="")):
    """eTradeValue vient de créer une reprise : la fiche CRM et ses relances sont posées tout de suite,
    sans attendre que le conseiller ouvre CalcAuto. Rien n'est envoyé au client."""
    raw = await request.body()
    if len(raw) > 1024:
        raise HTTPException(status_code=413, detail="Demande trop lourde.")
    try:
        dealer = etv_sync.verify_sync(raw, x_calcauto_timestamp, x_calcauto_signature)
    except LinkError as err:
        raise _http_error(err) from None
    if not _sync_pending.ask(dealer):
        return {"success": True, "queued": True}
    task = asyncio.create_task(_run_dealer_sync(dealer))
    _sync_tasks.add(task)
    task.add_done_callback(_sync_tasks.discard)
    return {"success": True, "queued": False}


@router.post("/etv/link-account")
async def link_account(body: AccountLink, authorization: Optional[str] = Header(None)):
    """Relie l'entrée eTradeValue au compte CalcAuto existant de la personne.

    Elle prouve que le compte est le sien avec son mot de passe CalcAuto. Ensuite,
    l'entrée par eTradeValue ouvre ce compte : contacts, soumissions et dossiers
    d'évaluation au même endroit.
    """
    user = await get_current_user(authorization)
    if not is_etv_only_account(user):
        raise HTTPException(status_code=400, detail="Ouvrez le calculateur à partir d'eTradeValue pour relier votre compte.")
    if not body.password:
        raise HTTPException(status_code=401, detail="Courriel ou mot de passe incorrect")
    target = await db.users.find_one({"email": body.email.strip().lower(),
                                      "password_hash": hash_password(body.password)})
    if not target:
        raise HTTPException(status_code=401, detail="Courriel ou mot de passe incorrect")
    reason = link_refusal(target, user["email"])
    if reason:
        raise HTTPException(status_code=403, detail=reason)

    etv_fields = {field: user.get(field) for field in ETV_PROFILE_KEYS}
    await db.users.update_one({"id": target["id"]}, {"$set": {"etv_link_key": user["email"], **etv_fields,
                                                              "last_login": datetime.utcnow()}})
    # Les dossiers déjà recopiés suivent ; le compte provisoire ne sert plus.
    await db.contacts.update_many({"owner_id": user["id"]}, {"$set": {"owner_id": target["id"]}})
    await db.users.update_one({"id": user["id"]}, {"$set": {"linked_to": target["id"]}})
    await db.tokens.delete_many({"user_id": user["id"]})

    token = generate_token()
    await db.tokens.insert_one({"user_id": target["id"], "token": token, "created_at": datetime.utcnow()})
    return {"success": True, "token": token,
            "user": {"id": target["id"], "name": target.get("name"), "email": target["email"],
                     "is_admin": bool(target.get("is_admin")) or target["email"] == ADMIN_EMAIL, "can_import": is_import_owner(target, ADMIN_EMAIL), **etv_fields}}


@router.put("/etv/dossiers/{eval_id}/desired")
async def pair_desired_vehicle(eval_id: str, body: DesiredPairing, authorization: Optional[str] = Header(None)):
    """Le conseiller jumelle un véhicule de l'inventaire à un contact d'évaluation.

    Le choix est gardé à part : la synchronisation avec eTradeValue ne l'écrase
    pas. Un numéro vide l'enlève et rend la place au véhicule de l'évaluation.
    """
    user = await get_current_user(authorization)
    key = {"owner_id": user["id"], "etv_eval_id": eval_id}
    if not await db.contacts.find_one(key):
        raise HTTPException(status_code=404, detail="Dossier introuvable.")
    chosen = pairing(body.stock, body.label, body.price)
    if chosen:
        await db.contacts.update_one(key, {"$set": {"desired_local": chosen}})
    else:
        await db.contacts.update_one(key, {"$unset": {"desired_local": ""}})
    contact = await db.contacts.find_one(key)
    etv_updated = await _push_desired(user, eval_id, chosen) if chosen else False
    return {"success": True, "desired": effective_desired(contact or {}), "desired_paired": bool(chosen),
            "etv_updated": etv_updated}


async def _push_desired(user: dict, eval_id: str, chosen: dict) -> bool:
    """Le véhicule choisi ici devient le véhicule convoité de la fiche dans eTradeValue.
    Au mieux : si eTradeValue ne répond pas, le choix reste gardé ici et rien ne bloque."""
    try:
        request = desired_request(user, eval_id, chosen)
    except LinkError:
        return False
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.put(f"{_etv_api_url()}/api/calcauto/dossiers/{eval_id}/desired",
                                        params=request["params"], headers=request["headers"], json=request["json"])
        return response.status_code == 200
    except httpx.HTTPError:
        return False


@router.get("/etv/listing")
async def vehicle_listing(stock: str = "", authorization: Optional[str] = Header(None)):
    """Lien de la fiche du site pour ce véhicule (aperçu avec photo dans le texto).

    Sans lien avec eTradeValue, ou si le véhicule n'est plus en vente, le lien
    est vide : le texto part quand même, sans aperçu.
    """
    user = await get_current_user(authorization)
    try:
        request = listing_request(user, stock)
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(f"{_etv_api_url()}/api/calcauto/fiche",
                                        params=request["params"], headers=request["headers"])
        data = response.json() if response.status_code == 200 else {}
    except (LinkError, httpx.HTTPError, ValueError):
        data = {}
    return {"url": safe_listing_url(data.get("url") if isinstance(data, dict) else "")}


def _etv_web_url() -> str:
    return (os.environ.get("ETV_WEB_URL") or "https://app.etradevalue.ca").rstrip("/")


async def _pending_followups(owner_id: str) -> list:
    """Relances non faites de ce compte, de la plus proche à la plus lointaine."""
    contacts = await db.contacts.find({"owner_id": owner_id, "source": "etradevalue"}).to_list(10000)
    items = []
    for contact in contacts:
        for step in contact.get("followups") or []:
            if not isinstance(step, dict) or step.get("done") or not isinstance(step.get("due"), datetime):
                continue
            items.append({"eval_id": contact.get("etv_eval_id"), "day": step.get("day"), "due": step["due"],
                          "name": contact.get("name"), "phone": contact.get("phone"), "email": contact.get("email"),
                          "trade": contact.get("trade"), "desired": effective_desired(contact),
                          "advisor": contact.get("etv_advisor"), "notes": contact.get("notes") or ""})
    return sorted(items, key=lambda item: item["due"])


@router.get("/etv/followups")
async def list_followups(authorization: Optional[str] = Header(None)):
    """Relances d'évaluation du conseiller : celles qui sont dues et celles qui s'en viennent."""
    user = await get_current_user(authorization)
    now = datetime.utcnow()
    items = [{**item, "due": item["due"].isoformat() + "Z", "overdue": item["due"] <= now,
              "etv_eval_id": item["eval_id"], "etv_advisor": item["advisor"]}
             for item in await _pending_followups(user["id"])]
    return {"followups": items, "due_count": sum(1 for item in items if item["overdue"])}


@router.put("/etv/followups/{eval_id}/{day}/done")
async def complete_followup(eval_id: str, day: int, authorization: Optional[str] = Header(None)):
    """Le conseiller a relancé son client : la relance sort de la liste et du calendrier."""
    user = await get_current_user(authorization)
    key = {"owner_id": user["id"], "etv_eval_id": eval_id}
    contact = await db.contacts.find_one(key)
    steps = (contact or {}).get("followups") or []
    if not any(isinstance(step, dict) and step.get("day") == day for step in steps):
        raise HTTPException(status_code=404, detail="Relance introuvable.")
    steps = [{**step, "done": True} if step.get("day") == day else step for step in steps]
    await db.contacts.update_one(key, {"$set": {"followups": steps}})
    return {"success": True}


@router.put("/etv/dossiers/{eval_id}/note")
async def add_dossier_note(eval_id: str, body: DossierNote, authorization: Optional[str] = Header(None)):
    """Note au dossier d'un client venu d'une reprise (16 déc. 2026), à tout moment, sans attendre
    une relance. La note va aussi aux copies du même dossier dans la concession. Rien n'est envoyé au client."""
    user = await get_current_user(authorization)
    contact = await db.contacts.find_one({"owner_id": user["id"], "etv_eval_id": eval_id})
    if not contact:
        raise HTTPException(status_code=404, detail="Dossier introuvable.")
    note = str(body.note or "").strip()[:etv_crm.NOTE_MAX]
    if not note:
        raise HTTPException(status_code=400, detail="Note vide.")
    actor = str(user.get("etv_username") or user.get("name") or user.get("email") or "")[:80]
    notes = await etv_crm.note_contact(db, contact, note, actor, datetime.utcnow())
    return {"success": True, "notes": notes}


@router.post("/etv/calendar-link")
async def calendar_link(authorization: Optional[str] = Header(None)):
    """Adresse privée du calendrier des relances, à abonner une seule fois dans le téléphone."""
    user = await get_current_user(authorization)
    token = user.get("calendar_token")
    if not token:
        token = secrets.token_urlsafe(32)
        await db.users.update_one({"id": user["id"]}, {"$set": {"calendar_token": token}})
    return {"path": f"/api/etv/calendar/{token}.ics"}


@router.get("/etv/calendar/{token}.ics")
async def calendar_file(token: str):
    """Calendrier des relances. L'adresse contient une clé secrète propre à la personne."""
    user = await db.users.find_one({"calendar_token": token}) if len(token) >= 32 else None
    if not user or user.get("is_blocked"):
        raise HTTPException(status_code=404, detail="Calendrier introuvable.")
    items = [{**item, "trade": trade_summary(item.get("trade"))} for item in await _pending_followups(user["id"])]
    return Response(content=calendar_feed(items, _etv_web_url(), datetime.utcnow()),
                    media_type="text/calendar; charset=utf-8", headers={"Cache-Control": "no-store"})


@router.post("/etv/transfer")
async def transfer_crm(request: Request, x_calcauto_timestamp: str = Header(default=""),
                       x_calcauto_signature: str = Header(default="")):
    """Départ d'un conseiller : eTradeValue, qui a vérifié qui le demande, fait suivre son CRM."""
    raw = await request.body()
    if len(raw) > 4096:
        raise HTTPException(status_code=413, detail="Demande trop lourde.")
    try:
        req = etv_transfer.verify_transfer(raw, x_calcauto_timestamp, x_calcauto_signature)
        return {"success": True, "moved": await etv_transfer.transfer(db, req, ADMIN_EMAIL)}
    except LinkError as err:
        raise _http_error(err) from None


@router.post("/etv/crm-action")
async def crm_action(request: Request, x_calcauto_timestamp: str = Header(default=""),
                     x_calcauto_signature: str = Header(default="")):
    """Onglet « Relances » d'eTradeValue : « Fait » ou « Plus tard » sur une relance. Rien n'est envoyé au client."""
    raw = await request.body()
    if len(raw) > 4096:
        raise HTTPException(status_code=413, detail="Demande trop lourde.")
    try:
        req = etv_crm.verify_action(raw, x_calcauto_timestamp, x_calcauto_signature)
        return await etv_crm.act(db, req, ADMIN_EMAIL)
    except LinkError as err:
        raise _http_error(err) from None


@router.post("/etv/crm-client")
async def crm_client(request: Request, x_calcauto_timestamp: str = Header(default=""),
                     x_calcauto_signature: str = Header(default="")):
    """eTradeValue : changer le nom d'un client ou fusionner deux fiches. L'ancien nom est gardé sur chaque fiche."""
    raw = await request.body()
    if len(raw) > 4096:
        raise HTTPException(status_code=413, detail="Demande trop lourde.")
    try:
        req = etv_client.verify_client(raw, x_calcauto_timestamp, x_calcauto_signature)
        return await etv_client.apply(db, req, ADMIN_EMAIL)
    except LinkError as err:
        raise _http_error(err) from None


@router.post("/etv/team-crm")
async def team_crm(request: Request, x_calcauto_timestamp: str = Header(default=""),
                   x_calcauto_signature: str = Header(default="")):
    """Vue « Mon équipe » d'eTradeValue : calculs et contacts des vendeurs d'une concession. Lecture seule."""
    raw = await request.body()
    if len(raw) > 1024:
        raise HTTPException(status_code=413, detail="Demande trop lourde.")
    try:
        dealer = etv_team.verify_team(raw, x_calcauto_timestamp, x_calcauto_signature)
        return await etv_team.team_crm(db, dealer, ADMIN_EMAIL)
    except LinkError as err:
        raise _http_error(err) from None


@router.post("/etv/stock-numbers")
async def stock_numbers_from_etv(request: Request, x_calcauto_timestamp: str = Header(default=""),
                            x_calcauto_signature: str = Header(default="")):
    """Numéros de stock à donner, depuis l'Inventaire d'eTradeValue : même liste et même base que
    l'Inventaire de CalcAuto (22 déc. 2026)."""
    raw = await request.body()
    if len(raw) > 2048:
        raise HTTPException(status_code=413, detail="Demande trop lourde.")
    try:
        req = etv_stock_numbers.verify(raw, x_calcauto_timestamp, x_calcauto_signature)
    except LinkError as err:
        raise _http_error(err) from None
    from routers.inventory import assign_stock_number, stock_number_rows
    user = etv_stock_numbers.user_for(req)
    if req["action"] == "list":
        return await stock_number_rows(user)
    return await assign_stock_number(user, req["vin"], req["stock_no"], f"etv:{req['username']}")


@router.post("/etv/loans")
async def loans_page(request: Request, x_calcauto_timestamp: str = Header(default=""),
                     x_calcauto_signature: str = Header(default="")):
    """Page « Loans » d'eTradeValue (admin) : meilleure location par stock, recalculée 1 jour
    après le dépôt des PDF de promo, le 17 du mois ou sur demande. Rien n'est envoyé."""
    raw = await request.body()
    if len(raw) > 16384:
        raise HTTPException(status_code=413, detail="Demande trop lourde.")
    try:
        req = etv_loans.verify(raw, x_calcauto_timestamp, x_calcauto_signature)
    except LinkError as err:
        raise _http_error(err) from None
    return await etv_loans.handle(db, req)
