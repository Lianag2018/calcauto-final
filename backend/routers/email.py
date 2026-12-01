from fastapi import APIRouter, HTTPException, Header
from typing import Optional, Dict, Any
from datetime import datetime
import html
import base64
import json
from database import db, ROOT_DIR, SMTP_EMAIL, logger
from models import SendCalculationEmailRequest, SendReportEmailRequest
from dependencies import get_current_user, get_optional_user, get_rate_for_term, require_admin
from services.email_service import send_email
from services.window_sticker import (
    fetch_window_sticker, save_window_sticker_to_db,
    convert_pdf_to_images, WINDOW_STICKER_URLS
)

from services.etv_link import mail_sender
from services.submission_sheet import submission_pdf
from services import quote_email

router = APIRouter()


# ============ WINDOW STICKER ENDPOINT ============

@router.get("/window-sticker/{vin}")
async def get_window_sticker(vin: str, authorization: Optional[str] = Header(None)):
    """
    Récupère le Window Sticker PDF pour un VIN.
    Télécharge depuis Chrysler/Jeep/Dodge/Ram et stocke dans MongoDB.
    """
    user = await get_current_user(authorization)
    
    # Vérifier si déjà en cache dans MongoDB
    cached = await db.window_stickers.find_one({"vin": vin}, {"_id": 0, "pdf_base64": 0})
    if cached:
        logger.info(f"Window Sticker trouvé en cache pour VIN={vin}")
        return {
            "success": True,
            "cached": True,
            "vin": vin,
            "pdf_url": f"/api/window-sticker/{vin}/pdf",
            "size_bytes": cached.get("size_bytes", 0)
        }
    
    # Télécharger depuis Chrysler/Stellantis
    result = await fetch_window_sticker(vin)
    
    if result["success"]:
        # Sauvegarder dans MongoDB
        await save_window_sticker_to_db(vin, result["pdf_base64"], user["id"])
        
        return {
            "success": True,
            "cached": False,
            "vin": vin,
            "pdf_url": f"/api/window-sticker/{vin}/pdf",
            "size_bytes": result["size_bytes"],
            "source": result.get("brand_source", "stellantis")
        }
    
    return {"success": False, "error": result.get("error", "Window Sticker non disponible")}


@router.get("/window-sticker/{vin}/details")
async def get_window_sticker_details(vin: str, authorization: Optional[str] = Header(None)):
    """
    Détails techniques lus sur le Window Sticker (options d'usine avec prix, équipement principal,
    consommation, garantie) pour la soumission imprimée. Lecture du PDF en cache, sinon du fabricant.
    Ne lève jamais : sans fiche lisible, la réponse est {"success": False}.
    """
    await get_current_user(authorization)
    vin = (vin or "").strip().upper()
    if len(vin) != 17:
        return {"success": False, "error": "VIN invalide"}
    try:
        doc = await db.window_stickers.find_one({"vin": vin})
        if doc and isinstance(doc.get("details"), dict) and doc["details"] and doc.get("description_jpeg_base64"):
            return {"success": True, "vin": vin, "details": {**doc["details"], "description_image": "data:image/jpeg;base64," + doc["description_jpeg_base64"]}}
        pdf_b64 = (doc or {}).get("pdf_base64")
        if not pdf_b64:
            result = await fetch_window_sticker(vin)
            if not result.get("success"):
                return {"success": False, "error": result.get("error", "Window Sticker non disponible")}
            pdf_b64 = result["pdf_base64"]
            user = await get_current_user(authorization)
            await save_window_sticker_to_db(vin, pdf_b64, user["id"])
        import fitz  # PyMuPDF
        from services.sticker_details import parse_sticker_words
        pdf = fitz.open(stream=base64.b64decode(pdf_b64), filetype="pdf")
        words = [(w[0], w[1], w[2], w[3], w[4]) for w in pdf[0].get_text("words")]
        details = parse_sticker_words(words)
        if not details:
            return {"success": False, "error": "Fiche illisible"}
        from services.sticker_details import render_description_jpeg
        pdf_bytes = base64.b64decode(pdf_b64)
        jpeg = render_description_jpeg(pdf_bytes)
        jpeg_b64 = base64.b64encode(jpeg).decode("ascii") if jpeg else ""
        await db.window_stickers.update_one({"vin": vin}, {"$set": {"details": details, "description_jpeg_base64": jpeg_b64}})
        if jpeg_b64:
            details = {**details, "description_image": "data:image/jpeg;base64," + jpeg_b64}
        return {"success": True, "vin": vin, "details": details}
    except HTTPException:
        raise
    except Exception as error:
        logger.warning(f"[WindowSticker] détails impossibles pour {vin}: {error}")
        return {"success": False, "error": "Détails non disponibles"}


