from fastapi import APIRouter, Body, HTTPException, UploadFile, File, Form, Header
from fastapi.responses import StreamingResponse
from database import db, ROOT_DIR, logger
import json
import io

try:
    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    EXCEL_AVAILABLE = True
except ImportError:
    EXCEL_AVAILABLE = False

router = APIRouter()

# ============ HELPER: Find latest data file ============

def _get_latest_data_file(prefix: str, target_month: int = None, target_year: int = None) -> str:
    """Find a specific or the most recent data file matching prefix.
    If target_month/year are provided, find that specific month's file.
    Otherwise, find the most recent."""
    import glob, re
    data_dir = ROOT_DIR / "data"
    
    month_order_en = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
                      "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
    month_order_fr = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
                      "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12}
    
    all_months = {**month_order_en, **month_order_fr}
    
    best_file = None
    best_score = (0, 0)
    target_file = None
    
    pattern = str(data_dir / f"{prefix}_*.json")
    for filepath in glob.glob(pattern):
        fname = filepath.split("/")[-1]
        part = fname.replace(f"{prefix}_", "").replace(".json", "")
        year_match = re.search(r'(\d{4})$', part)
        if not year_match:
            continue
        year = int(year_match.group(1))
        month_part = part[:year_match.start()].lower().strip()
        month_num = all_months.get(month_part, 0)
        
        # If targeting a specific month, check for exact match
        if target_month and target_year:
            if year == target_year and month_num == target_month:
                target_file = filepath
        
        score = (year, month_num)
        if score > best_score:
            best_score = score
            best_file = filepath
    
    if target_month and target_year:
        return target_file  # None if not found for that specific month
    
    return best_file


# ============ SCI LEASE ENDPOINTS ============

@router.get("/sci/residuals")
async def get_sci_residuals(month: int = None, year: int = None):
    """Retourne les valeurs résiduelles SCI. month/year optionnels pour historique.
    Fusionne les km_adjustments dynamiques si disponibles."""
    residuals_path = _get_latest_data_file("sci_residuals", month, year)
    if not residuals_path:
        raise HTTPException(status_code=404, detail="Residual data not found" + (f" for {month}/{year}" if month else ""))
    with open(residuals_path, 'r') as f:
        data = json.load(f)
    # Résiduels relevés dans TAQ Auto pour ce mois (fichier d'ajustements, s'il existe)
    from services.residual_overrides import apply_overrides
    data = apply_overrides(data, ROOT_DIR / "data")

    # Override km_adjustments with the latest dynamic file if available
    km_path = _get_latest_data_file("km_adjustments", month, year)
    if km_path:
        try:
            with open(km_path, 'r') as f:
                km_data = json.load(f)
            data['km_adjustments'] = km_data
        except Exception:
            pass  # Keep existing km_adjustments from residuals file

    return data

# Empreinte (SHA-256) de la clé du programme de veille du Mac ; la clé elle-même n'est nulle part dans le code.
# Pour la révoquer : remplacer cette valeur ou définir TAQ_VEILLE_KEY_SHA256 à une autre empreinte.
_VEILLE_KEY_SHA256 = "ff1cfb401ed793eb52d4007506fd7e395049640be1c43b174f1832099574c286"


async def _require_veille(authorization, x_admin_password, x_veille_key):
    """Veille TAQ : la clé dédiée (empreinte SHA-256 dans TAQ_VEILLE_KEY_SHA256) ou l'accès administrateur."""
    import hashlib
    import hmac
    import os
    expected = (os.environ.get("TAQ_VEILLE_KEY_SHA256") or _VEILLE_KEY_SHA256).strip().lower()
    key = (x_veille_key or "").strip()
    if expected and len(key) >= 32 and hmac.compare_digest(hashlib.sha256(key.encode()).hexdigest(), expected):
        return None
    from dependencies import require_admin_or_password
    return await require_admin_or_password(authorization, x_admin_password or "")


