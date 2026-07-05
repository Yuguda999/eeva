"""
Cart Router — session-based shopping cart for storefront visitors.

No login required. Each visitor gets a UUID session cookie.
Cart expires after 24 hours.
"""

import logging
import uuid

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.database import async_session, Business, Cart, CartItem, Product, Order

logger = logging.getLogger(__name__)

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

# Re-use the media URL filter from storefront
def _to_media_url(path: str | None) -> str:
    if not path:
        return ""
    import re
    cleaned = re.sub(r"^\.?/?storage/images/", "", path)
    return f"/media/{cleaned}"

templates.env.filters["to_media_url"] = _to_media_url

CART_COOKIE = "ireo_cart_session"


# ─── Helpers ─────────────────────────────────────────────────────────────────

async def _get_or_create_cart(session_token: str | None, business_id: int) -> tuple[Cart, str]:
    """Get existing cart or create new one. Returns (cart, session_token)."""
    async with async_session() as db:
        if session_token:
            result = await db.execute(
                select(Cart)
                .where(Cart.session_token == session_token, Cart.business_id == business_id)
                .options(selectinload(Cart.items).selectinload(CartItem.product))
            )
            cart = result.scalar_one_or_none()
            if cart and not cart.is_expired:
                return cart, session_token

        # Create new cart
        token = uuid.uuid4().hex
        cart = Cart(session_token=token, business_id=business_id)
        db.add(cart)
        await db.commit()
        await db.refresh(cart, attribute_names=["items"])
        return cart, token


async def _get_cart(session_token: str | None, business_id: int) -> Cart | None:
    """Get existing cart without creating one."""
    if not session_token:
        return None
    async with async_session() as db:
        result = await db.execute(
            select(Cart)
            .where(Cart.session_token == session_token, Cart.business_id == business_id)
            .options(selectinload(Cart.items).selectinload(CartItem.product))
        )
        cart = result.scalar_one_or_none()
        if cart and not cart.is_expired:
            return cart
    return None


async def _get_business_by_slug(slug: str) -> Business | None:
    async with async_session() as db:
        result = await db.execute(select(Business).where(Business.slug == slug))
        return result.scalar_one_or_none()


# ─── Cart API Endpoints ─────────────────────────────────────────────────────

@router.post("/store/{slug}/cart/add")
async def add_to_cart(request: Request, slug: str):
    """Add a product to the cart (AJAX)."""
    business = await _get_business_by_slug(slug)
    if not business:
        return JSONResponse({"error": "Store not found"}, status_code=404)

    data = await request.json()
    product_id = data.get("product_id")
    qty = data.get("quantity", 1)
    variant_id = data.get("variant_id")

    if not product_id:
        return JSONResponse({"error": "product_id required"}, status_code=400)

    # Verify product exists and is in stock
    async with async_session() as db:
        result = await db.execute(
            select(Product).where(Product.id == product_id, Product.business_id == business.id)
        )
        product = result.scalar_one_or_none()
        if not product:
            return JSONResponse({"error": "Product not found"}, status_code=404)
        if product.quantity is not None and product.quantity <= 0:
            return JSONResponse({"error": "Product is out of stock"}, status_code=409)

    session_token = request.cookies.get(CART_COOKIE)
    cart, token = await _get_or_create_cart(session_token, business.id)

    # Add or update item in cart
    async with async_session() as db:
        # Match on product_id AND variant_id
        query = select(CartItem).where(CartItem.cart_id == cart.id, CartItem.product_id == product_id)
        if variant_id:
            query = query.where(CartItem.variant_id == variant_id)
        else:
            query = query.where(CartItem.variant_id == None)
        result = await db.execute(query)
        existing = result.scalar_one_or_none()

        if existing:
            # Check stock before incrementing
            new_qty = existing.quantity + qty
            if product.quantity is not None and new_qty > product.quantity:
                return JSONResponse({"error": f"Only {product.quantity} available"}, status_code=409)
            existing.quantity = new_qty
            db.add(existing)
        else:
            if product.quantity is not None and qty > product.quantity:
                return JSONResponse({"error": f"Only {product.quantity} available"}, status_code=409)
            item = CartItem(cart_id=cart.id, product_id=product_id, variant_id=variant_id, quantity=qty)
            db.add(item)

        await db.commit()

    # Re-fetch cart for count
    updated_cart = await _get_cart(token, business.id)
    count = updated_cart.item_count if updated_cart else 0

    response = JSONResponse({"status": "ok", "cart_count": count, "product_name": product.name})
    response.set_cookie(CART_COOKIE, token, max_age=86400, httponly=True, samesite="lax")
    return response


@router.post("/store/{slug}/cart/update")
async def update_cart_item(request: Request, slug: str):
    """Update quantity of a cart item (AJAX)."""
    business = await _get_business_by_slug(slug)
    if not business:
        return JSONResponse({"error": "Store not found"}, status_code=404)

    data = await request.json()
    item_id = data.get("item_id")
    qty = data.get("quantity", 1)

    session_token = request.cookies.get(CART_COOKIE)
    if not session_token:
        return JSONResponse({"error": "No cart"}, status_code=400)

    async with async_session() as db:
        result = await db.execute(
            select(CartItem)
            .join(Cart)
            .where(CartItem.id == item_id, Cart.session_token == session_token)
            .options(selectinload(CartItem.product))
        )
        item = result.scalar_one_or_none()
        if not item:
            return JSONResponse({"error": "Item not found"}, status_code=404)

        if qty <= 0:
            await db.delete(item)
        else:
            # Check stock
            if item.product.quantity is not None and qty > item.product.quantity:
                return JSONResponse({"error": f"Only {item.product.quantity} available"}, status_code=409)
            item.quantity = qty
            db.add(item)

        await db.commit()

    cart = await _get_cart(session_token, business.id)
    return JSONResponse({
        "status": "ok",
        "cart_count": cart.item_count if cart else 0,
        "cart_total": cart.total if cart else 0,
    })


