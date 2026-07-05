"""
Storefront Router — serves auto-generated e-commerce websites.

Routes:
  /store/{slug}                  — Store home (product listing)
  /store/{slug}/checkout/{id}    — Checkout page
  /store/{slug}/pay/{id}         — Initiate Paystack payment (POST)
  /paystack/callback             — Paystack redirect after payment
  /paystack/webhook              — Paystack webhook for payment events
"""

import hashlib
import hmac
import json
import logging
import uuid

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from app.config import settings
from app.models.database import (
    async_session, Business, Product, ProductVariant, Order,
    Cart, CartItem, StoreVisit, DiscountCode,
)
from app.services import paystack_service
from app.services.storefront_themes import generate_theme, get_theme_css, get_cta_label, get_layout_type
from app.agents.payment import handle_payment_confirmation

logger = logging.getLogger(__name__)

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _to_media_url(path: str | None) -> str:
    """Convert stored image path to a URL path."""
    if not path:
        return ""
    # Stored as: ./storage/images/2348.../file.jpg
    # Need:     /media/2348.../file.jpg
    import re
    cleaned = re.sub(r"^\.?/?storage/images/", "", path)
    return f"/media/{cleaned}"


templates.env.filters["to_media_url"] = _to_media_url


# ─── Store Pages ─────────────────────────────────────────────────────────────

@router.get("/store/{slug}", response_class=HTMLResponse)
async def store_page(request: Request, slug: str):
    """Render the storefront for a business."""
    async with async_session() as session:
        result = await session.execute(
            select(Business).where(Business.slug == slug)
        )
        business = result.scalar_one_or_none()

        if not business:
            return HTMLResponse("<h1>Store not found</h1>", status_code=404)

        # Track store visit
        import hashlib
        client_ip = request.client.host if request.client else "unknown"
        visitor_hash = hashlib.sha256(client_ip.encode()).hexdigest()[:16]
        visit = StoreVisit(
            business_id=business.id,
            visitor_hash=visitor_hash,
            page="store",
            referrer=request.headers.get("referer", "")[:500],
        )
        session.add(visit)
        await session.commit()

        result = await session.execute(
            select(Product)
            .where(
                Product.business_id == business.id,
                (Product.in_stock == True) | (Product.quantity != None)
            )
            .order_by(
                Product.in_stock.desc(),
                Product.created_at.desc(),
            )
        )
        products = result.scalars().all()

    # Generate storefront theme
    theme = generate_theme(
        business_type=business.business_type or "custom",
        variant=business.theme_variant or 0,
        mode_override=business.theme_mode,
        color_override=business.theme_color,
    )
    theme_css = get_theme_css(theme)
    catalog_label = business.catalog_label or "Products"
    cta_label = get_cta_label(business.business_type or "custom")
    layout_type = get_layout_type(business.business_type or "custom")

    return templates.TemplateResponse(
        request=request,
        name="store.html",
        context={
            "business": business,
            "products": products,
            "theme": theme,
            "theme_css": theme_css,
            "catalog_label": catalog_label,
            "cta_label": cta_label,
            "layout_type": layout_type,
        },
    )


# ─── Product Detail ─────────────────────────────────────────────────────────

