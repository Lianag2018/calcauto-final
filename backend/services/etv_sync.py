"""Fiche CRM créée sans attendre que le conseiller ouvre CalcAuto (8 déc. 2026).

Avant : une reprise faite dans eTradeValue ne devenait une fiche CRM (avec ses relances à 2, 7 et
15 jours) que le jour où le conseiller ouvrait lui-même CalcAuto. Tant qu'il ne l'ouvrait pas, ni
lui ni son directeur ne voyaient la fiche ou ses relances.

Maintenant eTradeValue le demande, de serveur à serveur, avec la clé partagée (préfixe `sync:`) :
dès qu'une reprise est créée, puis à intervalle régulier. CalcAuto recopie alors les dossiers de
CHAQUE compte relié (conseiller, directeur, admin), dans SA concession seulement — les dossiers
viennent d'eTradeValue par la même route signée que d'habitude, qui revérifie le compte.
Rien n'est envoyé au client.
"""
import hashlib
import hmac
import json
import re
import time
import uuid
from datetime import datetime

from services.etv_link import (DEMO_EMAIL, STAFF_ROLES, LinkError, contact_from_dossier, followup_plan,
                               link_secret, owns_followups, sign)

SKEW_SECONDS = 300
DEALER_RE = r"[a-z0-9][a-z0-9-]{0,60}"


def verify_sync(raw: bytes, timestamp, signature, now=None) -> str:
    """Concession à recopier ('' = toutes), après vérification de la signature ; LinkError sinon."""
    secret = link_secret()
    try:
        sent = int(timestamp)
    except (TypeError, ValueError):
        raise LinkError(401, "Signature invalide.") from None
    if abs((now if now is not None else time.time()) - sent) > SKEW_SECONDS:
        raise LinkError(401, "Signature expirée.")
    expected = sign(secret, f"sync:{sent}:{hashlib.sha256(raw).hexdigest()}")
    if not hmac.compare_digest(expected.encode(), str(signature or "").encode()):
        raise LinkError(401, "Signature invalide.")
    try:
        data = json.loads(raw)
    except ValueError:
        raise LinkError(400, "Demande invalide.") from None
    dealer = str(data.get("dealer") or "").strip().lower() if isinstance(data, dict) else None
    if dealer is None or (dealer and not re.fullmatch(DEALER_RE, dealer)):
        raise LinkError(400, "Demande invalide.")
    return dealer


async def linked_users(db, dealer: str = "") -> list:
    """Comptes reliés à eTradeValue (d'une concession, ou de toutes) : jamais la démo ni un compte bloqué."""
    query = {"dealer_slug": dealer} if dealer else {}
    out = []
    for user in await db.users.find(query).to_list(None):
        if user.get("email") == DEMO_EMAIL or user.get("is_blocked") or not user.get("id"):
            continue
        if not str(user.get("dealer_slug") or "").strip() or (dealer and user.get("dealer_slug") != dealer):
            continue
        if not str(user.get("etv_username") or "").strip() or user.get("etv_role") not in STAFF_ROLES:
            continue
        out.append(user)
    return out


async def apply_dossiers(db, user: dict, dossiers: list, now=None) -> dict:
    """Recopie les dossiers dans les contacts de CE compte. Relances posées une seule fois, pour le
    conseiller du dossier seulement."""
    now = now or datetime.utcnow()
    created = updated = 0
    for dossier in dossiers:
        fields = contact_from_dossier(dossier)
        if not fields:
            continue
        key = {"owner_id": user["id"], "etv_eval_id": fields["etv_eval_id"]}
        fields["dealer_slug"] = user.get("dealer_slug") or ""
        existing = await db.contacts.find_one(key)
        if (not existing or "followups" not in existing) and owns_followups(user, fields.get("etv_advisor")):
            fields["followups"] = followup_plan(fields.get("etv_created_at"), now)
        if existing:
            await db.contacts.update_one(key, {"$set": fields})
            updated += 1
        else:
            await db.contacts.insert_one({"id": str(uuid.uuid4()), "owner_id": user["id"], "created_at": now, **fields})
            created += 1
    return {"created": created, "updated": updated, "total": created + updated}


async def sync_all(db, dealer: str, fetch, now=None) -> dict:
    """Recopie pour chaque compte relié. `fetch(user)` va chercher SES dossiers dans eTradeValue.
    Un compte en échec (désactivé là-bas, panne) n'empêche pas les autres."""
    users = await linked_users(db, dealer)
    done = failed = created = 0
    for user in users:
        try:
            result = await apply_dossiers(db, user, await fetch(user), now)
        except Exception:
            failed += 1
            continue
        done += 1
        created += result["created"]
    return {"users": len(users), "done": done, "failed": failed, "created": created}


class Pending:
    """Une seule recopie à la fois. Une demande reçue pendant une recopie en relance une autre à la
    fin (pour ne manquer aucune reprise) ; deux concessions différentes en attente = tout recopier."""

    def __init__(self):
        self.running = False
        self.again = None

    def ask(self, dealer: str) -> bool:
        """Vrai : lancer la recopie maintenant. Faux : elle est notée pour la fin de celle en cours."""
        if self.running:
            self.again = dealer if self.again in (None, dealer) else ""
            return False
        self.running = True
        return True

    def finish(self):
        """Concession à recopier ensuite, ou None quand il ne reste rien."""
        again, self.again = self.again, None
        if again is None:
            self.running = False
        return again