@router.post("/store/{slug}/cart/remove")
async def remove_from_cart(request: Request, slug: str):
    """Remove an item from the cart (AJAX)."""
    business = await _get_business_by_slug(slug)
    if not business:
        return JSONResponse({"error": "Store not found"}, status_code=404)

    data = await request.json()
    item_id = data.get("item_id")

    session_token = request.cookies.get(CART_COOKIE)
    if not session_token:
        return JSONResponse({"error": "No cart"}, status_code=400)

    async with async_session() as db:
        result = await db.execute(
            select(CartItem)
            .join(Cart)
            .where(CartItem.id == item_id, Cart.session_token == session_token)
        )
        item = result.scalar_one_or_none()
        if item:
            await db.delete(item)
            await db.commit()

    cart = await _get_cart(session_token, business.id)
    return JSONResponse({
        "status": "ok",
        "cart_count": cart.item_count if cart else 0,
        "cart_total": cart.total if cart else 0,
    })


@router.get("/store/{slug}/cart", response_class=HTMLResponse)
async def view_cart(request: Request, slug: str):
    """Render the cart page."""
    business = await _get_business_by_slug(slug)
    if not business:
        return HTMLResponse("<h1>Store not found</h1>", status_code=404)

    session_token = request.cookies.get(CART_COOKIE)
    cart = await _get_cart(session_token, business.id)

    items = []
    if cart:
        items = [item for item in cart.items if item.product]

    return templates.TemplateResponse(
        request=request,
        name="cart.html",
        context={
            "business": business,
            "cart": cart,
            "items": items,
            "cart_total": cart.total if cart else 0,
            "cart_count": cart.item_count if cart else 0,
        },
    )


@router.get("/store/{slug}/cart/count")
async def cart_count(request: Request, slug: str):
    """Get cart item count (AJAX, for badge)."""
    business = await _get_business_by_slug(slug)
    if not business:
        return JSONResponse({"count": 0})

    session_token = request.cookies.get(CART_COOKIE)
    cart = await _get_cart(session_token, business.id)
    return JSONResponse({"count": cart.item_count if cart else 0})


# ─── Cart Checkout ───────────────────────────────────────────────────────────

@router.post("/store/{slug}/cart/checkout")
async def cart_checkout(request: Request, slug: str):
    """Convert cart into orders and redirect to Paystack payment."""
    from fastapi import Form
    from app.config import settings
    from app.services import paystack_service

    business = await _get_business_by_slug(slug)
    if not business:
        return HTMLResponse("<h1>Store not found</h1>", status_code=404)

    session_token = request.cookies.get(CART_COOKIE)
    cart = await _get_cart(session_token, business.id)
    if not cart or not cart.items:
        return RedirectResponse(url=f"/store/{slug}/cart", status_code=303)

    # Parse form data (email + phone from a simple checkout form on cart page)
    form = await request.form()
    email = form.get("email", "")
    phone = form.get("phone", "")

    if not email:
        return HTMLResponse("<h1>Email is required</h1>", status_code=400)

    # Create one order per cart item, all sharing a cart_reference
    cart_ref = f"cart_{uuid.uuid4().hex[:12]}"
    payment_ref = f"ireo_{uuid.uuid4().hex[:12]}"
    total = 0
    product_names = []

    async with async_session() as db:
        for item in cart.items:
            if not item.product:
                continue
            # Skip out-of-stock items
            if item.product.quantity is not None and item.product.quantity <= 0:
                continue

            order = Order(
                business_id=business.id,
                product_id=item.product_id,
                customer_phone=phone,
                customer_email=email,
                quantity=item.quantity,
                total_amount=item.product.price * item.quantity,
                currency=item.product.currency,
                status="PENDING",
                payment_reference=f"{payment_ref}_{item.product_id}",
                cart_reference=cart_ref,
            )
            db.add(order)
            total += item.product.price * item.quantity
            product_names.append(item.product.name)

        await db.commit()

    if total == 0:
        return HTMLResponse("<h1>All items in your cart are out of stock</h1>", status_code=409)

    # Initialize single Paystack transaction for full cart total
    try:
        txn = await paystack_service.initialize_transaction(
            amount=total,
            email=email,
            reference=payment_ref,
            metadata={
                "cart_reference": cart_ref,
                "product_names": ", ".join(product_names),
                "business_slug": slug,
                "customer_phone": phone,
            },
            callback_url=f"{settings.base_url}/paystack/callback?reference={payment_ref}&slug={slug}",
        )

        # Clear the cart after creating orders
        async with async_session() as db:
            result = await db.execute(
                select(Cart).where(Cart.session_token == session_token)
            )
            cart_obj = result.scalar_one_or_none()
            if cart_obj:
                await db.delete(cart_obj)
                await db.commit()

        return RedirectResponse(url=txn["authorization_url"], status_code=303)

    except Exception as e:
        logger.error(f"Cart payment initiation failed: {e}")
        return HTMLResponse("<h1>Payment error. Please try again.</h1>", status_code=500)
