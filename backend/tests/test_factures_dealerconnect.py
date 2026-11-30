"""Factures DealerConnect : lecture exacte, accès réservé, rien d'écrit à l'essai."""
import asyncio
import io
import os
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

fitz = pytest.importorskip("fitz")
from fastapi import HTTPException, UploadFile  # noqa: E402
from routers import dealer_invoices as route  # noqa: E402
from services import dealer_invoices as di  # noqa: E402
from services.shared_inventory import SHARED_OWNER  # noqa: E402
from vin_utils import calculate_check_digit, validate_vin_checksum  # noqa: E402

CLIENT = "PERSONNE FICTIVE"


def vin(n=1):
    raw = f"3C6UR5DL0TG{n:06d}"
    return raw[:8] + calculate_check_digit(raw) + raw[9:]


ROWS = [("Modèle:", "DJ7H91", "2500 BIG HORN", 75545, 70154), ("Ensemble:", "24Z", "ENSEMBLE ECLAIR 24Z", 0, 0),
        ("", "ETM", "DIESEL", 10000, 8800), ("Peinture/Sièges/Garnissa", "PXJ", "NOIR ETINCEL", 495, 436),
        ("", "*MJ", "BAQUETS", 0, 0), ("", "-X9", "NOIR AVEC SIEGES NOIRS", 0, 0),
        ("Équipement en option:", "XM9", "SUPPR", -625, -550), ("", "4EX", "", 0, 0),
        ("Frais de transport:", "", "", 2595, 2595)]


def money(n):
    return f"{n:,}".replace(",", " ")


def pdf(n=1, rows=ROWS, total=None, cost=True, printed="2026-11-30 18:08", doc=None, niv=None):
    own = doc is None
    doc = fitz.open() if own else doc
    page = doc.new_page(width=612, height=792)
    put = lambda x, y, t: page.insert_text((x, y), t, fontsize=8)
    put(38, 94, "Date imprimée:"); put(140.6, 94, printed)
    put(227, 94, "NIV:"); put(291.8, 94, niv or vin(n))
    put(227, 110, "NCV:"); put(291.8, 110, "62694838")
    put(220, 280, "2026 2500 BIG HORN CREW CAB 4X4 (149 in WB 6FT 4 IN box) (DJ7H91)")
    put(140, 304, "Code de vente"); put(204, 304, "Description"); put(475, 304, "PDSF(CAD)")
    if cost:
        put(541, 304, "FWP(CAD)")
    y = 316
    for label, code, text, a, b in rows:
        put(38, y, label); put(161, y, code); put(204.5, y, text); put(494, y, money(a)); put(554, y, money(b)); y += 12
    t = total or (sum(r[3] for r in rows), sum(r[4] for r in rows))
    put(416, y + 24, "Prix total:"); put(484.5, y + 24, money(t[0])); put(549.5, y + 24, money(t[1]))
    put(38, y + 60, "Nom du client:"); put(140, y + 60, CLIENT)
    put(532, 766, "Page 1 de 1")
    return doc.tobytes() if own else None


def parse(data):
    return di.parse(data, validate_vin_checksum)


def test_lecture_exacte_sans_le_client():
    got = parse(pdf())
    assert (got["vin"], got["von"], got["year"], got["model_code"]) == (vin(), "62694838", 2026, "DJ7H91")
    assert (got["msrp"], got["cost"], got["transport"]) == (88010, 81435, 2595)
    assert (got["package"], got["paint"], got["interior"]) == ("24Z", "PXJ", "X9")
    assert got["interior_name"] == "NOIR AVEC SIEGES NOIRS" and len(got["lines"]) == 9
    assert CLIENT not in str(got)


@pytest.mark.parametrize("data,why", [
    (lambda: pdf(total=(88011, 81435)), "balancent"), (lambda: pdf(total=(88010, 81434)), "balancent"),
    (lambda: pdf(cost=False), "coûtant"), (lambda: pdf(niv="1" * 16 + "2"), "NIV"),
    (lambda: b"%PDF-1.4 casse", "PDF|NIV")])
def test_facture_douteuse_refusee(data, why):
    with pytest.raises(di.InvoiceError, match=why):
        parse(data())


