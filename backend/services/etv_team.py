"""Vue « Mon équipe » d'eTradeValue : les calculs CalcAuto des vendeurs d'UNE concession (3 déc. 2026).

Demandé par eTradeValue, de serveur à serveur, avec la clé partagée — eTradeValue a déjà vérifié
que la personne est directeur ou admin de cette concession. CalcAuto ne fait que LIRE :
  - seulement les comptes de cette concession (`dealer_slug`), jamais l'administrateur de CalcAuto,
    la démo ni une autre concession ;
  - les soumissions (calculs) et les contacts de ces comptes, les plus récents d'abord, plafonnés ;
  - rien n'est écrit, rien n'est envoyé.
eTradeValue jumelle ensuite ces fiches avec les reprises de la même concession.
"""
import hashlib
import hmac
import json
import re
import time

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
    out = {}
    for u in users:
        if u.get("is_admin") or u.get("email") in (admin_email, DEMO_EMAIL) or u.get("dealer_slug") != dealer:
            continue
        out[u["id"]] = {"username": _text(u.get("etv_username"), 80),
                        "name": _text(u.get("etv_name") or u.get("name") or u.get("etv_username"), 80)}
    return out


async def _newest(collection, owner_ids, date_field):
    rows = await collection.find({"owner_id": {"$in": owner_ids}}).to_list(None)
    rows = [r for r in rows if r.get("owner_id") in owner_ids]  # ceinture et bretelles
    rows.sort(key=lambda r: _iso(r.get(date_field)) or "", reverse=True)
    return rows[:MAX_ROWS], len(rows) > MAX_ROWS


async def team_crm(db, dealer, admin_email="") -> dict:
    sellers = await _sellers(db, dealer, admin_email)
    ids = list(sellers)
    if not ids:
        return {"dealer": dealer, "sellers": [], "submissions": [], "contacts": [], "truncated": False}
    subs, cut_s = await _newest(db.submissions, ids, "submission_date")
    contacts, cut_c = await _newest(db.contacts, ids, "created_at")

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
            "vehicle": " ".join(str(x) for x in (r.get("vehicle_year"), r.get("vehicle_brand"), r.get("vehicle_model")) if x)[:120],
            "vehicle_price": _number(r.get("vehicle_price")), "payment_monthly": _number(r.get("payment_monthly")),
            "term": r.get("term") if isinstance(r.get("term"), int) else None,
            "status": _text(r.get("status"), 40), "submission_date": _iso(r.get("submission_date")),
            "reminder_date": _iso(r.get("reminder_date")), "reminder_done": bool(r.get("reminder_done")),
        } for r in subs],
        "contacts": [{
            "id": _text(r.get("id"), 64), **seller(r),
            "name": _text(r.get("name")), "phone": _text(r.get("phone"), 40), "email": _text(r.get("email"), 160),
            "source": _text(r.get("source"), 40), "created_at": _iso(r.get("created_at")),
            "etv_eval_id": _text(r.get("etv_eval_id"), 64) or None,
        } for r in contacts],
        "truncated": cut_s or cut_c,
    }