@router.get("/store/{slug}/product/{product_id}", response_class=HTMLResponse)
async def product_detail_page(request: Request, slug: str, product_id: int):
    """Render a product detail page with image gallery."""
    async with async_session() as session:
        result = await session.execute(
            select(Business).where(Business.slug == slug)
        )
        business = result.scalar_one_or_none()

        if not business:
            return HTMLResponse("<h1>Store not found</h1>", status_code=404)

        result = await session.execute(
            select(Product).where(Product.id == product_id, Product.business_id == business.id)
        )
        product = result.scalar_one_or_none()

        if not product:
            return HTMLResponse("<h1>Product not found</h1>", status_code=404)

        # Track visit
        client_ip = request.client.host if request.client else "unknown"
        visitor_hash = hashlib.sha256(client_ip.encode()).hexdigest()[:16]
        visit = StoreVisit(
            business_id=business.id,
            visitor_hash=visitor_hash,
            page=f"product_{product_id}",
            referrer=request.headers.get("referer", "")[:500],
        )
        session.add(visit)
        await session.commit()

        # Related products (same category, exclude current)
        related = []
        if product.category:
            result = await session.execute(
                select(Product).where(
                    Product.business_id == business.id,
                    Product.category == product.category,
                    Product.id != product.id,
                    Product.in_stock == True,
                ).limit(4)
            )
            related = result.scalars().all()

    # Build image gallery list
    images = product.get_images_list()
    if not images and product.image_path:
        images = [product.image_path]

    # Load variant options and variants
    options = product.get_options_dict()  # e.g. {'Size': ['S','M','L'], 'Color': ['Red','Blue']}
    variants_data = []
    for v in (product.variants or []):
        variants_data.append({
            "id": v.id,
            "combination": v.get_combination(),
            "label": v.label,
            "price": v.price_override if v.price_override is not None else product.price,
            "in_stock": v.in_stock,
            "quantity": v.quantity,
        })

    # Generate storefront theme
    theme = generate_theme(
        business_type=business.business_type or "custom",
        variant=business.theme_variant or 0,
        mode_override=business.theme_mode,
        color_override=business.theme_color,
    )
    theme_css = get_theme_css(theme)

    return templates.TemplateResponse(
        request=request,
        name="product_detail.html",
        context={
            "business": business,
            "product": product,
            "images": images,
            "related": related,
            "options": options,
            "variants": variants_data,
            "variants_json": json.dumps(variants_data) if variants_data else "[]",
            "has_variants": len(variants_data) > 0,
            "theme": theme,
            "theme_css": theme_css,
            "cta_label": get_cta_label(business.business_type or "custom"),
        },
    )


# ─── Store Search API ────────────────────────────────────────────────────────

@router.get("/store/{slug}/search")
async def store_search(slug: str, q: str = ""):
    """Search products in a store. Returns JSON for AJAX usage."""
    from fastapi.responses import JSONResponse

    if not q or len(q.strip()) < 2:
        return JSONResponse({"results": []})

    query = q.strip().lower()

    async with async_session() as session:
        result = await session.execute(
            select(Business).where(Business.slug == slug)
        )
        business = result.scalar_one_or_none()
        if not business:
            return JSONResponse({"results": []})

        result = await session.execute(
            select(Product).where(
                Product.business_id == business.id,
                Product.in_stock == True,
            )
        )
        products = result.scalars().all()

    # Simple fuzzy search
    results = []
    for p in products:
        name_match = query in (p.name or "").lower()
        cat_match = query in (p.category or "").lower()
        desc_match = query in (p.description or "").lower()
        if name_match or cat_match or desc_match:
            results.append({
                "id": p.id,
                "name": p.name,
                "price": p.price,
                "category": p.category,
                "image": _to_media_url(p.image_path),
                "in_stock": p.in_stock,
                "quantity": p.quantity,
            })

    return JSONResponse({"results": results[:20]})


# ─── Discount Code Validation API ────────────────────────────────────────────

@router.post("/store/{slug}/validate-discount")
async def validate_discount_code(slug: str, request: Request):
    """Validate a discount code via AJAX. Returns discount details or error."""
    from fastapi.responses import JSONResponse

    try:
        body = await request.json()
        code = body.get("code", "").upper().strip()
        order_total = float(body.get("order_total", 0))
    except Exception:
        return JSONResponse({"valid": False, "error": "Invalid request"})

    if not code:
        return JSONResponse({"valid": False, "error": "Please enter a discount code"})

    async with async_session() as session:
        result = await session.execute(
            select(Business).where(Business.slug == slug)
        )
        business = result.scalar_one_or_none()
        if not business:
            return JSONResponse({"valid": False, "error": "Store not found"})

        result = await session.execute(
            select(DiscountCode).where(
                DiscountCode.business_id == business.id,
                DiscountCode.code == code,
            )
        )
        dc = result.scalar_one_or_none()

    if not dc:
        return JSONResponse({"valid": False, "error": "Invalid discount code"})

    if not dc.is_usable:
        if dc.is_expired:
            return JSONResponse({"valid": False, "error": "This code has expired"})
        if not dc.is_active:
            return JSONResponse({"valid": False, "error": "This code is no longer active"})
        return JSONResponse({"valid": False, "error": "This code has reached its usage limit"})

    discount_amount = dc.calculate_discount(order_total)

    if discount_amount <= 0 and dc.min_order_amount > 0:
        return JSONResponse({
            "valid": False,
            "error": f"Minimum order of \u20a6{dc.min_order_amount:,.0f} required",
        })

    if dc.discount_type == "PERCENTAGE":
        desc = f"{dc.discount_value:.0f}% off"
    else:
        desc = f"\u20a6{dc.discount_value:,.0f} off"

    return JSONResponse({
        "valid": True,
        "code": dc.code,
        "description": desc,
        "discount_amount": discount_amount,
        "new_total": max(0, order_total - discount_amount),
    })


