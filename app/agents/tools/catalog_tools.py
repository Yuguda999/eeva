"""
Catalog Tools — product CRUD operations.
"""

import json
import logging

from langchain_core.tools import tool
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.database import async_session, Business, Product, User
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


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

    business = await get_or_create_business(phone_number)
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
    business = await get_or_create_business(phone_number)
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
    business = await get_or_create_business(phone_number)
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
    business = await get_or_create_business(phone_number)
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