@router.get("/window-sticker/{vin}/pdf")
async def get_window_sticker_pdf(vin: str):
    """
    Retourne le PDF du Window Sticker (depuis MongoDB).
    """
    from fastapi.responses import Response
    
    doc = await db.window_stickers.find_one({"vin": vin})
    
    if not doc or "pdf_base64" not in doc:
        raise HTTPException(status_code=404, detail="Window Sticker non trouvé")
    
    pdf_bytes = base64.b64decode(doc["pdf_base64"])
    
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename=WindowSticker_{vin}.pdf"
        }
    )


@router.post("/send-calculation-email")
async def send_calculation_email(request: SendCalculationEmailRequest, authorization: Optional[str] = Header(None)):
    """Envoie un calcul de financement par email avec Window Sticker en pièce jointe et CC à l'utilisateur"""
    # 27 nov. 2026 : une session est exigée. Sans elle, n'importe qui pouvait faire partir
    # des courriels au nom de CalcAuto.
    await get_current_user(authorization)
    try:
        # Récupérer l'email de l'utilisateur connecté pour le CC
        user_email = None
        sender_name = None
        sender_info = {"dealer": request.dealer_name if request.dealer_name != "CalcAuto AiPro" else "",
                       "phone": request.dealer_phone, "name": ""}
        if authorization:
            try:
                user = await get_current_user(authorization)
                if user:
                    user_email = user.get("email")
                    # Arrivé par eTradeValue : le courriel part au nom du conseiller, et la
                    # copie va à son vrai courriel (jamais à l'adresse fictive du compte).
                    sender_info = {"dealer": user.get("etv_dealer_name") or sender_info["dealer"],
                                   "phone": user.get("etv_phone") or sender_info["phone"],
                                   "name": user.get("etv_name") or user.get("name") or "",
                                   "photo": user.get("etv_photo"), "logo": user.get("etv_dealer_logo"),
                                   "email": (mail_sender(user) or {}).get("copy") or ""}
                    sender = mail_sender(user)
                    if sender:
                        sender_name = sender["name"]
                        user_email = sender["copy"] or None
            except:
                pass
        
        vehicle = request.vehicle_info
        
        # ============ WINDOW STICKER ============
        window_sticker_pdf = None
        window_sticker_images = []  # Liste des images converties du PDF
        window_sticker_url = None
        vin = request.vin or vehicle.get("vin", "")
        
        if request.include_window_sticker and vin and len(vin) == 17:
            logger.info(f"Récupération Window Sticker pour VIN={vin}")
            
            # Vérifier cache MongoDB
            cached = await db.window_stickers.find_one({"vin": vin})
            
            if cached and "pdf_base64" in cached:
                window_sticker_pdf = base64.b64decode(cached["pdf_base64"])
                logger.info(f"Window Sticker trouvé en cache: {len(window_sticker_pdf)} bytes")
            else:
                # Télécharger depuis Chrysler/Stellantis
                ws_result = await fetch_window_sticker(vin, vehicle.get("brand"))
                if ws_result["success"]:
                    window_sticker_pdf = base64.b64decode(ws_result["pdf_base64"])
                    # Sauvegarder dans MongoDB
                    await save_window_sticker_to_db(vin, ws_result["pdf_base64"], "system")
                    logger.info(f"Window Sticker téléchargé et sauvegardé: {len(window_sticker_pdf)} bytes")
                else:
                    logger.warning(f"Window Sticker non disponible: {ws_result.get('error')}")
            
            # Convertir le PDF en images pour l'email
            if window_sticker_pdf:
                window_sticker_images = convert_pdf_to_images(window_sticker_pdf, max_pages=2, dpi=120)
                logger.info(f"Window Sticker converti en {len(window_sticker_images)} image(s)")
            
            # Construire l'URL du Window Sticker (basé sur la marque)
            brand_lower = vehicle.get("brand", "jeep").lower()
            if "chrysler" in brand_lower:
                window_sticker_url = f"https://www.chrysler.com/hostd/windowsticker/getWindowStickerPdf.do?vin={vin}"
            elif "dodge" in brand_lower:
                window_sticker_url = f"https://www.dodge.com/hostd/windowsticker/getWindowStickerPdf.do?vin={vin}"
            elif "ram" in brand_lower:
                window_sticker_url = f"https://www.ramtrucks.com/hostd/windowsticker/getWindowStickerPdf.do?vin={vin}"
            else:
                window_sticker_url = f"https://www.jeep.com/hostd/windowsticker/getWindowStickerPdf.do?vin={vin}"
        
        html_body = quote_email.build(
            request, sender_info, vin, window_sticker_images, window_sticker_url, window_sticker_pdf)

        subject = f"Soumission - {vehicle.get('brand', '')} {vehicle.get('model', '')} {vehicle.get('year', '')}"
        
        # Envoyer l'email avec ou sans Window Sticker en pièce jointe
        # Préparer les images inline pour CID
        inline_images = [{'cid': quote_email.LOGO_CID, 'data': (ROOT_DIR / 'assets' / 'etradevalue.jpg').read_bytes(),
                          'subtype': 'jpeg', 'filename': 'eTradeValue.jpg'}]
        if window_sticker_images and len(window_sticker_images) > 0:
            img = window_sticker_images[0]
            inline_images.append({
                'cid': f'windowsticker_{vin}',
                'data': base64.b64decode(img['base64']),
                'subtype': 'jpeg',
                'filename': f'WindowSticker_{vin}.jpg'
            })
        
        sheet = submission_pdf(request.submission_pdf_base64)
        extra = [(sheet, "Soumission.pdf")] if sheet else None
        if window_sticker_pdf:
            send_email(
                request.client_email, 
                subject, 
                html_body, 
                attachment_data=window_sticker_pdf,
                attachment_name=f"WindowSticker_{vin}.pdf",
                inline_images=inline_images,
                cc_email=user_email,  # CC à l'utilisateur connecté
                sender_name=sender_name,
                extra_attachments=extra
            )
            return {"success": True, "message": f"Email envoyé à {request.client_email}" + (f" (CC: {user_email})" if user_email else "")}
        else:
            send_email(
                request.client_email, 
                subject, 
                html_body, 
                inline_images=inline_images if inline_images else None,
                cc_email=user_email,  # CC à l'utilisateur connecté
                sender_name=sender_name,
                extra_attachments=extra
            )
            return {"success": True, "message": f"Email envoyé à {request.client_email}" + (f" (CC: {user_email})" if user_email else "")}
        
    except Exception as e:
        logger.error(f"Erreur envoi email: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Erreur d'envoi: {str(e)}")

