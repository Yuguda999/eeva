"""
AI Service — Vision (Gemini) + Text generation (CUDOS ASI Cloud).

Vision/multimodal tasks use Google Gemini (supports images natively).
Text-only tasks (content generation) use CUDOS ASI Cloud (Gemma-4).
"""

import json
import logging
import mimetypes
import pathlib

from google import genai
from google.genai import types as gemini_types
from openai import AsyncOpenAI

from app.config import settings
from app.models.schemas import BusinessProfileSchema, MarketingContent
from app.prompts.vision import VISION_SYSTEM_PROMPT, VISION_USER_PROMPT
from app.prompts.content import (
    CONTENT_SYSTEM_PROMPT,
    REGENERATE_PROMPT_TEMPLATE,
    build_content_prompt,
)

logger = logging.getLogger(__name__)

# ─── CUDOS client (text-only tasks) ──────────────────────────────────────────
client = AsyncOpenAI(
    api_key=settings.asi_api_key,
    base_url=settings.asi_base_url,
    timeout=60.0,
)

# ─── Gemini client (vision/multimodal tasks) ─────────────────────────────────
gemini_client = genai.Client(api_key=settings.gemini_api_key)


def _upload_image(image_path: str) -> gemini_types.Part:
    """Read a local image file and return a Gemini Part."""
    mime_type, _ = mimetypes.guess_type(image_path)
    if not mime_type:
        mime_type = "image/jpeg"

    image_bytes = pathlib.Path(image_path).read_bytes()
    return gemini_types.Part.from_bytes(data=image_bytes, mime_type=mime_type)


def _extract_json(raw_text: str) -> dict:
    """Strip markdown code fences and parse JSON from model output.

    Handles: code fences, trailing commas, truncated output.
    """
    text = raw_text.strip()

    # Strip code fences (```json ... ``` or ``` ... ```)
    if text.startswith("```"):
        lines = text.split("\n")
        # Remove first line (```json) and last line (```)
        if lines[-1].strip() == "```":
            text = "\n".join(lines[1:-1])
        else:
            # Truncated — no closing fence
            text = "\n".join(lines[1:])

    # Fix trailing commas before } or ] (common LLM quirk)
    import re
    text = re.sub(r",\s*([}\]])", r"\1", text)

    # Try parsing as-is
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # If truncated, try to close open braces/brackets
    open_braces = text.count("{") - text.count("}")
    open_brackets = text.count("[") - text.count("]")

    # Truncate at last complete value
    if open_braces > 0 or open_brackets > 0:
        # Find last comma and truncate there, then close
        last_comma = text.rfind(",")
        if last_comma > 0:
            text = text[:last_comma]
        text += "}" * open_braces + "]" * open_brackets

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Last resort — extract any JSON object
        match = re.search(r"\{[^{}]*\}", text)
        if match:
            return json.loads(match.group())
        raise


async def analyze_business(image_paths: list[str]) -> BusinessProfileSchema:
    """Analyze business images using Gemini vision.

    Args:
        image_paths: List of local file paths to business images.

    Returns:
        Structured BusinessProfileSchema with analysis results.
    """
    logger.info(f"Analyzing {len(image_paths)} business images via Gemini")

    # Build multimodal parts: text prompt + images
    parts: list[gemini_types.Part] = []
    for path in image_paths:
        parts.append(_upload_image(path))
    parts.append(gemini_types.Part.from_text(text=VISION_USER_PROMPT))

    try:
        response = await gemini_client.aio.models.generate_content(
            model=settings.gemini_vision_model,
            contents=parts,
            config=gemini_types.GenerateContentConfig(
                system_instruction=VISION_SYSTEM_PROMPT,
                temperature=0.3,
                max_output_tokens=1024,
            ),
        )

        raw_text = response.text.strip()
        logger.info(f"Vision raw response: {raw_text[:200]}...")

        data = _extract_json(raw_text)
        profile = BusinessProfileSchema(**data)
        logger.info(f"Business analysis complete: {profile.category}")
        return profile

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse vision response as JSON: {e}")
        logger.error(f"Raw response: {raw_text}")
        return BusinessProfileSchema(
            category="unknown",
            products=["unable to identify"],
            brand_tone="professional",
            target_audience="general audience",
            key_selling_points=["unique products"],
            summary="I had some trouble analyzing your images clearly. Could you send clearer photos?",
        )

    except Exception as e:
        logger.error(f"Vision analysis failed: {e}")
        raise


