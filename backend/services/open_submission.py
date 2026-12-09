"""Ouvrir UN calcul sauvegardé par son lien (carte Relance d'eTradeValue, 7 déc. 2026).

Le conseiller ouvre ses propres calculs. Le directeur ou l'administrateur d'une
concession ouvre aussi ceux de son équipe, jamais ceux d'une autre concession.
"""
from typing import Any, Dict, Optional

from services.dealer_stamp import in_dealer
from services.team_report import can_see_team


def _plain(sub: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: v for k, v in sub.items() if k != "_id"}
    for key in ("submission_date", "reminder_date"):
        if hasattr(out.get(key), "isoformat"):
            out[key] = out[key].isoformat()
    return out


async def find_openable(db, user: Dict[str, Any], submission_id: str) -> Optional[Dict[str, Any]]:
    sid = str(submission_id or "").strip()
    if not sid or not user or not user.get("id"):
        return None
    sub = await db.submissions.find_one({"id": sid})
    if not sub:
        return None
    if sub.get("owner_id") == user["id"]:
        return _plain(sub)
    if not can_see_team(user):
        return None
    owner = await db.users.find_one({"id": sub.get("owner_id")})
    dealer = str(user.get("dealer_slug") or "").strip()
    if not owner or str(owner.get("dealer_slug") or "").strip() != dealer:
        return None  # rien d'une concession ne part à une autre
    if not in_dealer(sub, dealer):
        return None  # fiche étiquetée pour une autre concession (lot 2), même si son vendeur a changé d'équipe
    return _plain(sub)