@router.post("/send-import-report")
async def send_import_report(request: SendReportEmailRequest, authorization: Optional[str] = Header(None)):
    """Envoie un rapport par email après l'import des programmes"""
    await require_admin(authorization)
    try:
        months_fr = {
            1: "Janvier", 2: "Février", 3: "Mars", 4: "Avril",
            5: "Mai", 6: "Juin", 7: "Juillet", 8: "Août",
            9: "Septembre", 10: "Octobre", 11: "Novembre", 12: "Décembre"
        }
        month_name = months_fr.get(request.program_month, str(request.program_month))
        
        # Générer le résumé par marque
        brands_html = ""
        for brand, count in request.brands_summary.items():
            brands_html += f"<tr><td style='padding: 8px; border-bottom: 1px solid #eee;'>{brand}</td><td style='padding: 8px; border-bottom: 1px solid #eee; text-align: center; font-weight: bold;'>{count}</td></tr>"
        
        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: Arial, sans-serif; background-color: #f5f5f5; margin: 0; padding: 20px; }}
                .container {{ max-width: 600px; margin: 0 auto; background: white; border-radius: 12px; overflow: hidden; box-shadow: 0 4px 6px rgba(0,0,0,0.1); }}
                .header {{ background: linear-gradient(135deg, #4ECDC4 0%, #44a08d 100%); color: white; padding: 30px; text-align: center; }}
                .header h1 {{ margin: 0; font-size: 24px; }}
                .content {{ padding: 30px; }}
                .success-badge {{ background: #d4edda; color: #155724; padding: 15px; border-radius: 8px; text-align: center; margin-bottom: 20px; }}
                .stats-box {{ background: #f8f9fa; border-radius: 8px; padding: 20px; margin: 20px 0; }}
                .big-number {{ font-size: 48px; font-weight: bold; color: #1a1a2e; text-align: center; }}
                .big-label {{ text-align: center; color: #666; }}
                table {{ width: 100%; border-collapse: collapse; margin-top: 15px; }}
                th {{ background: #1a1a2e; color: white; padding: 10px; text-align: left; }}
                .footer {{ background: #f8f9fa; padding: 20px; text-align: center; color: #666; font-size: 12px; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>✅ Import Réussi</h1>
                    <p>CalcAuto AiPro - Rapport d'import</p>
                </div>
                <div class="content">
                    <div class="success-badge">
                        <strong>🎉 Programmes {month_name} {request.program_year} importés avec succès!</strong>
                    </div>
                    
                    <div class="stats-box">
                        <div class="big-number">{request.programs_count}</div>
                        <div class="big-label">programmes de financement</div>
                    </div>
                    
                    <h3>Répartition par marque:</h3>
                    <table>
                        <tr>
                            <th>Marque</th>
                            <th style="text-align: center;">Nombre</th>
                        </tr>
                        {brands_html}
                    </table>
                    
                    <p style="margin-top: 20px; color: #666;">
                        Les nouveaux programmes sont maintenant disponibles dans l'application CalcAuto AiPro.
                    </p>
                </div>
                <div class="footer">
                    <p>Ce rapport a été généré automatiquement après l'import.</p>
                    <p>Date: {datetime.now().strftime('%d/%m/%Y à %H:%M')}</p>
                </div>
            </div>
        </body>
        </html>
        """
        
        subject = f"✅ Import {month_name} {request.program_year} - {request.programs_count} programmes"
        
        send_email(SMTP_EMAIL, subject, html_body)
        
        return {"success": True, "message": "Rapport envoyé par email"}
        
    except Exception as e:
        logger.error(f"Erreur envoi rapport: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Erreur d'envoi: {str(e)}")

@router.post("/test-email")
async def test_email(authorization: Optional[str] = Header(None)):
    """Teste la configuration email"""
    await require_admin(authorization)
    try:
        html_body = """
        <div style="font-family: Arial; padding: 20px; text-align: center;">
            <h1 style="color: #4ECDC4;">✅ Test Email Réussi!</h1>
            <p>Votre configuration de courriel fonctionne correctement.</p>
            <p style="color: #666;">CalcAuto AiPro</p>
        </div>
        """
        send_email(SMTP_EMAIL, "🧪 Test CalcAuto AiPro - Email OK", html_body)
        return {"success": True, "message": f"Email de test envoyé à {SMTP_EMAIL}"}
    except Exception as e:

        logger.error(f"Erreur test email: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Erreur: {str(e)}")
