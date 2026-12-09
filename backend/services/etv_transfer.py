"""Transfert du CRM CalcAuto d'un membre du personnel à un autre (30 nov. 2026).

Demandé par eTradeValue, de serveur à serveur, avec la clé partagée. Rien n'est effacé :
les fiches changent de propriétaire et gardent la trace de l'ancien (`transferred_from`).
L'opération peut être relancée : elle ne déplace que ce qui reste.
"""
import hashlib
import hmac
import json
import re
import time
import uuid
from datetime import datetime

from services.etv_link import DEMO_EMAIL, STAFF_ROLES, LinkError, account_email, link_secret, sign

SKEW_SECONDS = 300


def verify_transfer(raw: bytes, timestamp, signature, now=None) -> dict:
    """Corps vérifié de la demande ; lève LinkError sinon."""
    secret = link_secret()
    try:
        sent = int(timestamp)
    except (TypeError, ValueError):
        raise LinkError(401, "Signature invalide.") from None
    if abs((now if now is not None else time.time()) - sent) > SKEW_SECONDS:
        raise LinkError(401, "Signature expirée.")
    expected = sign(secret, f"transfer:{sent}:{hashlib.sha256(raw).hexdigest()}")
    if not hmac.compare_digest(expected.encode(), str(signature or "").encode()):
        raise LinkError(401, "Signature invalide.")
    try:
        data = json.loads(raw)
    except ValueError:
        raise LinkError(400, "Demande invalide.") from None
    if not isinstance(data, dict):
        raise LinkError(400, "Demande invalide.")
    dealer, source, target, role = (str(data.get(k) or "").strip() for k in ("dealer", "from", "to", "to_role"))
    if (not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", dealer) or role not in STAFF_ROLES
            or not all(re.fullmatch(r"[^\s@/]{1,80}", u) for u in (source, target))
            or source.lower() == target.lower()):
        raise LinkError(400, "Demande invalide.")
    return {"dealer": dealer, "from": source, "to": target, "to_role": role,
            "to_name": str(data.get("to_name") or target).strip()[:80] or target,
            "deactivate": data.get("deactivate") is True}


async def _accounts(db, username, dealer):
    """(compte provisoire eTradeValue, compte personnel relié), l'un ou l'autre absent."""
    email = account_email(username, dealer)
    return await db.users.find_one({"email": email}), await db.users.find_one({"etv_link_key": email})


async def _receiver(db, req):
    """Compte où l'autre conseiller arrive par eTradeValue ; créé s'il n'est jamais venu."""
    own, linked = await _accounts(db, req["to"], req["dealer"])
    user = linked or own
    if user:
        if user.get("is_blocked"):
            raise LinkError(409, "Le compte CalcAuto qui reçoit est désactivé.")
        return user
    user = {"id": str(uuid.uuid4()), "email": account_email(req["to"], req["dealer"]), "password_hash": "",
            "is_blocked": False, "is_admin": False, "name": req["to_name"], "dealer_slug": req["dealer"],
            "etv_username": req["to"], "etv_role": req["to_role"], "etv_name": req["to_name"],
            "created_at": datetime.utcnow()}
    await db.users.insert_one(dict(user))
    return user


async def transfer(db, req, admin_email="") -> dict:
    own, linked = await _accounts(db, req["from"], req["dealer"])
    counts = {"contacts": 0, "soumissions": 0, "deja_chez_lui": 0, "compte_relie_ignore": False}
    sources = [own] if own else []
    if linked:
        # Compte personnel relié : jamais un administrateur, la démo, ou une autre concession.
        if (linked.get("is_admin") or linked.get("email") in (admin_email, DEMO_EMAIL)
                or (linked.get("dealer_slug") or "") != req["dealer"]):
            counts["compte_relie_ignore"] = True
        else:
            sources.append(linked)
    if not sources:
        return counts
    target = await _receiver(db, req)
    for source in sources:
        if source["id"] == target["id"]:
            continue
        stamp = {"owner_id": target["id"], "transferred_from": source["id"], "transferred_at": datetime.utcnow(),
                 "dealer_slug": req["dealer"]}
        for contact in await db.contacts.find({"owner_id": source["id"]}).to_list(None):
            eval_id = contact.get("etv_eval_id")
            change = dict(stamp)
            if eval_id:
                # Un directeur a aussi les dossiers des autres : seuls les siens suivent.
                if str(contact.get("etv_advisor") or "").strip().lower() not in (req["from"].lower(), req["to"].lower()):
                    continue
                change["etv_advisor"] = req["to"]
                existing = await db.contacts.find_one({"owner_id": target["id"], "etv_eval_id": eval_id})
                if existing:
                    # Le dossier est déjà chez lui : on ajoute seulement ce qui lui manque.
                    keep = {k: contact[k] for k in ("followups", "desired_local")
                            if contact.get(k) and not existing.get(k)}
                    await db.contacts.update_one({"id": existing["id"]}, {"$set": {**keep, "etv_advisor": req["to"]}})
                    counts["deja_chez_lui"] += 1
                    continue
            result = await db.contacts.update_one({"id": contact["id"], "owner_id": source["id"]}, {"$set": change})
            counts["contacts"] += result.modified_count
        # Les offres avant les soumissions : une reprise après coupure retrouve toujours les deux.
        await db.better_offers.update_many({"owner_id": source["id"]},
                                           {"$set": {"owner_id": target["id"], "dealer_slug": req["dealer"]}})
        moved = await db.submissions.update_many({"owner_id": source["id"]}, {"$set": stamp})
        counts["soumissions"] += moved.modified_count
        if req["deactivate"]:
            # Sans ceci, une session CalcAuto déjà ouverte survivrait au départ.
            await db.tokens.delete_many({"user_id": source["id"]})
    return counts
