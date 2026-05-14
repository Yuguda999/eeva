"""
Business Tools — onboarding, profile setup, and business detection.
"""

import json
import logging

from langchain_core.tools import tool
from sqlalchemy import select

from app.config import settings
from app.models.database import async_session, Business, User
from app.agents.tools._helpers import get_or_create_business
from app.agents.templates import (
    BUSINESS_TEMPLATES,
    get_template,
    get_template_summary,
    get_catalog_label,
)

logger = logging.getLogger(__name__)


@tool
async def setup_business(
    phone_number: str,
    business_name: str = "",
    business_type: str = "",
    description: str = "",
    category: str = "",
    brand_tone: str = "",
    target_audience: str = "",
    location: str = "",
    catalog_label: str = "",
    logo_image_path: str = "",
    theme_color: str = "",
) -> str:
    """Set up or update a user's business profile. This is the PRIMARY onboarding tool.

    All fields except phone_number are optional — fill in what you know.

    Args:
        phone_number: The user's phone number.
        business_name: Business name.
        business_type: Template key from get_business_templates.
        description: Brief business description.
        category: Primary business category.
        brand_tone: Brand personality.
        target_audience: Who the business serves.
        location: Business location.
        catalog_label: What to call items: "Products", "Services", "Menu Items", etc.
        logo_image_path: Path to logo/brand image if available.
        theme_color: Hex color extracted from the business image/logo.
    """
    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.phone_number == phone_number)
        )
        user = result.scalar_one_or_none()
        if not user:
            return json.dumps({"success": False, "error": "User not found. Ask them to send 'hi' first."})

        result = await session.execute(
            select(Business).where(Business.owner_id == user.id)
        )
        biz = result.scalar_one_or_none()

        if not catalog_label and business_type:
            catalog_label = get_catalog_label(business_type)

        if biz:
            if business_name:
                biz.business_name = business_name
                biz.slug = business_name.lower().replace(" ", "-").replace("'", "")[:50] + f"-{phone_number[-4:]}"
            if business_type:
                biz.business_type = business_type
            if description:
                biz.description = description
            if category:
                biz.category = category
            if brand_tone:
                biz.brand_tone = brand_tone
            if target_audience:
                biz.target_audience = target_audience
            if location:
                biz.location = location
            if catalog_label:
                biz.catalog_label = catalog_label
            if logo_image_path and logo_image_path.startswith("./storage/"):
                biz.logo_path = logo_image_path
            if theme_color and theme_color.startswith("#"):
                biz.theme_color = theme_color
            biz.onboarding_complete = True
        else:
            name = business_name or f"{user.name or 'My'}'s Business"
            slug = name.lower().replace(" ", "-").replace("'", "")[:50] + f"-{phone_number[-4:]}"
            biz = Business(
                owner_id=user.id,
                business_name=name,
                slug=slug,
                business_type=business_type or "custom",
                category=category or "General",
                description=description or "",
                brand_tone=brand_tone or "",
                target_audience=target_audience or "",
                location=location or "",
                catalog_label=catalog_label or "Products",
                logo_path=logo_image_path if logo_image_path.startswith("./storage/") else None,
                theme_color=theme_color if theme_color.startswith("#") else None,
                onboarding_complete=True,
            )
            session.add(biz)

        await session.commit()
        await session.refresh(biz)

    tmpl = get_template(biz.business_type or "custom")
    features = tmpl.get("features", []) if tmpl else []
    suggested_categories = tmpl.get("suggested_categories", [])[:5] if tmpl else []

    store_url = f"{settings.base_url}/store/{biz.slug}"
    return json.dumps({
        "success": True,
        "business_name": biz.business_name,
        "business_type": biz.business_type,
        "category": biz.category,
        "catalog_label": biz.catalog_label,
        "store_url": store_url,
        "features": features,
        "suggested_categories": suggested_categories,
        "next_steps": [
            f"Add your first {(biz.catalog_label or 'items').lower()}",
            "Share your store link with customers",
            "Set up payment to start receiving orders",
        ],
    })


@tool
async def get_business_templates() -> str:
    """Get available business type templates to help classify a user's business."""
    summary = get_template_summary()
    return json.dumps({
        "templates": summary,
        "total_count": len(BUSINESS_TEMPLATES),
        "note": "Pick the best match. Use 'custom' for unique businesses not listed.",
    })


@tool
async def get_onboarding_status(phone_number: str) -> str:
    """Check if a user's business has been properly set up through onboarding.

    Args:
        phone_number: The user's phone number.
    """
    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.phone_number == phone_number)
        )
        user = result.scalar_one_or_none()
        if not user:
            return json.dumps({"status": "no_user", "onboarding_needed": True})

        result = await session.execute(
            select(Business).where(Business.owner_id == user.id)
        )
        biz = result.scalar_one_or_none()
        if not biz:
            return json.dumps({"status": "no_business", "onboarding_needed": True})

        return json.dumps({
            "status": "complete" if biz.onboarding_complete else "incomplete",
            "onboarding_needed": not biz.onboarding_complete,
            "business_name": biz.business_name,
            "business_type": biz.business_type,
            "category": biz.category,
            "catalog_label": biz.catalog_label,
        })


@tool
async def detect_business_from_image_tool(image_path: str) -> str:
    """Analyze an image to detect what kind of business it represents.

    Args:
        image_path: The local file path to the image.
    """
    from app.services import ai_service

    try:
        result = await ai_service.detect_business_from_image(image_path)
        return json.dumps(result)
    except Exception as e:
        logger.error(f"Business detection failed: {e}")
        return json.dumps({"error": str(e), "business_type": "custom"})


@tool
async def update_business(
    phone_number: str,
    new_name: str = "",
    new_description: str = "",
    new_category: str = "",
    new_brand_tone: str = "",
    new_target_audience: str = "",
) -> str:
    """Update the business profile (name, description, category, etc).

    Args:
        phone_number: The business owner's phone number.
        new_name: New business name (leave empty to keep current).
        new_description: New business description.
        new_category: New business category.
        new_brand_tone: New brand tone.
        new_target_audience: New target audience description.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    changes = {}
    async with async_session() as session:
        result = await session.execute(
            select(Business).where(Business.id == business.id)
        )
        biz = result.scalar_one_or_none()
        if not biz:
            return json.dumps({"success": False, "error": "Business not found"})

        if new_name:
            biz.business_name = new_name
            changes["name"] = new_name
        if new_description:
            biz.description = new_description
            changes["description"] = new_description
        if new_category:
            biz.category = new_category
            changes["category"] = new_category
        if new_brand_tone:
            biz.brand_tone = new_brand_tone
            changes["brand_tone"] = new_brand_tone
        if new_target_audience:
            biz.target_audience = new_target_audience
            changes["target_audience"] = new_target_audience

        if not changes:
            return json.dumps({"success": False, "error": "No changes provided."})

        await session.commit()

    return json.dumps({
        "success": True,
        "updated_fields": changes,
        "business_name": biz.business_name,
        "store_url": f"/store/{biz.slug}",
    })
