"""Confirmations de commande (POC) de DealerConnect : coûtant et détail de chaque véhicule.

Le PDF est lu par la position du texte, sans OCR. Rien n'est gardé qui ne balance pas :
la somme des lignes doit égaler le total imprimé, au PDSF comme au coûtant (FWP).
Le nom et l'adresse du client ne sont jamais extraits. Fonctions pures, sans base.
"""
import io
import re
import zipfile
from typing import Any, Callable, Dict, List, Tuple

MAX_FILE = 15 * 1024 * 1024
MAX_PDFS = 600
MAX_PDF = 2 * 1024 * 1024

_AMOUNT = re.compile(r"-?\d[\d\s  ]*")
_HEADER = re.compile(r"(20\d{2})\s+(.+)\s+\(([A-Z0-9]{6})\)$")
_PACKAGE = re.compile(r"\d[A-Z0-9]{2}")
_SECTIONS = (("Modèle", "modele"), ("Ensemble", "ensemble"), ("Peinture", "couleur"),
             ("Équipement en option", "option"), ("Non-équipement", "autre"), ("Équipements spéciaux", "special"),
             ("Frais de transport", "transport"))


class InvoiceError(ValueError):
    pass


def _amount(text: str) -> int:
    if not _AMOUNT.fullmatch(text.strip()):
        raise InvoiceError(f"montant illisible : {text[:20]}")
    return int(re.sub(r"[^\d-]", "", text))


def _rows(pdf) -> List[List[Tuple[float, str]]]:
    """Lignes de texte du haut vers le bas, en (position x, texte)."""
    out = []
    for page in pdf:
        rows: List[List[Any]] = []
        spans = [(s["origin"][1], s["origin"][0], s["text"].strip()) for b in page.get_text("dict")["blocks"]
                 for line in b.get("lines", []) for s in line["spans"] if s["text"].strip()]
        for y, x, text in sorted(spans):
            if rows and abs(rows[-1][0] - y) <= 2:
                rows[-1][1].append((x, text))
            else:
                rows.append([y, [(x, text)]])
        out.extend(sorted(cells) for _, cells in rows)
    return out


def _column(cells, low, high) -> str:
    return " ".join(t for x, t in cells if low <= x < high)


def parse(data: bytes, valid_vin: Callable[[str], bool]) -> Dict[str, Any]:
    import fitz
    try:
        with fitz.open(stream=data, filetype="pdf") as pdf:
            rows = _rows(pdf)
    except Exception as exc:
        raise InvoiceError("PDF illisible") from exc

    def after(label):
        for cells in rows:
            for i, (_, text) in enumerate(cells):
                if text == label and i + 1 < len(cells):
                    return cells[i + 1][1]
        return ""

    vin = after("NIV:").upper()
    if len(vin) != 17 or not valid_vin(vin):
        raise InvoiceError("NIV absent ou invalide")
    header = next((_HEADER.match(t) for cells in rows for _, t in cells if _HEADER.match(t)), None)
    if not header:
        raise InvoiceError("véhicule et code de modèle introuvables")

    lines, section, totals, started = [], "", None, False
    for cells in rows:
        texts = [t for _, t in cells]
        if "Code de vente" in texts:
            started = True
            if not any("FWP" in t for t in texts):
                raise InvoiceError("facture sans le coûtant : répondre OK à la question du prix")
            continue
        if not started:
            continue
        label = _column(cells, 0, 140)
        section = next((key for start, key in _SECTIONS if label.startswith(start)), section)
        msrp, cost = _column(cells, 470, 535), _column(cells, 535, 600)
        if any(t.startswith("Prix total") for t in texts):
            totals = (_amount(msrp), _amount(cost))
            break
        # En bas de page : numéro de page et mention légale, sans colonne de coûtant.
        if not msrp or not cost:
            continue
        # Montants sans libellé reconnu : la somme du contrôle final les refuse s'ils ne comptent pas.
        lines.append({"section": section, "code": _column(cells, 140, 203), "description": _column(cells, 203, 470),
                      "msrp": _amount(msrp), "cost": _amount(cost)})
    if not totals:
        raise InvoiceError("prix total introuvable")
    msrp, cost = totals
    if (sum(l["msrp"] for l in lines), sum(l["cost"] for l in lines)) != totals:
        raise InvoiceError("les lignes ne balancent pas avec le total")
    if not 0 < cost <= msrp:
        raise InvoiceError("total invraisemblable")

    colors = [l for l in lines if l["section"] == "couleur"]
    paint = next((l for l in colors if re.fullmatch(r"P[A-Z0-9]{2}", l["code"])), {})
    interior = next((l for l in colors if re.fullmatch(r"-[A-Z0-9]{2}", l["code"])), {})
    return {
        "vin": vin, "von": after("NCV:"), "year": int(header.group(1)), "vehicle": header.group(2),
        "model_code": header.group(3), "status": after("Statut:"), "printed_at": after("Date imprimée:"),
        "ordered_at": after("Date commandée:"),
        "package": next((l["code"] for l in lines if l["section"] == "ensemble" and _PACKAGE.fullmatch(l["code"])), ""),
        "paint": paint.get("code", ""), "paint_name": paint.get("description", ""),
        "interior": interior.get("code", "").lstrip("-"), "interior_name": interior.get("description", ""),
        "lines": lines, "msrp": msrp, "cost": cost,
        "transport": sum(l["cost"] for l in lines if l["section"] == "transport"),
    }