@router.post("/sci/residual-overrides")
async def update_residual_overrides(payload: dict = Body(...), dry_run: bool = False,
                                    authorization: str = Header(None), x_admin_password: str = Header(""),
                                    x_veille_key: str = Header("")):
    """Met à jour les résiduels TAQ du mois (programme de relevé sur le Mac, ou administrateur).

    Tout ou rien : le relevé est validé contre le guide du MÊME mois (versions connues ou marquées `taq_only`, 9 termes, résiduels
    qui descendent avec le terme, écart borné, pas de relevé plus petit de moitié). `dry_run=true` valide sans
    écrire. L'ancien fichier est gardé (`residual_overrides_taq_prev.json`) pour revenir en arrière.
    """
    import os
    import re
    from dependencies import require_admin_or_password
    from services.residual_overrides import FILENAME, validate_update

    await _require_veille(authorization, x_admin_password, x_veille_key)
    month = re.fullmatch(r"(\d{4})-(\d{2})(?:-\d{2})?", str(payload.get("effective_from", "")))
    if not month:
        raise HTTPException(status_code=422, detail="effective_from attendu (AAAA-MM-01).")
    year, mon = int(month.group(1)), int(month.group(2))
    guide_path = _get_latest_data_file("sci_residuals", mon, year)
    if not guide_path:
        raise HTTPException(status_code=404, detail="Aucun guide pour ce mois : le relevé n'est pas appliqué.")
    with open(guide_path, "r", encoding="utf-8") as f:
        guide = json.load(f)
    path = ROOT_DIR / "data" / FILENAME
    previous = None
    if path.is_file():
        try:
            previous = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            previous = None
    clean, problems, summary = validate_update(payload, guide, previous)
    if problems:
        logger.warning(f"[ResidualOverrides] relevé refusé ({len(problems)} problème(s)) : {problems[:3]}")
        raise HTTPException(status_code=422, detail={"message": "Relevé refusé : rien n'a été modifié.",
                                                     "problems": problems[:50], "summary": summary})
    if dry_run:
        return {"ok": True, "written": False, **summary}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=1), encoding="utf-8")
    if path.is_file():
        (ROOT_DIR / "data" / "residual_overrides_taq_prev.json").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    os.replace(tmp, path)
    logger.info(f"[ResidualOverrides] relevé TAQ appliqué : {summary}")
    return {"ok": True, "written": True, **summary}


@router.get("/sci/taq-check")
async def taq_check_state(authorization: str = Header(None), x_admin_password: str = Header(""),
                                    x_veille_key: str = Header("")):
    """Demande de comparaison avec TAQ en attente (lue par le programme du Mac)."""
    from dependencies import require_admin_or_password
    await _require_veille(authorization, x_admin_password, x_veille_key)
    pending = await db["taq_checks"].find_one({"_id": "pending"}, {"_id": 0})
    last = await db["taq_checks"].find_one({"_id": "last_done"}, {"_id": 0})
    return {"pending": bool(pending and pending.get("status") == "pending"), "request": pending, "last_done": last}


@router.post("/sci/taq-check/request")
async def taq_check_request(reason: str = "Demande manuelle", authorization: str = Header(None),
                            x_admin_password: str = Header(""), x_veille_key: str = Header("")):
    from dependencies import require_admin_or_password
    from services.data_store import request_taq_check
    await _require_veille(authorization, x_admin_password, x_veille_key)
    await request_taq_check(db, reason[:200])
    return {"ok": True}


@router.post("/sci/taq-check/done")
async def taq_check_done(payload: dict = Body(default={}), authorization: str = Header(None),
                         x_admin_password: str = Header(""), x_veille_key: str = Header("")):
    """Le programme du Mac a fini : la demande est close et le résultat gardé."""
    from datetime import datetime
    from dependencies import require_admin_or_password
    await _require_veille(authorization, x_admin_password, x_veille_key)
    done = {"finished_at": datetime.utcnow().isoformat(), "summary": str(payload.get("summary", ""))[:2000],
            "ok": bool(payload.get("ok"))}
    await db["taq_checks"].update_one({"_id": "pending"}, {"$set": {"status": "done"}})
    await db["taq_checks"].update_one({"_id": "last_done"}, {"$set": done}, upsert=True)
    return {"ok": True}


@router.get("/sci/lease-rates")
async def get_sci_lease_rates(month: int = None, year: int = None):
    """Retourne les taux de location SCI et lease cash. month/year optionnels pour historique."""
    rates_path = _get_latest_data_file("sci_lease_rates", month, year)
    if not rates_path:
        raise HTTPException(status_code=404, detail="Lease rates data not found" + (f" for {month}/{year}" if month else ""))
    with open(rates_path, 'r') as f:
        data = json.load(f)
    return data

