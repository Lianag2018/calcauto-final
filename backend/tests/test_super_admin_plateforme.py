"""Super-admin de la plateforme eTradeValue : mêmes droits dans CalcAuto, dans toute concession (7 déc. 2026)."""
import base64
import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services import dealer_stamp as ds  # noqa: E402
from services import etv_link as el  # noqa: E402

SECRET = "s" * 40
OWNER = "proprio@calcauto.ca"


def ticket(**over):
    payload = {"v": 1, "sub": "admin", "name": "Daniel", "role": "admin", "dealer": "weedon",
               "exp": time.time() + 60, "nonce": "n" * 20, **over}
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"{body}.{el.sign(SECRET.encode(), 'ticket:' + body)}"


@pytest.fixture(autouse=True)
def _secret(monkeypatch):
    monkeypatch.setattr(el, "link_secret", lambda: SECRET.encode())


def account(identity):
    return {"id": "u", "email": el.account_email(identity["username"], identity["dealer_slug"]),
            **el.etv_profile_fields(identity)}


def test_le_billet_signe_porte_la_marque():
    assert el.verify_ticket(ticket(super=True))["super"] is True
    assert el.verify_ticket(ticket())["super"] is False
    assert el.verify_ticket(ticket(super="true"))["super"] is False            # seulement le vrai booléen
    assert el.verify_ticket(ticket(super=True, role="directeur"))["super"] is False
    forged = ticket(super=True)[:-2] + "xx"                                    # marque ajoutée sans la clé
    with pytest.raises(el.LinkError):
        el.verify_ticket(forged)


def test_super_admin_a_tous_les_droits_dans_la_concession_ou_il_travaille():
    daniel = account(el.verify_ticket(ticket(super=True)))
    assert daniel["dealer_slug"] == "weedon" and el.is_platform_super(daniel)
    assert el.is_import_owner(daniel, OWNER)            # import des programmes
    assert ds.admin_dealer(daniel, OWNER) == ""         # onglet Admin : toutes les concessions
    assert ds.dealer_of(daniel, OWNER) == "weedon"      # ce qu'il crée reste à la concession où il travaille
    assert not el.sees_shared_inventory(daniel)         # et il y voit l'inventaire de CETTE concession


def test_un_admin_ordinaire_ou_un_compte_bloque_n_y_gagne_rien():
    weedon_admin = account(el.verify_ticket(ticket(sub="paul")))
    assert not el.is_platform_super(weedon_admin) and not el.is_import_owner(weedon_admin, OWNER)
    assert ds.admin_dealer(weedon_admin, OWNER) == "weedon"
    daniel = account(el.verify_ticket(ticket(super=True)))
    assert not el.is_platform_super({**daniel, "is_blocked": True})
    assert not el.is_platform_super({**daniel, "etv_role": "conseiller"})
    # Un billet suivant sans la marque retire le droit : le champ est reposé à chaque entrée.
    assert el.etv_profile_fields(el.verify_ticket(ticket()))["etv_super"] is False
