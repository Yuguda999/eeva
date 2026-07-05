"""
Pydantic schemas and enums for Ireo.
"""

from enum import Enum
from pydantic import BaseModel


# ─── Session States ─────────────────────────────────────────────────────────

class SessionState(str, Enum):
    NEW = "NEW"
    WAITING_FOR_IMAGES = "WAITING_FOR_IMAGES"
    ANALYZING = "ANALYZING"
    ANALYZED = "ANALYZED"
    WAITING_FOR_CONFIRMATION = "WAITING_FOR_CONFIRMATION"
    GENERATING = "GENERATING"
    CONTENT_GENERATED = "CONTENT_GENERATED"


# Valid state transitions
VALID_TRANSITIONS = {
    SessionState.NEW: [SessionState.WAITING_FOR_IMAGES],
    SessionState.WAITING_FOR_IMAGES: [SessionState.ANALYZING],
    SessionState.ANALYZING: [SessionState.ANALYZED],
    SessionState.ANALYZED: [SessionState.WAITING_FOR_CONFIRMATION],
    SessionState.WAITING_FOR_CONFIRMATION: [
        SessionState.GENERATING,
        SessionState.WAITING_FOR_IMAGES,  # user says "no"
    ],
    SessionState.GENERATING: [SessionState.CONTENT_GENERATED],
    SessionState.CONTENT_GENERATED: [
        SessionState.GENERATING,  # "more" / "change tone"
        SessionState.WAITING_FOR_IMAGES,  # new images
        SessionState.ANALYZING,  # new images sent
    ],
}


# ─── Business Profile Schema ────────────────────────────────────────────────

class BusinessProfileSchema(BaseModel):
    """Structured output from vision AI analysis."""

    category: str
    products: list[str]
    brand_tone: str
    target_audience: str
    key_selling_points: list[str]
    summary: str  # Human-readable summary for the user


# ─── Generated Content Schema ───────────────────────────────────────────────

class MarketingContent(BaseModel):
    """Structured output from content generation."""

    captions: list[str]  # 3-5 social media captions
    whatsapp_messages: list[str]  # 2-3 WhatsApp broadcast messages


# ─── WhatsApp Payload Schemas ───────────────────────────────────────────────

class WhatsAppMessage(BaseModel):
    """Parsed incoming WhatsApp message."""

    phone_number: str
    name: str | None = None
    message_text: str | None = None
    media_id: str | None = None
    media_type: str | None = None  # image, video, audio, document
    message_id: str | None = None
    timestamp: str | None = None
