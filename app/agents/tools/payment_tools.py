"""
Payment Tools — payment link generation.
"""

import json
import logging
import uuid

from langchain_core.tools import tool
from sqlalchemy import select

from app.config import settings
from app.models.database import async_session, Order, Product
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


@tool
async def generate_payment_link(phone_number: str, product_name: str) -> str:
    """Generate a Paystack payment link for a product.

    Use this when the user wants to create a payment link, or when a customer
    wants to buy something.

    Args:
        phone_number: The user's phone number.
        product_name: The name of the product to generate a payment link for.
    """
    from app.services import paystack_service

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
            available = [f"{p.name} (₦{p.price:,.0f})" for p in products]
            return json.dumps({
                "success": False,
                "error": f"Product '{product_name}' not found.",
                "available_products": available,
            })

        reference = f"eeva_{uuid.uuid4().hex[:12]}"
        order = Order(
            business_id=target.business_id,
            product_id=target.id,
            customer_phone=phone_number,
            total_amount=target.price,
            currency=target.currency,
            status="PENDING",
            payment_reference=reference,
        )
        session.add(order)
        await session.commit()

    try:
        txn = await paystack_service.initialize_transaction(
            amount=target.price,
            email=f"{phone_number}@eeva.store",
            reference=reference,
            metadata={
                "product_id": target.id,
                "product_name": target.name,
                "order_id": order.id,
                "business_id": target.business_id,
                "customer_phone": phone_number,
            },
            callback_url=f"{settings.base_url}/paystack/callback?reference={reference}",
        )
        return json.dumps({
            "success": True,
            "product_name": target.name,
            "price": target.price,
            "payment_url": txn["authorization_url"],
            "reference": reference,
        })
    except Exception as e:
        logger.error(f"Payment link generation failed: {e}")
        return json.dumps({"success": False, "error": str(e)})
