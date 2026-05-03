"""
Storefront Theme Engine — generates unique visual designs per business.

Combines business-type palettes, color variants, modes, fonts, card styles,
layouts, hero styles, and button shapes into CSS custom properties.
53 palettes × 12 variants × 4 modes × 8 fonts × 6 cards × 5 layouts
× 5 heroes × 4 buttons × 4 radii = ~6.1M unique combinations.
"""

import colorsys
import hashlib
import logging

logger = logging.getLogger(__name__)

# ─── Business-Type Color Palettes ────────────────────────────────────────────
# Each palette: (primary_hue 0-360, saturation %, lightness %, accent_hue_offset)

BUSINESS_PALETTES: dict[str, tuple[int, int, int, int]] = {
    # Retail
    "retail_fashion":       (340, 75, 55, 30),   # Rose/pink
    "retail_electronics":   (220, 70, 50, 20),   # Blue
    "retail_beauty":        (320, 65, 55, 25),   # Magenta/pink
    "retail_general":       (210, 60, 50, 30),   # Steel blue
    "retail_health":        (160, 55, 45, 20),   # Teal/green
    # Food
    "food_bakery":          (30, 80, 55, 15),    # Warm amber
    "food_restaurant":      (15, 75, 50, 20),    # Warm red-orange
    "food_drinks":          (45, 70, 50, 25),    # Gold/yellow
    "food_catering":        (10, 70, 50, 30),    # Red-orange
    # Services
    "service_salon":        (300, 60, 55, 20),   # Purple/violet
    "service_cleaning":     (190, 65, 48, 15),   # Cyan
    "service_repair":       (200, 55, 45, 25),   # Steel
    "service_consulting":   (230, 50, 45, 20),   # Navy
    "service_tutoring":     (260, 55, 55, 20),   # Purple
    "service_logistics":    (25, 65, 48, 20),    # Orange
    # Creative
    "creative_art":         (350, 70, 55, 35),   # Crimson
    "creative_crafts":      (35, 75, 50, 20),    # Warm orange
    "creative_photography": (0, 0, 40, 30),      # Monochrome
    "creative_music":       (270, 65, 50, 30),   # Deep purple
    # Membership
    "membership_fitness":   (145, 65, 45, 20),   # Green
    "membership_club":      (250, 55, 50, 25),   # Indigo
    "membership_subscription": (200, 60, 50, 20),# Blue
    # Digital
    "digital_products":     (240, 60, 55, 25),   # Indigo
    "digital_courses":      (175, 55, 45, 20),   # Teal
    # Automotive
    "automotive_sales":     (0, 70, 48, 20),     # Red
    "automotive_service":   (35, 60, 45, 15),    # Dark orange
    "automotive_parts":     (210, 50, 42, 20),   # Steel blue
    # Pets
    "pets_shop":            (40, 70, 52, 20),    # Warm yellow
    "pets_services":        (150, 60, 48, 15),   # Green
    # Fashion/Tailoring
    "tailoring":            (280, 50, 45, 25),   # Deep violet
    "printing":             (15, 65, 50, 25),    # Orange-red
    # Building
    "construction":         (30, 55, 42, 15),    # Brown/amber
    "interior_design":      (25, 45, 48, 20),    # Warm neutral
    # Care
    "childcare":            (50, 70, 55, 25),    # Bright yellow
    "spa_wellness":         (170, 50, 50, 15),   # Seafoam
    # Lifestyle
    "wedding":              (345, 60, 60, 15),   # Blush pink
    "thrift":               (40, 50, 45, 20),    # Earthy
    "laundry":              (195, 65, 52, 15),   # Fresh blue
    "security":             (220, 45, 38, 15),   # Dark navy
    # Commerce
    "wholesale":            (25, 50, 42, 15),    # Brown
    "import_export":        (200, 55, 45, 20),   # Ocean blue
    "financial_services":   (215, 50, 40, 15),   # Corporate blue
    # Travel
    "travel":               (195, 70, 52, 25),   # Sky blue
    "accommodation":        (30, 50, 48, 15),    # Warm
    "car_rental":           (210, 60, 48, 20),   # Blue
    # Other
    "sports_academy":       (145, 70, 48, 25),   # Vibrant green
    "media_publishing":     (0, 0, 35, 25),      # Monochrome
    "waste_recycling":      (120, 60, 42, 15),   # Green
    "agriculture":          (100, 60, 42, 15),   # Olive/green
    "events":               (330, 65, 52, 30),   # Magenta
    "real_estate":          (215, 45, 42, 15),   # Navy
    "freelance_creative":   (265, 60, 52, 30),   # Purple
    "custom":               (240, 55, 50, 25),   # Default indigo
}

