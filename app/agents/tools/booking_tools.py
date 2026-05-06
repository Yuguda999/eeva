"""
Booking Tools — appointments and service scheduling.
"""

import json
import logging

from langchain_core.tools import tool
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.database import async_session, Booking, Product, ServiceSlot
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


@tool
async def set_availability(phone_number: str, slots: str) -> str:
    """Set the business's availability schedule for bookings.

    Args:
        phone_number: The business owner's phone number.
        slots: JSON string of availability slots. Format:
            '[{"day": "Monday", "start": "09:00", "end": "17:00", "max_bookings": 3}]'
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    try:
        slot_list = json.loads(slots) if isinstance(slots, str) else slots
    except (json.JSONDecodeError, TypeError):
        return json.dumps({"success": False, "error": "Invalid slots format."})

    day_map = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
               "friday": 4, "saturday": 5, "sunday": 6}

    async with async_session() as session:
        result = await session.execute(
            select(ServiceSlot).where(ServiceSlot.business_id == business.id)
        )
        for old in result.scalars().all():
            await session.delete(old)

        created = []
        for s in slot_list:
            day = day_map.get(s.get("day", "").lower())
            if day is None:
                continue
            slot = ServiceSlot(
                business_id=business.id,
                day_of_week=day,
                start_time=s.get("start", "09:00"),
                end_time=s.get("end", "17:00"),
                max_bookings=s.get("max_bookings", 1),
            )
            session.add(slot)
            created.append(f"{s['day']}: {slot.start_time}-{slot.end_time}")

        await session.commit()

    return json.dumps({"success": True, "slots_created": len(created), "schedule": created})


@tool
async def create_booking(
    phone_number: str,
    customer_phone: str,
    booking_date: str,
    booking_time: str,
    service_name: str = "",
    customer_name: str = "",
    duration_minutes: int = 60,
    notes: str = "",
) -> str:
    """Create a new booking/appointment for a service business.

    Args:
        phone_number: The business owner's phone number.
        customer_phone: Customer's phone number.
        booking_date: Date in YYYY-MM-DD format.
        booking_time: Time in HH:MM format.
        service_name: Name of the service being booked.
        customer_name: Customer's name.
        duration_minutes: Appointment duration in minutes. Default 60.
        notes: Any notes about the booking.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    service_id = None
    service_price = None
    if service_name:
        async with async_session() as session:
            result = await session.execute(
                select(Product).where(Product.business_id == business.id, Product.in_stock == True)
            )
            for p in result.scalars().all():
                if p.name.lower() == service_name.lower() or service_name.lower() in p.name.lower():
                    service_id = p.id
                    service_price = p.price
                    break

    async with async_session() as session:
        booking = Booking(
            business_id=business.id,
            service_id=service_id,
            customer_phone=customer_phone,
            customer_name=customer_name or None,
            booking_date=booking_date,
            booking_time=booking_time,
            duration_minutes=duration_minutes,
            notes=notes or None,
            total_amount=service_price,
        )
        session.add(booking)
        await session.commit()
        await session.refresh(booking)

    return json.dumps({
        "success": True,
        "booking_id": booking.id,
        "date": booking_date,
        "time": booking_time,
        "service": service_name or "General Appointment",
        "duration": f"{duration_minutes} minutes",
        "customer": customer_name or customer_phone,
        "amount": f"₦{service_price:,.0f}" if service_price else "N/A",
    })


@tool
async def view_bookings(
    phone_number: str,
    status_filter: str = "all",
    date_filter: str = "",
) -> str:
    """View bookings/appointments for the business.

    Args:
        phone_number: The business owner's phone number.
        status_filter: Filter by status: all, pending, confirmed, completed, cancelled.
        date_filter: Optional date filter in YYYY-MM-DD format.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    async with async_session() as session:
        query = (
            select(Booking)
            .where(Booking.business_id == business.id)
            .options(selectinload(Booking.service))
            .order_by(Booking.booking_date.desc(), Booking.booking_time.desc())
            .limit(20)
        )
        if status_filter.upper() != "ALL":
            query = query.where(Booking.status == status_filter.upper())
        if date_filter:
            query = query.where(Booking.booking_date == date_filter)

        result = await session.execute(query)
        bookings = result.scalars().all()

    if not bookings:
        return json.dumps({"success": True, "bookings": [], "message": "No bookings found."})

    data = []
    for b in bookings:
        data.append({
            "id": b.id,
            "date": b.booking_date,
            "time": b.booking_time,
            "service": b.service_name,
            "customer": b.customer_name or b.customer_phone,
            "duration": f"{b.duration_minutes}min",
            "status": b.status,
            "amount": f"₦{b.total_amount:,.0f}" if b.total_amount else "N/A",
        })

    return json.dumps({"success": True, "bookings": data, "count": len(data)})


@tool
async def update_booking_status(phone_number: str, booking_id: int, new_status: str) -> str:
    """Update the status of a booking/appointment.

    Args:
        phone_number: The business owner's phone number.
        booking_id: The booking ID to update.
        new_status: New status. Options: CONFIRMED, COMPLETED, CANCELLED, NO_SHOW.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    valid = ["CONFIRMED", "COMPLETED", "CANCELLED", "NO_SHOW"]
    new_status = new_status.upper()
    if new_status not in valid:
        return json.dumps({"success": False, "error": f"Invalid status. Use: {', '.join(valid)}"})

    async with async_session() as session:
        result = await session.execute(
            select(Booking).where(Booking.id == booking_id, Booking.business_id == business.id)
        )
        booking = result.scalar_one_or_none()
        if not booking:
            return json.dumps({"success": False, "error": f"Booking #{booking_id} not found."})

        old = booking.status
        booking.status = new_status
        await session.commit()

    return json.dumps({"success": True, "booking_id": booking_id, "old_status": old, "new_status": new_status})
