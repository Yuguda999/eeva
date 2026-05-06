"""
Order Tools — order management and business statistics.
"""

import json
import logging

from langchain_core.tools import tool
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.database import async_session, Order, Product
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


@tool
async def view_orders(
    phone_number: str,
    status_filter: str = "all",
    limit: int = 10,
) -> str:
    """View recent orders for the business. Use this when the business owner asks about orders.

    Args:
        phone_number: The business owner's phone number.
        status_filter: Filter by order status. Options: all, pending, paid, confirmed, delivered, cancelled.
        limit: Maximum number of orders to return (default 10, max 50).
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    limit = min(limit, 50)

    async with async_session() as session:
        query = (
            select(Order)
            .where(Order.business_id == business.id)
            .options(selectinload(Order.product))
            .order_by(Order.created_at.desc())
            .limit(limit)
        )
        if status_filter.upper() != "ALL":
            query = query.where(Order.status == status_filter.upper())

        result = await session.execute(query)
        orders = result.scalars().all()

    if not orders:
        return json.dumps({"success": True, "orders": [], "message": "No orders found."})

    orders_data = []
    for o in orders:
        orders_data.append({
            "id": o.id,
            "product": o.product.name if o.product else "Unknown",
            "customer_phone": o.customer_phone or "N/A",
            "customer_email": o.customer_email or "N/A",
            "quantity": o.quantity,
            "total": f"₦{o.total_amount:,.0f}",
            "status": o.status,
            "cart_ref": o.cart_reference,
            "date": o.created_at.strftime("%Y-%m-%d %H:%M") if o.created_at else "",
        })

    return json.dumps({"success": True, "orders": orders_data, "count": len(orders_data)})


@tool
async def update_order_status(
    phone_number: str,
    order_id: int,
    new_status: str,
) -> str:
    """Update the status of an order. Use when owner says to mark an order as delivered, confirmed, or cancelled.

    Args:
        phone_number: The business owner's phone number.
        order_id: The order ID to update.
        new_status: The new status. Options: CONFIRMED, DELIVERED, CANCELLED.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    valid_statuses = ["CONFIRMED", "DELIVERED", "CANCELLED"]
    new_status = new_status.upper()
    if new_status not in valid_statuses:
        return json.dumps({"success": False, "error": f"Invalid status. Use: {', '.join(valid_statuses)}"})

    async with async_session() as session:
        result = await session.execute(
            select(Order)
            .where(Order.id == order_id, Order.business_id == business.id)
            .options(selectinload(Order.product))
        )
        order = result.scalar_one_or_none()

        if not order:
            return json.dumps({"success": False, "error": f"Order #{order_id} not found."})

        old_status = order.status
        order.status = new_status

        # If delivered, decrement stock
        if new_status == "DELIVERED" and order.product and order.product.quantity is not None:
            order.product.quantity = max(0, order.product.quantity - order.quantity)
            order.product.in_stock = order.product.quantity > 0

        await session.commit()

    return json.dumps({
        "success": True,
        "order_id": order_id,
        "product": order.product.name if order.product else "Unknown",
        "old_status": old_status,
        "new_status": new_status,
    })


@tool
async def get_business_stats(
    phone_number: str,
    period: str = "all",
) -> str:
    """Get business performance statistics. Use when the owner asks about sales, revenue, or performance.

    Args:
        phone_number: The business owner's phone number.
        period: Time period. Options: today, week, month, all.
    """
    from datetime import datetime, timezone, timedelta

    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    now = datetime.now(timezone.utc)
    if period == "today":
        since = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "week":
        since = now - timedelta(days=7)
    elif period == "month":
        since = now - timedelta(days=30)
    else:
        since = None

    async with async_session() as session:
        query = select(Order).where(
            Order.business_id == business.id,
            Order.status.in_(["PAID", "CONFIRMED", "DELIVERED"]),
        ).options(selectinload(Order.product))

        if since:
            query = query.where(Order.created_at >= since)

        result = await session.execute(query)
        orders = result.scalars().all()

        total_revenue = sum(o.total_amount for o in orders)
        total_orders = len(orders)

        product_sales = {}
        for o in orders:
            name = o.product.name if o.product else "Unknown"
            if name not in product_sales:
                product_sales[name] = {"quantity": 0, "revenue": 0}
            product_sales[name]["quantity"] += o.quantity
            product_sales[name]["revenue"] += o.total_amount

        best_sellers = sorted(
            product_sales.items(),
            key=lambda x: x[1]["revenue"],
            reverse=True,
        )[:5]

        pending_result = await session.execute(
            select(Order).where(
                Order.business_id == business.id,
                Order.status == "PENDING",
            )
        )
        pending_count = len(pending_result.scalars().all())

        products_result = await session.execute(
            select(Product).where(Product.business_id == business.id, Product.in_stock == True)
        )
        active_products = len(products_result.scalars().all())

        low_stock_result = await session.execute(
            select(Product).where(
                Product.business_id == business.id,
                Product.quantity != None,
                Product.quantity <= 5,
                Product.quantity > 0,
            )
        )
        low_stock = [{"name": p.name, "quantity": p.quantity} for p in low_stock_result.scalars().all()]

    return json.dumps({
        "success": True,
        "period": period,
        "total_revenue": f"₦{total_revenue:,.0f}",
        "total_revenue_raw": total_revenue,
        "total_orders": total_orders,
        "pending_orders": pending_count,
        "active_products": active_products,
        "best_sellers": [{"name": name, **data} for name, data in best_sellers],
        "low_stock_alerts": low_stock,
        "avg_order_value": f"₦{total_revenue / total_orders:,.0f}" if total_orders > 0 else "₦0",
    })
