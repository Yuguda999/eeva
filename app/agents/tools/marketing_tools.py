"""
Marketing Tools — content generation and business image analysis.
"""

import json
import logging

from langchain_core.tools import tool
from sqlalchemy import select

from app.models.database import async_session, Product
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


@tool
async def generate_marketing_content(
    phone_number: str,
    tone: str = "casual and trendy",
    extra_instruction: str = "",
) -> str:
    """Generate social media captions and WhatsApp broadcast messages.

    Use this when the user wants marketing content, social media posts,
    promotional captions, or WhatsApp broadcast messages.

    Args:
        phone_number: The user's phone number.
        tone: The desired tone/style (e.g., "casual and trendy", "luxury premium", "bold and urgent").
        extra_instruction: Any extra instruction from the user about the content.
    """
    from app.services import ai_service

    business = await get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    async with async_session() as session:
        result = await session.execute(
            select(Product)
            .where(Product.business_id == business.id, Product.in_stock == True)
        )
        products = result.scalars().all()

    if not products:
        return json.dumps({"error": "No products in catalog. Add products first."})

    product_names = [p.name for p in products]
    categories = list(set(p.category for p in products if p.category))

    try:
        content = await ai_service.generate_marketing_content(
            category=categories[0] if categories else business.category or "General",
            products=product_names,
            brand_tone=tone,
            target_audience=business.target_audience or "general audience",
            key_selling_points=[p.description for p in products if p.description][:5],
            tone_override=tone,
            extra_instruction=extra_instruction or None,
        )
        return json.dumps({
            "captions": content.captions,
            "whatsapp_messages": content.whatsapp_messages,
        })
    except Exception as e:
        logger.error(f"Marketing content generation failed: {e}")
        return json.dumps({"error": str(e)})


@tool
async def analyze_business_images(image_paths: list[str]) -> str:
    """Analyze multiple business images to understand what the business sells.

    Args:
        image_paths: List of local file paths to business/product images.
    """
    from app.services import ai_service

    try:
        profile = await ai_service.analyze_business(image_paths)
        return json.dumps({
            "category": profile.category,
            "products": profile.products,
            "brand_tone": profile.brand_tone,
            "target_audience": profile.target_audience,
            "key_selling_points": profile.key_selling_points,
            "summary": profile.summary,
        })
    except Exception as e:
        logger.error(f"Business analysis failed: {e}")
        return json.dumps({"error": str(e)})
