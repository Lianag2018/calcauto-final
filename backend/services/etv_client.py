"""Identité d'un client corrigée depuis eTradeValue (10 déc. 2026, demande de Daniel).

Deux usages, une seule opération : les fiches du client « de » prennent le nom et le téléphone « vers ».
  - Changer le nom : l'achat s'est fait à un autre nom (même téléphone, nouveau nom).
  - Fusionner : deux fiches du même client (nom ou téléphone écrits autrement) n'en font plus qu'une.

Demandé par eTradeValue, de serveur à serveur, signé avec la clé partagée (préfixe `client:`).
CalcAuto revérifie tout de son côté, comme pour les relances :
  - seulement les calculs et contacts des vendeurs de CETTE concession ;
  - un conseiller ne touche que ses propres fiches ; le directeur et l'admin, toute la concession ;
  - même client = même téléphone (10 derniers chiffres) ; sans téléphone, même nom.
Rien n'est effacé : chaque fiche touchée garde l'ancien nom et l'ancien téléphone dans
`client_previous`, avec la date et la personne. Rien n'est envoyé au client.

Deuxième nom (10 déc. 2026) : quand la demande porte `second_name`, il est inscrit sur les mêmes fiches
(`client_second_name` d'un calcul, `second_name` d'un contact). Exemple : la compagnie « 9382-9299
Québec inc. » et son propriétaire. Une valeur vide l'efface ; sans ce champ, il n'est pas touché.
"""
import hashlib
import hmac
import json
import re
import time
from datetime import datetime

from services.dealer_stamp import in_dealer
from services.etv_link import LinkError, link_secret, sign
from services.etv_team import DEALER_RE, MAX_ROWS, SKEW_SECONDS, _sellers

SCOPES = ("seller", "manager")
HISTORY_MAX = 20


def _text(value, limit):
    return " ".join(str(value or "").split())[:limit]


def client_key(phone, name):
    """Même règle qu'eTradeValue (`vehicle_sales.client_key`)."""
    digits = re.sub(r"\D", "", str(phone or ""))
    if len(digits) >= 10:
        return "t:" + digits[-10:]
    name = _text(name, 120).lower()
    return "n:" + name if name else ""


def verify_client(raw: bytes, timestamp, signature, now=None) -> dict:
    """Demande validée (signature, forme) ; lève LinkError sinon."""
    secret = link_secret()
    try:
        sent = int(timestamp)
    except (TypeError, ValueError):
        raise LinkError(401, "Signature invalide.") from None
    if abs((now if now is not None else time.time()) - sent) > SKEW_SECONDS:
        raise LinkError(401, "Signature expirée.")
    expected = sign(secret, f"client:{sent}:{hashlib.sha256(raw).hexdigest()}")
    if not hmac.compare_digest(expected.encode(), str(signature or "").encode()):
        raise LinkError(401, "Signature invalide.")
    try:
        data = json.loads(raw)
    except ValueError:
        raise LinkError(400, "Demande invalide.") from None
    if not isinstance(data, dict):
        raise LinkError(400, "Demande invalide.")
    req = {k: str(data.get(k) or "").strip() for k in ("dealer", "actor", "scope")}
    req.update({"from_name": _text(data.get("from_name"), 120), "from_phone": _text(data.get("from_phone"), 30),
                "to_name": _text(data.get("to_name"), 120), "to_phone": _text(data.get("to_phone"), 30)})
    if (not re.fullmatch(DEALER_RE, req["dealer"]) or not req["actor"] or len(req["actor"]) > 80
            or req["scope"] not in SCOPES or not req["to_name"]
            or not client_key(req["from_phone"], req["from_name"])):
        raise LinkError(400, "Demande invalide.")
    if "second_name" in data:
        req["second_name"] = _text(data.get("second_name"), 120)
    elif (req["from_name"], req["from_phone"]) == (req["to_name"], req["to_phone"] or req["from_phone"]):
        raise LinkError(400, "Rien à changer.")
    return req


async def apply(db, req, admin_email="", now=None) -> dict:
    """Donne le nom et le téléphone « vers » aux fiches du client « de ». Rend le nombre de fiches touchées."""
    now = now or datetime.utcnow()
    sellers = await _sellers(db, req["dealer"], admin_email)
    owners = [uid for uid, s in sellers.items() if req["scope"] == "manager" or s["username"] == req["actor"]]
    if not owners:
        raise LinkError(404, "Client introuvable.")
    key = client_key(req["from_phone"], req["from_name"])
    counts = {}
    second = req.get("second_name")  # None : le deuxième nom n'est pas touché
    for label, collection, name_field, phone_field, second_field in (
            ("submissions", db.submissions, "client_name", "client_phone", "client_second_name"),
            ("contacts", db.contacts, "name", "phone", "second_name")):
        rows = await collection.find({"owner_id": {"$in": owners}}).to_list(MAX_ROWS * 5)
        touched = 0
        for row in rows:
            if not in_dealer(row, req["dealer"]) or client_key(row.get(phone_field), row.get(name_field)) != key:
                continue
            new_phone = req["to_phone"] or str(row.get(phone_field) or "")
            changes = {}
            if (row.get(name_field), str(row.get(phone_field) or "")) != (req["to_name"], new_phone):
                history = [h for h in (row.get("client_previous") or []) if isinstance(h, dict)][-(HISTORY_MAX - 1):]
                history.append({"name": row.get(name_field) or "", "phone": row.get(phone_field) or "",
                                "at": now, "by": req["actor"]})
                changes = {name_field: req["to_name"], phone_field: new_phone, "client_previous": history}
            if second is not None and _text(row.get(second_field), 120) != second:
                changes[second_field] = second
            if not changes:
                continue
            await collection.update_one({"id": row.get("id"), "owner_id": row.get("owner_id")}, {"$set": changes})
            touched += 1
        counts[label] = touched
    return {"success": True, **counts}