@router.get("/store/{slug}/checkout/{product_id}", response_class=HTMLResponse)
async def checkout_page(request: Request, slug: str, product_id: int):
    """Render the checkout page for a product."""
    async with async_session() as session:
        result = await session.execute(
            select(Business).where(Business.slug == slug)
        )
        business = result.scalar_one_or_none()

        if not business:
            return HTMLResponse("<h1>Store not found</h1>", status_code=404)

        result = await session.execute(
            select(Product).where(Product.id == product_id, Product.business_id == business.id)
        )
        product = result.scalar_one_or_none()

        if not product:
            return HTMLResponse("<h1>Product not found</h1>", status_code=404)

        # Block checkout for out-of-stock products
        if product.quantity is not None and product.quantity <= 0:
            return HTMLResponse(
                "<h1>😔 Sold Out</h1><p>This product is currently out of stock.</p>"
                f'<p><a href="/store/{slug}">← Back to store</a></p>',
                status_code=409,
            )

    # Load variant if specified
    variant_id = request.query_params.get("variant")
    variant = None
    if variant_id:
        async with async_session() as session:
            result = await session.execute(
                select(ProductVariant).where(
                    ProductVariant.id == int(variant_id),
                    ProductVariant.product_id == product.id,
                )
            )
            variant = result.scalar_one_or_none()

    effective_price = product.price
    if variant and variant.price_override is not None:
        effective_price = variant.price_override

    # Load variant options for display
    import json as json_mod
    options = product.get_options_dict()
    variants_data = []
    for v in (product.variants or []):
        variants_data.append({
            "id": v.id,
            "combination": v.get_combination(),
            "label": v.label,
            "price": v.price_override if v.price_override is not None else product.price,
            "in_stock": v.in_stock,
        })

    # Generate storefront theme
    theme = generate_theme(
        business_type=business.business_type or "custom",
        variant=business.theme_variant or 0,
        mode_override=business.theme_mode,
        color_override=business.theme_color,
    )
    theme_css = get_theme_css(theme)

    return templates.TemplateResponse(
        request=request,
        name="checkout.html",
        context={
            "business": business,
            "product": product,
            "variant": variant,
            "variant_id": variant_id or "",
            "variant_label": variant.label if variant else "",
            "effective_price": effective_price,
            "options": options,
            "variants": variants_data,
            "variants_json": json_mod.dumps(variants_data) if variants_data else "[]",
            "has_variants": len(variants_data) > 0,
            "theme": theme,
            "theme_css": theme_css,
            "cta_label": get_cta_label(business.business_type or "custom"),
        },
    )


# ─── Payment Flow ────────────────────────────────────────────────────────────

