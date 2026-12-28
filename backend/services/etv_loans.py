"""Page « Loans » d'eTradeValue : la location la moins chère de chaque véhicule (18 déc. 2026).

Demandé par eTradeValue, de serveur à serveur, avec la clé partagée (préfixe `loans:`).
eTradeValue a déjà vérifié que la personne est admin de cette concession.

Actions :
- `get` : le dernier calcul gardé pour la concession (et lance le recalcul s'il est dû) ;
- `refresh` : recalcule maintenant (« Recalculer maintenant ») ;
- `choice` : garde la possibilité cochée sur la fiche d'un véhicule (déjà calculée, rien à recalculer) ;
  oubliée au changement de mois de programme ou si le rabais change. La fidélité n'est jamais gardée ;
- `rules` : enregistre les rabais ajoutés par l'admin (ex. subvention gouvernementale) ;
- `tick` : appelé régulièrement ; recalcule chaque concession dont le calcul est dû.

Le calcul est dû chaque jour (prix et rabais du site), 1 jour après le dépôt des PDF de promo
(programmes ou guide SCI) et le 17 du mois (services/loans.due_reason). Rien n'est envoyé à personne ; seuls `loans_snapshots` et
`loans_settings` sont écrits.
"""
import asyncio
import hashlib
import hmac
import json
import logging
import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from services import loans
from services.data_store import COLLECTION as DATA_FILES, TAQ_TRIGGERS
from services.etv_link import LinkError, account_email, clean_brands, link_secret, sign

logger = logging.getLogger(__name__)
SKEW_SECONDS = 300
DEALER_RE = r"[a-z0-9][a-z0-9-]{0,60}"
ACTIONS = ("get", "refresh", "rules", "choice", "tick")
MAX_RULES = 40
MAX_CHOICES = 500
_running: Dict[str, asyncio.Task] = {}
_again: set = set()      # demande reçue pendant un calcul : on recalcule une fois de plus


def verify(raw: bytes, timestamp, signature, now=None) -> Dict[str, Any]:
    secret = link_secret()
    try:
        sent = int(timestamp)
    except (TypeError, ValueError):
        raise LinkError(401, "Signature invalide.") from None
    if abs((now if now is not None else time.time()) - sent) > SKEW_SECONDS:
        raise LinkError(401, "Signature expirée.")
    expected = sign(secret, f"loans:{sent}:{hashlib.sha256(raw).hexdigest()}")
    if not hmac.compare_digest(expected.encode(), str(signature or "").encode()):
        raise LinkError(401, "Signature invalide.")
    try:
        data = json.loads(raw)
    except ValueError:
        raise LinkError(400, "Demande invalide.") from None
    if not isinstance(data, dict) or data.get("action") not in ACTIONS:
        raise LinkError(400, "Demande invalide.")
    dealer = str(data.get("dealer") or "").strip().lower()
    if data["action"] != "tick" and not re.fullmatch(DEALER_RE, dealer):
        raise LinkError(400, "Concession invalide.")
    choice = clean_choice(data.get("choice"))
    if data["action"] == "choice" and not choice:
        raise LinkError(400, "Choix invalide.")
    return {"choice": choice, "action": data["action"], "dealer": dealer, "username": str(data.get("username") or "")[:80],
            "brands": clean_brands(data.get("brands")), "rules": clean_rules(data.get("rules"))}


def clean_rules(rules: Any) -> List[Dict[str, Any]]:
    out = []
    for rule in (rules if isinstance(rules, list) else [])[:MAX_RULES]:
        if not isinstance(rule, dict):
            continue
        try:
            amount = round(float(rule.get("amount") or 0), 2)
        except (TypeError, ValueError):
            continue
        if not 0 < amount <= 50000:
            continue
        year = str(rule.get("year") or "").strip()
        out.append({"label": " ".join(str(rule.get("label") or "Rabais ajouté").split())[:60],
                    "brand": " ".join(str(rule.get("brand") or "").split())[:30],
                    "model": " ".join(str(rule.get("model") or "").split())[:40],
                    "year": year if re.fullmatch(r"20\d\d", year) else "",
                    "amount": amount, "after_tax": rule.get("after_tax", True) is not False,
                    "active": rule.get("active", True) is not False})
    return out


