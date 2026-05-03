"""
Scheduler Service — background task for sending scheduled WhatsApp broadcasts.

Runs an asyncio loop that checks every 60 seconds for due messages and
sends them to all customers who have ordered from the business.
"""

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select, distinct

from app.models.database import async_session, Business, Order, ScheduledMessage, User
from app.services import whatsapp_service

logger = logging.getLogger(__name__)

# Background task handle
_scheduler_task: asyncio.Task | None = None

CHECK_INTERVAL_SECONDS = 60


async def _get_customer_phones(business_id: int) -> list[str]:
    """Get unique customer phone numbers from paid/delivered orders."""
    async with async_session() as db:
        result = await db.execute(
            select(distinct(Order.customer_phone)).where(
                Order.business_id == business_id,
                Order.customer_phone != None,
                Order.customer_phone != "",
                Order.status.in_(["PAID", "CONFIRMED", "DELIVERED"]),
            )
        )
        phones = [row[0] for row in result.all() if row[0]]
    return phones


async def _send_broadcast(message: ScheduledMessage) -> int:
    """Send a broadcast message to all customers. Returns count of recipients."""
    phones = await _get_customer_phones(message.business_id)

    if not phones:
        logger.info(f"Scheduled message #{message.id}: no customers to send to")
        return 0

    sent_count = 0
    for phone in phones:
        try:
            await whatsapp_service.send_text_message(phone, message.content)
            sent_count += 1
        except Exception as e:
            logger.error(f"Failed to send broadcast to {phone}: {e}")
        # Small delay between sends to avoid rate limiting
        await asyncio.sleep(0.5)

    return sent_count


async def _check_and_send_due_messages():
    """Check for due scheduled messages and send them."""
    now = datetime.now(timezone.utc)

    async with async_session() as db:
        result = await db.execute(
            select(ScheduledMessage).where(
                ScheduledMessage.status == "PENDING",
                ScheduledMessage.scheduled_for <= now,
            )
        )
        due_messages = result.scalars().all()

        for msg in due_messages:
            logger.info(f"Processing scheduled message #{msg.id} for business {msg.business_id}")
            try:
                # Mark as in-progress to prevent double-send
                msg.status = "SENDING"
                await db.commit()

                sent_count = await _send_broadcast(msg)

                msg.status = "SENT"
                msg.sent_at = datetime.now(timezone.utc)
                msg.recipient_count = sent_count
                await db.commit()

                logger.info(f"Scheduled message #{msg.id} sent to {sent_count} customers")

                # Notify the business owner
                try:
                    biz_result = await db.execute(
                        select(Business).where(Business.id == msg.business_id)
                    )
                    business = biz_result.scalar_one_or_none()
                    if business:
                        owner_result = await db.execute(
                            select(User).where(User.id == business.owner_id)
                        )
                        owner = owner_result.scalar_one_or_none()
                        if owner:
                            await whatsapp_service.send_text_message(
                                owner.phone_number,
                                f"📢 *Broadcast sent!*\n\n"
                                f"Your scheduled message was delivered to {sent_count} customer(s).\n\n"
                                f"Preview: {msg.content[:100]}{'...' if len(msg.content) > 100 else ''}"
                            )
                except Exception as e:
                    logger.error(f"Failed to notify owner about broadcast: {e}")

            except Exception as e:
                logger.error(f"Failed to process scheduled message #{msg.id}: {e}")
                msg.status = "FAILED"
                await db.commit()


async def _scheduler_loop():
    """Main scheduler loop — runs forever, checking for due messages."""
    logger.info("📅 Scheduler started — checking for broadcasts every 60s")
    while True:
        try:
            await _check_and_send_due_messages()
        except Exception as e:
            logger.error(f"Scheduler loop error: {e}", exc_info=True)
        await asyncio.sleep(CHECK_INTERVAL_SECONDS)


def start_scheduler():
    """Start the background scheduler task."""
    global _scheduler_task
    if _scheduler_task is not None:
        logger.warning("Scheduler already running")
        return

    loop = asyncio.get_event_loop()
    _scheduler_task = loop.create_task(_scheduler_loop())
    logger.info("📅 Message scheduler registered")


def stop_scheduler():
    """Stop the background scheduler task."""
    global _scheduler_task
    if _scheduler_task is not None:
        _scheduler_task.cancel()
        _scheduler_task = None
        logger.info("📅 Message scheduler stopped")
