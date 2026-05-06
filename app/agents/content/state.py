"""
Content Agent — state definitions.
"""

from typing import Any, Optional
from typing_extensions import TypedDict


class ContentState(TypedDict, total=False):
    """State for the Content Agent workflow."""
    query: str
    phone_number: str
    business_id: Optional[int]
    business_name: Optional[str]
    business_category: Optional[str]
    product_context: Optional[str]
    brand_voice: Optional[str]
    brand_tone: Optional[str]
    # Generation params
    num_days: int  # calendar days to generate
    platforms: list[str]  # target platforms
    # Generated content
    calendar_entries: Optional[list[dict]]  # list of content calendar entries
    media_prompts: Optional[list[str]]  # AI image generation prompts
    # Output
    response: str
    error: Optional[str]