@router.get("/sci/vehicle-hierarchy")
async def get_sci_vehicle_hierarchy():
    """Retourne la hiérarchie des véhicules SCI: marque -> modèle -> trim -> body_style"""
    residuals_path = _get_latest_data_file("sci_residuals")
    if not residuals_path:
        raise HTTPException(status_code=404, detail="Residual data not found")
    with open(residuals_path, 'r') as f:
        data = json.load(f)
    # Même liste que /sci/residuals : les versions que TAQ a en plus du guide y sont aussi
    from services.residual_overrides import apply_overrides
    data = apply_overrides(data, ROOT_DIR / "data")
    
    hierarchy = {}
    for v in data.get("vehicles", []):
        brand = v["brand"]
        model = v["model_name"]
        trim = v.get("trim", "")
        body = v.get("body_style", "")
        year = v.get("model_year", 2026)
        
        if brand not in hierarchy:
            hierarchy[brand] = {}
        if model not in hierarchy[brand]:
            hierarchy[brand][model] = {"years": set(), "trims": {}}
        hierarchy[brand][model]["years"].add(year)
        if trim not in hierarchy[brand][model]["trims"]:
            hierarchy[brand][model]["trims"][trim] = []
        if body and body not in hierarchy[brand][model]["trims"][trim]:
            hierarchy[brand][model]["trims"][trim].append(body)
    
    # Convert sets to sorted lists
    result = {}
    for brand, models in hierarchy.items():
        result[brand] = {}
        for model, info in models.items():
            result[brand][model] = {
                "years": sorted(list(info["years"]), reverse=True),
                "trims": info["trims"]
            }
    
    return result

