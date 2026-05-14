"""
Variant Tools — product options and combinatorial variant management.
"""

import json
import itertools
import logging

from langchain_core.tools import tool
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.database import async_session, Product, ProductOption, ProductVariant
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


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
    business = await get_or_create_business(phone_number)
    if not business:
        return "Error: User not found."

    try:
        opts = json.loads(options) if isinstance(options, str) else options
    except (json.JSONDecodeError, TypeError):
        return json.dumps({"success": False, "error": "Invalid options format. Use JSON like: {\"Size\": [\"S\", \"M\", \"L\"]}"})

    if not isinstance(opts, dict) or not opts:
        return json.dumps({"success": False, "error": "Options must be a non-empty dict like {\"Size\": [\"S\", \"M\", \"L\"]}"})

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

        for opt_name, opt_values in opts.items():
            if not isinstance(opt_values, list) or not opt_values:
                continue
            existing_opt = None
            for o in target.options:
                if o.option_name.lower() == opt_name.lower():
                    existing_opt = o
                    break
            if existing_opt:
                current_vals = existing_opt.get_values()
                merged = list(dict.fromkeys(current_vals + opt_values))
                existing_opt.set_values(merged)
            else:
                new_opt = ProductOption(product_id=target.id, option_name=opt_name)
                new_opt.set_values(opt_values)
                session.add(new_opt)

        await session.flush()
        await session.refresh(target, attribute_names=["options"])

        variants_created = 0
        if generate_variants:
            all_opts = {}
            for o in target.options:
                all_opts[o.option_name] = o.get_values()

            if all_opts:
                keys = list(all_opts.keys())
                value_lists = [all_opts[k] for k in keys]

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


@tool
async def view_product_variants(phone_number: str, product_name: str) -> str:
    """View all variant options and generated variants for a product.

    Shows the option axes (e.g. Size, Color) and all variant combinations
    with their prices and stock levels.

    Args:
        phone_number: The user's phone number.
        product_name: Name of the product (case-insensitive match).
    """
    business = await get_or_create_business(phone_number)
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


@tool
async def delete_product_option(phone_number: str, product_name: str, option_name: str) -> str:
    """Delete a variant option axis from a product.

    Removes the option (e.g. "Color") and all variant combinations that include it.

    Args:
        phone_number: The user's phone number.
        product_name: Name of the product (case-insensitive match).
        option_name: Name of the option to remove (e.g. "Color", "Size"). Use "all" to remove all options and variants.
    """
    business = await get_or_create_business(phone_number)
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
            for opt in target.options:
                removed_options.append(opt.option_name)
                await session.delete(opt)
            for v in target.variants:
                await session.delete(v)
                removed_variants += 1
        else:
            for opt in target.options:
                if opt.option_name.lower() == option_name.lower():
                    removed_options.append(opt.option_name)
                    await session.delete(opt)
                    break

            if not removed_options:
                available = [o.option_name for o in target.options]
                return json.dumps({"success": False, "error": f"Option '{option_name}' not found.", "available_options": available})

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
