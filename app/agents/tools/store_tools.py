"""
Store Tools — storefront and dashboard link generation.
"""

import json
import logging

from langchain_core.tools import tool

from app.config import settings
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


@tool
async def get_store_link(phone_number: str) -> str:
    """Get the user's online store URL.

    Args:
        phone_number: The user's phone number.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    store_url = f"{settings.base_url}/store/{business.slug}"
    product_count = len([p for p in (business.products or []) if p.in_stock])

    return json.dumps({
        "store_url": store_url,
        "business_name": business.business_name,
        "product_count": product_count,
    })


@tool
async def get_dashboard_link(phone_number: str) -> str:
    """Get the business analytics dashboard URL.

    Args:
        phone_number: The user's phone number.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    dashboard_url = f"{settings.base_url}/dashboard/{business.slug}"

    return json.dumps({
        "dashboard_url": dashboard_url,
        "business_name": business.business_name,
        "instructions": "Visit the URL, enter your phone number, and you'll receive a 6-digit OTP on WhatsApp to log in.",
    })
