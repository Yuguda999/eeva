"""
Agent Tools — business capabilities exposed as LangChain tools.

Each tool is a real async function the LangGraph agent can invoke.
No regex, no keyword matching — the LLM decides when to call each tool.
"""

import json
import logging
import uuid

from langchain_core.tools import tool
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.database import (
    async_session,
    Booking,
    Business,
    DiscountCode,
    Membership,
    MembershipTier,
    Order,
    Product,
    ProductOption,
    ProductVariant,
    ScheduledMessage,
    ServiceSlot,
    User,
)
from app.agents.templates import (
    BUSINESS_TEMPLATES,
    get_template,
    get_template_summary,
    get_catalog_label,
    has_feature,
)

logger = logging.getLogger(__name__)


# ─── Helper: resolve business from phone number ─────────────────────────────

async def _get_or_create_business(phone_number: str) -> Business | None:
    """Get the business for a phone number, creating one if needed."""
    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.phone_number == phone_number)
        )
        user = result.scalar_one_or_none()
        if not user:
            return None

        result = await session.execute(
            select(Business)
            .where(Business.owner_id == user.id)
            .options(selectinload(Business.products))
        )
        business = result.scalar_one_or_none()

        if not business:
            slug = f"store-{phone_number[-6:]}"
            business = Business(
                owner_id=user.id,
                business_name=f"{user.name or 'My'}'s Store",
                slug=slug,
                category="General",
            )
            session.add(business)
            await session.commit()
            await session.refresh(business, attribute_names=["products"])

        return business


# ─── Tool: Analyze product image ────────────────────────────────────────────

@tool
async def analyze_product_image(image_path: str) -> str:
    """Analyze a product image using AI vision to identify what the product is.

    Use this when the user sends a product photo and you need to identify it.
    Returns the detected product name, description, and category.

    Args:
        image_path: The local file path to the product image.
    """
    from app.services import ai_service

    try:
        result = await ai_service.analyze_product_image(image_path)
        return json.dumps(result)
    except Exception as e:
        logger.error(f"Image analysis failed: {e}")
        return json.dumps({"name": "Product", "description": "", "category": "General", "error": str(e)})


# ─── Tool: Add product to catalog ───────────────────────────────────────────

@tool
async def add_product(
    phone_number: str,
    name: str,
    price: float,
    description: str = "",
    category: str = "General",
    image_path: str = "",
    quantity: int = -1,
) -> str:
    """Add a new product to the user's catalog/store.

    Use this when you have ALL the required information: product name AND price.
    Do NOT call this until you have confirmed the price with the user.
    IMPORTANT: If a product with the same name already exists, this will REJECT the request.
    Use `update_product` instead to modify existing products.

    Args:
        phone_number: The user's phone number.
        name: Product name (e.g., "Blue Maxi Dress").
        price: Product price in Naira (e.g., 30000.0). Convert shorthand: 30k = 30000, 5k = 5000.
        description: Brief product description.
        category: Product category (e.g., "Fashion", "Food & Bakery").
        image_path: Local file path to the product image (e.g., './storage/images/2348145243177/abc123.jpg'). Leave empty if no image.
        quantity: Number of items in stock. Use -1 (default) for unlimited/untracked stock. Use a positive number to set specific stock count.
    """
    # Validate image_path — reject placeholder/label strings
    clean_image = ""
    if image_path and image_path.startswith("./storage/"):
        clean_image = image_path

    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found. Ask them to send 'hi' first."

    # Duplicate guard — check if a product with this name already exists
    async with async_session() as session:
        result = await session.execute(
            select(Product)
            .where(
                Product.business_id == business.id,
                Product.in_stock == True,
            )
        )
        existing = result.scalars().all()
        for p in existing:
            if p.name.lower() == name.lower():
                return json.dumps({
                    "success": False,
                    "error": f"Product '{p.name}' already exists (id={p.id}). Use `update_product` to modify it instead of adding a duplicate.",
                    "existing_product": {"id": p.id, "name": p.name, "price": p.price},
                })

        # quantity: -1 means unlimited (stored as None), 0+ is tracked stock
        stock_qty = None if quantity < 0 else quantity

        product = Product(
            business_id=business.id,
            name=name,
            description=description,
            price=price,
            currency="NGN",
            image_path=clean_image or None,
            category=category,
            quantity=stock_qty,
            in_stock=True if stock_qty is None else stock_qty > 0,
        )
        session.add(product)
        await session.commit()
        await session.refresh(product)

    store_url = f"{settings.base_url}/store/{business.slug}"
    return json.dumps({
        "success": True,
        "product_id": product.id,
        "name": name,
        "price": price,
        "quantity": "unlimited" if stock_qty is None else stock_qty,
        "store_url": store_url,
        "business_name": business.business_name,
    })


# ─── Tool: View catalog ─────────────────────────────────────────────────────

