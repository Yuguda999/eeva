"""
Image Tools — generate AI images and fetch stock photos.

- generate_image: Create custom AI-generated images from text prompts
- fetch_stock_image: Find and download relevant stock photos from Pexels

Generated images are saved locally and served via public URL,
making them ready for WhatsApp messages and social media posts.
"""

import json
import logging
from typing import Optional

from langchain_core.tools import tool

from app.config import settings
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


@tool
async def generate_image(phone_number: str, prompt: str, size: Optional[str] = "1024x1024") -> str:
    """Generate an AI image from a text description.

    Creates a custom image using AI based on the prompt. The image is saved
    and returned with both a local file path (for WhatsApp) and a public URL
    (for Instagram/social media). Completely free, no API key needed.

    Args:
        phone_number: The business owner's phone number.
        prompt: Detailed description of the image to generate. Be specific about
                style, colors, composition, and subject for best results.
        size: Image dimensions as "WIDTHxHEIGHT". Default: "1024x1024".
              Common sizes: "1024x1024" (square), "1792x1024" (landscape),
              "1024x1792" (portrait/story).
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found."})

    from app.services import image_service

    try:
        # Parse size
        parts = size.split("x")
        width = int(parts[0]) if len(parts) >= 2 else 1024
        height = int(parts[1]) if len(parts) >= 2 else 1024

        result = await image_service.generate_image(
            prompt=prompt,
            business_phone=phone_number,
            width=width,
            height=height,
        )

        # Send the image via WhatsApp automatically
        try:
            from app.services import whatsapp_service
            await whatsapp_service.send_image_message(
                phone_number, result["file_path"], caption=f"🎨 {prompt[:200]}"
            )
        except Exception as wa_err:
            logger.warning(f"Could not send image via WhatsApp: {wa_err}")

        return json.dumps({
            "success": True,
            "file_path": result["file_path"],
            "public_url": result["public_url"],
            "prompt": prompt,
            "size": result["size"],
            "image_sent_via_whatsapp": True,
            "message": f"Image generated and sent! Public URL: {result['public_url']}",
        })

    except Exception as e:
        logger.error(f"Image generation failed: {e}", exc_info=True)
        return json.dumps({
            "success": False,
            "error": f"Image generation failed: {str(e)}",
        })


@tool
async def fetch_stock_image(
    phone_number: str,
    query: str,
    orientation: Optional[str] = "square",
) -> str:
    """Fetch a relevant stock photo from Pexels.

    Searches for and downloads a high-quality stock photo matching the query.
    Returns both local file path and public URL. Free with Pexels API key.

    Args:
        phone_number: The business owner's phone number.
        query: Search query for finding relevant photos (e.g., "luxury fashion",
               "coffee shop interior", "Nigerian food").
        orientation: "square", "landscape", or "portrait". Default: "square".
    """
    if not settings.pexels_api_key:
        return json.dumps({
            "success": False,
            "error": "Stock photos not configured. Add PEXELS_API_KEY to .env (free at pexels.com/api).",
        })

    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found."})

    from app.services import image_service

    try:
        result = await image_service.fetch_stock_image(
            query=query,
            business_phone=phone_number,
            orientation=orientation,
        )

        # Send the image via WhatsApp automatically
        try:
            from app.services import whatsapp_service
            await whatsapp_service.send_image_message(
                phone_number, result["file_path"],
                caption=f"📸 {result['attribution']}"
            )
        except Exception as wa_err:
            logger.warning(f"Could not send stock image via WhatsApp: {wa_err}")

        return json.dumps({
            "success": True,
            "file_path": result["file_path"],
            "public_url": result["public_url"],
            "query": query,
            "photographer": result["photographer"],
            "attribution": result["attribution"],
            "image_sent_via_whatsapp": True,
            "message": f"Stock photo sent! {result['attribution']}. Public URL: {result['public_url']}",
        })

    except Exception as e:
        logger.error(f"Stock image fetch failed: {e}", exc_info=True)
        return json.dumps({
            "success": False,
            "error": f"Stock photo search failed: {str(e)}",
        })