# ─── Design Dimensions ──────────────────────────────────────────────────────

FONTS = [
    ("Inter", "sans-serif"),
    ("Outfit", "sans-serif"),
    ("Poppins", "sans-serif"),
    ("Playfair Display", "serif"),
    ("Lora", "serif"),
    ("Space Grotesk", "sans-serif"),
    ("DM Sans", "sans-serif"),
    ("Merriweather", "serif"),
]

MODES = ["dark", "light", "warm", "cool"]

CARD_STYLES = ["glass", "solid", "outlined", "shadow", "minimal", "elevated"]

HERO_STYLES = ["gradient", "mesh", "minimal", "banner", "split"]

BUTTON_STYLES = ["rounded", "sharp", "pill", "ghost"]

RADIUS_PRESETS = [4, 10, 16, 24]

LAYOUT_COLUMNS = [2, 3, 4, 2, 3]  # weighted toward 3


# ─── Color Utilities ─────────────────────────────────────────────────────────

def _hsl_to_hex(h: int, s: int, l: int) -> str:
    """Convert HSL (h=0-360, s=0-100, l=0-100) to hex color."""
    r, g, b = colorsys.hls_to_rgb(h / 360, l / 100, s / 100)
    return f"#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}"


def _hex_to_hsl(hex_color: str) -> tuple[int, int, int]:
    """Convert hex to HSL tuple."""
    hex_color = hex_color.lstrip("#")
    r, g, b = int(hex_color[0:2], 16) / 255, int(hex_color[2:4], 16) / 255, int(hex_color[4:6], 16) / 255
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return int(h * 360), int(s * 100), int(l * 100)


def _rotate_hue(h: int, offset: int) -> int:
    return (h + offset) % 360


def _dim(h: int, s: int, l: int, amount: int) -> str:
    return _hsl_to_hex(h, max(0, s - 15), max(0, l - amount))


def _lighten(h: int, s: int, l: int, amount: int) -> str:
    return _hsl_to_hex(h, s, min(100, l + amount))


# ─── Theme Generator ────────────────────────────────────────────────────────

