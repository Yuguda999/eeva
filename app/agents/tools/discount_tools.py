"""
Discount Tools — discount/coupon code management.
"""

import json
import logging

from langchain_core.tools import tool
from sqlalchemy import select

from app.models.database import async_session, DiscountCode
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


@tool
async def create_discount_code(
    phone_number: str,
    code: str,
    discount_type: str,
    discount_value: float,
    min_order_amount: float = 0.0,
    max_uses: int = -1,
    expires_in_days: int = -1,
) -> str:
    """Create a discount/coupon code for the business.

    Args:
        phone_number: The business owner's phone number.
        code: The discount code string (e.g., "SAVE20").
        discount_type: "PERCENTAGE" or "FIXED".
        discount_value: The discount amount.
        min_order_amount: Minimum order total required. Default 0.
        max_uses: Maximum uses. Use -1 for unlimited.
        expires_in_days: Days until expiry. Use -1 for no expiry.
    """
    from datetime import timedelta, datetime, timezone

    business = await get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    discount_type = discount_type.upper()
    if discount_type not in ("PERCENTAGE", "FIXED"):
        return json.dumps({"success": False, "error": "discount_type must be 'PERCENTAGE' or 'FIXED'."})

    if discount_type == "PERCENTAGE" and (discount_value <= 0 or discount_value > 100):
        return json.dumps({"success": False, "error": "Percentage discount must be between 1 and 100."})

    if discount_value <= 0:
        return json.dumps({"success": False, "error": "Discount value must be positive."})

    code = code.upper().strip()

    async with async_session() as session:
        result = await session.execute(
            select(DiscountCode).where(
                DiscountCode.business_id == business.id,
                DiscountCode.code == code,
                DiscountCode.is_active == True,
            )
        )
        if result.scalar_one_or_none():
            return json.dumps({"success": False, "error": f"Code '{code}' already exists."})

        expires_at = None
        if expires_in_days > 0:
            expires_at = datetime.now(timezone.utc) + timedelta(days=expires_in_days)

        dc = DiscountCode(
            business_id=business.id,
            code=code,
            discount_type=discount_type,
            discount_value=discount_value,
            min_order_amount=min_order_amount,
            max_uses=None if max_uses < 0 else max_uses,
            expires_at=expires_at,
        )
        session.add(dc)
        await session.commit()
        await session.refresh(dc)

    desc = f"{discount_value:.0f}% off" if discount_type == "PERCENTAGE" else f"₦{discount_value:,.0f} off"
    if min_order_amount > 0:
        desc += f" (min order ₦{min_order_amount:,.0f})"

    return json.dumps({
        "success": True,
        "code": code,
        "description": desc,
        "max_uses": "unlimited" if max_uses < 0 else max_uses,
        "expires": expires_at.strftime("%Y-%m-%d") if expires_at else "never",
        "message": f"Discount code '{code}' created: {desc}.",
    })


@tool
async def view_discount_codes(phone_number: str) -> str:
    """View all discount codes for the business.

    Args:
        phone_number: The business owner's phone number.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    async with async_session() as session:
        result = await session.execute(
            select(DiscountCode)
            .where(DiscountCode.business_id == business.id)
            .order_by(DiscountCode.created_at.desc())
        )
        codes = result.scalars().all()

    if not codes:
        return json.dumps({"success": True, "codes": [], "message": "No discount codes yet."})

    codes_data = []
    for c in codes:
        desc = f"{c.discount_value:.0f}% off" if c.discount_type == "PERCENTAGE" else f"₦{c.discount_value:,.0f} off"
        codes_data.append({
            "code": c.code,
            "description": desc,
            "type": c.discount_type,
            "value": c.discount_value,
            "min_order": f"₦{c.min_order_amount:,.0f}" if c.min_order_amount > 0 else "none",
            "uses": f"{c.current_uses}/{c.max_uses}" if c.max_uses else f"{c.current_uses}/unlimited",
            "active": c.is_active,
            "usable": c.is_usable,
            "expires": c.expires_at.strftime("%Y-%m-%d") if c.expires_at else "never",
        })

    return json.dumps({"success": True, "codes": codes_data, "count": len(codes_data)})


@tool
async def deactivate_discount_code(phone_number: str, code: str) -> str:
    """Deactivate a discount code so it can no longer be used.

    Args:
        phone_number: The business owner's phone number.
        code: The discount code to deactivate.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    code = code.upper().strip()

    async with async_session() as session:
        result = await session.execute(
            select(DiscountCode).where(
                DiscountCode.business_id == business.id,
                DiscountCode.code == code,
            )
        )
        dc = result.scalar_one_or_none()

        if not dc:
            return json.dumps({"success": False, "error": f"Discount code '{code}' not found."})
        if not dc.is_active:
            return json.dumps({"success": False, "error": f"Code '{code}' is already deactivated."})

        dc.is_active = False
        await session.commit()

    return json.dumps({
        "success": True,
        "code": code,
        "message": f"Discount code '{code}' has been deactivated.",
    })
