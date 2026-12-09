"""Lot 4 (7 déc. 2026) : chaque concession ne voit que les programmes de ses marques."""
import base64
import json
import os
import re
import sys

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
for _name in ("pypdf", "pytesseract", "cv2", "pdfplumber", "fitz", "openpyxl", "openpyxl.styles"):
    try:
        __import__(_name)
    except Exception:  # module absent du poste de test : la CI a les vrais
        sys.modules[_name] = MagicMock()

from services import etv_link  # noqa: E402
from services.program_brands import brand_query, brands_of, clean_brands  # noqa: E402

GROUP = ["alfa romeo", "chrysler", "dodge", "fiat", "jeep", "ram"]


def _shown(user, brand):
    query = brand_query(user)
    if not query:
        return True
    assert query["brand"]["$options"] == "i"
    return bool(re.match(query["brand"]["$regex"], brand, re.I))


def test_une_concession_ne_voit_que_les_programmes_de_ses_marques():
    kia = {"etv_brands": ["kia"]}
    assert _shown(kia, "Kia") and _shown(kia, " KIA ")
    assert not any(_shown(kia, b) for b in ("Jeep", "Ram", "Dodge", "Chrysler", "Fiat"))
    chrysler = {"etv_brands": GROUP}
    assert all(_shown(chrysler, b) for b in ("Jeep", "Ram", "Dodge", "Chrysler", "Fiat", "Alfa  Romeo"))
    assert not _shown(chrysler, "Kia") and not _shown(chrysler, "Ramcharger")


def test_marques_inconnues_rien_n_est_filtre():
    for user in (None, {}, {"etv_brands": []}, {"etv_brands": "kia"}, {"etv_brands": None}):
        assert brand_query(user) == {}
        assert _shown(user, "Jeep")


def test_une_valeur_piegee_ne_devient_jamais_une_requete():
    assert clean_brands([{"$ne": None}, ".*", "kia|jeep", "", 7, "Kia"]) == ["kia"]
    assert brands_of({"etv_brands": [".*"]}) == []
    assert len(clean_brands([f"marque {i}" for i in range(40)])) == 12


def _ticket(monkeypatch, **extra):
    monkeypatch.setenv("CALCAUTO_LINK_SECRET", "s" * 40)
    payload = {"v": 1, "sub": "lea", "role": "conseiller", "dealer": "kia-thetford", "exp": 1300,
               "nonce": "n" * 20, **extra}
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"{body}.{etv_link.sign(etv_link.link_secret(), 'ticket:' + body)}"


def test_le_billet_pose_les_marques_sur_le_compte(monkeypatch):
    identity = etv_link.verify_ticket(_ticket(monkeypatch, brands=["Kia", "kia", {"x": 1}]), now=1000)
    assert identity["brands"] == ["kia"]
    assert etv_link.etv_profile_fields(identity)["etv_brands"] == ["kia"]
    assert "etv_brands" in etv_link.ETV_PROFILE_KEYS
    # Un billet d'avant le lot 4 : marques inconnues, donc aucun filtre.
    old = etv_link.verify_ticket(_ticket(monkeypatch), now=1000)
    assert etv_link.etv_profile_fields(old)["etv_brands"] == []


class _Programs:
    """Faux `db.programs` : applique le filtre de marque et de période comme Mongo."""
    def __init__(self, rows):
        self.rows = rows

    def _match(self, query):
        def ok(row):
            for key, want in (query or {}).items():
                if isinstance(want, dict):
                    if not re.match(want["$regex"], str(row.get(key) or ""), re.I):
                        return False
                elif row.get(key) != want:
                    return False
            return True
        return [r for r in self.rows if ok(r)]

    async def find_one(self, query=None, sort=None):
        found = sorted(self._match(query), key=lambda r: (r["program_year"], r["program_month"]), reverse=True)
        return found[0] if found else None

    def find(self, query=None):
        rows = self._match(query)
        chain = SimpleNamespace()
        chain.sort = lambda *_a: chain

        async def to_list(_n):
            return rows
        chain.to_list = to_list
        return chain

    def aggregate(self, pipeline):
        rows = self._match(pipeline[0]["$match"]) if "$match" in pipeline[0] else self.rows
        counts = {}
        for r in rows:
            counts[(r["program_month"], r["program_year"])] = counts.get((r["program_month"], r["program_year"]), 0) + 1
        out = [{"_id": {"month": m, "year": y}, "count": c} for (m, y), c in counts.items()]
        return SimpleNamespace(to_list=lambda _n: asyncio.sleep(0, out))


def _row(brand, month, year=2026):
    return {"id": f"{brand}-{month}", "brand": brand, "model": "X", "year": 2026,
            "program_month": month, "program_year": year}


def test_la_route_des_programmes_suit_la_session(monkeypatch):
    from routers import programs
    rows = [_row("Jeep", 12), _row("Ram", 12), _row("Kia", 11), _row("Jeep", 11)]
    users = {"kia": {"etv_brands": ["kia"]}, "jeep": {"etv_brands": GROUP}, "ancien": {}}

    async def who(authorization=None):
        return users.get(authorization)
    monkeypatch.setattr(programs, "db", SimpleNamespace(programs=_Programs(rows)))
    monkeypatch.setattr(programs, "get_optional_user", who)
    monkeypatch.setattr(programs, "VehicleProgram", lambda **p: p)

    def brands(auth, **kw):
        return sorted(p["brand"] for p in asyncio.run(programs.get_programs(authorization=auth, **kw)))
    assert brands("kia") == ["Kia"]                    # sa période la plus récente est novembre
    assert brands("jeep") == ["Jeep", "Ram"]           # décembre, sans le Kia
    assert brands("jeep", month=11, year=2026) == ["Jeep"]
    assert brands("kia", month=12, year=2026) == []    # aucun programme Chrysler pour une concession Kia
    assert brands(None) == ["Jeep", "Ram"] and brands("ancien") == ["Jeep", "Ram"]   # comme avant

    def periods(auth):
        return sorted((p.month, p.count) for p in asyncio.run(programs.get_periods(authorization=auth)))
    assert periods("kia") == [(11, 1)]
    assert periods(None) == [(11, 2), (12, 2)]