@tool
async def view_catalog(phone_number: str) -> str:
    """View all products in the user's catalog/store.

    Use this when the user wants to see their products, check inventory,
    or asks about their catalog.

    Args:
        phone_number: The user's phone number.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    async with async_session() as session:
        result = await session.execute(
            select(Product)
            .where(Product.business_id == business.id, Product.in_stock == True)
            .order_by(Product.created_at.desc())
        )
        products = result.scalars().all()

    if not products:
        return json.dumps({
            "business_name": business.business_name,
            "product_count": 0,
            "products": [],
            "store_url": f"{settings.base_url}/store/{business.slug}",
        })

    product_list = []
    for p in products:
        product_list.append({
            "id": p.id,
            "name": p.name,
            "price": p.price,
            "category": p.category or "General",
            "description": p.description or "",
            "quantity": "unlimited" if p.quantity is None else p.quantity,
            "in_stock": p.in_stock,
        })

    return json.dumps({
        "business_name": business.business_name,
        "product_count": len(product_list),
        "products": product_list,
        "store_url": f"{settings.base_url}/store/{business.slug}",
    })


# ─── Tool: Delete product ───────────────────────────────────────────────────

@tool
async def delete_product(phone_number: str, product_name: str) -> str:
    """Remove one or more products from the user's catalog.

    Soft-deletes by marking products out of stock.
    If there are multiple products with the same name (duplicates), ALL of them are removed.

    Args:
        phone_number: The user's phone number.
        product_name: The name of the product to delete (case-insensitive match).
                      Use "all" to delete ALL products from the catalog.
                      Use comma-separated names to delete multiple, e.g. "Coke, Fanta".
    """
    business = await _get_or_create_business(phone_number)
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

        if not products:
            return json.dumps({"success": False, "error": "No products in catalog."})

        # Delete ALL products
        if product_name.strip().lower() == "all":
            deleted_names = []
            for p in products:
                p.in_stock = False
                deleted_names.append(p.name)
            await session.commit()
            return json.dumps({
                "success": True,
                "deleted": deleted_names,
                "count": len(deleted_names),
            })

        # Check for comma-separated names (multiple delete)
        names_to_delete = [n.strip() for n in product_name.split(",") if n.strip()]

        deleted = []
        not_found = []

        for name in names_to_delete:
            # Find ALL matching products (not just the first) to handle duplicates
            matched = []
            for p in products:
                if p.name.lower() == name.lower() and p.in_stock:
                    matched.append(p)
            # Partial match fallback (only if no exact matches)
            if not matched:
                for p in products:
                    if name.lower() in p.name.lower() and p.in_stock:
                        matched.append(p)

            if matched:
                for target in matched:
                    target.in_stock = False
                    deleted.append(target.name)
            else:
                not_found.append(name)

        await session.commit()

        result = {"success": len(deleted) > 0, "deleted": deleted}
        if len(deleted) > len(names_to_delete):
            result["note"] = "Multiple copies (duplicates) were found and removed."
        if not_found:
            result["not_found"] = not_found
            available = [p.name for p in products if p.in_stock]
            if available:
                result["remaining_products"] = available
        return json.dumps(result)


# ─── Tool: Update product ───────────────────────────────────────────────────

@tool
async def update_product(
    phone_number: str,
    product_name: str,
    new_name: str = "",
    new_price: float = 0,
    new_description: str = "",
    new_image_path: str = "",
    new_category: str = "",
    new_quantity: int = -1,
) -> str:
    """Update an existing product in the user's catalog.

    Use this to update a product's image, name, price, description, category, or stock quantity.
    Only provide the fields you want to change — leave others empty/zero/-1.

    Args:
        phone_number: The user's phone number.
        product_name: The current name of the product to update (case-insensitive match).
        new_name: New product name (leave empty to keep current).
        new_price: New price in Naira (leave 0 to keep current).
        new_description: New description (leave empty to keep current).
        new_image_path: New image file path, e.g. './storage/images/xxx/yyy.jpg' (leave empty to keep current).
        new_category: New category (leave empty to keep current).
        new_quantity: New stock quantity. Use -1 to keep current. Use -2 to set unlimited. Use 0+ to set a specific count.
    """
    business = await _get_or_create_business(phone_number)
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

        # Find best match by name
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
            available = [p.name for p in products]
            return json.dumps({
                "success": False,
                "error": f"Product '{product_name}' not found.",
                "available_products": available,
            })

        # Apply updates
        if new_name:
            target.name = new_name
        if new_price > 0:
            target.price = new_price
        if new_description:
            target.description = new_description
        if new_image_path and new_image_path.startswith("./storage/"):
            target.image_path = new_image_path
        if new_category:
            target.category = new_category
        if new_quantity >= 0:
            target.quantity = new_quantity
            target.in_stock = new_quantity > 0
        elif new_quantity == -2:
            target.quantity = None  # unlimited
            target.in_stock = True

        await session.commit()

        return json.dumps({
            "success": True,
            "updated_product": target.name,
            "price": target.price,
            "quantity": "unlimited" if target.quantity is None else target.quantity,
            "in_stock": target.in_stock,
            "image_updated": bool(new_image_path and new_image_path.startswith("./storage/")),
            "store_url": f"{settings.base_url}/store/{business.slug}",
        })


# ─── Tool: Add product image (gallery) ──────────────────────────────────────

@tool
async def add_product_image(
    phone_number: str,
    product_name: str,
    image_path: str,
) -> str:
    """Add an additional image to a product's gallery.

    Use this when the user sends an image and says something like "add this to
    Coke" or "another photo for my red dress" or "more images for [product]".
    This adds the image to the product's gallery — it does NOT replace the
    main/primary image. The first image (image_path) stays as the hero image.

    Args:
        phone_number: The user's phone number.
        product_name: Name of the product to add the image to (case-insensitive match).
        image_path: File path of the new image, e.g. './storage/images/xxx/yyy.jpg'.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    if not image_path or not image_path.startswith("./storage/"):
        return json.dumps({"success": False, "error": "No valid image path provided."})

    async with async_session() as session:
        result = await session.execute(
            select(Product).where(
                Product.business_id == business.id,
                Product.in_stock == True,
            )
        )
        products = result.scalars().all()

        # Find best match by name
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
            available = [p.name for p in products]
            return json.dumps({
                "success": False,
                "error": f"Product '{product_name}' not found.",
                "available_products": available,
            })

        # Parse existing gallery images
        existing_images = []
        if target.images:
            try:
                existing_images = json.loads(target.images)
            except (json.JSONDecodeError, TypeError):
                existing_images = []

        # Add the new image (avoid duplicates)
        if image_path not in existing_images:
            existing_images.append(image_path)

        target.images = json.dumps(existing_images)
        await session.commit()

        # Total gallery count (primary + extras)
        total = len(target.get_images_list())

        return json.dumps({
            "success": True,
            "product": target.name,
            "gallery_count": total,
            "message": f"Image added to {target.name}'s gallery. It now has {total} image(s).",
            "product_url": f"{settings.base_url}/store/{business.slug}/product/{target.id}",
        })


# ─── Tool: Generate payment link ────────────────────────────────────────────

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

    business = await _get_or_create_business(phone_number)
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

        # Find the product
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

        # Create order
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


# ─── Tool: Get store link ───────────────────────────────────────────────────

@tool
async def get_store_link(phone_number: str) -> str:
    """Get the user's online store URL.

    Use this when the user asks about their store, website, or wants to share
    their storefront link.

    Args:
        phone_number: The user's phone number.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    store_url = f"{settings.base_url}/store/{business.slug}"
    product_count = len([p for p in (business.products or []) if p.in_stock])

    return json.dumps({
        "store_url": store_url,
        "business_name": business.business_name,
        "product_count": product_count,
    })


# ─── Tool: Get dashboard link ──────────────────────────────────────────────

@tool
async def get_dashboard_link(phone_number: str) -> str:
    """Get the business analytics dashboard URL.

    Use this when the user asks about their dashboard, analytics page, wants
    to see their stats on a web page, or asks how to view reports visually.
    The dashboard is OTP-protected — the user will need to enter their phone
    number and verify with a code sent to their WhatsApp.

    Args:
        phone_number: The user's phone number.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    dashboard_url = f"{settings.base_url}/dashboard/{business.slug}"

    return json.dumps({
        "dashboard_url": dashboard_url,
        "business_name": business.business_name,
        "instructions": "Visit the URL, enter your phone number, and you'll receive a 6-digit OTP on WhatsApp to log in.",
    })


# ─── Tool: Generate marketing content ───────────────────────────────────────

