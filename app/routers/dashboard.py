"""
Dashboard Router — OTP-authenticated web dashboard for business owners.

Flow:
1. Owner visits /dashboard/{slug} → sees login page
2. Enters phone number → OTP sent to WhatsApp
3. Enters 6-digit OTP → verified → dashboard shown
4. Session stored in secure cookie (2h TTL)
"""

import hashlib
import logging
import random
import secrets
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.database import (
    async_session,
    Business,
    Order,
    OTPCode,
    Product,
    StoreVisit,
    User,
)

logger = logging.getLogger(__name__)

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

# In-memory session store (move to Redis for production)
_dashboard_sessions: dict[str, dict] = {}
SESSION_COOKIE = "eeva_dashboard_session"
SESSION_TTL = timedelta(hours=2)


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _create_session(business_id: int, slug: str) -> str:
    """Create a dashboard session and return the token."""
    token = secrets.token_hex(32)
    _dashboard_sessions[token] = {
        "business_id": business_id,
        "slug": slug,
        "created_at": datetime.now(timezone.utc),
    }
    return token


def _validate_session(token: str, slug: str) -> dict | None:
    """Validate a dashboard session token."""
    if not token or token not in _dashboard_sessions:
        return None
    session = _dashboard_sessions[token]
    if session["slug"] != slug:
        return None
    age = datetime.now(timezone.utc) - session["created_at"]
    if age > SESSION_TTL:
        del _dashboard_sessions[token]
        return None
    return session


async def _get_business_by_slug(slug: str) -> Business | None:
    async with async_session() as db:
        result = await db.execute(
            select(Business).where(Business.slug == slug).options(selectinload(Business.owner))
        )
        return result.scalar_one_or_none()


# ─── OTP Routes ──────────────────────────────────────────────────────────────

@router.post("/dashboard/{slug}/request-otp")
async def request_otp(request: Request, slug: str):
    """Send OTP to the business owner's WhatsApp."""
    data = await request.json()
    phone = data.get("phone", "").strip()

    if not phone:
        return JSONResponse({"error": "Phone number required"}, status_code=400)

    business = await _get_business_by_slug(slug)
    if not business:
        return JSONResponse({"error": "Store not found"}, status_code=404)

    # Verify phone matches business owner
    async with async_session() as db:
        result = await db.execute(
            select(User).where(User.id == business.owner_id)
        )
        owner = result.scalar_one_or_none()

    if not owner or not phone.endswith(owner.phone_number[-6:]):
        return JSONResponse({"error": "Phone number doesn't match the store owner"}, status_code=403)

    # Generate 6-digit OTP
    code = f"{random.randint(100000, 999999)}"

    async with async_session() as db:
        otp = OTPCode(
            business_id=business.id,
            phone_number=phone,
            code=code,
        )
        db.add(otp)
        await db.commit()

    # Send OTP via WhatsApp
    try:
        from app.services import whatsapp_service
        await whatsapp_service.send_text_message(
            phone_number=owner.phone_number,
            text=f"🔐 Your Eeva Dashboard login code is: *{code}*\n\nThis code expires in 10 minutes. Don't share it with anyone.",
        )
        logger.info(f"OTP sent to {owner.phone_number[-4:]}")
    except Exception as e:
        logger.error(f"Failed to send OTP: {e}")
        return JSONResponse({"error": "Failed to send OTP. Try again."}, status_code=500)

    return JSONResponse({"status": "ok", "message": "OTP sent to your WhatsApp"})


@router.post("/dashboard/{slug}/verify-otp")
async def verify_otp(request: Request, slug: str):
    """Verify OTP and create dashboard session."""
    data = await request.json()
    phone = data.get("phone", "").strip()
    code = data.get("code", "").strip()

    if not phone or not code:
        return JSONResponse({"error": "Phone and code required"}, status_code=400)

    business = await _get_business_by_slug(slug)
    if not business:
        return JSONResponse({"error": "Store not found"}, status_code=404)

    async with async_session() as db:
        result = await db.execute(
            select(OTPCode).where(
                OTPCode.business_id == business.id,
                OTPCode.code == code,
                OTPCode.used == False,
            ).order_by(OTPCode.created_at.desc())
        )
        otp = result.scalar_one_or_none()

    if not otp:
        return JSONResponse({"error": "Invalid code"}, status_code=401)

    if otp.is_expired:
        return JSONResponse({"error": "Code expired. Request a new one."}, status_code=401)

    # Mark OTP as used
    async with async_session() as db:
        result = await db.execute(select(OTPCode).where(OTPCode.id == otp.id))
        otp_obj = result.scalar_one()
        otp_obj.used = True
        await db.commit()

    # Create session
    token = _create_session(business.id, slug)

    response = JSONResponse({"status": "ok", "redirect": f"/dashboard/{slug}"})
    response.set_cookie(
        SESSION_COOKIE, token,
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=True, samesite="lax",
    )
    return response


# ─── Dashboard Pages ────────────────────────────────────────────────────────

