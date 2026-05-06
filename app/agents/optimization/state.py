"""Optimization Agent — state."""
from typing import Optional
from typing_extensions import TypedDict

class OptimizationState(TypedDict, total=False):
    query: str
    phone_number: str
    business_id: Optional[int]
    business_name: Optional[str]
    performance_data: Optional[list[dict]]
    content_entries: Optional[list[dict]]
    order_stats: Optional[dict]
    analysis: Optional[str]
    recommendations: Optional[list[str]]
    response: str
    error: Optional[str]
