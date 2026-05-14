"""
Branding Agent — state definitions.
"""

from typing import Any, Optional
from typing_extensions import TypedDict


class BrandingState(TypedDict, total=False):
    """State for the Branding Agent workflow."""
    query: str
    phone_number: str
    business_id: Optional[int]
    business_name: Optional[str]
    business_category: Optional[str]
    product_context: Optional[str]  # product names/descriptions for brand inference
    image_paths: Optional[list[str]]
    # Generated brand assets
    brand_voice: Optional[str]
    brand_tone: Optional[str]
    slogan: Optional[str]
    tagline: Optional[str]
    color_palette: Optional[str]
    brand_guide: Optional[str]
    # Output
    response: str
    error: Optional[str]