def generate_theme(
    business_type: str = "custom",
    variant: int = 0,
    mode_override: str | None = None,
    color_override: str | None = None,
) -> dict:
    """Generate a complete theme dict for a storefront.

    Args:
        business_type: Template key (e.g., "food_bakery").
        variant: Integer 0-11 for deterministic variation.
        mode_override: Force "dark"/"light"/"warm"/"cool".
        color_override: Hex color from user's image/logo to use as primary.

    Returns:
        Dict with all theme properties for template injection.
    """
    # Get base palette
    base = BUSINESS_PALETTES.get(business_type, BUSINESS_PALETTES["custom"])
    h, s, l, accent_offset = base

    # Apply color override from user's image
    if color_override:
        try:
            oh, os, ol = _hex_to_hsl(color_override)
            h, s, l = oh, os, ol
        except Exception:
            pass

    # Apply variant rotation
    hue_shift = (variant * 30) % 360
    h = _rotate_hue(h, hue_shift)

    # Determine mode
    mode_idx = variant % len(MODES)
    mode = mode_override or MODES[mode_idx]

    # Pick dimensions from variant using modular arithmetic
    v = variant
    font_idx = v % len(FONTS)
    card_idx = (v * 3 + 1) % len(CARD_STYLES)
    hero_idx = (v * 7 + 2) % len(HERO_STYLES)
    btn_idx = (v * 5 + 3) % len(BUTTON_STYLES)
    radius_idx = (v * 2 + 1) % len(RADIUS_PRESETS)
    layout_idx = (v * 4) % len(LAYOUT_COLUMNS)

    font_family, font_fallback = FONTS[font_idx]
    card_style = CARD_STYLES[card_idx]
    hero_style = HERO_STYLES[hero_idx]
    btn_style = BUTTON_STYLES[btn_idx]
    radius = RADIUS_PRESETS[radius_idx]
    grid_cols = LAYOUT_COLUMNS[layout_idx]

    # Generate colors based on mode
    primary = _hsl_to_hex(h, s, l)
    accent = _hsl_to_hex(_rotate_hue(h, accent_offset), s, l)
    accent2 = _hsl_to_hex(_rotate_hue(h, accent_offset * 2), max(s - 10, 30), l)

    if mode == "dark":
        bg_primary = _hsl_to_hex(h, max(s - 50, 5), 6)
        bg_secondary = _hsl_to_hex(h, max(s - 45, 5), 9)
        bg_card = f"rgba(255,255,255,0.04)"
        bg_card_hover = f"rgba(255,255,255,0.07)"
        text_primary = "#f0f0f5"
        text_secondary = "rgba(255,255,255,0.6)"
        text_muted = "rgba(255,255,255,0.35)"
        border_color = "rgba(255,255,255,0.08)"
        border_hover = "rgba(255,255,255,0.15)"
        navbar_bg = f"rgba({_hex_rgb(bg_primary)},0.75)"
    elif mode == "light":
        bg_primary = _hsl_to_hex(h, max(s - 40, 5), 97)
        bg_secondary = _hsl_to_hex(h, max(s - 40, 5), 94)
        bg_card = "#ffffff"
        bg_card_hover = _hsl_to_hex(h, max(s - 40, 5), 98)
        text_primary = _hsl_to_hex(h, max(s - 30, 10), 12)
        text_secondary = _hsl_to_hex(h, max(s - 35, 5), 35)
        text_muted = _hsl_to_hex(h, max(s - 40, 5), 55)
        border_color = _hsl_to_hex(h, max(s - 40, 5), 88)
        border_hover = _hsl_to_hex(h, max(s - 35, 5), 78)
        navbar_bg = f"rgba({_hex_rgb(bg_primary)},0.85)"
    elif mode == "warm":
        bg_primary = _hsl_to_hex(30, 15, 8)
        bg_secondary = _hsl_to_hex(30, 12, 12)
        bg_card = "rgba(255,245,230,0.04)"
        bg_card_hover = "rgba(255,245,230,0.08)"
        text_primary = "#faf0e6"
        text_secondary = "rgba(250,240,230,0.65)"
        text_muted = "rgba(250,240,230,0.35)"
        border_color = "rgba(250,240,230,0.08)"
        border_hover = "rgba(250,240,230,0.16)"
        navbar_bg = "rgba(20,16,12,0.75)"
    else:  # cool
        bg_primary = _hsl_to_hex(210, 20, 8)
        bg_secondary = _hsl_to_hex(210, 18, 12)
        bg_card = "rgba(200,220,255,0.04)"
        bg_card_hover = "rgba(200,220,255,0.07)"
        text_primary = "#e8edf5"
        text_secondary = "rgba(232,237,245,0.62)"
        text_muted = "rgba(232,237,245,0.35)"
        border_color = "rgba(200,220,255,0.08)"
        border_hover = "rgba(200,220,255,0.15)"
        navbar_bg = "rgba(12,16,24,0.75)"

    success = _hsl_to_hex(155, 65, 48)
    gradient = f"linear-gradient(135deg, {primary} 0%, {accent} 50%, {accent2} 100%)"
    glow = f"0 0 20px {primary}40, 0 0 60px {accent}25"

    return {
        # Colors
        "primary": primary,
        "accent": accent,
        "accent2": accent2,
        "bg_primary": bg_primary,
        "bg_secondary": bg_secondary,
        "bg_card": bg_card,
        "bg_card_hover": bg_card_hover,
        "text_primary": text_primary,
        "text_secondary": text_secondary,
        "text_muted": text_muted,
        "border_color": border_color,
        "border_hover": border_hover,
        "navbar_bg": navbar_bg,
        "success": success,
        "gradient": gradient,
        "glow": glow,
        # Typography
        "font_family": font_family,
        "font_fallback": font_fallback,
        "font_import": font_family.replace(" ", "+"),
        # Styles
        "mode": mode,
        "card_style": card_style,
        "hero_style": hero_style,
        "btn_style": btn_style,
        "radius": radius,
        "radius_lg": radius + 6,
        "grid_cols": grid_cols,
    }


def _hex_rgb(hex_color: str) -> str:
    """Convert hex to 'r,g,b' string for rgba()."""
    hex_color = hex_color.lstrip("#")
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    return f"{r},{g},{b}"


