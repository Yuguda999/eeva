"""
Image Service — generate AI images and fetch stock photos.

- AI Generation: Pollinations.ai (completely free, no API key)
- Stock Photos: Pexels API (free, 200 req/hour)

Generated images are saved to the business's storage directory and
served via the storefront's static files, making them accessible
as public URLs for social media posting.
"""

import logging
import uuid
from pathlib import Path

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

STORAGE_BASE = Path(settings.storage_path)


async def generate_image(
    prompt: str,
    business_phone: str = "shared",
    width: int = 1024,
    height: int = 1024,
) -> dict:
    """Generate an AI image using Pollinations.ai.

    Completely free, no API key required. Supports any text prompt.

    Args:
        prompt: Descriptive text prompt for the image.
        business_phone: Phone number for organizing storage.
        width: Image width in pixels.
        height: Image height in pixels.

    Returns:
        Dict with local file path and public URL.
    """
    from urllib.parse import quote

    # Build Pollinations URL
    encoded_prompt = quote(prompt)
    pollinations_url = (
        f"https://image.pollinations.ai/prompt/{encoded_prompt}"
        f"?width={width}&height={height}&nologo=true"
    )

    # Download the generated image
    async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
        response = await client.get(pollinations_url)
        if response.status_code != 200:
            logger.error(f"Image generation failed [{response.status_code}]")
            raise ValueError(f"Image generation failed with status {response.status_code}")

        # Ensure content is an image
        content_type = response.headers.get("content-type", "")
        if "image" not in content_type:
            raise ValueError(f"Unexpected response type: {content_type}")

        image_data = response.content

    # Save to storage
    save_dir = STORAGE_BASE / business_phone
    save_dir.mkdir(parents=True, exist_ok=True)

    filename = f"gen_{uuid.uuid4().hex[:12]}.png"
    file_path = save_dir / filename
    file_path.write_bytes(image_data)

    # Build public URL (served via storefront static files)
    public_url = f"{settings.base_url}/media/images/{business_phone}/{filename}"

    logger.info(f"AI image generated: {file_path} ({len(image_data)} bytes)")

    return {
        "file_path": str(file_path),
        "public_url": public_url,
        "prompt": prompt,
        "size": f"{width}x{height}",
    }


async def fetch_stock_image(
    query: str,
    business_phone: str = "shared",
    orientation: str = "square",
) -> dict:
    """Fetch a stock photo from Pexels.

    Args:
        query: Search query for finding relevant photos.
        business_phone: Phone number for organizing storage.
        orientation: "square", "landscape", or "portrait".

    Returns:
        Dict with local file path, public URL, and attribution.
    """
    if not settings.pexels_api_key:
        raise ValueError("Pexels API key not configured. Add PEXELS_API_KEY to .env (free at pexels.com/api)")

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(
            "https://api.pexels.com/v1/search",
            params={
                "query": query,
                "per_page": 5,
                "orientation": orientation,
            },
            headers={"Authorization": settings.pexels_api_key},
        )
        if response.status_code != 200:
            logger.error(f"Pexels search failed [{response.status_code}]: {response.text}")
            raise ValueError(f"Stock photo search failed: {response.status_code}")

        data = response.json()
        photos = data.get("photos", [])

        if not photos:
            raise ValueError(f"No stock photos found for '{query}'")

        # Pick the first result
        photo = photos[0]
        photographer = photo.get("photographer", "Unknown")
        photo_url = photo["src"].get("large2x") or photo["src"].get("original")

        # Download the image
        img_response = await client.get(photo_url, follow_redirects=True)
        img_response.raise_for_status()

    # Save locally
    save_dir = STORAGE_BASE / business_phone
    save_dir.mkdir(parents=True, exist_ok=True)

    ext = "jpg"
    filename = f"stock_{uuid.uuid4().hex[:12]}.{ext}"
    file_path = save_dir / filename
    file_path.write_bytes(img_response.content)

    public_url = f"{settings.base_url}/media/{business_phone}/{filename}"

    logger.info(f"Stock photo saved: {file_path} by {photographer}")

    return {
        "file_path": str(file_path),
        "public_url": public_url,
        "query": query,
        "photographer": photographer,
        "attribution": f"Photo by {photographer} on Pexels",
        "source_url": photo.get("url", ""),
    }