@router.post("/store/{slug}/pay/{product_id}")
async def initiate_payment(
    slug: str, product_id: int,
    email: str = Form(...),
    phone: str = Form(""),
    quantity: int = Form(1),
    variant_id: int = Form(0),
    discount_code: str = Form(""),
):
    """Create a Paystack transaction and redirect to payment page."""
    quantity = max(1, quantity)

    async with async_session() as session:
        result = await session.execute(
            select(Business).where(Business.slug == slug)
        )
        business = result.scalar_one_or_none()

        if not business:
            return HTMLResponse("<h1>Store not found</h1>", status_code=404)

        result = await session.execute(
            select(Product).where(Product.id == product_id, Product.business_id == business.id)
        )
        product = result.scalar_one_or_none()

        if not product:
            return HTMLResponse("<h1>Product not found</h1>", status_code=404)

        # Block payment for out-of-stock products
        if product.quantity is not None and product.quantity <= 0:
            return HTMLResponse(
                "<h1>😔 Sold Out</h1><p>This product is no longer available.</p>"
                f'<p><a href="/store/{slug}">← Back to store</a></p>',
                status_code=409,
            )

        # Resolve variant
        variant = None
        variant_info = None
        unit_price = product.price

        if variant_id and variant_id > 0:
            variant_result = await session.execute(
                select(ProductVariant).where(
                    ProductVariant.id == variant_id,
                    ProductVariant.product_id == product.id,
                )
            )
            variant = variant_result.scalar_one_or_none()
            if variant:
                variant_info = variant.label
                if variant.price_override is not None:
                    unit_price = variant.price_override
                # Check variant stock
                if variant.quantity is not None and quantity > variant.quantity:
                    return HTMLResponse(
                        f"<h1>Not enough stock</h1><p>Only {variant.quantity} available for {variant.label}.</p>"
                        f'<p><a href="/store/{slug}">← Back to store</a></p>',
                        status_code=409,
                    )

        # Check stock vs requested quantity
        if product.quantity is not None and quantity > product.quantity:
            return HTMLResponse(
                f"<h1>Not enough stock</h1><p>Only {product.quantity} available.</p>"
                f'<p><a href="/store/{slug}">← Back to store</a></p>',
                status_code=409,
            )

        # Calculate total
        total_amount = unit_price * quantity

        # Apply discount code
        applied_discount = 0.0
        discount_code_str = ""
        if discount_code and discount_code.strip():
            dc_result = await session.execute(
                select(DiscountCode).where(
                    DiscountCode.business_id == business.id,
                    DiscountCode.code == discount_code.upper().strip(),
                )
            )
            dc = dc_result.scalar_one_or_none()
            if dc and dc.is_usable:
                applied_discount = dc.calculate_discount(total_amount)
                if applied_discount > 0:
                    total_amount -= applied_discount
                    discount_code_str = dc.code

        total_amount = max(total_amount, 0)  # Never negative

        # Create order with quantity
        reference = f"ireo_{uuid.uuid4().hex[:12]}"
        order = Order(
            business_id=business.id,
            product_id=product.id,
            variant_id=variant.id if variant else None,
            variant_info=variant_info,
            customer_phone=phone,
            customer_email=email,
            quantity=quantity,
            total_amount=total_amount,
            currency=product.currency,
            status="PENDING",
            payment_reference=reference,
            discount_code=discount_code_str or None,
            discount_amount=applied_discount,
        )
        session.add(order)
        await session.commit()

    # Initialize Paystack
    try:
        txn = await paystack_service.initialize_transaction(
            amount=total_amount,
            email=email,
            reference=reference,
            metadata={
                "product_id": product.id,
                "product_name": product.name,
                "quantity": quantity,
                "order_id": order.id,
                "business_slug": slug,
                "customer_phone": phone,
                "variant_info": variant_info,
                "discount_code": discount_code_str,
                "discount_amount": applied_discount,
            },
            callback_url=f"{settings.base_url}/paystack/callback?reference={reference}&slug={slug}",
        )

        # Redirect to Paystack payment page
        return RedirectResponse(url=txn["authorization_url"], status_code=303)

    except Exception as e:
        logger.error(f"Payment initiation failed: {e}")
        return HTMLResponse("<h1>Payment error. Please try again.</h1>", status_code=500)


# ─── Paystack Callback (redirect after payment) ─────────────────────────────

@router.get("/paystack/callback", response_class=HTMLResponse)
async def paystack_callback(request: Request, reference: str = "", slug: str = ""):
    """Handle Paystack redirect after payment."""
    success = False

    if reference:
        try:
            txn = await paystack_service.verify_transaction(reference)
            if txn["status"] == "success":
                success = True
                # Process payment confirmation
                await handle_payment_confirmation(reference)
        except Exception as e:
            logger.error(f"Paystack callback verification failed: {e}")

    store_url = f"/store/{slug}" if slug else None

    return templates.TemplateResponse(
        request=request,
        name="payment_result.html",
        context={"success": success, "reference": reference, "store_url": store_url},
    )


# ─── Paystack Webhook (server-to-server) ─────────────────────────────────────

@router.post("/paystack/webhook")
async def paystack_webhook(request: Request):
    """Receive Paystack payment events (server-to-server).

    Verifies the x-paystack-signature header using HMAC-SHA512 to ensure
    the request is genuinely from Paystack and not spoofed.
    """
    try:
        body = await request.body()

        # Verify Paystack signature
        signature = request.headers.get("x-paystack-signature", "")
        expected = hmac.new(
            settings.paystack_secret_key.encode("utf-8"),
            body,
            hashlib.sha512,
        ).hexdigest()

        if not hmac.compare_digest(signature, expected):
            logger.warning("Paystack webhook signature mismatch — rejecting")
            return Response(content="Invalid signature", status_code=401)

        import json
        payload = json.loads(body)
        event = payload.get("event", "")
        data = payload.get("data", {})

        logger.info(f"Paystack webhook (verified): {event}")

        if event == "charge.success":
            reference = data.get("reference", "")
            if reference:
                await handle_payment_confirmation(reference)

        return {"status": "ok"}

    except Exception as e:
        logger.error(f"Paystack webhook error: {e}")
        return {"status": "error"}