def split(name: str, data: bytes) -> List[Tuple[str, bytes]]:
    """Un zip, un PDF seul ou un PDF de plusieurs véhicules (« Vue POC ») -> un PDF par véhicule."""
    if data[:4] == b"PK\x03\x04":
        out = []
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for info in archive.infolist():
                    if info.is_dir() or not info.filename.lower().endswith(".pdf"):
                        continue
                    if info.file_size > MAX_PDF or len(out) >= MAX_PDFS:
                        raise InvoiceError("archive trop grosse")
                    out.append((info.filename.rsplit("/", 1)[-1], archive.read(info)))
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
            raise InvoiceError("archive illisible") from exc
        return out
    if data[:4] != b"%PDF":
        raise InvoiceError("ni un PDF ni une archive zip")
    import fitz
    out: List[Tuple[str, bytes]] = []
    try:
        with fitz.open(stream=data, filetype="pdf") as pdf:
            starts = [i for i, page in enumerate(pdf) if "NIV:" in page.get_text()]
            if len(starts) <= 1:
                return [(name, data)]
            if len(starts) > MAX_PDFS:
                raise InvoiceError("trop de factures dans ce PDF")
            for n, first in enumerate(starts):
                last = (starts[n + 1] if n + 1 < len(starts) else pdf.page_count) - 1
                with fitz.open() as part:
                    part.insert_pdf(pdf, from_page=first, to_page=last)
                    out.append((f"{name} (page {first + 1})", part.tobytes(garbage=3, deflate=True)))
    except InvoiceError:
        raise
    except Exception as exc:
        raise InvoiceError("PDF illisible") from exc
    return out


def read(files: List[Tuple[str, bytes]], valid_vin: Callable[[str], bool]) -> Dict[str, Any]:
    """Lit tout sans écrire. Une facture douteuse est rapportée, les autres restent bonnes."""
    invoices: Dict[str, Dict[str, Any]] = {}
    refused: List[Dict[str, str]] = []
    count = 0
    for name, data in files:
        try:
            parts = split(name, data)
        except InvoiceError as exc:
            refused.append({"file": name[:80], "reason": str(exc)})
            continue
        for part_name, pdf in parts:
            count += 1
            if count > MAX_PDFS:
                refused.append({"file": part_name[:80], "reason": "trop de factures à la fois"})
                return {"invoices": list(invoices.values()), "refused": refused}
            try:
                invoice = parse(pdf, valid_vin)
            except InvoiceError as exc:
                refused.append({"file": part_name[:80], "reason": str(exc)})
                continue
            kept = invoices.get(invoice["vin"])
            if not kept or invoice["printed_at"] >= kept["printed_at"]:
                invoices[invoice["vin"]] = {**invoice, "pdf": pdf}
    return {"invoices": list(invoices.values()), "refused": refused}


def summary(invoice: Dict[str, Any]) -> Dict[str, Any]:
    return {"cost": invoice.get("cost"), "msrp": invoice.get("msrp"), "printed_at": invoice.get("printed_at")}


def code_entries(invoices: List[Dict[str, Any]], shared: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Corrections de code et de couleur pour les fiches partagées de même NIV."""
    by_vin = {i["vin"]: i for i in invoices}
    out = []
    for vehicle in shared:
        invoice = by_vin.get(str(vehicle.get("vin") or "").strip().upper())
        if not invoice or not vehicle.get("stock_no"):
            continue
        entry = {"stock_no": vehicle["stock_no"], "vin": invoice["vin"], "model_code": invoice["model_code"]}
        if invoice["paint"] and invoice["interior"]:
            entry["color"] = f"{invoice['paint']} {invoice['interior']}"
        out.append(entry)
    return out


def pairings(invoices: List[Dict[str, Any]], shared: List[Dict[str, Any]],
             listed: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Numéro de stock Kennebec et étape de chaque facture, par NIV exact.

    Un numéro déjà attribué n'est jamais effacé (véhicule vendu, sorti du site). Deux
    numéros pour le même NIV : celui que le site a montré le plus récemment.
    """
    from services.dealerconnect_inventory import EN_STOCK, INCONNU, stage
    stocks: Dict[str, Tuple[str, str]] = {}
    for vehicle in shared:
        vin, stock = str(vehicle.get("vin") or "").strip().upper(), str(vehicle.get("stock_no") or "").strip()
        if not vin or not stock or stock.startswith("DC-"):
            continue
        seen = str(vehicle.get("last_synced_at") or "")
        if vin not in stocks or seen > stocks[vin][0]:
            stocks[vin] = (seen, stock)
    stages = {str(r.get("vin") or "").upper(): r.get("stage") for r in listed}
    changes = []
    for invoice in invoices:
        vin = invoice["vin"]
        stock = stocks.get(vin, ("", ""))[1] or str(invoice.get("stock_no") or "")
        step = stages.get(vin)
        if not step or step == INCONNU:
            # « KZ » dit seulement facturé : en stock ou en route, la facture ne le sait pas.
            status = str(invoice.get("status") or "").split("-")[0].strip()
            step = EN_STOCK if vin in stocks else (INCONNU if status.startswith("KZ") else stage(status))
        if step == INCONNU and invoice.get("stage"):
            step = invoice["stage"]
        if stock != str(invoice.get("stock_no") or "") or step != invoice.get("stage"):
            changes.append({"vin": vin, "stock_no": stock, "stage": step})
    return changes