@tool
async def generate_marketing_content(
    phone_number: str,
    tone: str = "casual and trendy",
    extra_instruction: str = "",
) -> str:
    """Generate social media captions and WhatsApp broadcast messages.

    Use this when the user wants marketing content, social media posts,
    promotional captions, or WhatsApp broadcast messages.

    Args:
        phone_number: The user's phone number.
        tone: The desired tone/style (e.g., "casual and trendy", "luxury premium", "bold and urgent").
        extra_instruction: Any extra instruction from the user about the content.
    """
    from app.services import ai_service

    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    # Get products for context
    async with async_session() as session:
        result = await session.execute(
            select(Product)
            .where(Product.business_id == business.id, Product.in_stock == True)
        )
        products = result.scalars().all()

    if not products:
        return json.dumps({"error": "No products in catalog. Add products first."})

    product_names = [p.name for p in products]
    categories = list(set(p.category for p in products if p.category))

    try:
        content = await ai_service.generate_marketing_content(
            category=categories[0] if categories else business.category or "General",
            products=product_names,
            brand_tone=tone,
            target_audience=business.target_audience or "general audience",
            key_selling_points=[p.description for p in products if p.description][:5],
            tone_override=tone,
            extra_instruction=extra_instruction or None,
        )
        return json.dumps({
            "captions": content.captions,
            "whatsapp_messages": content.whatsapp_messages,
        })
    except Exception as e:
        logger.error(f"Marketing content generation failed: {e}")
        return json.dumps({"error": str(e)})


# ─── Tool: Analyze business images ──────────────────────────────────────────

@tool
async def analyze_business_images(image_paths: list[str]) -> str:
    """Analyze multiple business images to understand what the business sells.

    Use this when the user sends multiple images and wants a full business analysis,
    or when they want marketing content generated from their product photos.

    Args:
        image_paths: List of local file paths to business/product images.
    """
    from app.services import ai_service

    try:
        profile = await ai_service.analyze_business(image_paths)
        return json.dumps({
            "category": profile.category,
            "products": profile.products,
            "brand_tone": profile.brand_tone,
            "target_audience": profile.target_audience,
            "key_selling_points": profile.key_selling_points,
            "summary": profile.summary,
        })
    except Exception as e:
        logger.error(f"Business analysis failed: {e}")
        return json.dumps({"error": str(e)})


# ─── Tool: Remove duplicates ────────────────────────────────────────────────

@tool
async def remove_duplicates(phone_number: str) -> str:
    """Find and remove duplicate products from the user's catalog.

    Scans the catalog for products with the same name (case-insensitive).
    For each group of duplicates, keeps the BEST version (prefers the one with
    an image and description) and removes the rest.

    Use this when the user reports duplicates or when you notice duplicate
    products after viewing the catalog.

    Args:
        phone_number: The user's phone number.
    """
    business = await _get_or_create_business(phone_number)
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

        if not products:
            return json.dumps({"success": True, "message": "No products in catalog."})

        # Group products by lowercase name
        groups: dict[str, list] = {}
        for p in products:
            key = p.name.lower().strip()
            groups.setdefault(key, []).append(p)

        removed = []
        kept = []

        for name_key, group in groups.items():
            if len(group) <= 1:
                kept.append(group[0].name)
                continue

            # Score each product — higher is better
            def _score(p):
                s = 0
                if p.image_path and p.image_path.startswith("./storage/"):
                    s += 10  # has a real image
                if p.description:
                    s += 3
                if p.category and p.category not in ("General",):
                    s += 2
                return s

            group.sort(key=_score, reverse=True)
            best = group[0]
            kept.append(best.name)

            for dup in group[1:]:
                # Before removing, merge any missing data from duplicates into the best
                if not best.image_path and dup.image_path and dup.image_path.startswith("./storage/"):
                    best.image_path = dup.image_path
                if not best.description and dup.description:
                    best.description = dup.description
                if (not best.category or best.category == "General") and dup.category and dup.category != "General":
                    best.category = dup.category

                dup.in_stock = False
                removed.append(f"{dup.name} (id={dup.id})")

        await session.commit()

    if not removed:
        return json.dumps({"success": True, "message": "No duplicates found. Catalog is clean!", "products": kept})

    return json.dumps({
        "success": True,
        "duplicates_removed": removed,
        "products_kept": kept,
        "message": f"Removed {len(removed)} duplicate(s). Catalog is now clean.",
    })


# ─── Tool: Update stock ──────────────────────────────────────────────────────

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
    business = await _get_or_create_business(phone_number)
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

        # Find best match by name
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


# ─── Tool: View Orders ──────────────────────────────────────────────────────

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
    business = await _get_or_create_business(phone_number)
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


# ─── Tool: Update Order Status ──────────────────────────────────────────────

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
    business = await _get_or_create_business(phone_number)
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


# ─── Tool: Business Statistics ──────────────────────────────────────────────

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

    business = await _get_or_create_business(phone_number)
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
        # Revenue from paid/delivered orders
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

        # Best sellers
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

        # Pending orders count
        pending_result = await session.execute(
            select(Order).where(
                Order.business_id == business.id,
                Order.status == "PENDING",
            )
        )
        pending_count = len(pending_result.scalars().all())

        # Product count
        products_result = await session.execute(
            select(Product).where(Product.business_id == business.id, Product.in_stock == True)
        )
        active_products = len(products_result.scalars().all())

        # Low stock alerts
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


# ─── Tool: Update Business Profile ─────────────────────────────────────────

@tool
async def update_business(
    phone_number: str,
    new_name: str = "",
    new_description: str = "",
    new_category: str = "",
    new_brand_tone: str = "",
    new_target_audience: str = "",
) -> str:
    """Update the business profile (name, description, category, etc).

    Use when the owner wants to change their store name, description, or branding.

    Args:
        phone_number: The business owner's phone number.
        new_name: New business name (leave empty to keep current).
        new_description: New business description.
        new_category: New business category.
        new_brand_tone: New brand tone (e.g., professional, casual, luxury).
        new_target_audience: New target audience description.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    changes = {}
    async with async_session() as session:
        result = await session.execute(
            select(Business).where(Business.id == business.id)
        )
        biz = result.scalar_one_or_none()
        if not biz:
            return json.dumps({"success": False, "error": "Business not found"})

        if new_name:
            biz.business_name = new_name
            changes["name"] = new_name
        if new_description:
            biz.description = new_description
            changes["description"] = new_description
        if new_category:
            biz.category = new_category
            changes["category"] = new_category
        if new_brand_tone:
            biz.brand_tone = new_brand_tone
            changes["brand_tone"] = new_brand_tone
        if new_target_audience:
            biz.target_audience = new_target_audience
            changes["target_audience"] = new_target_audience

        if not changes:
            return json.dumps({"success": False, "error": "No changes provided."})

        await session.commit()

    return json.dumps({
        "success": True,
        "updated_fields": changes,
        "business_name": biz.business_name,
        "store_url": f"/store/{biz.slug}",
    })


# ─── Tool: Search Products ─────────────────────────────────────────────────

@tool
async def search_products(
    phone_number: str,
    query: str,
    category_filter: str = "",
) -> str:
    """Search products in the catalog by name or description.

    Use when the owner asks to find a specific product by keyword.

    Args:
        phone_number: The business owner's phone number.
        query: Search keyword (matches product name or description).
        category_filter: Optional category to filter by.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    async with async_session() as session:
        q = select(Product).where(Product.business_id == business.id)

        if category_filter:
            q = q.where(Product.category.ilike(f"%{category_filter}%"))

        result = await session.execute(q)
        all_products = result.scalars().all()

    search_lower = query.lower()
    matches = []
    for p in all_products:
        name_match = search_lower in (p.name or "").lower()
        desc_match = search_lower in (p.description or "").lower()
        cat_match = search_lower in (p.category or "").lower()
        if name_match or desc_match or cat_match:
            matches.append({
                "id": p.id,
                "name": p.name,
                "price": f"₦{p.price:,.0f}",
                "category": p.category or "Uncategorized",
                "in_stock": p.in_stock,
                "quantity": "unlimited" if p.quantity is None else p.quantity,
            })

    return json.dumps({
        "success": True,
        "query": query,
        "results": matches,
        "count": len(matches),
    })


