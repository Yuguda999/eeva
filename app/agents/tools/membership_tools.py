"""
Membership Tools — membership tiers and member management.
"""

import json
import logging
from datetime import datetime, timezone, timedelta

from langchain_core.tools import tool
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.database import async_session, Membership, MembershipTier
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


@tool
async def create_membership_tier(
    phone_number: str,
    name: str,
    price: float,
    billing_period: str = "MONTHLY",
    description: str = "",
    benefits: str = "[]",
    max_members: int = -1,
) -> str:
    """Create a membership tier/plan for the business.

    Args:
        phone_number: The business owner's phone number.
        name: Tier name (e.g., "Basic", "Premium", "VIP").
        price: Price per billing period in Naira.
        billing_period: WEEKLY, MONTHLY, QUARTERLY, YEARLY, ONE_TIME.
        description: What this tier includes.
        benefits: JSON list of benefits.
        max_members: Maximum members. -1 for unlimited.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    billing_period = billing_period.upper()
    valid_periods = ["WEEKLY", "MONTHLY", "QUARTERLY", "YEARLY", "ONE_TIME"]
    if billing_period not in valid_periods:
        return json.dumps({"success": False, "error": f"Invalid period. Use: {', '.join(valid_periods)}"})

    try:
        benefits_list = json.loads(benefits) if isinstance(benefits, str) else benefits
    except (json.JSONDecodeError, TypeError):
        benefits_list = []

    async with async_session() as session:
        tier = MembershipTier(
            business_id=business.id,
            name=name,
            description=description or None,
            price=price,
            billing_period=billing_period,
            max_members=None if max_members < 0 else max_members,
        )
        tier.set_benefits(benefits_list if isinstance(benefits_list, list) else [])
        session.add(tier)
        await session.commit()
        await session.refresh(tier)

    return json.dumps({
        "success": True,
        "tier_id": tier.id,
        "name": name,
        "price": f"₦{price:,.0f}/{billing_period.lower()}",
        "benefits": benefits_list,
        "max_members": "unlimited" if max_members < 0 else max_members,
    })


@tool
async def view_membership_tiers(phone_number: str) -> str:
    """View all membership tiers/plans for the business.

    Args:
        phone_number: The business owner's phone number.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    async with async_session() as session:
        result = await session.execute(
            select(MembershipTier)
            .where(MembershipTier.business_id == business.id)
            .options(selectinload(MembershipTier.memberships))
        )
        tiers = result.scalars().all()

    if not tiers:
        return json.dumps({"success": True, "tiers": [], "message": "No membership tiers yet."})

    data = []
    for t in tiers:
        data.append({
            "id": t.id,
            "name": t.name,
            "price": f"₦{t.price:,.0f}/{t.billing_period.lower()}",
            "description": t.description or "",
            "benefits": t.get_benefits_list(),
            "active_members": t.active_member_count,
            "max_members": "unlimited" if t.max_members is None else t.max_members,
            "is_active": t.is_active,
        })

    return json.dumps({"success": True, "tiers": data, "count": len(data)})


@tool
async def add_member(
    phone_number: str,
    tier_name: str,
    customer_phone: str,
    customer_name: str = "",
    customer_email: str = "",
) -> str:
    """Add a customer as a member to a specific membership tier.

    Args:
        phone_number: The business owner's phone number.
        tier_name: Name of the membership tier.
        customer_phone: Customer's phone number.
        customer_name: Customer's name.
        customer_email: Customer's email.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    async with async_session() as session:
        result = await session.execute(
            select(MembershipTier).where(MembershipTier.business_id == business.id, MembershipTier.is_active == True)
        )
        tiers = result.scalars().all()

        target_tier = None
        for t in tiers:
            if t.name.lower() == tier_name.lower():
                target_tier = t
                break
        if not target_tier:
            for t in tiers:
                if tier_name.lower() in t.name.lower():
                    target_tier = t
                    break

        if not target_tier:
            available = [t.name for t in tiers]
            return json.dumps({"success": False, "error": f"Tier '{tier_name}' not found.", "available_tiers": available})

        if target_tier.max_members is not None and target_tier.active_member_count >= target_tier.max_members:
            return json.dumps({"success": False, "error": f"Tier '{target_tier.name}' is full."})

        now = datetime.now(timezone.utc)
        period_map = {"WEEKLY": 7, "MONTHLY": 30, "QUARTERLY": 90, "YEARLY": 365}
        days = period_map.get(target_tier.billing_period, 0)
        expires = (now + timedelta(days=days)) if days > 0 else None

        member = Membership(
            business_id=business.id,
            tier_id=target_tier.id,
            customer_phone=customer_phone,
            customer_name=customer_name or None,
            customer_email=customer_email or None,
            expires_at=expires,
        )
        session.add(member)
        await session.commit()
        await session.refresh(member)

    return json.dumps({
        "success": True,
        "member_id": member.id,
        "tier": target_tier.name,
        "customer": customer_name or customer_phone,
        "expires": expires.strftime("%Y-%m-%d") if expires else "never",
        "price": f"₦{target_tier.price:,.0f}/{target_tier.billing_period.lower()}",
    })


@tool
async def view_members(
    phone_number: str,
    tier_filter: str = "",
    status_filter: str = "ACTIVE",
) -> str:
    """View members of the business's membership program.

    Args:
        phone_number: The business owner's phone number.
        tier_filter: Optional tier name to filter by.
        status_filter: Status filter: ACTIVE, EXPIRED, CANCELLED, ALL.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    async with async_session() as session:
        query = (
            select(Membership)
            .where(Membership.business_id == business.id)
            .options(selectinload(Membership.tier))
            .order_by(Membership.created_at.desc())
            .limit(50)
        )
        if status_filter.upper() != "ALL":
            query = query.where(Membership.status == status_filter.upper())

        result = await session.execute(query)
        members = result.scalars().all()

    if tier_filter:
        members = [m for m in members if m.tier and tier_filter.lower() in m.tier.name.lower()]

    if not members:
        return json.dumps({"success": True, "members": [], "message": "No members found."})

    data = []
    for m in members:
        data.append({
            "id": m.id,
            "name": m.customer_name or m.customer_phone,
            "phone": m.customer_phone,
            "tier": m.tier_name,
            "status": m.status,
            "started": m.started_at.strftime("%Y-%m-%d") if m.started_at else "",
            "expires": m.expires_at.strftime("%Y-%m-%d") if m.expires_at else "never",
        })

    return json.dumps({"success": True, "members": data, "count": len(data)})