@router.post("/sci/calculate-lease")
async def calculate_lease(payload: dict):
    """
    Calcul de location SCI Quebec — Formule exacte (annuite en avance).
    
    Methode:
    1. Cap cost = prix + frais dossier - lease cash
    1b. Plus de 24 000 km par annee : residuel moins 0,12 $ par km de plus sur la duree
    2. Net cap cost = cap + solde + du_echange - val_echange - comptant (avant taxes) - bonus
    3. PMT arriere = (ncc * mr * factor - residuel * mr) / (factor - 1)
    4. PMT avance = PMT arriere / (1 + mr)
    5. Taxes QC SUR le paiement (5% TPS + 9.975% TVQ)
    6. Aucun autre credit de taxe d'echange : l'echange a deja baisse le paiement.
       La part du paiement qui rembourse le montant du sur l'echange n'est pas taxee.
    7. Aux deux semaines et a la semaine : interet recalcule sur 26 ou 52 periodes par annee.
    Echange, solde, comptant, boni, frequences et kilometrage alignes sur TAQ Auto le 17 novembre 2026.
    """
    import math
    
    try:
        msrp = float(payload.get("msrp", 0))
        selling_price = float(payload.get("selling_price", 0))
        term = int(payload.get("term", 36))
        annual_rate = float(payload.get("annual_rate", 0))
        residual_pct = float(payload.get("residual_pct", 0))
        km_per_year = int(payload.get("km_per_year", 24000))
        lease_cash = float(payload.get("lease_cash", 0))
        bonus_cash = float(payload.get("bonus_cash", 0))
        cash_down = float(payload.get("cash_down", 0))
        trade_value = float(payload.get("trade_value", 0))
        trade_owed = float(payload.get("trade_owed", 0))
        frais_dossier = float(payload.get("frais_dossier", 259.95))
        solde_reporte = float(payload.get("solde_reporte", 0))
        rabais_concess = float(payload.get("rabais_concess", 0))
        accessoires = float(payload.get("accessoires", 0))
        
        if msrp <= 0 or selling_price <= 0 or term <= 0:
            raise HTTPException(status_code=400, detail="Invalid input values")
        
        # Constantes fiscales QC
        TPS = 0.05
        TVQ = 0.09975
        TAUX_TAXE = TPS + TVQ
        
        # Ajustement km
        residuals_path = _get_latest_data_file("sci_residuals")
        km_adj = 0
        if residuals_path:
            with open(residuals_path, 'r') as f:
                res_data = json.load(f)
            adjustments = res_data.get("km_adjustments", {}).get("adjustments", {})
            km_key = str(km_per_year)
            term_key = str(term)
            if km_key in adjustments and term_key in adjustments[km_key]:
                km_adj = adjustments[km_key][term_key]
        
        # 1. Residuel ajuste
        adjusted_residual_pct = residual_pct + km_adj
        # Plus de 24 000 km par annee : le pourcentage ne change pas, le residuel baisse de 0,12 $ par km de plus.
        from services.lease_math import extra_km_reduction, MAX_KM
        if km_per_year > MAX_KM:
            raise HTTPException(status_code=400, detail="Kilometrage maximal : 36 000 km par annee")
        km_residual_reduction = extra_km_reduction(km_per_year, term)
        residual_value = msrp * (adjusted_residual_pct / 100) - km_residual_reduction
        
        # 2. Cout capitalise
        sp = selling_price + accessoires - rabais_concess
        cap_cost = sp + frais_dossier - lease_cash
        
        # 3 à 8. Montant financé, paiement et taxes (règles alignées sur TAQ Auto)
        from services.lease_math import lease_payment
        calc = lease_payment(cap_cost, residual_value, annual_rate, term, bonus_cash=bonus_cash,
                             cash_down=cash_down, trade_value=trade_value, trade_owed=trade_owed,
                             solde_reporte=solde_reporte)
        net_cap_cost = calc["net_cap_cost"]
        monthly_before_tax = calc["monthly_before_tax"]
        finance_charge = calc["finance_charge"]
        tps_on_payment = calc["tps_on_payment"]
        tvq_on_payment = calc["tvq_on_payment"]
        monthly_payment = calc["monthly_payment"]
        # Champs gardés à zéro pour les anciens écrans : plus de crédit de taxe d'échange à part.
        credit_taxe = 0
        credit_perdu = 0
        # Interet recalcule sur 26 ou 52 periodes par annee, comme TAQ Auto.
        biweekly_payment = calc["biweekly_payment"]
        weekly_payment = calc["weekly_payment"]
        total_cost = monthly_payment * term
        cout_emprunt = finance_charge * term
        
        return {
            "success": True,
            "msrp": msrp,
            "selling_price": selling_price,
            "lease_cash": lease_cash,
            "bonus_cash": bonus_cash,
            "residual_pct": round(adjusted_residual_pct, 2),
            "residual_value": round(residual_value, 2),
            "km_adjustment": km_adj,
            "km_residual_reduction": round(km_residual_reduction, 2),
            "annual_rate": annual_rate,
            "term": term,
            "cap_cost": round(cap_cost, 2),
            "net_cap_cost": round(net_cap_cost, 2),
            "monthly_before_tax": round(monthly_before_tax, 2),
            "tps_on_payment": round(tps_on_payment, 2),
            "tvq_on_payment": round(tvq_on_payment, 2),
            "credit_taxe_echange": round(credit_taxe, 2),
            "credit_perdu": round(credit_perdu, 2),
            "monthly_payment": round(monthly_payment, 2),
            "biweekly_payment": round(biweekly_payment, 2),
            "weekly_payment": round(weekly_payment, 2),
            "total_lease_cost": round(total_cost, 2),
            "cout_emprunt": round(cout_emprunt, 2),
            "cash_down": cash_down,
            "trade_value": trade_value,
            "trade_owed": trade_owed,
            "frais_dossier": frais_dossier,
            "solde_reporte": solde_reporte,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lease calculation error: {str(e)}")



# ============ LEASE SCI EXCEL EXPORT/IMPORT ============

@router.get("/sci/export-excel")
async def export_sci_lease_excel():
    """Exporte les taux de location SCI en Excel"""
    if not EXCEL_AVAILABLE:
        raise HTTPException(status_code=500, detail="openpyxl non disponible")

    rates_path = _get_latest_data_file("sci_lease_rates")
    if not rates_path:
        raise HTTPException(status_code=404, detail="Fichier de taux SCI introuvable")

    with open(rates_path, 'r') as f:
        data = json.load(f)

    terms = data.get("terms", [24, 27, 36, 39, 42, 48, 51, 54, 60])
    wb = openpyxl.Workbook()

    hfont = Font(bold=True, color="FFFFFF", size=11)
    hfill = PatternFill(start_color="1a1a2e", end_color="1a1a2e", fill_type="solid")
    center = Alignment(horizontal="center", vertical="center")
    border = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))
    std_fill = PatternFill(start_color="FFF0F0", end_color="FFF0F0", fill_type="solid")
    alt_fill = PatternFill(start_color="F0F4FF", end_color="F0F4FF", fill_type="solid")
    cash_fill = PatternFill(start_color="E8F5E9", end_color="E8F5E9", fill_type="solid")

    for year_key, sheet_title in [("vehicles_2026", "Lease 2026"), ("vehicles_2025", "Lease 2025")]:
        vehicles = data.get(year_key, [])
        if not vehicles:
            continue

        ws = wb.create_sheet(title=sheet_title) if wb.sheetnames != ["Sheet"] else wb.active
        if ws.title == "Sheet":
            ws.title = sheet_title

        headers = ["Marque", "Modele", "Lease Cash ($)"]
        for t in terms:
            headers.append(f"Std {t}M")
        headers.append("Alt Lease Cash ($)")
        for t in terms:
            headers.append(f"Alt {t}M")

        for ci, h in enumerate(headers, 1):
            c = ws.cell(row=1, column=ci, value=h)
            c.font = hfont
            c.fill = hfill
            c.alignment = center
            c.border = border

        ws.column_dimensions['A'].width = 12
        ws.column_dimensions['B'].width = 55

        # Figer colonnes A-B et ligne 1
        ws.freeze_panes = 'C2'

        for ri, v in enumerate(vehicles, 2):
            std = v.get("standard_rates") or {}
            alt = v.get("alternative_rates") or {}

            row = [v.get("brand", ""), v.get("model", ""), v.get("lease_cash", 0) or 0]
            for t in terms:
                row.append(std.get(str(t)))
            row.append(v.get("alt_lease_cash") or v.get("alternative_lease_cash") or 0)
            for t in terms:
                row.append(alt.get(str(t)))

            for ci, val in enumerate(row, 1):
                c = ws.cell(row=ri, column=ci, value=val)
                c.border = border
                if ci >= 3:
                    c.alignment = center
                if ci == 3:
                    c.fill = cash_fill
                elif 4 <= ci <= 3 + len(terms):
                    c.fill = std_fill
                elif ci == 4 + len(terms):
                    c.fill = cash_fill
                elif ci > 4 + len(terms):
                    c.fill = alt_fill

    # Instructions
    ws2 = wb.create_sheet("Instructions")
    for i, t in enumerate([
        "INSTRUCTIONS - TAUX DE LOCATION SCI",
        "",
        "1. Modifiez les taux dans les onglets Lease 2026 et Lease 2025",
        "2. Lease Cash = rabais avant taxes pour location standard",
        "3. Std = taux de location standard SCI",
        "4. Alt Lease Cash = rabais avant taxes pour location alternative",
        "5. Alt = taux de location alternative SCI",
        "6. Vide = pas de taux disponible pour ce terme",
        "7. Sauvegardez et reimportez dans l'application",
    ], 1):
        c = ws2.cell(row=i, column=1, value=t)
        if i == 1: c.font = Font(bold=True, size=14)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=sci_lease_rates.xlsx"}
    )


