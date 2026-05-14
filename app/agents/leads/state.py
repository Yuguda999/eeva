"""Leads Agent — state."""
from typing import Optional
from typing_extensions import TypedDict

class LeadsState(TypedDict, total=False):
    query: str
    phone_number: str
    business_id: Optional[int]
    business_name: Optional[str]
    leads: Optional[list[dict]]
    funnels: Optional[list[dict]]
    auto_replies: Optional[list[dict]]
    action: Optional[str]  # view, create_funnel, add_lead, score, auto_reply
    response: str
    error: Optional[str]