@router.get("/dashboard/{slug}", response_class=HTMLResponse)
async def dashboard_page(request: Request, slug: str):
    """Render the dashboard (requires OTP session)."""
    token = request.cookies.get(SESSION_COOKIE)
    session_data = _validate_session(token, slug)

    business = await _get_business_by_slug(slug)
    if not business:
        return HTMLResponse("<h1>Store not found</h1>", status_code=404)

    # If not authenticated, show login page
    if not session_data:
        return templates.TemplateResponse(
            request=request,
            name="dashboard_login.html",
            context={"business": business},
        )

    # Fetch dashboard data — use naive datetimes for SQLite compatibility
    now = datetime.utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_ago = now - timedelta(days=7)
    month_ago = now - timedelta(days=30)

    async with async_session() as db:
        # All paid orders
        result = await db.execute(
            select(Order).where(
                Order.business_id == business.id,
                Order.status.in_(["PAID", "CONFIRMED", "DELIVERED"]),
            ).options(selectinload(Order.product))
        )
        all_orders = result.scalars().all()

        # Recent orders (all statuses)
        result = await db.execute(
            select(Order).where(
                Order.business_id == business.id,
            ).options(selectinload(Order.product))
            .order_by(Order.created_at.desc()).limit(20)
        )
        recent_orders = result.scalars().all()

        # Products
        result = await db.execute(
            select(Product).where(Product.business_id == business.id)
        )
        products = result.scalars().all()

        # Store visits today
        result = await db.execute(
            select(func.count(StoreVisit.id)).where(
                StoreVisit.business_id == business.id,
                StoreVisit.created_at >= today_start,
            )
        )
        visits_today = result.scalar() or 0

        # Unique visitors this week
        result = await db.execute(
            select(func.count(func.distinct(StoreVisit.visitor_hash))).where(
                StoreVisit.business_id == business.id,
                StoreVisit.created_at >= week_ago,
            )
        )
        unique_visitors_week = result.scalar() or 0

    # Calculate stats
    today_orders = [o for o in all_orders if o.created_at and o.created_at >= today_start]
    week_orders = [o for o in all_orders if o.created_at and o.created_at >= week_ago]
    month_orders = [o for o in all_orders if o.created_at and o.created_at >= month_ago]

    revenue_today = sum(o.total_amount for o in today_orders)
    revenue_week = sum(o.total_amount for o in week_orders)
    revenue_month = sum(o.total_amount for o in month_orders)
    revenue_all = sum(o.total_amount for o in all_orders)

    # Best sellers
    product_sales = {}
    for o in all_orders:
        name = o.product.name if o.product else "Unknown"
        if name not in product_sales:
            product_sales[name] = {"quantity": 0, "revenue": 0}
        product_sales[name]["quantity"] += o.quantity
        product_sales[name]["revenue"] += o.total_amount

    best_sellers = sorted(product_sales.items(), key=lambda x: x[1]["revenue"], reverse=True)[:5]

    # Low stock
    low_stock = [p for p in products if p.quantity is not None and 0 < p.quantity <= 5]
    out_of_stock = [p for p in products if p.quantity is not None and p.quantity <= 0]

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "business": business,
            "revenue_today": revenue_today,
            "revenue_week": revenue_week,
            "revenue_month": revenue_month,
            "revenue_all": revenue_all,
            "orders_today": len(today_orders),
            "orders_week": len(week_orders),
            "orders_all": len(all_orders),
            "best_sellers": best_sellers,
            "recent_orders": recent_orders,
            "total_products": len(products),
            "low_stock": low_stock,
            "out_of_stock": out_of_stock,
            "visits_today": visits_today,
            "unique_visitors_week": unique_visitors_week,
        },
    )


# ─── Stats API ──────────────────────────────────────────────────────────────

@router.get("/api/dashboard/{slug}/stats")
async def dashboard_stats_api(request: Request, slug: str):
    """JSON stats API for AJAX dashboard updates."""
    token = request.cookies.get(SESSION_COOKIE)
    session_data = _validate_session(token, slug)

    if not session_data:
        return JSONResponse({"error": "Unauthorized"}, status_code=401)

    # Re-use the stats tool
    from app.agents.tools import get_business_stats

    async with async_session() as db:
        result = await db.execute(
            select(Business).where(Business.slug == slug).options(selectinload(Business.owner))
        )
        business = result.scalar_one_or_none()

    if not business or not business.owner:
        return JSONResponse({"error": "Business not found"}, status_code=404)

    import json
    stats_json = await get_business_stats.ainvoke(
        {"phone_number": business.owner.phone_number, "period": "all"}
    )
    return JSONResponse(json.loads(stats_json))


@router.post("/dashboard/{slug}/logout")
async def dashboard_logout(request: Request, slug: str):
    """Logout from dashboard."""
    token = request.cookies.get(SESSION_COOKIE)
    if token and token in _dashboard_sessions:
        del _dashboard_sessions[token]

    response = RedirectResponse(url=f"/dashboard/{slug}", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response