def clean_choice(choice: Any) -> Optional[Dict[str, Any]]:
    """Cases cochées sur la fiche d'un véhicule ; None si la demande n'est pas valable."""
    if not isinstance(choice, dict) or not re.fullmatch(r"[A-Za-z0-9-]{1,30}", str(choice.get("stock") or "")):
        return None
    try:
        amount = round(float(choice.get("amount") or 0), 2)
    except (TypeError, ValueError):
        return None
    if not 0 <= amount <= 100000:
        return None
    if choice.get("option") not in ("", "std+", "alt", "alt+"):
        return None
    return {"stock": str(choice["stock"]), "amount": amount, "option": choice["option"]}


def choices_for(settings: Dict[str, Any], month: Any, year: Any) -> Dict[str, Dict[str, Any]]:
    """Choix encore valables : ceux faits pendant ce mois de programme."""
    return {c["stock"]: c for c in settings.get("choices") or [] if c.get("period") == f"{year}-{month}"}


async def last_deposit(db) -> Optional[datetime]:
    """Dernier dépôt de PDF de promo : programmes du mois ou guide SCI (taux, résiduels)."""
    moments = []
    latest = await db.programs.find_one(sort=[("program_year", -1), ("program_month", -1)])
    if latest:
        newest = await db.programs.find_one({"program_month": latest.get("program_month"),
                                             "program_year": latest.get("program_year")},
                                            sort=[("created_at", -1)])
        if newest and isinstance(newest.get("created_at"), datetime):
            moments.append(newest["created_at"])
    async for doc in db[DATA_FILES].find({"name": {"$regex": "^(" + "|".join(TAQ_TRIGGERS) + ")"}},
                                         {"updated_at": 1}):
        if isinstance(doc.get("updated_at"), datetime):
            moments.append(doc["updated_at"])
    return max(moments) if moments else None


async def _user_for(db, settings: Dict[str, Any]) -> Dict[str, Any]:
    dealer, username = settings["_id"], settings.get("username") or ""
    user = None
    if username:
        email = account_email(username, dealer)
        user = await db.users.find_one({"etv_link_key": email}) or await db.users.find_one({"email": email})
    if not user or str(user.get("dealer_slug") or dealer).lower() != dealer:
        user = {"id": f"loans-{dealer}", "dealer_slug": dealer, "etv_role": "admin"}
    if not str(user.get("etv_username") or "").strip() or not user.get("etv_role"):
        # Le calcul du jour tourne sans personne : sans nom de compte, la lecture des factures
        # (PDSF, code de modèle) était refusée sans bruit et un véhicule arrivé mais pas encore
        # sur le site restait à 0 $ (stock 47038, Daniel, 28 déc. 2026). eTradeValue revérifie
        # que ce compte existe et est actif dans la concession.
        user = {**user, "etv_username": str(user.get("etv_username") or username or "admin").strip() or "admin",
                "etv_role": user.get("etv_role") or "admin"}
    if settings.get("brands"):
        user = {**user, "etv_brands": settings["brands"]}
    return user


async def compute(db, dealer: str, reason: str) -> Dict[str, Any]:
    from routers.inventory import _decode_vin, _latest_programs, inventory_for
    from routers.sci import get_sci_lease_rates, get_sci_residuals
    from services.shared_inventory import SHARED_OWNER
    settings = await db.loans_settings.find_one({"_id": dealer}) or {"_id": dealer}
    user = await _user_for(db, settings)
    vehicles = await inventory_for(user)
    # Ram 2500/3500 : cabine, boîte et traction changent le résiduel et la fiche du site ne les dit pas.
    for v in vehicles:
        if str(v.get("model") or "").strip() in ("2500", "3500") and (v.get("type") or "neuf") == "neuf":
            v["residual_body"] = loans.hd_body_from_code(v.get("invoice_code"))     # la facture fait foi
            if not v["residual_body"]:
                decoded = await _decode_vin(v.get("vin"))
                v["residual_body"] = loans.hd_residual_body(decoded.get("cab"), decoded.get("drive"),
                                                            decoded.get("bed"))
    programs = await _latest_programs()
    period = programs[0] if programs else {}
    result = loans.build(vehicles, programs, await get_sci_lease_rates(), await get_sci_residuals(),
                         settings.get("rules") or [], shared_owner=SHARED_OWNER)
    snapshot = {"_id": dealer, "computed_at": datetime.utcnow(), "reason": reason,
                "program_month": period.get("program_month"), "program_year": period.get("program_year"),
                **result}
    await db.loans_snapshots.replace_one({"_id": dealer}, snapshot, upsert=True)
    return snapshot


