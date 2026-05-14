"""
Shared helpers for tool modules — resolving businesses from phone numbers, etc.
"""

import json
import logging

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.database import async_session, Business, User

logger = logging.getLogger(__name__)


async def get_or_create_business(phone_number: str) -> Business | None:
    """Get the business for a phone number, creating one if needed."""
    # Normalize: strip +, spaces, dashes
    phone_number = phone_number.strip().lstrip("+").replace(" ", "").replace("-", "")

    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.phone_number == phone_number)
        )
        user = result.scalar_one_or_none()
        if not user:
            return None

        result = await session.execute(
            select(Business)
            .where(Business.owner_id == user.id)
            .options(selectinload(Business.products))
        )
        business = result.scalar_one_or_none()

        if not business:
            slug = f"store-{phone_number[-6:]}"
            business = Business(
                owner_id=user.id,
                business_name=f"{user.name or 'My'}'s Store",
                slug=slug,
                category="General",
            )
            session.add(business)
            await session.commit()
            await session.refresh(business, attribute_names=["products"])

        return business


def find_product_by_name(products, product_name: str):
    """Find a product in a list by name (exact then partial match)."""
    # Exact match first
    for p in products:
        if p.name.lower() == product_name.lower():
            return p
    # Partial match fallback
    for p in products:
        if product_name.lower() in p.name.lower():
            return p
    return None
