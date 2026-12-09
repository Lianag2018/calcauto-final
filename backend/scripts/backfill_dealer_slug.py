"""Rattrapage du lot 2 : pose l'étiquette de concession sur les fiches d'avant le 7 déc. 2026.

    python scripts/backfill_dealer_slug.py            # compte seulement, n'écrit RIEN
    python scripts/backfill_dealer_slug.py --apply    # écrit (demande le oui de Daniel)

Chaque fiche sans étiquette (client, soumission, offre, véhicule personnel) reçoit la
concession du compte qui la possède. Une fiche déjà étiquetée n'est jamais touchée, et un
compte sans concession (ancien compte, démo, inscription libre) laisse ses fiches telles
quelles. Les options de véhicule sans étiquette vont à l'inventaire commun, qui les lisait
déjà. Relancer le script ne change rien de plus.
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.dealer_stamp import dealer_of  # noqa: E402
from services.etv_link import SHARED_INVENTORY_DEALER  # noqa: E402

OWNED = ("contacts", "submissions", "better_offers", "inventory")
UNTAGGED = {"$in": [None, ""]}


def plan(users, admin_email=""):
    """{concession: [id des comptes]} pour les comptes qui ont une concession."""
    by_dealer = {}
    for user in users:
        dealer = dealer_of(user, admin_email)
        if dealer and user.get("id"):
            by_dealer.setdefault(dealer, []).append(user["id"])
    return by_dealer


async def run(db, admin_email="", apply=False):
    users = await db.users.find({}, {"_id": 0, "id": 1, "email": 1, "dealer_slug": 1}).to_list(None)
    report = {}
    for dealer, ids in sorted(plan(users, admin_email).items()):
        for name in OWNED:
            query = {"owner_id": {"$in": ids}, "dealer_slug": UNTAGGED}
            collection = getattr(db, name)
            if apply:
                count = (await collection.update_many(query, {"$set": {"dealer_slug": dealer}})).modified_count
            else:
                count = await collection.count_documents(query)
            report[f"{dealer}.{name}"] = count
    query = {"dealer_slug": UNTAGGED}
    if apply:
        result = await db.vehicle_options.update_many(query, {"$set": {"dealer_slug": SHARED_INVENTORY_DEALER}})
        report["options"] = result.modified_count
    else:
        report["options"] = await db.vehicle_options.count_documents(query)
    return report


if __name__ == "__main__":
    from database import ADMIN_EMAIL, db  # noqa: E402

    writing = "--apply" in sys.argv[1:]
    result = asyncio.run(run(db, ADMIN_EMAIL, apply=writing))
    print("ÉCRIT" if writing else "À FAIRE (rien d'écrit)")
    for key, value in result.items():
        if value:
            print(f"  {key}: {value}")