def start(db, dealer: str, reason: str) -> bool:
    """Lance le calcul en arrière-plan ; faux s'il tourne déjà pour cette concession."""
    task = _running.get(dealer)
    if task and not task.done():
        _again.add(dealer)
        return False

    async def run():
        try:
            await compute(db, dealer, reason)
            while dealer in _again:
                _again.discard(dealer)
                await compute(db, dealer, reason)
        except Exception as exc:  # une panne ne casse jamais le serveur
            logger.warning(f"[loans] calcul impossible pour {dealer}: {type(exc).__name__}: {exc}")
            await db.loans_snapshots.update_one({"_id": dealer}, {"$set": {
                "last_error": f"{type(exc).__name__}", "last_error_at": datetime.utcnow()}}, upsert=True)

    _running[dealer] = asyncio.create_task(run())
    return True


def _public(snapshot: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not snapshot:
        return {"rows": [], "skipped": [], "computed_at": None}
    out = {k: v for k, v in snapshot.items() if k != "_id"}
    for key in ("computed_at", "last_error_at"):
        if isinstance(out.get(key), datetime):
            out[key] = out[key].isoformat() + "Z"
    return out


async def handle(db, req: Dict[str, Any]) -> Dict[str, Any]:
    if req["action"] == "tick":
        return {"success": True, "started": await tick(db)}
    dealer = req["dealer"]
    update = {"brands": req["brands"]} if req["brands"] else {}
    if req["username"]:
        update["username"] = req["username"]
    if req["action"] == "rules":
        update["rules"] = req["rules"]
    if req["action"] == "choice":
        shown = await db.loans_snapshots.find_one({"_id": dealer}) or {}
        saved = (await db.loans_settings.find_one({"_id": dealer}) or {}).get("choices") or []
        fresh = {**req["choice"], "by": req["username"], "at": datetime.utcnow(),
                 "period": f"{shown.get('program_year')}-{shown.get('program_month')}"}
        update["choices"] = [c for c in saved if c.get("stock") != fresh["stock"]][-(MAX_CHOICES - 1):] + [fresh]
    await db.loans_settings.update_one({"_id": dealer}, {"$set": {**update, "updated_at": datetime.utcnow()}},
                                       upsert=True)
    snapshot = await db.loans_snapshots.find_one({"_id": dealer})
    started = False
    reasons = {"refresh": "Demande de l'admin", "rules": "Rabais ajoutés modifiés"}
    if req["action"] in reasons:
        started = start(db, dealer, reasons[req["action"]])
    else:
        reason = loans.due_reason(datetime.utcnow(), await last_deposit(db), (snapshot or {}).get("computed_at"))
        if reason or not snapshot or not snapshot.get("computed_at"):
            started = start(db, dealer, reason or "Premier calcul")
    settings = await db.loans_settings.find_one({"_id": dealer}) or {}
    task = _running.get(dealer)
    return {"success": True, "dealer": dealer, "running": bool(task and not task.done()), "started": started,
            "choices": {k: {"amount": c["amount"], "option": c["option"]} for k, c in choices_for(
                settings, (snapshot or {}).get("program_month"), (snapshot or {}).get("program_year")).items()},
            "rules": settings.get("rules") or [], "last_deposit": _iso(await last_deposit(db)),
            **_public(snapshot)}


def _iso(moment: Optional[datetime]) -> Optional[str]:
    return moment.isoformat() + "Z" if isinstance(moment, datetime) else None


async def tick(db) -> List[str]:
    """Recalcule chaque concession dont le calcul est dû (1 jour après un dépôt, le 17)."""
    deposit = await last_deposit(db)
    started = []
    async for settings in db.loans_settings.find({}, {"_id": 1}):
        dealer = settings["_id"]
        snapshot = await db.loans_snapshots.find_one({"_id": dealer}, {"computed_at": 1})
        reason = loans.due_reason(datetime.utcnow(), deposit, (snapshot or {}).get("computed_at"))
        if reason and start(db, dealer, reason):
            started.append(dealer)
    return started


async def watch(db, interval: float = 1800.0) -> None:
    """Boucle du serveur : même vérification toutes les 30 minutes tant qu'il est éveillé."""
    while True:
        await asyncio.sleep(interval)
        try:
            await tick(db)
        except Exception as exc:
            logger.warning(f"[loans] vérification impossible: {type(exc).__name__}")
