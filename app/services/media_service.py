"""
Media Service — download images from WhatsApp and store locally.
"""

import logging
import os
import uuid

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


def ensure_storage_dir(user_phone: str) -> str:
    """Ensure the storage directory exists for a user and return its path."""
    # Sanitize phone number for directory name
    safe_phone = user_phone.replace("+", "").replace(" ", "")
    user_dir = os.path.join(settings.storage_path, safe_phone)
    os.makedirs(user_dir, exist_ok=True)
    return user_dir


async def download_from_whatsapp(media_id: str, user_phone: str) -> str:
    """Download media from WhatsApp Cloud API and save locally.
    
    WhatsApp media download is a two-step process:
    1. GET the media URL using the media_id
    2. GET the actual media binary from the URL
    
    Args:
        media_id: WhatsApp media ID from the incoming message.
        user_phone: User's phone number (for organizing storage).
        
    Returns:
        Local file path where the image was saved.
    """
    headers = {
        "Authorization": f"Bearer {settings.whatsapp_access_token}",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        # Step 1: Get the media URL
        media_url_endpoint = (
            f"https://graph.facebook.com/{settings.whatsapp_api_version}/{media_id}"
        )
        logger.info(f"Fetching media URL for media_id: {media_id}")

        response = await client.get(media_url_endpoint, headers=headers)
        response.raise_for_status()
        media_data = response.json()
        media_url = media_data.get("url")

        if not media_url:
            raise ValueError(f"No URL returned for media_id: {media_id}")

        # Step 2: Download the actual media
        logger.info(f"Downloading media from: {media_url[:50]}...")
        media_response = await client.get(media_url, headers=headers)
        media_response.raise_for_status()

        # Determine file extension from content-type
        content_type = media_response.headers.get("content-type", "image/jpeg")
        ext_map = {
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
            "image/gif": ".gif",
            "audio/ogg": ".ogg",
            "audio/ogg; codecs=opus": ".ogg",
            "audio/mpeg": ".mp3",
            "audio/mp4": ".m4a",
            "audio/webm": ".webm",
            "video/mp4": ".mp4",
        }
        ext = ext_map.get(content_type, ".bin")

        # Save to local storage
        user_dir = ensure_storage_dir(user_phone)
        filename = f"{uuid.uuid4().hex}{ext}"
        file_path = os.path.join(user_dir, filename)

        with open(file_path, "wb") as f:
            f.write(media_response.content)

        logger.info(f"Saved media to: {file_path} ({len(media_response.content)} bytes)")
        return file_path


def get_image_paths_for_user(user_phone: str) -> list[str]:
    """Get all stored image paths for a user."""
    safe_phone = user_phone.replace("+", "").replace(" ", "")
    user_dir = os.path.join(settings.storage_path, safe_phone)

    if not os.path.exists(user_dir):
        return []

    image_extensions = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
    paths = []
    for f in os.listdir(user_dir):
        if os.path.splitext(f)[1].lower() in image_extensions:
            paths.append(os.path.join(user_dir, f))

    return sorted(paths)
