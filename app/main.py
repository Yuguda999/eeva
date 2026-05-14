"""
Eeva — AI Business Operating System on WhatsApp

Main FastAPI application.
"""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.models.database import init_db
from app.routers.webhook import router as webhook_router
from app.routers.storefront import router as storefront_router
from app.routers.cart import router as cart_router
from app.routers.dashboard import router as dashboard_router
from app.routers.auth_router import router as auth_router
from app.services.scheduler_service import start_scheduler, stop_scheduler

# ─── Logging ─────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)-30s | %(levelname)-7s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# ─── Lifespan ────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events."""
    # Startup
    logger.info("🚀 Starting Eeva...")

    # Ensure storage directory exists
    os.makedirs(settings.storage_path, exist_ok=True)
    logger.info(f"📁 Storage path: {os.path.abspath(settings.storage_path)}")

    # Initialize database
    await init_db()
    logger.info("🗄️  Database initialized")

    # Start background scheduler for scheduled messages
    start_scheduler()

    logger.info(f"🤖 AI Model: {settings.asi_model}")
    logger.info(f"📱 WhatsApp Phone ID: {settings.whatsapp_phone_number_id}")
    logger.info(f"🌐 Storefront URL: {settings.base_url}/store/{{slug}}")
    logger.info("✅ Eeva is ready!")

    yield

    # Shutdown
    stop_scheduler()
    logger.info("👋 Shutting down Eeva...")


# ─── App ─────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Eeva — AI Business Platform",
    description="WhatsApp-based AI business operating system",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files — serve product images
app.mount("/media", StaticFiles(directory=settings.storage_path), name="media")

# Include routers
app.include_router(webhook_router)
app.include_router(storefront_router)
app.include_router(cart_router)
app.include_router(dashboard_router)
app.include_router(auth_router)


# ─── Health Check ────────────────────────────────────────────────────────────

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "eeva",
        "version": "3.0.0",
        "architecture": "multi-agent-orchestrator",
        "model": settings.gemini_vision_model,
        "agents": {
            "orchestrator": "active",
            "branding": "active",
            "content": "active",
            "distribution": "active",
            "leads": "active",
            "optimization": "active",
        },
        "direct_tools": 35,
        "social_apis": {
            "instagram": bool(settings.instagram_access_token),
            "facebook": bool(settings.facebook_page_access_token),
            "whatsapp": bool(settings.whatsapp_access_token),
        },
    }