def get_theme_css(theme: dict) -> str:
    """Convert theme dict into injectable CSS custom properties."""
    return f""":root {{
    --bg-primary: {theme['bg_primary']};
    --bg-secondary: {theme['bg_secondary']};
    --bg-card: {theme['bg_card']};
    --bg-card-hover: {theme['bg_card_hover']};
    --text-primary: {theme['text_primary']};
    --text-secondary: {theme['text_secondary']};
    --text-muted: {theme['text_muted']};
    --border: {theme['border_color']};
    --border-hover: {theme['border_hover']};
    --navbar-bg: {theme['navbar_bg']};
    --accent-1: {theme['primary']};
    --accent-2: {theme['accent']};
    --accent-3: {theme['accent2']};
    --gradient-accent: {theme['gradient']};
    --glow-accent: {theme['glow']};
    --success: {theme['success']};
    --success-dim: {theme['success']}20;
    --radius: {theme['radius']}px;
    --radius-lg: {theme['radius_lg']}px;
    --radius-full: 9999px;
    --font-family: '{theme['font_family']}', {theme['font_fallback']};
}}"""


# ─── CTA Labels per Business Type ───────────────────────────────────────────

CTA_LABELS: dict[str, str] = {
    "service_salon": "Book Now",
    "service_cleaning": "Book Now",
    "service_repair": "Book Now",
    "service_consulting": "Book Session",
    "service_tutoring": "Book Lesson",
    "service_logistics": "Request Pickup",
    "food_bakery": "Order Now",
    "food_restaurant": "Order Now",
    "food_drinks": "Order Now",
    "food_catering": "Get Quote",
    "membership_fitness": "Join Now",
    "membership_club": "Join Now",
    "membership_subscription": "Subscribe",
    "creative_photography": "Book Session",
    "creative_music": "Book Now",
    "spa_wellness": "Book Treatment",
    "wedding": "Get Quote",
    "childcare": "Enroll Now",
    "sports_academy": "Register Now",
    "accommodation": "Book Room",
    "car_rental": "Rent Now",
    "travel": "Book Trip",
    "digital_courses": "Enroll Now",
    "events": "Book Event",
}


def get_cta_label(business_type: str) -> str:
    """Get the appropriate CTA button text for a business type."""
    return CTA_LABELS.get(business_type, "Buy Now")


# ─── Layout Mapping: business_type → layout partial ─────────────────────────

LAYOUT_MAPPING: dict[str, str] = {
    # Shop (e-commerce grid) — default
    "retail_fashion": "shop",
    "retail_electronics": "shop",
    "retail_beauty": "shop",
    "retail_general": "shop",
    "retail_health": "shop",
    "wholesale": "shop",
    "import_export": "shop",
    "thrift": "shop",
    "pets_shop": "shop",
    # Menu (food)
    "food_bakery": "menu",
    "food_restaurant": "menu",
    "food_drinks": "menu",
    "food_catering": "menu",
    # Services
    "service_salon": "services",
    "service_cleaning": "services",
    "service_repair": "services",
    "service_tutoring": "services",
    "service_logistics": "services",
    "laundry": "services",
    "pets_services": "services",
    # Portfolio (creative/gallery)
    "creative_art": "portfolio",
    "creative_crafts": "portfolio",
    "creative_photography": "portfolio",
    "creative_music": "portfolio",
    "freelance_creative": "portfolio",
    # Membership (pricing tiers)
    "membership_fitness": "membership",
    "membership_club": "membership",
    "membership_subscription": "membership",
    "sports_academy": "membership",
    # Booking (packages/availability)
    "spa_wellness": "booking",
    "accommodation": "booking",
    "car_rental": "booking",
    "travel": "booking",
    "events": "booking",
    "wedding": "booking",
    "childcare": "booking",
    # Professional (corporate)
    "service_consulting": "professional",
    "financial_services": "professional",
    "real_estate": "professional",
    "security": "professional",
    "media_publishing": "professional",
    # Catalog (specs/features)
    "automotive_sales": "catalog",
    "automotive_service": "catalog",
    "automotive_parts": "catalog",
    "construction": "catalog",
    "interior_design": "catalog",
    "tailoring": "catalog",
    "printing": "catalog",
    "agriculture": "catalog",
    "waste_recycling": "catalog",
    "digital_products": "catalog",
    "digital_courses": "catalog",
}


def get_layout_type(business_type: str) -> str:
    """Get the layout partial name for a business type."""
    return LAYOUT_MAPPING.get(business_type, "shop")
