"""
Eeva Configuration — loads settings from .env file.
"""

import logging

from pydantic_settings import BaseSettings
from pydantic import Field

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # --- CUDOS ASI Cloud (AI) ---
    asi_api_key: str = Field(..., description="CUDOS ASI Cloud API key")
    asi_base_url: str = Field(
        default="https://inference.asicloud.cudos.org/v1",
        description="CUDOS ASI Cloud base URL",
    )
    asi_model: str = Field(
        default="google/gemma-4-31b-it",
        description="Model to use for AI inference",
    )

    # --- Google Gemini (Vision) ---
    gemini_api_key: str = Field(
        default="",
        description="Google Gemini API key for vision/multimodal tasks",
    )
    gemini_vision_model: str = Field(
        default="gemini-2.5-flash",
        description="Gemini model for vision tasks",
    )

    # --- WhatsApp Cloud API ---
    whatsapp_access_token: str = Field(..., description="WhatsApp Cloud API access token")
    whatsapp_phone_number_id: str = Field(..., description="WhatsApp phone number ID")
    whatsapp_verify_token: str = Field(
        default="eeva_verify_secret_2024",
        description="Webhook verification token",
    )

    # --- Paystack ---
    paystack_secret_key: str = Field(
        default="sk_test_xxxxx",
        description="Paystack Secret Key",
    )
    paystack_public_key: str = Field(
        default="pk_test_xxxxx",
        description="Paystack Public Key",
    )

    # --- Database ---
    database_url: str = Field(
        default="sqlite+aiosqlite:///./eeva.db",
        description="Database connection URL",
    )

    # --- Storage ---
    storage_path: str = Field(
        default="./storage/images",
        description="Local path for storing uploaded images",
    )

    # --- Storefront ---
    base_url: str = Field(
        default="http://localhost:8000",
        description="Base URL for the application (storefront links, payment callbacks)",
    )

    # --- Social Media APIs (optional — gracefully skip if not set) ---
    instagram_access_token: str = Field(
        default="",
        description="Instagram Graph API access token for posting",
    )
    instagram_business_account_id: str = Field(
        default="",
        description="Instagram Business Account ID",
    )
    facebook_page_access_token: str = Field(
        default="",
        description="Facebook Page access token for posting",
    )
    facebook_page_id: str = Field(
        default="",
        description="Facebook Page ID for posting (legacy — per-business OAuth preferred)",
    )
    facebook_app_id: str = Field(
        default="",
        description="Facebook App ID (for OAuth flows)",
    )
    facebook_app_secret: str = Field(
        default="",
        description="Facebook App Secret (for OAuth flows)",
    )

    # --- Twitter / X API ---
    twitter_client_id: str = Field(
        default="",
        description="Twitter/X OAuth 2.0 Client ID",
    )
    twitter_client_secret: str = Field(
        default="",
        description="Twitter/X OAuth 2.0 Client Secret",
    )

    # --- LinkedIn API ---
    linkedin_client_id: str = Field(
        default="",
        description="LinkedIn OAuth 2.0 Client ID",
    )
    linkedin_client_secret: str = Field(
        default="",
        description="LinkedIn OAuth 2.0 Client Secret",
    )

    # --- Search API ---
    tavily_api_key: str = Field(
        default="",
        description="Tavily API key for web search (free at tavily.com)",
    )
    pexels_api_key: str = Field(
        default="",
        description="Pexels API key for stock photos (free at pexels.com/api)",
    )

    # --- Media Generation APIs (optional) ---
    openai_api_key: str = Field(
        default="",
        description="OpenAI API key for image/video generation (DALL-E, Sora)",
    )
    google_imagen_enabled: bool = Field(
        default=False,
        description="Enable Google Imagen for image generation via Gemini",
    )

    # --- WhatsApp API Version ---
    whatsapp_api_version: str = Field(
        default="v21.0",
        description="Meta Graph API version",
    )

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False


def _detect_ngrok_url() -> str | None:
    """Try to auto-detect the ngrok public URL from the local API."""
    try:
        import httpx
        resp = httpx.get("http://localhost:4040/api/tunnels", timeout=2.0)
        tunnels = resp.json().get("tunnels", [])
        for t in tunnels:
            if t.get("proto") == "https":
                return t["public_url"]
        if tunnels:
            return tunnels[0]["public_url"]
    except Exception:
        pass
    return None


# Singleton instance
settings = Settings()

# Auto-detect ngrok and override BASE_URL if it's still set to localhost
if "localhost" in settings.base_url or "127.0.0.1" in settings.base_url:
    ngrok_url = _detect_ngrok_url()
    if ngrok_url:
        settings.base_url = ngrok_url
        logger.info(f"🔗 Auto-detected ngrok URL: {ngrok_url}")
    else:
        logger.warning("⚠️  BASE_URL is localhost and ngrok not detected — payment callbacks will fail")
