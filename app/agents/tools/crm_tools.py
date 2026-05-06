"""
CRM Tools — customer relationship management.
"""

import json
import logging

from langchain_core.tools import tool
from sqlalchemy import select

from app.models.database import async_session, Order
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


@tool
async def view_customers(
    phone_number: str,
    sort_by: str = "recent",
) -> str:
    """View customers who have placed orders. Basic CRM functionality.

    Args:
        phone_number: The business owner's phone number.
        sort_by: How to sort. Options: recent (most recent first), top_spenders (highest total spent).
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    async with async_session() as session:
        result = await session.execute(
            select(Order).where(
                Order.business_id == business.id,
                Order.status.in_(["PAID", "CONFIRMED", "DELIVERED"]),
            )
        )
        orders = result.scalars().all()

    customers = {}
    for o in orders:
        key = o.customer_email or o.customer_phone or "Unknown"
        if key not in customers:
            customers[key] = {
                "email": o.customer_email or "N/A",
                "phone": o.customer_phone or "N/A",
                "orders": 0,
                "total_spent": 0,
                "last_order": None,
            }
        customers[key]["orders"] += 1
        customers[key]["total_spent"] += o.total_amount
        if o.created_at:
            if customers[key]["last_order"] is None or o.created_at > customers[key]["last_order"]:
                customers[key]["last_order"] = o.created_at

    customer_list = list(customers.values())
    if sort_by == "top_spenders":
        customer_list.sort(key=lambda c: c["total_spent"], reverse=True)
    else:
        customer_list.sort(key=lambda c: c["last_order"] or "", reverse=True)

    for c in customer_list:
        c["total_spent"] = f"₦{c['total_spent']:,.0f}"
        c["last_order"] = c["last_order"].strftime("%Y-%m-%d") if c["last_order"] else "N/A"

    return json.dumps({
        "success": True,
        "customers": customer_list[:20],
        "total_customers": len(customer_list),
    })
