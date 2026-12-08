"""Onglet « Relances » d'eTradeValue : « Fait » et « Plus tard » sur une relance CalcAuto (4 déc. 2026).

Demandé par eTradeValue, de serveur à serveur, signé avec la clé partagée (préfixe `crm:`).
eTradeValue a déjà vérifié la personne (conseiller, directeur ou admin de la concession) ;
CalcAuto revérifie tout de son côté :
  - la relance appartient à un vendeur de CETTE concession (mêmes règles que « Mon équipe ») ;
  - un conseiller ne touche que ses propres relances ; le directeur et l'admin, toute la concession ;
  - « Fait » suit exactement la règle de CalcAuto (suite 2-7-30 jours, double clic ignoré) ;
  - « Plus tard » déplace seulement la date, entre maintenant et un an.
Rien n'est envoyé au client : aucun texto, aucun courriel.
"""
import hashlib
import hmac
import json
import re
import time
from datetime import datetime, timedelta

from services.dealer_stamp import in_dealer
from services.etv_link import LinkError, link_secret, sign
from services.etv_team import DEALER_RE, SKEW_SECONDS, _sellers
from services.followup import is_repeat_done, next_reminder

KINDS = ("submission", "followup")
ACTIONS = ("done", "snooze")
SCOPES = ("seller", "manager")
NOTE_MAX = 500
SNOOZE_MAX_DAYS = 365


def _parse_until(value, now):
    try:
        until = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise LinkError(400, "Date invalide.") from None
    if until.tzinfo:
        until = (until - until.utcoffset()).replace(tzinfo=None)  # CalcAuto garde l'heure UTC sans fuseau
    if until <= now or until > now + timedelta(days=SNOOZE_MAX_DAYS):
        raise LinkError(400, "Date invalide.")
    return until


def verify_action(raw: bytes, timestamp, signature, now=None) -> dict:
    """Demande validée (signature, forme) ; lève LinkError sinon."""
    secret = link_secret()
    try:
        sent = int(timestamp)
    except (TypeError, ValueError):
        raise LinkError(401, "Signature invalide.") from None
    if abs((now if now is not None else time.time()) - sent) > SKEW_SECONDS:
        raise LinkError(401, "Signature expirée.")
    expected = sign(secret, f"crm:{sent}:{hashlib.sha256(raw).hexdigest()}")
    if not hmac.compare_digest(expected.encode(), str(signature or "").encode()):
        raise LinkError(401, "Signature invalide.")
    try:
        data = json.loads(raw)
    except ValueError:
        raise LinkError(400, "Demande invalide.") from None
    if not isinstance(data, dict):
        raise LinkError(400, "Demande invalide.")
    req = {k: str(data.get(k) or "").strip() for k in ("dealer", "actor", "scope", "kind", "id", "action", "until")}
    req["note"] = str(data.get("note") or "").strip()[:NOTE_MAX]
    day = data.get("day")
    req["day"] = day if isinstance(day, int) and not isinstance(day, bool) else None
    if (not re.fullmatch(DEALER_RE, req["dealer"]) or not req["actor"] or len(req["actor"]) > 80
            or req["scope"] not in SCOPES or req["kind"] not in KINDS or req["action"] not in ACTIONS
            or not req["id"] or len(req["id"]) > 64 or (req["kind"] == "followup" and req["day"] is None)):
        raise LinkError(400, "Demande invalide.")
    return req


def _with_note(old, note, actor, now):
    if not note:
        return None
    line = f"[{now.strftime('%Y-%m-%d %H:%M')} UTC · {actor}] {note}"
    old = str(old or "").strip()
    return (old + "\n" + line) if old else line


async def act(db, req, admin_email="", now=None) -> dict:
    """Applique « Fait » ou « Plus tard ». 404 si la relance n'est pas à cette personne."""
    now = now or datetime.utcnow()
    sellers = await _sellers(db, req["dealer"], admin_email)
    collection = db.submissions if req["kind"] == "submission" else db.contacts
    row = await collection.find_one({"id": req["id"]})
    owner = (row or {}).get("owner_id")
    if not row or owner not in sellers or not in_dealer(row, req["dealer"]):
        raise LinkError(404, "Relance introuvable.")
    if req["scope"] == "seller" and sellers[owner]["username"] != req["actor"]:
        raise LinkError(404, "Relance introuvable.")
    until = _parse_until(req["until"], now) if req["action"] == "snooze" else None
    match = {"id": req["id"], "owner_id": owner}

    if req["kind"] == "followup":
        steps = row.get("followups") or []
        if not any(isinstance(s, dict) and s.get("day") == req["day"] for s in steps):
            raise LinkError(404, "Relance introuvable.")
        changed = {"done": True} if req["action"] == "done" else {"due": until, "done": False}
        steps = [{**s, **changed} if isinstance(s, dict) and s.get("day") == req["day"] else s for s in steps]
        await db.contacts.update_one(match, {"$set": {"followups": steps}})
        return {"success": True, "next": until.isoformat() if until else None}

    update = {}
    note = _with_note(row.get("notes"), req["note"], req["actor"], now)
    if note:
        update["notes"] = note[-4000:]
    if req["action"] == "snooze":
        update.update({"reminder_date": until, "reminder_done": False})
        await db.submissions.update_one(match, {"$set": update})
        return {"success": True, "next": until.isoformat()}

    # Même règle que PUT /submissions/{id}/done : la suite 2-7-30 jours se planifie seule.
    if is_repeat_done(row.get("followup_done_at"), now):
        pending = None if row.get("reminder_done") else row.get("reminder_date")
        return {"success": True, "next": pending.isoformat() if hasattr(pending, "isoformat") else None}
    update.update({"reminder_done": True, "status": "contacted", "followup_done_at": now})
    match["followup_step"] = row.get("followup_step")
    following = next_reminder(row.get("submission_date"), row.get("followup_step"), now)
    if following:
        update.update({"reminder_date": following[0], "followup_step": following[1], "reminder_done": False})
    result = await db.submissions.update_one(match, {"$set": update})
    if getattr(result, "matched_count", 1) == 0:
        return {"success": True, "next": None}  # une autre demande est passée la première
    return {"success": True, "next": following[0].isoformat() if following else None}
