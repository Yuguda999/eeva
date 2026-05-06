"""
Messaging Tools — scheduled WhatsApp broadcasts.
"""

import json
import logging

from langchain_core.tools import tool
from sqlalchemy import select

from app.models.database import async_session, ScheduledMessage
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


@tool
async def schedule_message(phone_number: str, content: str, scheduled_time: str) -> str:
    """Schedule a WhatsApp broadcast message to all customers for a future time.

    Args:
        phone_number: The business owner's phone number.
        content: The message content to broadcast. Keep it under 1000 characters.
        scheduled_time: When to send, in ISO format like "2026-05-03T10:00:00".
    """
    from datetime import datetime, timezone

    business = await get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    if not content or len(content.strip()) < 5:
        return json.dumps({"success": False, "error": "Message content is too short."})
    if len(content) > 1000:
        return json.dumps({"success": False, "error": "Message is too long. Keep it under 1000 characters."})

    try:
        send_at = datetime.fromisoformat(scheduled_time.replace("Z", "+00:00"))
        if send_at.tzinfo is None:
            send_at = send_at.replace(tzinfo=timezone.utc)
    except (ValueError, AttributeError):
        return json.dumps({"success": False, "error": f"Invalid time format: '{scheduled_time}'. Use ISO format."})

    now = datetime.now(timezone.utc)
    if send_at <= now:
        return json.dumps({"success": False, "error": "Scheduled time must be in the future."})

    async with async_session() as session:
        day_start = send_at.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + __import__("datetime").timedelta(days=1)

        result = await session.execute(
            select(ScheduledMessage).where(
                ScheduledMessage.business_id == business.id,
                ScheduledMessage.status == "PENDING",
                ScheduledMessage.scheduled_for >= day_start,
                ScheduledMessage.scheduled_for < day_end,
            )
        )
        if result.scalars().all():
            return json.dumps({"success": False, "error": "You already have a broadcast scheduled for that day."})

        msg = ScheduledMessage(
            business_id=business.id,
            content=content.strip(),
            scheduled_for=send_at,
        )
        session.add(msg)
        await session.commit()
        await session.refresh(msg)

    return json.dumps({
        "success": True,
        "message_id": msg.id,
        "content_preview": content[:100] + ("..." if len(content) > 100 else ""),
        "scheduled_for": send_at.strftime("%Y-%m-%d %H:%M UTC"),
        "message": f"Broadcast scheduled for {send_at.strftime('%B %d, %Y at %H:%M UTC')}.",
    })


@tool
async def view_scheduled_messages(phone_number: str) -> str:
    """View all scheduled broadcast messages.

    Args:
        phone_number: The business owner's phone number.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    async with async_session() as session:
        result = await session.execute(
            select(ScheduledMessage)
            .where(ScheduledMessage.business_id == business.id)
            .order_by(ScheduledMessage.created_at.desc())
            .limit(20)
        )
        messages = result.scalars().all()

    if not messages:
        return json.dumps({"success": True, "messages": [], "message": "No scheduled messages yet."})

    msgs_data = []
    for m in messages:
        msgs_data.append({
            "id": m.id,
            "content_preview": m.content[:80] + ("..." if len(m.content) > 80 else ""),
            "scheduled_for": m.scheduled_for.strftime("%Y-%m-%d %H:%M UTC") if m.scheduled_for else "",
            "status": m.status,
            "recipients": m.recipient_count,
            "sent_at": m.sent_at.strftime("%Y-%m-%d %H:%M UTC") if m.sent_at else None,
        })

    return json.dumps({"success": True, "messages": msgs_data, "count": len(msgs_data)})


@tool
async def cancel_scheduled_message(phone_number: str, message_id: int) -> str:
    """Cancel a pending scheduled broadcast message.

    Args:
        phone_number: The business owner's phone number.
        message_id: The ID of the scheduled message to cancel.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    async with async_session() as session:
        result = await session.execute(
            select(ScheduledMessage).where(
                ScheduledMessage.id == message_id,
                ScheduledMessage.business_id == business.id,
            )
        )
        msg = result.scalar_one_or_none()

        if not msg:
            return json.dumps({"success": False, "error": f"Scheduled message #{message_id} not found."})
        if msg.status != "PENDING":
            return json.dumps({"success": False, "error": f"Cannot cancel — message status is '{msg.status}'."})

        msg.status = "CANCELLED"
        await session.commit()

    return json.dumps({
        "success": True,
        "message_id": message_id,
        "message": f"Scheduled message #{message_id} has been cancelled.",
    })
