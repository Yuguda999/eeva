"""
Facebook Service — post content to a Facebook Page via the Meta Graph API.

Supports both:
- Per-business tokens (from social_connections table — SaaS mode)
- Legacy global tokens (from .env — backward compatible)
"""

import logging
from pathlib import Path

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

GRAPH_API_BASE = f"https://graph.facebook.com/{settings.whatsapp_api_version}"


def _get_legacy_credentials() -> tuple[str, str] | None:
    """Get legacy credentials from .env (backward compatibility)."""
    if settings.facebook_page_access_token and settings.facebook_page_id:
        return settings.facebook_page_access_token, settings.facebook_page_id
    return None


async def post_text(
    message: str,
    access_token: str | None = None,
    page_id: str | None = None,
) -> dict:
    """Publish a text-only post to a Facebook Page.

    Args:
        message: The post text (supports emojis, hashtags, links).
        access_token: Per-business Page access token. Falls back to .env if not provided.
        page_id: The Facebook Page ID. Falls back to .env if not provided.

    Returns:
        API response with the post ID.
    """
    if not access_token or not page_id:
        legacy = _get_legacy_credentials()
        if legacy:
            access_token, page_id = legacy
        else:
            raise ValueError("No Facebook credentials available.")

    url = f"{GRAPH_API_BASE}/{page_id}/feed"
    payload = {
        "message": message,
        "access_token": access_token,
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(url, data=payload)
        response.raise_for_status()
        result = response.json()
        logger.info(f"Facebook text post published: {result.get('id')}")
        return result


async def post_photo_url(
    image_url: str,
    caption: str = "",
    access_token: str | None = None,
    page_id: str | None = None,
) -> dict:
    """Publish a photo post using an image URL.

    Args:
        image_url: A publicly accessible URL of the image.
        caption: Optional caption text for the photo.
        access_token: Per-business Page access token.
        page_id: The Facebook Page ID.

    Returns:
        API response with the post ID.
    """
    if not access_token or not page_id:
        legacy = _get_legacy_credentials()
        if legacy:
            access_token, page_id = legacy
        else:
            raise ValueError("No Facebook credentials available.")

    url = f"{GRAPH_API_BASE}/{page_id}/photos"
    payload = {
        "url": image_url,
        "access_token": access_token,
    }
    if caption:
        payload["caption"] = caption

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(url, data=payload)
        response.raise_for_status()
        result = response.json()
        logger.info(f"Facebook photo post published: {result.get('id')}")
        return result


async def post_photo_file(
    file_path: str,
    caption: str = "",
    access_token: str | None = None,
    page_id: str | None = None,
) -> dict:
    """Publish a photo post by uploading a local image file.

    Args:
        file_path: Local path to the image file.
        caption: Optional caption text for the photo.
        access_token: Per-business Page access token.
        page_id: The Facebook Page ID.

    Returns:
        API response with the post ID.
    """
    if not access_token or not page_id:
        legacy = _get_legacy_credentials()
        if legacy:
            access_token, page_id = legacy
        else:
            raise ValueError("No Facebook credentials available.")

    url = f"{GRAPH_API_BASE}/{page_id}/photos"
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"Image file not found: {file_path}")

    import mimetypes
    mime_type, _ = mimetypes.guess_type(file_path)
    if not mime_type:
        mime_type = "image/jpeg"

    data = {"access_token": access_token}
    if caption:
        data["caption"] = caption

    async with httpx.AsyncClient(timeout=60.0) as client:
        with open(file_path, "rb") as f:
            files = {"source": (path.name, f, mime_type)}
            response = await client.post(url, data=data, files=files)
        response.raise_for_status()
        result = response.json()
        logger.info(f"Facebook photo upload published: {result.get('id')}")
        return result


# ─── Facebook OAuth Helpers ──────────────────────────────────────────────────

def generate_oauth_url(state: str) -> str:
    """Generate a Facebook OAuth authorization URL.

    Args:
        state: Opaque state string (encodes business_id for the callback).

    Returns:
        Authorization URL to redirect the user to.
    """
    from urllib.parse import urlencode

    callback_url = f"{settings.base_url}/auth/facebook/callback"

    params = {
        "client_id": settings.facebook_app_id,
        "redirect_uri": callback_url,
        "scope": "pages_show_list,pages_read_engagement",
        "response_type": "code",
        "state": state,
    }

    return f"https://www.facebook.com/{settings.whatsapp_api_version}/dialog/oauth?{urlencode(params)}"


async def exchange_code_for_token(code: str) -> dict:
    """Exchange a Facebook OAuth code for tokens.

    Returns a short-lived user token, which we then exchange for a
    long-lived token and finally a Page access token.
    """
    callback_url = f"{settings.base_url}/auth/facebook/callback"

    # Step 1: Exchange code for short-lived user token
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.get(
            f"{GRAPH_API_BASE}/oauth/access_token",
            params={
                "client_id": settings.facebook_app_id,
                "redirect_uri": callback_url,
                "client_secret": settings.facebook_app_secret,
                "code": code,
            },
        )
        if response.status_code != 200:
            logger.error(f"Facebook token exchange failed [{response.status_code}]: {response.text}")
        response.raise_for_status()
        short_token = response.json()["access_token"]

        # Step 2: Exchange for long-lived user token (60 days)
        response = await client.get(
            f"{GRAPH_API_BASE}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": settings.facebook_app_id,
                "client_secret": settings.facebook_app_secret,
                "fb_exchange_token": short_token,
            },
        )
        response.raise_for_status()
        long_lived_token = response.json()["access_token"]

        # Step 3: Get the user's pages and their Page access tokens
        response = await client.get(
            f"{GRAPH_API_BASE}/me/accounts",
            params={"access_token": long_lived_token},
        )
        response.raise_for_status()
        pages = response.json().get("data", [])

        if not pages:
            raise ValueError("No Facebook Pages found. Please create a Page first.")

        # Return the first page's token + info
        page = pages[0]
        return {
            "access_token": page["access_token"],
            "page_id": page["id"],
            "page_name": page.get("name", "Unknown Page"),
        }