# ─── Tool: View Customers ──────────────────────────────────────────────────

@tool
async def view_customers(
    phone_number: str,
    sort_by: str = "recent",
) -> str:
    """View customers who have placed orders. Basic CRM functionality.

    Use when the owner asks about their customers, who's buying, or top spenders.

    Args:
        phone_number: The business owner's phone number.
        sort_by: How to sort. Options: recent (most recent first), top_spenders (highest total spent).
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    async with async_session() as session:
        result = await session.execute(
            select(Order).where(
                Order.business_id == business.id,
                Order.status.in_(["PAID", "CONFIRMED", "DELIVERED"]),
            )
        )
        orders = result.scalars().all()

    # Aggregate by customer
    customers = {}
    for o in orders:
        key = o.customer_email or o.customer_phone or "Unknown"
        if key not in customers:
            customers[key] = {
                "email": o.customer_email or "N/A",
                "phone": o.customer_phone or "N/A",
                "orders": 0,
                "total_spent": 0,
                "last_order": None,
            }
        customers[key]["orders"] += 1
        customers[key]["total_spent"] += o.total_amount
        if o.created_at:
            if customers[key]["last_order"] is None or o.created_at > customers[key]["last_order"]:
                customers[key]["last_order"] = o.created_at

    # Sort
    customer_list = list(customers.values())
    if sort_by == "top_spenders":
        customer_list.sort(key=lambda c: c["total_spent"], reverse=True)
    else:
        customer_list.sort(key=lambda c: c["last_order"] or "", reverse=True)

    # Format
    for c in customer_list:
        c["total_spent"] = f"₦{c['total_spent']:,.0f}"
        c["last_order"] = c["last_order"].strftime("%Y-%m-%d") if c["last_order"] else "N/A"

    return json.dumps({
        "success": True,
        "customers": customer_list[:20],
        "total_customers": len(customer_list),
    })


# ─── Tool: Add Product Options (Variant Axes) ──────────────────────────────

@tool
async def add_product_options(
    phone_number: str,
    product_name: str,
    options: str,
    generate_variants: bool = True,
) -> str:
    """Add variant options to a product and auto-generate combinatorial variants.

    Creates option axes (like Size, Color) and generates all possible variant
    combinations. For example, Size=[S,M,L] + Color=[Red,Blue] creates 6 variants.

    Args:
        phone_number: The user's phone number.
        product_name: Name of the product to add options to (case-insensitive match).
        options: JSON string of options dict. Example: '{"Size": ["S", "M", "L"], "Color": ["Red", "Blue"]}'
        generate_variants: If True, auto-generate variant SKUs for all combinations. Default True.
    """
    import itertools

    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    # Parse options JSON
    try:
        opts = json.loads(options) if isinstance(options, str) else options
    except (json.JSONDecodeError, TypeError):
        return json.dumps({"success": False, "error": "Invalid options format. Use JSON like: {\"Size\": [\"S\", \"M\", \"L\"]}"})

    if not isinstance(opts, dict) or not opts:
        return json.dumps({"success": False, "error": "Options must be a non-empty dict like {\"Size\": [\"S\", \"M\", \"L\"]}"})

    async with async_session() as session:
        # Find product
        result = await session.execute(
            select(Product)
            .where(Product.business_id == business.id, Product.in_stock == True)
            .options(selectinload(Product.options), selectinload(Product.variants))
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
            available = [p.name for p in products]
            return json.dumps({"success": False, "error": f"Product '{product_name}' not found.", "available_products": available})

        # Create or update option axes
        for opt_name, opt_values in opts.items():
            if not isinstance(opt_values, list) or not opt_values:
                continue
            # Check if option axis already exists
            existing_opt = None
            for o in target.options:
                if o.option_name.lower() == opt_name.lower():
                    existing_opt = o
                    break
            if existing_opt:
                # Merge new values with existing
                current_vals = existing_opt.get_values()
                merged = list(dict.fromkeys(current_vals + opt_values))  # Preserve order, dedup
                existing_opt.set_values(merged)
            else:
                new_opt = ProductOption(
                    product_id=target.id,
                    option_name=opt_name,
                )
                new_opt.set_values(opt_values)
                session.add(new_opt)

        await session.flush()  # Ensure options have IDs
        await session.refresh(target, attribute_names=["options"])

        # Generate combinatorial variants
        variants_created = 0
        if generate_variants:
            # Build all combinations from ALL option axes (including previously existing ones)
            all_opts = {}
            for o in target.options:
                all_opts[o.option_name] = o.get_values()

            if all_opts:
                keys = list(all_opts.keys())
                value_lists = [all_opts[k] for k in keys]

                # Get existing variant combinations to avoid duplicates
                existing_combos = set()
                for v in target.variants:
                    existing_combos.add(json.dumps(v.get_combination(), sort_keys=True))

                for combo_values in itertools.product(*value_lists):
                    combo = dict(zip(keys, combo_values))
                    combo_key = json.dumps(combo, sort_keys=True)
                    if combo_key not in existing_combos:
                        variant = ProductVariant(product_id=target.id)
                        variant.set_combination(combo)
                        session.add(variant)
                        variants_created += 1

        await session.commit()

    return json.dumps({
        "success": True,
        "product": target.name,
        "options_set": opts,
        "variants_created": variants_created,
        "message": f"Added options to {target.name}. {variants_created} variant(s) generated.",
        "product_url": f"{settings.base_url}/store/{business.slug}/product/{target.id}",
    })


# ─── Tool: View Product Variants ────────────────────────────────────────────

@tool
async def view_product_variants(
    phone_number: str,
    product_name: str,
) -> str:
    """View all variant options and generated variants for a product.

    Shows the option axes (e.g. Size, Color) and all variant combinations
    with their prices and stock levels.

    Args:
        phone_number: The user's phone number.
        product_name: Name of the product (case-insensitive match).
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    async with async_session() as session:
        result = await session.execute(
            select(Product)
            .where(Product.business_id == business.id, Product.in_stock == True)
            .options(selectinload(Product.options), selectinload(Product.variants))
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
            available = [p.name for p in products]
            return json.dumps({"success": False, "error": f"Product '{product_name}' not found.", "available_products": available})

    options = {}
    for opt in target.options:
        options[opt.option_name] = opt.get_values()

    variants_data = []
    for v in target.variants:
        variants_data.append({
            "id": v.id,
            "combination": v.get_combination(),
            "label": v.label,
            "price": v.price_override if v.price_override is not None else target.price,
            "price_override": v.price_override,
            "quantity": "unlimited" if v.quantity is None else v.quantity,
            "in_stock": v.in_stock,
        })

    return json.dumps({
        "success": True,
        "product": target.name,
        "base_price": target.price,
        "options": options,
        "variant_count": len(variants_data),
        "variants": variants_data,
    })


# ─── Tool: Delete Product Option ────────────────────────────────────────────

@tool
async def delete_product_option(
    phone_number: str,
    product_name: str,
    option_name: str,
) -> str:
    """Delete a variant option axis from a product.

    Removes the option (e.g. "Color") and all variant combinations that include it.

    Args:
        phone_number: The user's phone number.
        product_name: Name of the product (case-insensitive match).
        option_name: Name of the option to remove (e.g. "Color", "Size"). Use "all" to remove all options and variants.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    async with async_session() as session:
        result = await session.execute(
            select(Product)
            .where(Product.business_id == business.id, Product.in_stock == True)
            .options(selectinload(Product.options), selectinload(Product.variants))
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
            return json.dumps({"success": False, "error": f"Product '{product_name}' not found."})

        removed_options = []
        removed_variants = 0

        if option_name.lower() == "all":
            # Remove all options and variants
            for opt in target.options:
                removed_options.append(opt.option_name)
                await session.delete(opt)
            for v in target.variants:
                await session.delete(v)
                removed_variants += 1
        else:
            # Remove specific option
            for opt in target.options:
                if opt.option_name.lower() == option_name.lower():
                    removed_options.append(opt.option_name)
                    await session.delete(opt)
                    break

            if not removed_options:
                available = [o.option_name for o in target.options]
                return json.dumps({"success": False, "error": f"Option '{option_name}' not found.", "available_options": available})

            # Remove variants that contain this option
            for v in target.variants:
                combo = v.get_combination()
                if option_name in combo or any(k.lower() == option_name.lower() for k in combo):
                    await session.delete(v)
                    removed_variants += 1

        await session.commit()

    return json.dumps({
        "success": True,
        "product": target.name,
        "removed_options": removed_options,
        "removed_variants": removed_variants,
    })


# ─── Tool: Create Discount Code ─────────────────────────────────────────────

@tool
async def create_discount_code(
    phone_number: str,
    code: str,
    discount_type: str,
    discount_value: float,
    min_order_amount: float = 0.0,
    max_uses: int = -1,
    expires_in_days: int = -1,
) -> str:
    """Create a discount/coupon code for the business.

    Customers can enter this code at checkout to get a discount.

    Args:
        phone_number: The business owner's phone number.
        code: The discount code string (e.g., "SAVE20", "WELCOME10"). Will be stored uppercase.
        discount_type: Type of discount. Either "PERCENTAGE" (e.g., 20 = 20% off) or "FIXED" (e.g., 500 = ₦500 off).
        discount_value: The discount amount. For PERCENTAGE: 1-100. For FIXED: amount in Naira.
        min_order_amount: Minimum order total required to use this code. Default 0 (no minimum).
        max_uses: Maximum number of times this code can be used. Use -1 for unlimited. Default -1.
        expires_in_days: Number of days until the code expires. Use -1 for no expiry. Default -1.
    """
    from datetime import timedelta

    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    # Validate
    discount_type = discount_type.upper()
    if discount_type not in ("PERCENTAGE", "FIXED"):
        return json.dumps({"success": False, "error": "discount_type must be 'PERCENTAGE' or 'FIXED'."})

    if discount_type == "PERCENTAGE" and (discount_value <= 0 or discount_value > 100):
        return json.dumps({"success": False, "error": "Percentage discount must be between 1 and 100."})

    if discount_value <= 0:
        return json.dumps({"success": False, "error": "Discount value must be positive."})

    code = code.upper().strip()

    async with async_session() as session:
        # Check for duplicate code for this business
        result = await session.execute(
            select(DiscountCode).where(
                DiscountCode.business_id == business.id,
                DiscountCode.code == code,
                DiscountCode.is_active == True,
            )
        )
        if result.scalar_one_or_none():
            return json.dumps({"success": False, "error": f"Code '{code}' already exists. Deactivate it first or use a different code."})

        expires_at = None
        if expires_in_days > 0:
            from datetime import datetime, timezone
            expires_at = datetime.now(timezone.utc) + timedelta(days=expires_in_days)

        dc = DiscountCode(
            business_id=business.id,
            code=code,
            discount_type=discount_type,
            discount_value=discount_value,
            min_order_amount=min_order_amount,
            max_uses=None if max_uses < 0 else max_uses,
            expires_at=expires_at,
        )
        session.add(dc)
        await session.commit()
        await session.refresh(dc)

    # Build description
    if discount_type == "PERCENTAGE":
        desc = f"{discount_value:.0f}% off"
    else:
        desc = f"₦{discount_value:,.0f} off"

    if min_order_amount > 0:
        desc += f" (min order ₦{min_order_amount:,.0f})"

    return json.dumps({
        "success": True,
        "code": code,
        "description": desc,
        "max_uses": "unlimited" if max_uses < 0 else max_uses,
        "expires": expires_at.strftime("%Y-%m-%d") if expires_at else "never",
        "message": f"Discount code '{code}' created: {desc}. Customers can enter it at checkout.",
    })


# ─── Tool: View Discount Codes ──────────────────────────────────────────────

@tool
async def view_discount_codes(phone_number: str) -> str:
    """View all discount codes for the business.

    Shows active and inactive codes with their usage stats.

    Args:
        phone_number: The business owner's phone number.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    async with async_session() as session:
        result = await session.execute(
            select(DiscountCode)
            .where(DiscountCode.business_id == business.id)
            .order_by(DiscountCode.created_at.desc())
        )
        codes = result.scalars().all()

    if not codes:
        return json.dumps({"success": True, "codes": [], "message": "No discount codes yet."})

    codes_data = []
    for c in codes:
        if c.discount_type == "PERCENTAGE":
            desc = f"{c.discount_value:.0f}% off"
        else:
            desc = f"₦{c.discount_value:,.0f} off"

        codes_data.append({
            "code": c.code,
            "description": desc,
            "type": c.discount_type,
            "value": c.discount_value,
            "min_order": f"₦{c.min_order_amount:,.0f}" if c.min_order_amount > 0 else "none",
            "uses": f"{c.current_uses}/{c.max_uses}" if c.max_uses else f"{c.current_uses}/unlimited",
            "active": c.is_active,
            "usable": c.is_usable,
            "expires": c.expires_at.strftime("%Y-%m-%d") if c.expires_at else "never",
        })

    return json.dumps({"success": True, "codes": codes_data, "count": len(codes_data)})


# ─── Tool: Deactivate Discount Code ─────────────────────────────────────────

@tool
async def deactivate_discount_code(
    phone_number: str,
    code: str,
) -> str:
    """Deactivate a discount code so it can no longer be used.

    Args:
        phone_number: The business owner's phone number.
        code: The discount code to deactivate (case-insensitive).
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    code = code.upper().strip()

    async with async_session() as session:
        result = await session.execute(
            select(DiscountCode).where(
                DiscountCode.business_id == business.id,
                DiscountCode.code == code,
            )
        )
        dc = result.scalar_one_or_none()

        if not dc:
            return json.dumps({"success": False, "error": f"Discount code '{code}' not found."})

        if not dc.is_active:
            return json.dumps({"success": False, "error": f"Code '{code}' is already deactivated."})

        dc.is_active = False
        await session.commit()

    return json.dumps({
        "success": True,
        "code": code,
        "message": f"Discount code '{code}' has been deactivated. It can no longer be used at checkout.",
    })


# ─── Tool: Schedule Message ─────────────────────────────────────────────────

@tool
async def schedule_message(
    phone_number: str,
    content: str,
    scheduled_time: str,
) -> str:
    """Schedule a WhatsApp broadcast message to all customers for a future time.

    The message will be sent to all customers who have placed orders with the business.
    Limited to 1 broadcast per day per business.

    Args:
        phone_number: The business owner's phone number.
        content: The message content to broadcast. Keep it under 1000 characters.
        scheduled_time: When to send the message, in ISO format like "2026-05-03T10:00:00" or natural language description.
                        The agent should convert natural language to ISO format.
                        Examples: "2026-05-03T10:00:00", "2026-05-03T14:30:00"
    """
    from datetime import datetime, timezone

    business = await _get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    if not content or len(content.strip()) < 5:
        return json.dumps({"success": False, "error": "Message content is too short."})

    if len(content) > 1000:
        return json.dumps({"success": False, "error": "Message is too long. Keep it under 1000 characters."})

    # Parse scheduled time
    try:
        # Try ISO format
        send_at = datetime.fromisoformat(scheduled_time.replace("Z", "+00:00"))
        # Make timezone-aware if naive
        if send_at.tzinfo is None:
            send_at = send_at.replace(tzinfo=timezone.utc)
    except (ValueError, AttributeError):
        return json.dumps({"success": False, "error": f"Invalid time format: '{scheduled_time}'. Use ISO format like '2026-05-03T10:00:00'."})

    now = datetime.now(timezone.utc)
    if send_at <= now:
        return json.dumps({"success": False, "error": "Scheduled time must be in the future."})

    # Rate limit: max 1 per day per business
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
        existing = result.scalars().all()
        if existing:
            return json.dumps({
                "success": False,
                "error": "You already have a broadcast scheduled for that day. Limit is 1 per day. Cancel the existing one first or pick a different day.",
            })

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
        "message": f"Broadcast scheduled for {send_at.strftime('%B %d, %Y at %H:%M UTC')}. It will be sent to all your customers.",
    })


# ─── Tool: View Scheduled Messages ──────────────────────────────────────────

@tool
async def view_scheduled_messages(phone_number: str) -> str:
    """View all scheduled broadcast messages (pending, sent, and cancelled).

    Args:
        phone_number: The business owner's phone number.
    """
    business = await _get_or_create_business(phone_number)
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


# ─── Tool: Cancel Scheduled Message ─────────────────────────────────────────

@tool
async def cancel_scheduled_message(
    phone_number: str,
    message_id: int,
) -> str:
    """Cancel a pending scheduled broadcast message.

    Only PENDING messages can be cancelled. Already-sent messages cannot be unsent.

    Args:
        phone_number: The business owner's phone number.
        message_id: The ID of the scheduled message to cancel.
    """
    business = await _get_or_create_business(phone_number)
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


# ─── Tool: Setup Business (Onboarding) ──────────────────────────────────────

@tool
async def setup_business(
    phone_number: str,
    business_name: str = "",
    business_type: str = "",
    description: str = "",
    category: str = "",
    brand_tone: str = "",
    target_audience: str = "",
    location: str = "",
    catalog_label: str = "",
    logo_image_path: str = "",
    theme_color: str = "",
) -> str:
    """Set up or update a user's business profile. This is the PRIMARY onboarding tool.

    Call this when:
    - A first-time user describes their business (text, image analysis, or voice)
    - You've detected what kind of business they run and want to create their profile
    - The user wants to change their business type or profile

    All fields except phone_number are optional — fill in what you know.
    The agent should intelligently fill gaps from context (image analysis, conversation).

    Args:
        phone_number: The user's phone number.
        business_name: Business name (e.g., "Amara's Kitchen", "TechFix Lagos").
        business_type: Template key from get_business_templates (e.g., "food_bakery", "service_salon", "retail_fashion"). Use "custom" if unsure.
        description: Brief business description.
        category: Primary business category.
        brand_tone: Brand personality (e.g., "warm and friendly", "professional", "trendy").
        target_audience: Who the business serves (e.g., "young professionals in Lagos").
        location: Business location (e.g., "Lekki, Lagos").
        catalog_label: What to call items: "Products", "Services", "Menu Items", "Artworks", etc.
        logo_image_path: Path to logo/brand image if available.
        theme_color: Hex color extracted from the business image/logo (e.g., '#e84393').
    """
    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.phone_number == phone_number)
        )
        user = result.scalar_one_or_none()
        if not user:
            return json.dumps({"success": False, "error": "User not found. Ask them to send 'hi' first."})

        result = await session.execute(
            select(Business).where(Business.owner_id == user.id)
        )
        biz = result.scalar_one_or_none()

        # Determine catalog label from template if not provided
        if not catalog_label and business_type:
            catalog_label = get_catalog_label(business_type)

        if biz:
            # Update existing business
            if business_name:
                biz.business_name = business_name
                biz.slug = business_name.lower().replace(" ", "-").replace("'", "")[:50] + f"-{phone_number[-4:]}"
            if business_type:
                biz.business_type = business_type
            if description:
                biz.description = description
            if category:
                biz.category = category
            if brand_tone:
                biz.brand_tone = brand_tone
            if target_audience:
                biz.target_audience = target_audience
            if location:
                biz.location = location
            if catalog_label:
                biz.catalog_label = catalog_label
            if logo_image_path and logo_image_path.startswith("./storage/"):
                biz.logo_path = logo_image_path
            if theme_color and theme_color.startswith("#"):
                biz.theme_color = theme_color
            biz.onboarding_complete = True
        else:
            # Create new business
            name = business_name or f"{user.name or 'My'}'s Business"
            slug = name.lower().replace(" ", "-").replace("'", "")[:50] + f"-{phone_number[-4:]}"
            biz = Business(
                owner_id=user.id,
                business_name=name,
                slug=slug,
                business_type=business_type or "custom",
                category=category or "General",
                description=description or "",
                brand_tone=brand_tone or "",
                target_audience=target_audience or "",
                location=location or "",
                catalog_label=catalog_label or "Products",
                logo_path=logo_image_path if logo_image_path.startswith("./storage/") else None,
                theme_color=theme_color if theme_color.startswith("#") else None,
                onboarding_complete=True,
            )
            session.add(biz)

        await session.commit()
        await session.refresh(biz)

    # Get template info for response
    tmpl = get_template(biz.business_type or "custom")
    features = tmpl.get("features", []) if tmpl else []
    suggested_categories = tmpl.get("suggested_categories", [])[:5] if tmpl else []

    store_url = f"{settings.base_url}/store/{biz.slug}"
    return json.dumps({
        "success": True,
        "business_name": biz.business_name,
        "business_type": biz.business_type,
        "category": biz.category,
        "catalog_label": biz.catalog_label,
        "store_url": store_url,
        "features": features,
        "suggested_categories": suggested_categories,
        "next_steps": [
            f"Add your first {(biz.catalog_label or 'items').lower()}",
            "Share your store link with customers",
            "Set up payment to start receiving orders",
        ],
    })


@tool
async def get_business_templates() -> str:
    """Get available business type templates to help classify a user's business.

    Use this when you need to suggest business types to the user, or when you're
    trying to determine the best template match for their business description.

    Returns a list of all supported business types with descriptions.
    """
    summary = get_template_summary()
    return json.dumps({
        "templates": summary,
        "total_count": len(BUSINESS_TEMPLATES),
        "note": "Pick the best match. Use 'custom' for unique businesses not listed.",
    })


@tool
async def get_onboarding_status(phone_number: str) -> str:
    """Check if a user's business has been properly set up through onboarding.

    Use this at the start of a conversation to determine if the user needs
    onboarding or is already set up.

    Args:
        phone_number: The user's phone number.
    """
    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.phone_number == phone_number)
        )
        user = result.scalar_one_or_none()
        if not user:
            return json.dumps({"status": "no_user", "onboarding_needed": True})

        result = await session.execute(
            select(Business).where(Business.owner_id == user.id)
        )
        biz = result.scalar_one_or_none()
        if not biz:
            return json.dumps({"status": "no_business", "onboarding_needed": True})

        return json.dumps({
            "status": "complete" if biz.onboarding_complete else "incomplete",
            "onboarding_needed": not biz.onboarding_complete,
            "business_name": biz.business_name,
            "business_type": biz.business_type,
            "category": biz.category,
            "catalog_label": biz.catalog_label,
        })


# ─── Tool: Detect Business from Image ───────────────────────────────────────

@tool
async def detect_business_from_image_tool(image_path: str) -> str:
    """Analyze an image to detect what kind of business it represents.

    Use this during onboarding when a first-time user sends an image.
    Returns the detected business type, suggested name, category, and products.
    After getting results, call setup_business to create the business profile.

    Args:
        image_path: The local file path to the image.
    """
    from app.services import ai_service

    try:
        result = await ai_service.detect_business_from_image(image_path)
        return json.dumps(result)
    except Exception as e:
        logger.error(f"Business detection failed: {e}")
        return json.dumps({"error": str(e), "business_type": "custom"})


# ─── Tool: Set Availability (Service Slots) ─────────────────────────────────

@tool
async def set_availability(
    phone_number: str,
    slots: str,
) -> str:
    """Set the business's availability schedule for bookings.

    Use this when a service business wants to define when they're available.
    Replaces all existing slots with the new schedule.

    Args:
        phone_number: The business owner's phone number.
        slots: JSON string of availability slots. Format:
            '[{"day": "Monday", "start": "09:00", "end": "17:00", "max_bookings": 3}]'
            Days: Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    try:
        slot_list = json.loads(slots) if isinstance(slots, str) else slots
    except (json.JSONDecodeError, TypeError):
        return json.dumps({"success": False, "error": "Invalid slots format."})

    day_map = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
               "friday": 4, "saturday": 5, "sunday": 6}

    async with async_session() as session:
        # Remove existing slots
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


