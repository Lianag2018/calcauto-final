"""Import des programmes : le compte du propriétaire seulement, sans mot de passe. Hors réseau."""
import asyncio
import inspect
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import dependencies
from models import ImportRequest, SaveProgramsRequest
from routers import auth, import_wizard, programs, sci
from services.etv_link import is_import_owner

OWNER = "patron@exemple.ca"
ETV = {"email": "admin@kennebec.etradevalue", "etv_username": "admin", "etv_role": "admin", "dealer_slug": "kennebec"}


@pytest.mark.parametrize("user", [{"email": OWNER}, {"email": OWNER.upper()}, ETV, {**ETV, "etv_username": "Admin"}])
def test_le_proprietaire_entre(user):
    assert is_import_owner(user, OWNER)


@pytest.mark.parametrize("user", [
    None, {}, {"email": "autre@exemple.ca", "is_admin": True}, {"email": "admin@kennebec.etradevalue"},
    {**ETV, "email": "autre@kennebec.etradevalue", "etv_username": "autre"},
    {**ETV, "email": "admin@kia-thetford.etradevalue", "dealer_slug": "kia-thetford"},
    {**ETV, "dealer_slug": "kia-thetford"}, {**ETV, "etv_role": "conseiller"},
    {**ETV, "is_blocked": True}, {"email": OWNER, "is_blocked": True},
])
def test_les_autres_restent_dehors(user):
    assert not is_import_owner(user, OWNER)


GARDEES = [import_wizard.import_access, import_wizard.scan_pdf, import_wizard.extract_pdf,
           import_wizard.extract_pdf_async, import_wizard.upload_residual_guide, import_wizard.save_programs,
           programs.import_programs, programs.recalculate_sort_orders, programs.import_programs_excel,
           sci.import_sci_lease_excel]


@pytest.mark.parametrize("route", GARDEES, ids=lambda r: r.__name__)
@pytest.mark.parametrize("user,attendu", [(None, 401), ({"email": "autre@exemple.ca", "is_admin": True}, 403)])
def test_chaque_route_refuse(route, user, attendu, monkeypatch):
    """La vraie route est appelée : elle refuse avant de lire le fichier ou la base."""
    async def courant(_authorization=None):
        if not user:
            raise HTTPException(401, "Token manquant")
        return user
    monkeypatch.setattr(dependencies, "get_current_user", courant)
    params = inspect.signature(route).parameters
    assert "password" not in params
    kwargs = {n: None for n in params}
    with pytest.raises(HTTPException) as refus:
        asyncio.run(route(**kwargs))
    assert refus.value.status_code == attendu


def test_aucun_mot_de_passe_dans_les_demandes():
    for modele in (ImportRequest, SaveProgramsRequest):
        assert "password" not in modele.model_fields


@pytest.mark.parametrize("email", ["x@kennebec.etradevalue", "X@KENNEBEC.ETRADEVALUE", auth.ADMIN_EMAIL])
def test_inscription_refusee_pour_les_adresses_reservees(email):
    # 8 déc. 2026 : l'inscription libre est fermée pour tout le monde (410).
    with pytest.raises(HTTPException) as refus:
        asyncio.run(auth.register_user(SimpleNamespace(name="x", email=email, password="x")))
    assert refus.value.status_code == 410


# 1er déc. : après les programmes, l'import du guide résiduel recevait « Token invalide »
# parce que l'import fermait toutes les sessions, celle du propriétaire comprise.
def test_l_import_garde_la_session_du_proprietaire():
    assert dependencies.sessions_a_fermer({"id": "u-1"}) == {"user_id": {"$ne": "u-1"}}


@pytest.mark.parametrize("route", [import_wizard.save_programs, programs.import_programs_excel,
                                   sci.import_sci_lease_excel], ids=lambda r: r.__name__)
def test_aucun_import_ne_ferme_toutes_les_sessions(route):
    code = inspect.getsource(route)
    assert "tokens.delete_many({})" not in code
    assert "sessions_a_fermer(owner)" in code