async def generate_marketing_content(
    category: str,
    products: list[str],
    brand_tone: str,
    target_audience: str,
    key_selling_points: list[str],
    tone_override: str | None = None,
    audience_override: str | None = None,
    extra_instruction: str | None = None,
) -> MarketingContent:
    """Generate marketing captions and WhatsApp messages.
    
    Args:
        category: Business category.
        products: List of products/services.
        brand_tone: Brand voice/tone.
        target_audience: Who the content targets.
        key_selling_points: Key selling points.
        tone_override: Optional tone override from user.
        audience_override: Optional audience override from user.
        extra_instruction: Optional extra instruction.
        
    Returns:
        MarketingContent with captions and WhatsApp messages.
    """
    logger.info(f"Generating marketing content for: {category}")

    user_prompt = build_content_prompt(
        category=category,
        products=products,
        brand_tone=brand_tone,
        target_audience=target_audience,
        key_selling_points=key_selling_points,
        tone_override=tone_override,
        audience_override=audience_override,
        extra_instruction=extra_instruction,
    )

    try:
        response = await client.chat.completions.create(
            model=settings.asi_model,
            messages=[
                {"role": "system", "content": CONTENT_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.8,  # Higher creativity for marketing
            max_tokens=2048,
        )

        raw_text = response.choices[0].message.content.strip()
        logger.info(f"Content raw response: {raw_text[:200]}...")

        # Parse JSON
        json_text = raw_text
        if json_text.startswith("```"):
            lines = json_text.split("\n")
            json_text = "\n".join(lines[1:-1])

        data = json.loads(json_text)
        content = MarketingContent(**data)
        logger.info(f"Generated {len(content.captions)} captions, {len(content.whatsapp_messages)} WA messages")
        return content

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse content response: {e}")
        logger.error(f"Raw: {raw_text}")
        return MarketingContent(
            captions=["Check out our amazing products! 🔥 #business #trending"],
            whatsapp_messages=["Hey! We've got something special for you. Check it out! 🙌"],
        )

    except Exception as e:
        logger.error(f"Content generation failed: {e}")
        raise


async def regenerate_content(
    category: str,
    products: list[str],
    brand_tone: str,
    target_audience: str,
    key_selling_points: list[str],
    instruction: str,
) -> MarketingContent:
    """Regenerate content with a specific user instruction (e.g., 'change tone to luxury').
    
    Args:
        instruction: What the user wants changed.
        
    Returns:
        Fresh MarketingContent.
    """
    logger.info(f"Regenerating content with instruction: {instruction}")

    user_prompt = REGENERATE_PROMPT_TEMPLATE.format(
        category=category,
        products=", ".join(products),
        tone=brand_tone,
        audience=target_audience,
        selling_points=", ".join(key_selling_points),
        instruction=instruction,
    )

    try:
        response = await client.chat.completions.create(
            model=settings.asi_model,
            messages=[
                {"role": "system", "content": CONTENT_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.9,
            max_tokens=2048,
        )

        raw_text = response.choices[0].message.content.strip()
        json_text = raw_text
        if json_text.startswith("```"):
            lines = json_text.split("\n")
            json_text = "\n".join(lines[1:-1])

        data = json.loads(json_text)
        return MarketingContent(**data)

    except json.JSONDecodeError:
        logger.error(f"Failed to parse regenerated content")
        return MarketingContent(
            captions=["Fresh content coming your way! 🔥 Stay tuned! #new"],
            whatsapp_messages=["Hey! Something new is here. Check it out! 🙌"],
        )


PRODUCT_DETECT_PROMPT = """You are a product identification AI. Look at this image and identify:
1. What product/item is shown
2. A short, catchy product name (2-4 words)
3. A brief description (1 sentence)
4. Product category

Respond in JSON ONLY:
{"name": "product name", "description": "brief description", "category": "category"}

Examples:
- A blue dress → {"name": "Blue Maxi Dress", "description": "Elegant flowing maxi dress in royal blue", "category": "Fashion"}
- Sneakers → {"name": "Classic Sneakers", "description": "Comfortable everyday sneakers with premium finish", "category": "Footwear"}
- A cake → {"name": "Custom Layer Cake", "description": "Beautiful multi-layered celebration cake", "category": "Food & Bakery"}

Be specific and descriptive. Use the image details."""


async def analyze_product_image(image_path: str) -> dict:
    """Analyze a single product image using Gemini vision.

    Returns:
        Dict with 'name', 'description', 'category'.
    """
    logger.info(f"Analyzing product image via Gemini: {image_path}")

    image_part = _upload_image(image_path)

    try:
        response = await gemini_client.aio.models.generate_content(
            model=settings.gemini_vision_model,
            contents=[image_part, gemini_types.Part.from_text(text=PRODUCT_DETECT_PROMPT)],
            config=gemini_types.GenerateContentConfig(
                system_instruction="You identify products in images. Respond in JSON only.",
                temperature=0.2,
                max_output_tokens=512,
            ),
        )

        raw_text = response.text.strip()
        logger.info(f"Product detection: {raw_text[:150]}")

        data = _extract_json(raw_text)
        return {
            "name": data.get("name", "Product"),
            "description": data.get("description", ""),
            "category": data.get("category", "General"),
        }

    except Exception as e:
        logger.error(f"Product image analysis failed: {e}")
        return {"name": "Product", "description": "", "category": "General"}


# ─── Business Detection from Image ──────────────────────────────────────────

BUSINESS_DETECT_PROMPT = """You are a business intelligence AI. Look at this image and determine what kind of business this represents.

Analyze the image to identify:
1. What type of business this is (e.g., fashion store, bakery, hair salon, repair shop, art gallery)
2. A suggested business name (catchy, 2-4 words, based on what you see)
3. The business category
4. What products or services are visible
5. The brand personality/tone
6. Who the target customers likely are
7. A business type key from this list (pick the BEST match):
   - retail_fashion, retail_electronics, retail_beauty, retail_general, retail_health
   - food_bakery, food_restaurant, food_drinks, food_catering
   - service_salon, service_cleaning, service_repair, service_consulting, service_tutoring, service_logistics
   - creative_art, creative_crafts, creative_photography, creative_music
   - membership_fitness, membership_club, membership_subscription
   - digital_products, digital_courses
   - automotive_sales, automotive_service, automotive_parts
   - pets_shop, pets_services, tailoring, printing
   - construction, interior_design, childcare, spa_wellness
   - wedding, thrift, laundry, security
   - wholesale, import_export, financial_services
   - travel, accommodation, car_rental, sports_academy
   - agriculture, events, real_estate, freelance_creative, media_publishing, waste_recycling
   - custom (if nothing fits)

Respond in JSON ONLY:
{
    "business_type": "the type key from the list above",
    "business_name_suggestion": "Suggested Business Name",
    "category": "Main category",
    "products_detected": ["item1", "item2"],
    "brand_tone": "e.g., trendy and youthful, professional, warm and homey",
    "target_audience": "e.g., young women, health-conscious adults, business professionals",
    "description": "A brief 1-2 sentence business description",
    "catalog_label": "Products or Services or Menu Items or Artworks etc.",
    "dominant_color": "#hex color that best represents the brand/logo from the image"
}

Be specific and creative with the business name. Use context clues from the image.
Extract the most prominent brand color from the image (logo color, dominant color, or primary color used in branding). Return as hex."""


async def detect_business_from_image(image_path: str) -> dict:
    """Analyze an image to detect what kind of business it represents.

    Uses Gemini vision to extract business type, suggested name, category,
    and other business characteristics from a single image.

    Args:
        image_path: Local file path to the image.

    Returns:
        Dict with business_type, business_name_suggestion, category,
        products_detected, brand_tone, target_audience, description, catalog_label.
    """
    logger.info(f"Detecting business from image via Gemini: {image_path}")

    image_part = _upload_image(image_path)

    try:
        response = await gemini_client.aio.models.generate_content(
            model=settings.gemini_vision_model,
            contents=[image_part, gemini_types.Part.from_text(text=BUSINESS_DETECT_PROMPT)],
            config=gemini_types.GenerateContentConfig(
                system_instruction="You analyze images to identify businesses. Respond in JSON only.",
                temperature=0.3,
                max_output_tokens=1024,
            ),
        )

        raw_text = response.text.strip()
        logger.info(f"Business detection: {raw_text[:200]}")

        data = _extract_json(raw_text)
        return {
            "business_type": data.get("business_type", "custom"),
            "business_name_suggestion": data.get("business_name_suggestion", "My Business"),
            "category": data.get("category", "General"),
            "products_detected": data.get("products_detected", []),
            "brand_tone": data.get("brand_tone", "professional"),
            "target_audience": data.get("target_audience", "general audience"),
            "description": data.get("description", ""),
            "catalog_label": data.get("catalog_label", "Products"),
            "dominant_color": data.get("dominant_color", ""),
        }

    except Exception as e:
        logger.error(f"Business detection from image failed: {e}")
        return {
            "business_type": "custom",
            "business_name_suggestion": "My Business",
            "category": "General",
            "products_detected": [],
            "brand_tone": "professional",
            "target_audience": "general audience",
            "description": "",
            "catalog_label": "Products",
            "dominant_color": "",
        }

