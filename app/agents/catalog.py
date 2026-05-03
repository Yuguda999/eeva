"""
Catalog DB Helpers — database operations for product management.

These are used by the agent tools. Flow logic now lives in the LangGraph agent.
"""

import logging

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.database import async_session, Business, Product, User

logger = logging.getLogger(__name__)


async def get_or_create_business(phone_number: str) -> Business | None:
    """Get the business for this phone number, or create one if the user exists."""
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