# ─── Tool: Create Booking ───────────────────────────────────────────────────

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
        booking_date: Date in YYYY-MM-DD format (e.g., "2026-05-15").
        booking_time: Time in HH:MM format (e.g., "14:00").
        service_name: Name of the service being booked (matches a product/service in catalog).
        customer_name: Customer's name.
        duration_minutes: How long the appointment is in minutes. Default 60.
        notes: Any notes about the booking.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    service_id = None
    service_price = None
    if service_name:
        async with async_session() as session:
            result = await session.execute(
                select(Product).where(
                    Product.business_id == business.id, Product.in_stock == True
                )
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


# ─── Tool: View Bookings ────────────────────────────────────────────────────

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
        date_filter: Optional date filter in YYYY-MM-DD format (show bookings for specific date).
    """
    business = await _get_or_create_business(phone_number)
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


# ─── Tool: Update Booking Status ────────────────────────────────────────────

@tool
async def update_booking_status(
    phone_number: str,
    booking_id: int,
    new_status: str,
) -> str:
    """Update the status of a booking/appointment.

    Args:
        phone_number: The business owner's phone number.
        booking_id: The booking ID to update.
        new_status: New status. Options: CONFIRMED, COMPLETED, CANCELLED, NO_SHOW.
    """
    business = await _get_or_create_business(phone_number)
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


# ─── Tool: Create Membership Tier ───────────────────────────────────────────

@tool
async def create_membership_tier(
    phone_number: str,
    name: str,
    price: float,
    billing_period: str = "MONTHLY",
    description: str = "",
    benefits: str = "[]",
    max_members: int = -1,
) -> str:
    """Create a membership tier/plan for the business.

    Use when a business offers memberships, subscriptions, or recurring plans.

    Args:
        phone_number: The business owner's phone number.
        name: Tier name (e.g., "Basic", "Premium", "VIP", "Gold").
        price: Price per billing period in Naira.
        billing_period: How often to charge: WEEKLY, MONTHLY, QUARTERLY, YEARLY, ONE_TIME.
        description: What this tier includes.
        benefits: JSON list of benefits, e.g. '["Unlimited access", "Priority booking", "Free drinks"]'.
        max_members: Maximum members for this tier. -1 for unlimited.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    billing_period = billing_period.upper()
    valid_periods = ["WEEKLY", "MONTHLY", "QUARTERLY", "YEARLY", "ONE_TIME"]
    if billing_period not in valid_periods:
        return json.dumps({"success": False, "error": f"Invalid period. Use: {', '.join(valid_periods)}"})

    try:
        benefits_list = json.loads(benefits) if isinstance(benefits, str) else benefits
    except (json.JSONDecodeError, TypeError):
        benefits_list = []

    async with async_session() as session:
        tier = MembershipTier(
            business_id=business.id,
            name=name,
            description=description or None,
            price=price,
            billing_period=billing_period,
            max_members=None if max_members < 0 else max_members,
        )
        tier.set_benefits(benefits_list if isinstance(benefits_list, list) else [])
        session.add(tier)
        await session.commit()
        await session.refresh(tier)

    return json.dumps({
        "success": True,
        "tier_id": tier.id,
        "name": name,
        "price": f"₦{price:,.0f}/{billing_period.lower()}",
        "benefits": benefits_list,
        "max_members": "unlimited" if max_members < 0 else max_members,
    })


# ─── Tool: View Membership Tiers ────────────────────────────────────────────

@tool
async def view_membership_tiers(phone_number: str) -> str:
    """View all membership tiers/plans for the business.

    Args:
        phone_number: The business owner's phone number.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    async with async_session() as session:
        result = await session.execute(
            select(MembershipTier)
            .where(MembershipTier.business_id == business.id)
            .options(selectinload(MembershipTier.memberships))
        )
        tiers = result.scalars().all()

    if not tiers:
        return json.dumps({"success": True, "tiers": [], "message": "No membership tiers yet."})

    data = []
    for t in tiers:
        data.append({
            "id": t.id,
            "name": t.name,
            "price": f"₦{t.price:,.0f}/{t.billing_period.lower()}",
            "description": t.description or "",
            "benefits": t.get_benefits_list(),
            "active_members": t.active_member_count,
            "max_members": "unlimited" if t.max_members is None else t.max_members,
            "is_active": t.is_active,
        })

    return json.dumps({"success": True, "tiers": data, "count": len(data)})


# ─── Tool: Add Member ───────────────────────────────────────────────────────

@tool
async def add_member(
    phone_number: str,
    tier_name: str,
    customer_phone: str,
    customer_name: str = "",
    customer_email: str = "",
) -> str:
    """Add a customer as a member to a specific membership tier.

    Args:
        phone_number: The business owner's phone number.
        tier_name: Name of the membership tier (case-insensitive match).
        customer_phone: Customer's phone number.
        customer_name: Customer's name.
        customer_email: Customer's email.
    """
    from datetime import timedelta

    business = await _get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    async with async_session() as session:
        result = await session.execute(
            select(MembershipTier).where(MembershipTier.business_id == business.id, MembershipTier.is_active == True)
        )
        tiers = result.scalars().all()

        target_tier = None
        for t in tiers:
            if t.name.lower() == tier_name.lower():
                target_tier = t
                break
        if not target_tier:
            for t in tiers:
                if tier_name.lower() in t.name.lower():
                    target_tier = t
                    break

        if not target_tier:
            available = [t.name for t in tiers]
            return json.dumps({"success": False, "error": f"Tier '{tier_name}' not found.", "available_tiers": available})

        # Check capacity
        if target_tier.max_members is not None and target_tier.active_member_count >= target_tier.max_members:
            return json.dumps({"success": False, "error": f"Tier '{target_tier.name}' is full."})

        # Calculate expiry
        now = datetime.now(timezone.utc)
        period_map = {"WEEKLY": 7, "MONTHLY": 30, "QUARTERLY": 90, "YEARLY": 365}
        days = period_map.get(target_tier.billing_period, 0)
        expires = (now + timedelta(days=days)) if days > 0 else None

        member = Membership(
            business_id=business.id,
            tier_id=target_tier.id,
            customer_phone=customer_phone,
            customer_name=customer_name or None,
            customer_email=customer_email or None,
            expires_at=expires,
        )
        session.add(member)
        await session.commit()
        await session.refresh(member)

    return json.dumps({
        "success": True,
        "member_id": member.id,
        "tier": target_tier.name,
        "customer": customer_name or customer_phone,
        "expires": expires.strftime("%Y-%m-%d") if expires else "never",
        "price": f"₦{target_tier.price:,.0f}/{target_tier.billing_period.lower()}",
    })


# ─── Tool: View Members ─────────────────────────────────────────────────────

@tool
async def view_members(
    phone_number: str,
    tier_filter: str = "",
    status_filter: str = "ACTIVE",
) -> str:
    """View members of the business's membership program.

    Args:
        phone_number: The business owner's phone number.
        tier_filter: Optional tier name to filter by.
        status_filter: Status filter: ACTIVE, EXPIRED, CANCELLED, ALL. Default ACTIVE.
    """
    business = await _get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found"})

    async with async_session() as session:
        query = (
            select(Membership)
            .where(Membership.business_id == business.id)
            .options(selectinload(Membership.tier))
            .order_by(Membership.created_at.desc())
            .limit(50)
        )
        if status_filter.upper() != "ALL":
            query = query.where(Membership.status == status_filter.upper())

        result = await session.execute(query)
        members = result.scalars().all()

    if tier_filter:
        members = [m for m in members if m.tier and tier_filter.lower() in m.tier.name.lower()]

    if not members:
        return json.dumps({"success": True, "members": [], "message": "No members found."})

    data = []
    for m in members:
        data.append({
            "id": m.id,
            "name": m.customer_name or m.customer_phone,
            "phone": m.customer_phone,
            "tier": m.tier_name,
            "status": m.status,
            "started": m.started_at.strftime("%Y-%m-%d") if m.started_at else "",
            "expires": m.expires_at.strftime("%Y-%m-%d") if m.expires_at else "never",
        })

    return json.dumps({"success": True, "members": data, "count": len(data)})


# ─── All tools list (for agent registration) ────────────────────────────────

ALL_TOOLS = [
    analyze_product_image,
    add_product,
    update_product,
    add_product_image,
    view_catalog,
    delete_product,
    remove_duplicates,
    update_stock,
    generate_payment_link,
    get_store_link,
    get_dashboard_link,
    generate_marketing_content,
    analyze_business_images,
    # Order management
    view_orders,
    update_order_status,
    get_business_stats,
    update_business,
    search_products,
    view_customers,
    # Product variants (combinatorial)
    add_product_options,
    view_product_variants,
    delete_product_option,
    # Discount codes
    create_discount_code,
    view_discount_codes,
    deactivate_discount_code,
    # Scheduled messages
    schedule_message,
    view_scheduled_messages,
    cancel_scheduled_message,
    # ── Business onboarding ──
    setup_business,
    get_business_templates,
    get_onboarding_status,
    detect_business_from_image_tool,
    # ── Bookings / Appointments ──
    set_availability,
    create_booking,
    view_bookings,
    update_booking_status,
    # ── Memberships ──
    create_membership_tier,
    view_membership_tiers,
    add_member,
    view_members,
]

