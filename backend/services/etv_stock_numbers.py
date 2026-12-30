"""Numéros de stock à donner, depuis l'Inventaire d'eTradeValue (22 déc. 2026).

eTradeValue relaie, de serveur à serveur avec la clé partagée (préfixe `stocknum:`), la liste et
les saisies de ses directeurs et admins. eTradeValue a déjà vérifié le rôle et la concession.
La liste et la base sont les mêmes que dans l'Inventaire de CalcAuto : un numéro tapé d'un
côté apparaît de l'autre.
"""
import hashlib
import hmac
import json
import re
import time

from services.etv_link import LinkError, link_secret, sign

SKEW_SECONDS = 300
DEALER_RE = r"[a-z0-9][a-z0-9-]{0,60}"
MANAGER_ROLES = ("admin", "directeur")
# 30 déc. 2026 : la liste remplit l'Inventaire d'eTradeValue pour tout le personnel (véhicules
# DealerConnect hors site, « Commandé pour »). Donner un numéro reste au directeur et à l'admin.
READER_ROLES = MANAGER_ROLES + ("conseiller",)


def verify(raw: bytes, timestamp, signature, now=None) -> dict:
    """Demande vérifiée : dealer, action (list|set), username, role, et vin/stock_no pour set."""
    secret = link_secret()
    try:
        sent = int(timestamp)
    except (TypeError, ValueError):
        raise LinkError(401, "Signature invalide.") from None
    if abs((now if now is not None else time.time()) - sent) > SKEW_SECONDS:
        raise LinkError(401, "Signature expirée.")
    expected = sign(secret, f"stocknum:{sent}:{hashlib.sha256(raw).hexdigest()}")
    if not hmac.compare_digest(expected.encode(), str(signature or "").encode()):
        raise LinkError(401, "Signature invalide.")
    try:
        data = json.loads(raw)
    except ValueError:
        raise LinkError(400, "Demande invalide.") from None
    if not isinstance(data, dict):
        raise LinkError(400, "Demande invalide.")
    dealer = str(data.get("dealer") or "").strip()
    action = str(data.get("action") or "").strip()
    role = str(data.get("role") or "").strip().lower()
    username = str(data.get("username") or "").strip()[:80]
    if not re.fullmatch(DEALER_RE, dealer) or action not in ("list", "set") or not username:
        raise LinkError(400, "Demande invalide.")
    if role not in (READER_ROLES if action == "list" else MANAGER_ROLES):
        raise LinkError(403, "Réservé à un administrateur ou un directeur.")
    return {"dealer": dealer, "action": action, "role": role, "username": username,
            "vin": str(data.get("vin") or "")[:20], "stock_no": str(data.get("stock_no") or "")[:20]}


def user_for(req: dict) -> dict:
    """Compte au nom duquel CalcAuto lit l'inventaire de cette concession."""
    return {"id": f"etv-stock-{req['dealer']}", "dealer_slug": req["dealer"], "etv_role": req["role"],
            "etv_username": req["username"]}