@router.post("/sci/import-excel")
async def import_sci_lease_excel(file: UploadFile = File(...), program_month: int = Form(0), program_year: int = Form(0),
                                 authorization: str = Header(None)):
    """Importe un Excel corrigé pour les taux SCI. 
    program_month/year optionnels pour cibler un mois spécifique (sinon le plus récent)."""
    from dependencies import require_owner, sessions_a_fermer
    import uuid
    from datetime import datetime

    owner = await require_owner(authorization)

    if not EXCEL_AVAILABLE:
        raise HTTPException(status_code=500, detail="openpyxl non disponible")

    # Cibler le bon fichier: mois spécifique OU le plus récent
    if program_month > 0 and program_year > 0:
        rates_path = _get_latest_data_file("sci_lease_rates", program_month, program_year)
        if not rates_path:
            # Créer le fichier pour ce mois s'il n'existe pas
            en_months = ["", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
            rates_path = str(ROOT_DIR / "data" / f"sci_lease_rates_{en_months[program_month]}{program_year}.json")
            fr_months = ["", "Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre"]
            initial_data = {"program_period": f"{fr_months[program_month]} {program_year}", "terms": [24, 27, 36, 39, 42, 48, 51, 54, 60], "vehicles_2026": [], "vehicles_2025": []}
            with open(rates_path, 'w') as f:
                json.dump(initial_data, f, indent=2, ensure_ascii=False)
    else:
        rates_path = _get_latest_data_file("sci_lease_rates")
    
    if not rates_path:
        raise HTTPException(status_code=404, detail="Fichier de taux SCI introuvable")
    with open(rates_path, 'r') as f:
        data = json.load(f)

    # 1. SNAPSHOT AVANT: copie profonde de l'etat actuel
    import copy
    data_before = copy.deepcopy(data)

    terms = data.get("terms", [24, 27, 36, 39, 42, 48, 51, 54, 60])
    content = await file.read()
    wb = openpyxl.load_workbook(io.BytesIO(content))

    updated_total = 0
    unchanged_total = 0
    comparison_details = []

    for year_key, possible_titles in [("vehicles_2026", ["Lease 2026"]), ("vehicles_2025", ["Lease 2025"])]:
        ws = None
        for title in possible_titles:
            if title in wb.sheetnames:
                ws = wb[title]
                break
        if not ws:
            continue

        vehicles = data.get(year_key, [])
        vehicles_before = data_before.get(year_key, [])

        for ri, row in enumerate(ws.iter_rows(min_row=2, values_only=True)):
            if ri >= len(vehicles):
                break
            if not row or not row[0]:
                continue

            v = vehicles[ri]
            old_v = vehicles_before[ri] if ri < len(vehicles_before) else {}

            v["brand"] = str(row[0]).strip() if row[0] else v.get("brand", "")
            v["model"] = str(row[1]).strip() if row[1] else v.get("model", "")
            v["lease_cash"] = float(row[2]) if row[2] is not None else 0

            std = {}
            has_std = False
            for i, t in enumerate(terms):
                val = row[3 + i]
                if val is not None:
                    std[str(t)] = float(val)
                    has_std = True
            v["standard_rates"] = std if has_std else None

            alt_cash_idx = 3 + len(terms)
            # Les deux noms : « alt_lease_cash » est celui que l'import PDF écrit et que l'écran lit.
            v["alternative_lease_cash"] = float(row[alt_cash_idx]) if row[alt_cash_idx] is not None else 0
            v["alt_lease_cash"] = v["alternative_lease_cash"]

            alt = {}
            has_alt = False
            for i, t in enumerate(terms):
                val = row[alt_cash_idx + 1 + i]
                if val is not None:
                    alt[str(t)] = float(val)
                    has_alt = True
            v["alternative_rates"] = alt if has_alt else None

            # Comparer avant/apres pour ce vehicule
            changes = {}
            if (old_v.get("lease_cash") or 0) != v["lease_cash"]:
                changes["lease_cash"] = {"avant": old_v.get("lease_cash", 0) or 0, "apres": v["lease_cash"]}
            old_alt_cash = old_v.get("alt_lease_cash") or old_v.get("alternative_lease_cash") or 0
            if old_alt_cash != v.get("alternative_lease_cash", 0):
                changes["alternative_lease_cash"] = {"avant": old_alt_cash, "apres": v.get("alternative_lease_cash", 0)}
            if old_v.get("standard_rates") != v.get("standard_rates"):
                changes["standard_rates"] = {"avant": old_v.get("standard_rates"), "apres": v.get("standard_rates")}
            if old_v.get("alternative_rates") != v.get("alternative_rates"):
                changes["alternative_rates"] = {"avant": old_v.get("alternative_rates"), "apres": v.get("alternative_rates")}

            if changes:
                updated_total += 1
                comparison_details.append({
                    "vehicule": f"{v.get('brand','')} {v.get('model','')}",
                    "changes": changes
                })
            else:
                unchanged_total += 1

        data[year_key] = vehicles

    with open(rates_path, 'w') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    # Sauvegarder la comparaison dans MongoDB
    comparison_id = str(uuid.uuid4())
    comparison_doc = {
        "id": comparison_id,
        "type": "sci_lease",
        "date": datetime.utcnow().isoformat(),
        "updated": updated_total,
        "unchanged": unchanged_total,
        "details": comparison_details
    }
    await db.import_comparisons.insert_one(comparison_doc)

    # Les autres sessions se reconnectent ; celle du propriétaire reste ouverte.
    r = await db.tokens.delete_many(sessions_a_fermer(owner))
    logger.info(f"[SCI IMPORT] {updated_total} modifies, {unchanged_total} inchanges, {r.deleted_count} tokens invalides")

    return {
        "success": True,
        "message": f"Import SCI termine: {updated_total} modifies, {unchanged_total} inchanges.",
        "comparison_id": comparison_id,
        "updated": updated_total,
        "unchanged": unchanged_total,
        "comparison": comparison_details[:50]
    }


@router.get("/sci/comparisons")
async def get_sci_comparisons():
    """Retourne l'historique des comparaisons d'imports SCI"""
    comparisons = await db.import_comparisons.find(
        {"type": "sci_lease"},
        {"_id": 0}
    ).sort("date", -1).to_list(20)
    return comparisons

