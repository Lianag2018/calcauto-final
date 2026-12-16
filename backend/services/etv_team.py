"""Vue « Mon équipe » d'eTradeValue : les calculs CalcAuto des vendeurs d'UNE concession (3 déc. 2026).

Demandé par eTradeValue, de serveur à serveur, avec la clé partagée — eTradeValue a déjà vérifié
que la personne est directeur ou admin de cette concession. CalcAuto ne fait que LIRE :
  - seulement les comptes de cette concession (`dealer_slug`), jamais la démo ni une autre concession ;
  - le compte propriétaire de CalcAuto (`ADMIN_EMAIL`) compte comme un vendeur de SA concession :
    la première de `CALCAUTO_ADMIN_DEALERS` (4 déc. 2026, demande de Daniel : ses calculs manquaient
    dans « Mon équipe »). Il n'apparaît jamais dans une autre concession ;
  - les soumissions (calculs) et les contacts de ces comptes, les plus récents d'abord, plafonnés ;
  - rien n'est écrit, rien n'est envoyé.
eTradeValue jumelle ensuite ces fiches avec les reprises de la même concession.
"""
import hashlib
import hmac
import json
import os
import re
import time

from services.dealer_stamp import in_dealer, owner_dealer
from services.etv_link import DEMO_EMAIL, LinkError, link_secret, sign

SKEW_SECONDS = 300
MAX_ROWS = 2000
DEALER_RE = r"[a-z0-9][a-z0-9-]{0,60}"


def verify_team(raw: bytes, timestamp, signature, now=None) -> str:
    """Concession demandée, après vérification de la signature ; lève LinkError sinon."""
    secret = link_secret()
    try:
        sent = int(timestamp)
    except (TypeError, ValueError):
        raise LinkError(401, "Signature invalide.") from None
    if abs((now if now is not None else time.time()) - sent) > SKEW_SECONDS:
        raise LinkError(401, "Signature expirée.")
    expected = sign(secret, f"team:{sent}:{hashlib.sha256(raw).hexdigest()}")
    if not hmac.compare_digest(expected.encode(), str(signature or "").encode()):
        raise LinkError(401, "Signature invalide.")
    try:
        data = json.loads(raw)
    except ValueError:
        raise LinkError(400, "Demande invalide.") from None
    dealer = str(data.get("dealer") or "").strip() if isinstance(data, dict) else ""
    if not re.fullmatch(DEALER_RE, dealer):
        raise LinkError(400, "Demande invalide.")
    return dealer


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else (str(value) if value else None)


def _text(value, limit=120):
    return str(value or "").strip()[:limit]


def _number(value):
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if n == n else None  # NaN exclu


async def _sellers(db, dealer, admin_email):
    users = await db.users.find({"dealer_slug": dealer}).to_list(None)
    owner = None
    if admin_email and dealer == owner_dealer():
        owner = await db.users.find_one({"email": admin_email})
    out = {}
    for u in users:
        if u.get("email") == DEMO_EMAIL or u.get("dealer_slug") != dealer:
            continue
        if u.get("is_admin") or (admin_email and u.get("email") == admin_email):
            continue  # un admin n'entre que par le compte propriétaire, plus bas
        out[u["id"]] = {"username": _text(u.get("etv_username"), 80),
                        "name": _text(u.get("etv_name") or u.get("name") or u.get("etv_username"), 80)}
    if owner and owner.get("id") and owner.get("email") == admin_email and not owner.get("is_blocked"):
        # Nom de compte eTradeValue du propriétaire : le sien s'il est relié, sinon « admin »
        # (le super-admin d'eTradeValue), pour que ses calculs aient un vendeur dans le filtre.
        username = _text(owner.get("etv_username"), 80) or "admin"
        out[owner["id"]] = {"username": username,
                            "name": _text(owner.get("etv_name") or owner.get("name") or username, 80)}
    return out


async def _newest(collection, owner_ids, date_field, dealer):
    rows = await collection.find({"owner_id": {"$in": owner_ids}}).to_list(None)
    # Ceinture et bretelles ; et une fiche étiquetée pour une autre concession reste chez elle.
    rows = [r for r in rows if r.get("owner_id") in owner_ids and in_dealer(r, dealer)]
    rows.sort(key=lambda r: _iso(r.get(date_field)) or "", reverse=True)
    return rows[:MAX_ROWS], len(rows) > MAX_ROWS


def _pending_followups(contact):
    """Relances d'évaluation pas encore faites (2, 7, 15 jours), pour l'onglet Relances (4 déc. 2026)."""
    out = []
    for step in contact.get("followups") or []:
        if isinstance(step, dict) and not step.get("done") and isinstance(step.get("day"), int) and step.get("due"):
            out.append({"day": step["day"], "due": _iso(step["due"])})
    return out


async def team_crm(db, dealer, admin_email="") -> dict:
    sellers = await _sellers(db, dealer, admin_email)
    ids = list(sellers)
    if not ids:
        return {"dealer": dealer, "sellers": [], "submissions": [], "contacts": [], "truncated": False}
    subs, cut_s = await _newest(db.submissions, ids, "submission_date", dealer)
    contacts, cut_c = await _newest(db.contacts, ids, "created_at", dealer)

    def seller(row):
        s = sellers[row["owner_id"]]
        return {"seller": s["username"], "seller_name": s["name"]}

    return {
        "dealer": dealer,
        "sellers": [v for v in sellers.values() if v["username"]],
        "submissions": [{
            "id": _text(r.get("id"), 64), **seller(r),
            "client_name": _text(r.get("client_name")), "client_phone": _text(r.get("client_phone"), 40),
            "client_email": _text(r.get("client_email"), 160),
            "client_second_name": _text(r.get("client_second_name"), 120) or None,
            "vehicle": " ".join(str(x) for x in (r.get("vehicle_year"), r.get("vehicle_brand"), r.get("vehicle_model")) if x)[:120],
            "vehicle_price": _number(r.get("vehicle_price")), "payment_monthly": _number(r.get("payment_monthly")),
            "term": r.get("term") if isinstance(r.get("term"), int) else None,
            "status": _text(r.get("status"), 40), "submission_date": _iso(r.get("submission_date")),
            "reminder_date": _iso(r.get("reminder_date")), "reminder_done": bool(r.get("reminder_done")),
            "notes": _text(r.get("notes"), 1000) or None,
        } for r in subs],
        "contacts": [{
            "id": _text(r.get("id"), 64), **seller(r),
            "name": _text(r.get("name")), "phone": _text(r.get("phone"), 40), "email": _text(r.get("email"), 160),
            "second_name": _text(r.get("second_name"), 120) or None,
            "source": _text(r.get("source"), 40), "created_at": _iso(r.get("created_at")),
            "etv_eval_id": _text(r.get("etv_eval_id"), 64) or None,
            "followups": _pending_followups(r),
            "notes": _text(r.get("notes"), 1000) or None,
        } for r in contacts],
        "truncated": cut_s or cut_c,
    }
