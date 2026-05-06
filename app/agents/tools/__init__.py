"""
Tool Registry — re-exports all tools organized by domain.

ALL_TOOLS: Every direct tool (for backward compat or the general-purpose agent).
DIRECT_TOOLS: Fast CRUD tools used directly by the orchestrator.
AGENT_TOOLS: Sub-agent wrapper tools added by the orchestrator.
"""

from app.agents.tools.catalog_tools import (
    add_product,
    add_product_image,
    analyze_product_image,
    delete_product,
    remove_duplicates,
    search_products,
    update_product,
    view_catalog,
)
from app.agents.tools.variant_tools import (
    add_product_options,
    delete_product_option,
    view_product_variants,
)
from app.agents.tools.order_tools import (
    get_business_stats,
    update_order_status,
    view_orders,
)
from app.agents.tools.payment_tools import generate_payment_link
from app.agents.tools.business_tools import (
    detect_business_from_image_tool,
    get_business_templates,
    get_onboarding_status,
    setup_business,
    update_business,
)
from app.agents.tools.booking_tools import (
    create_booking,
    set_availability,
    update_booking_status,
    view_bookings,
)
from app.agents.tools.membership_tools import (
    add_member,
    create_membership_tier,
    view_members,
    view_membership_tiers,
)
from app.agents.tools.stock_tools import update_stock
from app.agents.tools.crm_tools import view_customers
from app.agents.tools.messaging_tools import (
    cancel_scheduled_message,
    schedule_message,
    view_scheduled_messages,
)
from app.agents.tools.marketing_tools import (
    analyze_business_images,
    generate_marketing_content,
)
from app.agents.tools.store_tools import get_dashboard_link, get_store_link
from app.agents.tools.discount_tools import (
    create_discount_code,
    deactivate_discount_code,
    view_discount_codes,
)
from app.agents.tools.time_tools import get_current_time
from app.agents.tools.social_tools import (
    connect_social_account,
    disconnect_social_account,
    view_social_connections,
    post_to_twitter,
    post_to_facebook,
    post_to_instagram,
    post_to_linkedin,
)
from app.agents.tools.research_tools import web_search, research_topic
from app.agents.tools.image_tools import generate_image, fetch_stock_image
from app.agents.tools.planning_tools import create_action_plan, mark_step_done

# ─── All direct tools (backward-compatible flat list) ────────────────────────

DIRECT_TOOLS = [
    # Catalog
    analyze_product_image,
    add_product,
    update_product,
    add_product_image,
    view_catalog,
    delete_product,
    remove_duplicates,
    search_products,
    # Stock
    update_stock,
    # Variants
    add_product_options,
    view_product_variants,
    delete_product_option,
    # Orders
    view_orders,
    update_order_status,
    get_business_stats,
    # Payments
    generate_payment_link,
    # Store
    get_store_link,
    get_dashboard_link,
    # Marketing (basic — complex marketing goes through Content Agent)
    generate_marketing_content,
    analyze_business_images,
    # Business profile
    setup_business,
    get_business_templates,
    get_onboarding_status,
    detect_business_from_image_tool,
    update_business,
    # CRM
    view_customers,
    # Discounts
    create_discount_code,
    view_discount_codes,
    deactivate_discount_code,
    # Scheduled messages
    schedule_message,
    view_scheduled_messages,
    cancel_scheduled_message,
    # Bookings
    set_availability,
    create_booking,
    view_bookings,
    update_booking_status,
    # Memberships
    create_membership_tier,
    view_membership_tiers,
    add_member,
    view_members,
    # Time
    get_current_time,
    # Social media
    connect_social_account,
    disconnect_social_account,
    view_social_connections,
    post_to_twitter,
    post_to_facebook,
    post_to_instagram,
    post_to_linkedin,
    # Research
    web_search,
    research_topic,
    # Image
    generate_image,
    fetch_stock_image,
    # Planning (internal)
    create_action_plan,
    mark_step_done,
]

# Backward compatibility alias
ALL_TOOLS = DIRECT_TOOLS
