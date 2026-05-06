"""
Stock Tools — inventory management.
"""

import json
import logging

from langchain_core.tools import tool
from sqlalchemy import select

from app.models.database import async_session, Product
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


@tool
async def update_stock(
    phone_number: str,
    product_name: str,
    action: str = "set",
    amount: int = 0,
) -> str:
    """Update the stock quantity of a product.

    Use this for inventory management — restocking, recording sales, or setting stock levels.

    Args:
        phone_number: The user's phone number.
        product_name: The name of the product to update stock for (case-insensitive match).
        action: One of: "set" (set exact quantity), "add" (add to current stock),
                "subtract" (remove from stock), "unlimited" (set to unlimited/untracked).
        amount: The quantity to set/add/subtract. Not used for "unlimited" action.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    async with async_session() as session:
        result = await session.execute(
            select(Product)
            .where(
                Product.business_id == business.id,
                Product.in_stock == True,
            )
        )
        products = result.scalars().all()

        target = None
        for p in products:
            if p.name.lower() == product_name.lower():
                target = p
                break
        if not target:
            for p in products:
                if product_name.lower() in p.name.lower():
                    target = p
                    break

        if not target:
            # Also check out-of-stock products (might be restocking)
            result2 = await session.execute(
                select(Product)
                .where(
                    Product.business_id == business.id,
                    Product.in_stock == False,
                )
            )
            oos_products = result2.scalars().all()
            for p in oos_products:
                if p.name.lower() == product_name.lower():
                    target = p
                    break
            if not target:
                for p in oos_products:
                    if product_name.lower() in p.name.lower():
                        target = p
                        break

        if not target:
            available = [p.name for p in products]
            return json.dumps({
                "success": False,
                "error": f"Product '{product_name}' not found.",
                "available_products": available,
            })

        old_qty = target.quantity
        action = action.lower().strip()

        if action == "unlimited":
            target.quantity = None
            target.in_stock = True
        elif action == "set":
            target.quantity = max(0, amount)
            target.in_stock = target.quantity > 0
        elif action == "add":
            current = target.quantity if target.quantity is not None else 0
            target.quantity = current + max(0, amount)
            target.in_stock = target.quantity > 0
        elif action == "subtract":
            current = target.quantity if target.quantity is not None else 0
            target.quantity = max(0, current - amount)
            target.in_stock = target.quantity > 0
        else:
            return json.dumps({
                "success": False,
                "error": f"Unknown action '{action}'. Use: set, add, subtract, or unlimited.",
            })

        await session.commit()

        new_qty_display = "unlimited" if target.quantity is None else target.quantity
        old_qty_display = "unlimited" if old_qty is None else old_qty

        return json.dumps({
            "success": True,
            "product": target.name,
            "action": action,
            "previous_quantity": old_qty_display,
            "new_quantity": new_qty_display,
            "in_stock": target.in_stock,
        })
