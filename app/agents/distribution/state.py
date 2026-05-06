"""Distribution Agent — state."""
from typing import Optional
from typing_extensions import TypedDict

class DistributionState(TypedDict, total=False):
    query: str
    phone_number: str
    business_id: Optional[int]
    business_name: Optional[str]
    platform: Optional[str]
    content_to_post: Optional[str]
    media_url: Optional[str]
    # API status
    ig_available: bool
    fb_available: bool
    wa_available: bool
    # Results
    post_result: Optional[dict]
    response: str
    error: Optional[str]
