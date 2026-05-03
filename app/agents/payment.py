"""
Payment DB Helpers — Paystack payment confirmation logic.

Tool-based payment link generation now lives in agents/tools.py.
This module only handles the webhook callback (server-to-server confirmation).
"""

import logging

from sqlalchemy import select

from app.models.database import async_session, Business, Order, Product, User, DiscountCode
from app.services import paystack_service, whatsapp_service

logger = logging.getLogger(__name__)


async def handle_payment_confirmation(reference: str):
    """Called when Paystack webhook/callback confirms payment.

    Handles both single-product orders and cart-based multi-item orders.
    Cart orders share a payment_reference prefix (e.g. eeva_xxx) while individual
    order rows have suffixed references (e.g. eeva_xxx_<product_id>).
    """
    # Verify with Paystack first
    try:
        txn = await paystack_service.verify_transaction(reference)
    except Exception as e:
        logger.error(f"Payment verification failed: {e}")
        return

    if txn["status"] != "success":
        logger.warning(f"Payment not successful: {reference} → {txn['status']}")
        # Try to mark orders as failed
        async with async_session() as session:
            result = await session.execute(
                select(Order).where(
                    (Order.payment_reference == reference)
                    | (Order.payment_reference.like(f"{reference}_%"))
                )
            )
            for order in result.scalars().all():
                order.status = "FAILED"
            await session.commit()
        return

    # Find matching orders — try exact match first, then prefix match for cart orders
    async with async_session() as session:
        # Exact match (single product orders)
        result = await session.execute(
            select(Order).where(Order.payment_reference == reference)
        )
        orders = result.scalars().all()

        # If no exact match, try prefix match (cart orders: eeva_xxx → eeva_xxx_<pid>)
        if not orders:
            result = await session.execute(
                select(Order).where(Order.payment_reference.like(f"{reference}_%"))
            )
            orders = result.scalars().all()

        # Still no match? Check Paystack metadata for cart_reference
        if not orders:
            metadata = txn.get("metadata", {})
            cart_ref = metadata.get("cart_reference")
            if cart_ref:
                result = await session.execute(
                    select(Order).where(Order.cart_reference == cart_ref)
                )
                orders = result.scalars().all()

        if not orders:
            logger.warning(f"No order found for reference: {reference}")
            return

        # Process all matched orders
        total_amount = 0
        product_names = []
        business_id = None
        customer_phone = None

        for order in orders:
            if order.status in ("PAID", "CONFIRMED", "DELIVERED"):
                continue  # Already processed

            order.status = "PAID"
            order.paystack_reference = txn.get("reference", reference)
            total_amount += order.total_amount
            business_id = order.business_id
            customer_phone = customer_phone or order.customer_phone

            # Get and update product stock
            product_result = await session.execute(
                select(Product).where(Product.id == order.product_id)
            )
            product = product_result.scalar_one_or_none()

            if product:
                qty_label = f"{product.name} x{order.quantity}" if order.quantity > 1 else product.name
                if order.variant_info:
                    qty_label += f" ({order.variant_info})"
                product_names.append(qty_label)
                # Decrement stock by actual quantity ordered
                if product.quantity is not None:
                    product.quantity = max(0, product.quantity - order.quantity)
                    product.in_stock = product.quantity > 0

            # Decrement variant stock if applicable
            if order.variant_id:
                from app.models.database import ProductVariant
                variant_result = await session.execute(
                    select(ProductVariant).where(ProductVariant.id == order.variant_id)
                )
                variant = variant_result.scalar_one_or_none()
                if variant and variant.quantity is not None:
                    variant.quantity = max(0, variant.quantity - order.quantity)
                    variant.in_stock = variant.quantity > 0

            # Track discount code usage
            if order.discount_code:
                dc_result = await session.execute(
                    select(DiscountCode).where(
                        DiscountCode.business_id == order.business_id,
                        DiscountCode.code == order.discount_code,
                    )
                )
                dc = dc_result.scalar_one_or_none()
                if dc:
                    dc.current_uses += 1

        await session.commit()

        if not product_names:
            logger.info(f"Orders already processed for: {reference}")
            return

        # Get business and owner for notifications
        business = None
        owner = None
        if business_id:
            business_result = await session.execute(
                select(Business).where(Business.id == business_id)
            )
            business = business_result.scalar_one_or_none()

            if business:
                owner_result = await session.execute(
                    select(User).where(User.id == business.owner_id)
                )
                owner = owner_result.scalar_one_or_none()

        # Build notification message
        items_text = ", ".join(product_names)
        order_count = len(product_names)

        # Notify customer
        if customer_phone:
            try:
                await whatsapp_service.send_text_message(
                    customer_phone,
                    f"✅ *Payment confirmed!*\n\n"
                    f"🛍️ {items_text}\n"
                    f"💰 ₦{total_amount:,.0f}\n"
                    f"📄 Ref: {reference}\n\n"
                    f"Thank you for your purchase! 🎉"
                )
            except Exception as e:
                logger.error(f"Failed to notify customer: {e}")

        # Notify business owner
        if owner:
            try:
                await whatsapp_service.send_text_message(
                    owner.phone_number,
                    f"💰 *New sale{'s' if order_count > 1 else ''}!*\n\n"
                    f"🛍️ {items_text} ({order_count} item{'s' if order_count > 1 else ''})\n"
                    f"💵 ₦{total_amount:,.0f}\n"
                    f"👤 {customer_phone or 'Web customer'}\n"
                    f"📄 Ref: {reference}"
                )
            except Exception as e:
                logger.error(f"Failed to notify owner: {e}")

        logger.info(f"Payment confirmed: {reference} — {order_count} item(s), ₦{total_amount:,.0f}")