def archive(*files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in files:
            z.writestr(name, data)
    return out.getvalue()


def test_zip_et_pdf_de_plusieurs_vehicules():
    doc = fitz.open(); pdf(1, doc=doc); doc.new_page(); pdf(2, doc=doc)
    got = di.read([("tout.pdf", doc.tobytes()), ("a.zip", archive(("x/3.pdf", pdf(3)), ("note.txt", b"x"))),
                   ("mauvais.exe", b"MZ")], validate_vin_checksum)
    assert {i["vin"] for i in got["invoices"]} == {vin(1), vin(2), vin(3)}
    assert [r["file"] for r in got["refused"]] == ["mauvais.exe"]
    assert all(parse(i["pdf"])["vin"] == i["vin"] for i in got["invoices"])


class Cursor(list):
    async def to_list(self, n): return list(self)
    async def __aiter__(self):
        for d in list(self): yield d


class Table:
    def __init__(self, docs=()): self.docs, self.writes = list(docs), 0
    def _ok(self, d, q): return all(d.get(k) == v for k, v in q.items())
    def find(self, q, *_): return Cursor(d.copy() for d in self.docs if self._ok(d, q))
    async def find_one(self, q, *_): return next((d.copy() for d in self.docs if self._ok(d, q)), None)
    async def update_one(self, q, u, upsert=False):
        self.writes += 1
        doc = next((d for d in self.docs if self._ok(d, q)), None)
        if doc is None:
            doc = {}; self.docs.append(doc)
        doc.update(u["$set"])


class DB:
    def __init__(self):
        self.inventory = Table([{"owner_id": SHARED_OWNER, "stock_no": "46093", "vin": vin(), "model_code": "DJ7L91", "color": ""}])
        self.inventory_overrides, self.dealer_invoices = Table(), Table()
        self.settings, self.dealerconnect_vehicles = Table(), Table()


DIRECTOR = {"id": "d", "etv_role": "directeur", "dealer_slug": "kennebec"}
REFUSED = [{"id": "c", "etv_role": "conseiller", "dealer_slug": "kennebec"},
           {"id": "x", "etv_role": "directeur", "dealer_slug": "kia-thetford"}, {"id": "n"}]


@pytest.fixture
def base(monkeypatch):
    db, who = DB(), {"user": DIRECTOR}
    async def current(_): return who["user"]
    monkeypatch.setattr(route, "db", db); monkeypatch.setattr(route, "get_current_user", current)
    return db, who


def run(x): return asyncio.run(x)


def send(data, dry_run=False):
    return run(route.import_invoices(files=[UploadFile(io.BytesIO(data), filename="f.zip")], dry_run=dry_run, authorization="x"))


def test_essai_a_blanc_n_ecrit_rien(base):
    db, _ = base
    got = send(pdf(), dry_run=True)
    assert got["read"] == got["with_stock"] == 1 and len(got["corrections"]) == 2 and not got["written"]
    assert db.dealer_invoices.writes == db.inventory.writes == db.inventory_overrides.writes == 0


def test_ecriture_puis_vieille_impression_ignoree(base):
    db, _ = base
    send(pdf())
    assert db.dealer_invoices.docs[0]["cost"] == 81435
    assert db.inventory.docs[0]["model_code"] == "DJ7H91" and db.inventory.docs[0]["color"] == "PXJ X9"
    got = send(pdf(printed="2026-11-01 08:00"))
    assert len(got["refused"]) == 1 and db.dealer_invoices.docs[0]["printed_at"] == "2026-11-30 18:08"


@pytest.mark.parametrize("user", REFUSED)
def test_cout_detail_et_pdf_refuses(base, user):
    db, who = base
    send(pdf())
    who["user"] = user
    for call in (lambda: run(route.get_invoice(vin(), "x")), lambda: run(route.get_invoice_pdf(vin(), "x")),
                 lambda: send(pdf())):
        with pytest.raises(HTTPException) as exc:
            call()
        assert exc.value.status_code == 403
    cards = [{"vin": vin()}]
    run(route.attach_costs(cards, user))
    assert "invoice" not in cards[0]


def test_directeur_voit_le_cout_et_le_pdf(base):
    send(pdf())
    cards = [{"vin": vin()}, {"vin": vin(9)}]
    run(route.attach_costs(cards, DIRECTOR))
    assert cards[0]["invoice"]["cost"] == 81435 and "invoice" not in cards[1]
    answer = run(route.get_invoice_pdf(vin(), "x"))
    assert parse(answer.body)["vin"] == vin() and "no-store" in answer.headers["cache-control"]


# ---------- jumelage aux numéros de stock ----------
def pair(invoice, shared=(), listed=()):
    got = di.pairings([{"vin": vin(), **invoice}], list(shared), list(listed))
    return (got[0]["stock_no"], got[0]["stage"]) if got else None


@pytest.mark.parametrize("invoice,shared,listed,expected", [
    ({"status": "KZ - Libéré"}, [{"vin": vin(), "stock_no": "46093"}], [], ("46093", "en_stock")),
    ({"status": "KZ - Libéré"}, [], [{"vin": vin(), "stage": "en_route"}], ("", "en_route")),
    ({"status": "D - Usine"}, [], [], ("", "en_construction")),
    ({"status": "C - Commande"}, [], [], ("", "commande")),
    ({"status": "KZ - Libéré"}, [], [], ("", "inconnu")),
    ({"status": "KZ"}, [{"vin": vin(), "stock_no": "DC-TG000001"}, {"vin": vin(2), "stock_no": "1"}], [], ("", "inconnu")),
    ({"status": "KZ"}, [{"vin": vin(), "stock_no": "1", "last_synced_at": "2026-11-01"},
                        {"vin": vin(), "stock_no": "2", "last_synced_at": "2026-11-30"}], [], ("2", "en_stock"))])
def test_jumelage(invoice, shared, listed, expected):
    assert pair(invoice, shared, listed) == expected


def test_un_numero_attribue_n_est_jamais_efface():
    assert pair({"status": "KZ", "stock_no": "46093", "stage": "en_stock"}) is None


def test_jumelage_une_fois_par_jour_et_des_que_le_stock_parait(base):
    db, _ = base
    db.inventory.docs = []
    send(pdf())
    assert db.dealer_invoices.docs[0]["stock_no"] == ""
    assert run(route.daily_pairing("2026-11-30")) is True
    db.inventory.docs = [{"owner_id": SHARED_OWNER, "stock_no": "47008", "vin": vin()}]
    assert run(route.daily_pairing("2026-11-30")) is False
    assert db.dealer_invoices.docs[0]["stock_no"] == ""
    assert run(route.daily_pairing("2026-12-01")) is True
    assert db.dealer_invoices.docs[0]["stock_no"] == "47008"
    got = run(route.list_invoices("x"))
    assert (got["total"], got["without_stock"], got["last_check"]) == (1, 0, "2026-12-01")


@pytest.mark.parametrize("user", REFUSED)
def test_liste_refusee(base, user):
    base[1]["user"] = user
    with pytest.raises(HTTPException):
        run(route.list_invoices("x"))
