"""
CalcAuto AiPro - Main Application Entry Point

This is the central entry point that wires together all modular routers.
All business logic resides in the routers/ and services/ directories.
"""
from fastapi import FastAPI, APIRouter
from fastapi.middleware.cors import CORSMiddleware
from database import client, db, logger

# Import all routers
from routers.auth import router as auth_router
from routers.programs import router as programs_router
from routers.submissions import router as submissions_router
from routers.contacts import router as contacts_router
from routers.inventory import router as inventory_router
from routers.invoice import router as invoice_router
from routers.email import router as email_router
from routers.import_wizard import router as import_wizard_router
from routers.sci import router as sci_router
from routers.admin import router as admin_router
from routers.etv import router as etv_router
from routers.dealer_invoices import router as dealer_invoices_router

# Create the main app
app = FastAPI()

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")


# ============ Root Endpoints ============

@api_router.get("/")
async def root():
    return {"message": "Vehicle Financing Calculator API - v4 (avec historique et Bonus Cash)"}


@api_router.api_route("/ping", methods=["GET", "HEAD"])
async def ping():
    """Endpoint pour garder le serveur actif (keep-alive)"""
    return {"status": "ok", "message": "Server is alive"}


# ============ Include All Routers ============

api_router.include_router(auth_router)
api_router.include_router(programs_router)
api_router.include_router(submissions_router)
api_router.include_router(contacts_router)
api_router.include_router(inventory_router)
api_router.include_router(invoice_router)
api_router.include_router(email_router)
api_router.include_router(import_wizard_router)
api_router.include_router(sci_router)
api_router.include_router(admin_router)
api_router.include_router(etv_router)
api_router.include_router(dealer_invoices_router)

# Mount the API router on the app
app.include_router(api_router)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()


@app.on_event("startup")
async def keep_imported_data_files():
    """Les fichiers écrits par les imports survivent aux redémarrages : ils
    sont relus depuis la base au démarrage, puis recopiés en base à mesure."""
    import asyncio
    from database import ROOT_DIR
    from services import data_store
    data_dir = ROOT_DIR / "data"
    try:
        restored = await data_store.restore_files(db, data_dir)
        logger.info(f"[DataStore] {restored} fichier(s) de données relu(s) depuis la base")
    except Exception as e:
        logger.warning(f"[DataStore] relecture depuis la base impossible: {e}")
    data_store.snapshot(data_dir)
    app.state.data_store_task = asyncio.create_task(data_store.watch(db, data_dir, logger))


@app.on_event("startup")
async def pair_invoices_every_day():
    """Une fois par jour : factures DealerConnect jumelées aux numéros de stock Kennebec."""
    import asyncio
    from routers.dealer_invoices import watch_pairing
    app.state.invoice_pairing_task = asyncio.create_task(watch_pairing())


@app.on_event("startup")
async def close_demo_entry():
    """27 nov. 2026 : l'ancien compte démo (administrateur sans mot de passe) est fermé."""
    try:
        from services import test_account
        closed = await test_account.close_old_demo(db)
        logger.info(f"[SECURITE] compte démo fermé, {closed} session(s) retirée(s)")
    except Exception as e:
        logger.warning(f"[SECURITE] fermeture du compte démo impossible: {type(e).__name__}")


@app.on_event("startup")
async def run_data_migration():
    """Migration automatique: corrige les donnees 2025 erronees au demarrage"""
    try:
        migration_key = "migration_fix_2025_v3"
        existing = await db.migrations.find_one({"key": migration_key})
        if existing:
            logger.info(f"[MIGRATION] {migration_key} deja executee, skip")
            return

        logger.info(f"[MIGRATION] Execution de {migration_key}...")

        # 1. Mettre TOUS les bonus_cash a 0 pour 2025 (Delivery Credits erroneement importes)
        r1 = await db.programs.update_many(
            {"year": 2025, "bonus_cash": {"$gt": 0}},
            {"$set": {"bonus_cash": 0}}
        )
        logger.info(f"[MIGRATION] bonus_cash mis a 0 pour {r1.modified_count} programmes 2025")

        # 2. Fiat 500e BEV 2025: seul vehicule avec vrai Bonus Cash ($5,000 AFTER TAX)
        r2 = await db.programs.update_many(
            {"year": 2025, "brand": "Fiat", "model": "500e"},
            {"$set": {"bonus_cash": 5000}}
        )
        logger.info(f"[MIGRATION] Fiat 500e bonus_cash=5000 pour {r2.modified_count} programmes")

        # 3. Corriger l'inversion Compass North <-> Compass Altitude/Trailhawk
        # PDF dit: North = $7,500, Altitude/Trailhawk/TH Elite = $5,500
        r3a = await db.programs.update_many(
            {"year": 2025, "model": "Compass", "trim": {"$regex": "North"}},
            {"$set": {"consumer_cash": 7500}}
        )
        r3b = await db.programs.update_many(
            {"year": 2025, "model": "Compass", "trim": {"$regex": "Altitude|Trailhawk"}},
            {"$set": {"consumer_cash": 5500}}
        )
        logger.info(f"[MIGRATION] Compass North={r3a.modified_count}, Altitude/TH={r3b.modified_count}")

        # 4. Mettre TOUS les bonus_cash a 0 pour 2026 aussi (meme probleme)
        r4 = await db.programs.update_many(
            {"year": 2026, "bonus_cash": {"$gt": 0}},
            {"$set": {"bonus_cash": 0}}
        )
        logger.info(f"[MIGRATION] bonus_cash mis a 0 pour {r4.modified_count} programmes 2026")

        # Marquer la migration comme executee
        await db.migrations.insert_one({"key": migration_key, "executed_at": __import__('datetime').datetime.utcnow()})
        logger.info(f"[MIGRATION] {migration_key} terminee avec succes!")

        # Migration: Supprimer les doublons de janvier (garder uniquement le dernier mois)
        migration_key2 = "migration_remove_january_dupes_v1"
        existing2 = await db.migrations.find_one({"key": migration_key2})
        if not existing2:
            r5 = await db.programs.delete_many({"program_month": 1, "program_year": 2026})
            logger.info(f"[MIGRATION] Supprime {r5.deleted_count} doublons de janvier 2026")
            await db.migrations.insert_one({"key": migration_key2, "executed_at": __import__('datetime').datetime.utcnow()})

    except Exception as e:
        logger.error(f"[MIGRATION] Erreur: {e}")
