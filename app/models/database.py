"""
Database models and engine setup — SQLAlchemy async with SQLite.

Multi-tenant: each Business is a tenant with Products, Orders, Payments.
"""

import json
from datetime import datetime, timezone, timedelta

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase, relationship, sessionmaker

from app.config import settings


# --- Async Engine ---
engine = create_async_engine(settings.database_url, echo=False)
async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def utcnow():
    return datetime.now(timezone.utc)


# ─── Users ───────────────────────────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    phone_number = Column(String(20), unique=True, nullable=False, index=True)
    name = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=utcnow)

    sessions = relationship("Session", back_populates="user", lazy="selectin")
    business = relationship("Business", back_populates="owner", uselist=False, lazy="selectin")


# ─── Businesses (Tenants) ────────────────────────────────────────────────────

class Business(Base):
    __tablename__ = "businesses"

    id = Column(Integer, primary_key=True, autoincrement=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, unique=True)
    business_name = Column(String(200), nullable=False)
    slug = Column(String(100), unique=True, nullable=False, index=True)
    category = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    brand_tone = Column(String(100), nullable=True)
    target_audience = Column(String(200), nullable=True)
    logo_path = Column(String(500), nullable=True)

    # ── Business type & onboarding ──
    business_type = Column(String(50), nullable=True, default=None)  # Template key: "retail_fashion", "service_salon", etc.
    business_type_metadata = Column(Text, nullable=True)  # JSON: type-specific config
    onboarding_complete = Column(Boolean, default=False)  # Has user gone through intelligent setup?
    catalog_label = Column(String(50), nullable=True, default="Products")  # "Products", "Services", "Menu Items", etc.
    currency = Column(String(10), default="NGN")
    location = Column(String(200), nullable=True)

    # ── Storefront theme ──
    theme_variant = Column(Integer, default=0)  # 0-11, selects design variation
    theme_mode = Column(String(10), nullable=True)  # Override: "dark", "light", "warm", "cool"
    theme_color = Column(String(10), nullable=True)  # Override: hex color from logo/image e.g. "#e84393"

    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    owner = relationship("User", back_populates="business")
    products = relationship("Product", back_populates="business", lazy="selectin")
    orders = relationship("Order", back_populates="business", lazy="selectin")
    service_slots = relationship("ServiceSlot", back_populates="business", lazy="selectin")
    bookings = relationship("Booking", back_populates="business", lazy="selectin")
    membership_tiers = relationship("MembershipTier", back_populates="business", lazy="selectin")
    memberships = relationship("Membership", back_populates="business", lazy="selectin")


# ─── Products ────────────────────────────────────────────────────────────────

class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    price = Column(Float, nullable=False)
    currency = Column(String(10), default="NGN")
    image_path = Column(String(500), nullable=True)
    category = Column(String(100), nullable=True)
    quantity = Column(Integer, nullable=True, default=None)  # None = unlimited, 0 = out of stock
    in_stock = Column(Boolean, default=True)
    sort_order = Column(Integer, default=0)  # For manual ordering
    images = Column(Text, nullable=True)  # JSON list of image paths for gallery
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    business = relationship("Business", back_populates="products")
    orders = relationship("Order", back_populates="product", lazy="selectin")
    options = relationship("ProductOption", back_populates="product", lazy="selectin", cascade="all, delete-orphan")
    variants = relationship("ProductVariant", back_populates="product", lazy="selectin", cascade="all, delete-orphan")

    def get_images_list(self) -> list[str]:
        """Get all images including primary image_path."""
        imgs = []
        if self.image_path:
            imgs.append(self.image_path)
        if self.images:
            try:
                extras = json.loads(self.images)
                imgs.extend(extras)
            except (json.JSONDecodeError, TypeError):
                pass
        return imgs

    def get_options_dict(self) -> dict[str, list[str]]:
        """Get variant options as {type: [values]}. E.g. {'Size': ['S','M','L'], 'Color': ['Red','Blue']}"""
        result = {}
        for opt in (self.options or []):
            result[opt.option_name] = opt.get_values()
        return result


# ─── Product Options (variant axes) ──────────────────────────────────────────

class ProductOption(Base):
    """Defines a variant axis for a product, e.g. 'Size' with values ['S','M','L','XL']."""
    __tablename__ = "product_options"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    option_name = Column(String(100), nullable=False)  # e.g. "Size", "Color"
    option_values = Column(Text, nullable=False)  # JSON list, e.g. '["S","M","L"]'
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, default=utcnow)

    product = relationship("Product", back_populates="options")

    def get_values(self) -> list[str]:
        try:
            return json.loads(self.option_values)
        except (json.JSONDecodeError, TypeError):
            return []

    def set_values(self, values: list[str]):
        self.option_values = json.dumps(values)


# ─── Product Variants (combinatorial SKUs) ──────────────────────────────────

class ProductVariant(Base):
    """A specific combination of options, e.g. {'Size':'L', 'Color':'Red'}.

    Each variant can override the base product price and track its own stock.
    If no variant row exists for a combination, it inherits the base product's price/stock.
    """
    __tablename__ = "product_variants"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    combination = Column(Text, nullable=False)  # JSON dict, e.g. '{"Size":"L","Color":"Red"}'
    sku = Column(String(100), nullable=True)  # Optional SKU label
    price_override = Column(Float, nullable=True)  # None = use base product price
    quantity = Column(Integer, nullable=True, default=None)  # None = unlimited
    in_stock = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)

    product = relationship("Product", back_populates="variants")

    def get_combination(self) -> dict:
        try:
            return json.loads(self.combination)
        except (json.JSONDecodeError, TypeError):
            return {}

    def set_combination(self, combo: dict):
        self.combination = json.dumps(combo, sort_keys=True)

    @property
    def label(self) -> str:
        """Human-readable label, e.g. 'Size: L / Color: Red'."""
        combo = self.get_combination()
        return " / ".join(f"{k}: {v}" for k, v in combo.items())

    @property
    def effective_price(self) -> float | None:
        """Return the override price, or None to signal 'use base price'."""
        return self.price_override


# ─── Orders ──────────────────────────────────────────────────────────────────

class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    variant_id = Column(Integer, ForeignKey("product_variants.id"), nullable=True)  # Specific variant purchased
    variant_info = Column(String(300), nullable=True)  # Human label, e.g. "Size: L / Color: Red"
    customer_phone = Column(String(20), nullable=True)
    customer_name = Column(String(100), nullable=True)
    customer_email = Column(String(200), nullable=True)
    quantity = Column(Integer, default=1)
    total_amount = Column(Float, nullable=False)
    currency = Column(String(10), default="NGN")
    status = Column(String(30), default="PENDING")  # PENDING, PAID, CONFIRMED, DELIVERED, CANCELLED
    payment_reference = Column(String(100), nullable=True, unique=True)
    paystack_reference = Column(String(100), nullable=True)
    cart_reference = Column(String(100), nullable=True, index=True)  # Groups multi-item cart orders
    discount_code = Column(String(100), nullable=True)  # Discount code applied
    discount_amount = Column(Float, default=0.0)  # Amount discounted
    delivery_fee = Column(Float, default=0.0)
    delivery_address = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    business = relationship("Business", back_populates="orders")
    product = relationship("Product", back_populates="orders")
    variant = relationship("ProductVariant", lazy="selectin")


# ─── Cart (anonymous session-based) ─────────────────────────────────────────

class Cart(Base):
    __tablename__ = "carts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_token = Column(String(64), unique=True, nullable=False, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    created_at = Column(DateTime, default=utcnow)
    expires_at = Column(DateTime, default=lambda: utcnow() + timedelta(hours=24))

    items = relationship("CartItem", back_populates="cart", lazy="selectin", cascade="all, delete-orphan")

    @property
    def is_expired(self):
        if not self.expires_at:
            return False
        now = datetime.utcnow() if self.expires_at.tzinfo is None else datetime.now(timezone.utc)
        return now > self.expires_at

    @property
    def total(self):
        return sum(item.subtotal for item in self.items)

    @property
    def item_count(self):
        return sum(item.quantity for item in self.items)


class CartItem(Base):
    __tablename__ = "cart_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    cart_id = Column(Integer, ForeignKey("carts.id", ondelete="CASCADE"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    variant_id = Column(Integer, ForeignKey("product_variants.id"), nullable=True)  # Specific variant
    quantity = Column(Integer, default=1, nullable=False)
    created_at = Column(DateTime, default=utcnow)

    cart = relationship("Cart", back_populates="items")
    product = relationship("Product", lazy="selectin")
    variant = relationship("ProductVariant", lazy="selectin")

    @property
    def unit_price(self):
        """Price considering variant override."""
        if self.variant and self.variant.price_override is not None:
            return self.variant.price_override
        return self.product.price if self.product else 0

    @property
    def subtotal(self):
        return self.unit_price * self.quantity

    @property
    def variant_label(self) -> str:
        """Human-readable variant label, e.g. 'Size: L / Color: Red'."""
        if self.variant:
            return self.variant.label
        return ""


# ─── OTP Codes (dashboard authentication) ───────────────────────────────────

class OTPCode(Base):
    __tablename__ = "otp_codes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    phone_number = Column(String(20), nullable=False)
    code = Column(String(6), nullable=False)
    used = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utcnow)
    expires_at = Column(DateTime, default=lambda: utcnow() + timedelta(minutes=10))

    @property
    def is_expired(self):
        if not self.expires_at:
            return False
        now = datetime.utcnow() if self.expires_at.tzinfo is None else datetime.now(timezone.utc)
        return now > self.expires_at


# ─── Store Visits (analytics) ───────────────────────────────────────────────

class StoreVisit(Base):
    __tablename__ = "store_visits"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    visitor_hash = Column(String(64), nullable=True)
    page = Column(String(200), nullable=True)
    referrer = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=utcnow)


# ─── Sessions (WhatsApp conversations) ──────────────────────────────────────

class Session(Base):
    __tablename__ = "sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    state = Column(String(50), default="NEW", nullable=False)
    active_agent = Column(String(50), nullable=True)  # marketing, catalog, payment, etc.
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="sessions")
    images = relationship("Image", back_populates="session", lazy="selectin")
    business_profile = relationship(
        "BusinessProfile", back_populates="session", uselist=False, lazy="selectin"
    )
    generated_contents = relationship(
        "GeneratedContent", back_populates="session", lazy="selectin"
    )
    messages = relationship("Message", back_populates="session", lazy="selectin")


# ─── Images ──────────────────────────────────────────────────────────────────

class Image(Base):
    __tablename__ = "images"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    file_path = Column(String(500), nullable=False)
    original_media_id = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=utcnow)

    session = relationship("Session", back_populates="images")


# ─── Business Profiles (from vision analysis) ───────────────────────────────

class BusinessProfile(Base):
    __tablename__ = "business_profiles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False, unique=True)
    category = Column(String(100), nullable=True)
    products = Column(Text, nullable=True)  # JSON string
    brand_tone = Column(String(100), nullable=True)
    target_audience = Column(String(200), nullable=True)
    key_selling_points = Column(Text, nullable=True)  # JSON string
    raw_analysis = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    session = relationship("Session", back_populates="business_profile")

    def get_products_list(self) -> list[str]:
        if self.products:
            return json.loads(self.products)
        return []

    def get_selling_points(self) -> list[str]:
        if self.key_selling_points:
            return json.loads(self.key_selling_points)
        return []


# ─── Generated Content ──────────────────────────────────────────────────────

class GeneratedContent(Base):
    __tablename__ = "generated_content"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    content_type = Column(String(50), nullable=False)
    content = Column(Text, nullable=False)
    tone = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=utcnow)

    session = relationship("Session", back_populates="generated_contents")


# ─── Messages (conversation history) ────────────────────────────────────────

class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    role = Column(String(20), nullable=False)
    content = Column(Text, nullable=False)
    media_id = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=utcnow)

    session = relationship("Session", back_populates="messages")


# ─── Discount Codes ─────────────────────────────────────────────────────────

class DiscountCode(Base):
    """Discount/coupon codes created by business owners."""
    __tablename__ = "discount_codes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    code = Column(String(50), nullable=False, index=True)  # e.g. "SAVE20"
    discount_type = Column(String(20), nullable=False)  # "PERCENTAGE" or "FIXED"
    discount_value = Column(Float, nullable=False)  # e.g. 20 (20%) or 500 (₦500)
    min_order_amount = Column(Float, default=0.0)  # Minimum cart total to apply
    max_uses = Column(Integer, nullable=True)  # None = unlimited uses
    current_uses = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    @property
    def is_expired(self):
        if not self.expires_at:
            return False
        now = datetime.utcnow() if self.expires_at.tzinfo is None else datetime.now(timezone.utc)
        return now > self.expires_at

    @property
    def is_usable(self):
        """Check if this code can still be used."""
        if not self.is_active:
            return False
        if self.is_expired:
            return False
        if self.max_uses is not None and self.current_uses >= self.max_uses:
            return False
        return True

    def calculate_discount(self, order_total: float) -> float:
        """Calculate the discount amount for a given order total."""
        if order_total < self.min_order_amount:
            return 0.0
        if self.discount_type == "PERCENTAGE":
            return round(order_total * (self.discount_value / 100), 2)
        elif self.discount_type == "FIXED":
            return min(self.discount_value, order_total)  # Can't discount more than total
        return 0.0


# ─── Scheduled Messages ─────────────────────────────────────────────────────

class ScheduledMessage(Base):
    """WhatsApp broadcast messages scheduled for future delivery."""
    __tablename__ = "scheduled_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    content = Column(Text, nullable=False)
    scheduled_for = Column(DateTime, nullable=False)
    status = Column(String(20), default="PENDING")  # PENDING, SENT, CANCELLED, FAILED
    recipient_count = Column(Integer, default=0)  # How many customers received it
    sent_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)


# ─── Service Slots (availability windows) ───────────────────────────────────

class ServiceSlot(Base):
    """Defines when a service business is available for bookings.

    E.g., Monday 9:00-17:00, Saturday 10:00-14:00.
    Used by salons, consultants, tutors, repair shops, etc.
    """
    __tablename__ = "service_slots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    day_of_week = Column(Integer, nullable=False)  # 0=Monday, 6=Sunday
    start_time = Column(String(5), nullable=False)  # "09:00" (HH:MM)
    end_time = Column(String(5), nullable=False)    # "17:00" (HH:MM)
    max_bookings = Column(Integer, default=1)  # Max concurrent bookings per slot
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)

    business = relationship("Business", back_populates="service_slots")

    DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    @property
    def day_name(self) -> str:
        """Human-readable day name."""
        if 0 <= self.day_of_week <= 6:
            return self.DAY_NAMES[self.day_of_week]
        return f"Day {self.day_of_week}"


# ─── Bookings (appointments / reservations) ─────────────────────────────────

class Booking(Base):
    """A customer appointment or reservation for a service business.

    Links to a Product (which represents a service) and a specific date/time.
    """
    __tablename__ = "bookings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    service_id = Column(Integer, ForeignKey("products.id"), nullable=True)  # The service (product) being booked
    customer_phone = Column(String(20), nullable=False)
    customer_name = Column(String(100), nullable=True)
    booking_date = Column(String(10), nullable=False)  # "2026-05-15" (YYYY-MM-DD)
    booking_time = Column(String(5), nullable=False)    # "14:00" (HH:MM)
    duration_minutes = Column(Integer, default=60)
    status = Column(String(20), default="PENDING")  # PENDING, CONFIRMED, COMPLETED, CANCELLED, NO_SHOW
    notes = Column(Text, nullable=True)
    total_amount = Column(Float, nullable=True)  # Price of the service
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    business = relationship("Business", back_populates="bookings")
    service = relationship("Product", lazy="selectin")

    @property
    def service_name(self) -> str:
        """Name of the booked service."""
        return self.service.name if self.service else "General Appointment"


# ─── Membership Tiers ───────────────────────────────────────────────────────

class MembershipTier(Base):
    """Defines a membership plan/tier for the business.

    E.g., "Basic" (₦5,000/month), "Premium" (₦15,000/month), "VIP" (₦50,000/year).
    Used by gyms, clubs, subscription services, online courses, etc.
    """
    __tablename__ = "membership_tiers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    name = Column(String(100), nullable=False)  # "Basic", "Premium", "VIP"
    description = Column(Text, nullable=True)
    price = Column(Float, nullable=False)
    currency = Column(String(10), default="NGN")
    billing_period = Column(String(20), default="MONTHLY")  # MONTHLY, QUARTERLY, YEARLY, ONE_TIME, WEEKLY
    benefits = Column(Text, nullable=True)  # JSON list of benefit strings
    max_members = Column(Integer, nullable=True)  # None = unlimited
    is_active = Column(Boolean, default=True)
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, default=utcnow)

    business = relationship("Business", back_populates="membership_tiers")
    memberships = relationship("Membership", back_populates="tier", lazy="selectin")

    def get_benefits_list(self) -> list[str]:
        if self.benefits:
            try:
                return json.loads(self.benefits)
            except (json.JSONDecodeError, TypeError):
                return []
        return []

    def set_benefits(self, benefits: list[str]):
        self.benefits = json.dumps(benefits)

    @property
    def active_member_count(self) -> int:
        return len([m for m in (self.memberships or []) if m.status == "ACTIVE"])


# ─── Memberships (customer subscriptions) ───────────────────────────────────

class Membership(Base):
    """A customer's active membership in a business.

    Tracks when they joined, when it expires, and payment status.
    """
    __tablename__ = "memberships"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    tier_id = Column(Integer, ForeignKey("membership_tiers.id"), nullable=False)
    customer_phone = Column(String(20), nullable=False)
    customer_name = Column(String(100), nullable=True)
    customer_email = Column(String(200), nullable=True)
    status = Column(String(20), default="ACTIVE")  # ACTIVE, EXPIRED, CANCELLED, PAUSED
    started_at = Column(DateTime, default=utcnow)
    expires_at = Column(DateTime, nullable=True)  # None = never expires (one-time)
    auto_renew = Column(Boolean, default=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    business = relationship("Business", back_populates="memberships")
    tier = relationship("MembershipTier", back_populates="memberships")

    @property
    def is_expired(self):
        if not self.expires_at:
            return False
        now = datetime.utcnow() if self.expires_at.tzinfo is None else datetime.now(timezone.utc)
        return now > self.expires_at

    @property
    def tier_name(self) -> str:
        return self.tier.name if self.tier else "Unknown"


# ─── Lead (CRM — potential customers) ───────────────────────────────────────

class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    phone = Column(String, nullable=False)
    name = Column(String, nullable=True)
    email = Column(String, nullable=True)
    source = Column(String, default="whatsapp")  # whatsapp, storefront, manual, funnel
    status = Column(String, default="NEW")  # NEW, CONTACTED, QUALIFIED, CONVERTED, LOST
    score = Column(Integer, default=0)  # 0-100 qualification score
    notes = Column(Text, nullable=True)
    tags = Column(Text, nullable=True)  # JSON list of tags
    last_contact_at = Column(DateTime, nullable=True)
    converted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    business = relationship("Business", backref="leads")

    def get_tags(self) -> list[str]:
        if not self.tags:
            return []
        try:
            return json.loads(self.tags)
        except (json.JSONDecodeError, TypeError):
            return []

    def set_tags(self, tags: list[str]):
        self.tags = json.dumps(tags)


# ─── Lead Funnel (WhatsApp sales flows) ─────────────────────────────────────

class LeadFunnel(Base):
    __tablename__ = "lead_funnels"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    name = Column(String, nullable=False)  # e.g., "Welcome Flow", "Product Inquiry"
    trigger_keyword = Column(String, nullable=True)  # keyword that triggers this funnel
    steps = Column(Text, nullable=True)  # JSON list of funnel steps
    is_active = Column(Boolean, default=True)
    total_entries = Column(Integer, default=0)  # how many leads entered this funnel
    total_conversions = Column(Integer, default=0)
    created_at = Column(DateTime, default=utcnow)

    business = relationship("Business", backref="lead_funnels")

    def get_steps(self) -> list[dict]:
        if not self.steps:
            return []
        try:
            return json.loads(self.steps)
        except (json.JSONDecodeError, TypeError):
            return []

    def set_steps(self, steps: list[dict]):
        self.steps = json.dumps(steps)


# ─── Auto-Reply Templates ───────────────────────────────────────────────────

class AutoReply(Base):
    __tablename__ = "auto_replies"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    trigger_type = Column(String, default="keyword")  # keyword, first_message, after_hours
    trigger_value = Column(String, nullable=True)  # the keyword or condition
    response_text = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True)
    times_triggered = Column(Integer, default=0)
    created_at = Column(DateTime, default=utcnow)

    business = relationship("Business", backref="auto_replies")


# ─── Content Calendar ───────────────────────────────────────────────────────

class ContentCalendar(Base):
    __tablename__ = "content_calendar"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    scheduled_date = Column(String, nullable=False)  # YYYY-MM-DD
    platform = Column(String, nullable=False)  # instagram, facebook, whatsapp
    content_type = Column(String, default="post")  # post, story, reel, broadcast
    caption = Column(Text, nullable=True)
    hashtags = Column(Text, nullable=True)
    media_prompt = Column(Text, nullable=True)  # AI image/video generation prompt
    media_url = Column(String, nullable=True)  # generated media URL
    status = Column(String, default="DRAFT")  # DRAFT, SCHEDULED, POSTED, FAILED
    performance_id = Column(Integer, ForeignKey("content_performance.id"), nullable=True)
    created_at = Column(DateTime, default=utcnow)
    posted_at = Column(DateTime, nullable=True)

    business = relationship("Business", backref="content_calendar")
    performance = relationship("ContentPerformance", backref="calendar_entry", uselist=False)


# ─── Brand Asset (identity artifacts) ───────────────────────────────────────

class BrandAsset(Base):
    __tablename__ = "brand_assets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    asset_type = Column(String, nullable=False)  # brand_voice, slogan, brand_guide, color_palette, tagline
    content = Column(Text, nullable=False)  # the actual content (text or JSON)
    version = Column(Integer, default=1)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    business = relationship("Business", backref="brand_assets")


# ─── Content Performance (engagement tracking) ──────────────────────────────

class ContentPerformance(Base):
    __tablename__ = "content_performance"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    content_ref = Column(String, nullable=True)  # reference to content (calendar_id, post URL, etc.)
    platform = Column(String, nullable=False)  # instagram, facebook, whatsapp
    impressions = Column(Integer, default=0)
    clicks = Column(Integer, default=0)
    engagement_count = Column(Integer, default=0)  # likes, reactions, replies
    shares = Column(Integer, default=0)
    conversions = Column(Integer, default=0)  # orders generated
    revenue_attributed = Column(Float, default=0.0)  # revenue linked to this content
    utm_campaign = Column(String, nullable=True)  # UTM campaign tag
    tracked_url = Column(String, nullable=True)  # shortened/tracked URL
    recorded_at = Column(DateTime, default=utcnow)

    business = relationship("Business", backref="content_performance")

    @property
    def engagement_rate(self) -> float:
        if self.impressions == 0:
            return 0.0
        return (self.engagement_count / self.impressions) * 100

    @property
    def click_rate(self) -> float:
        if self.impressions == 0:
            return 0.0
        return (self.clicks / self.impressions) * 100


# ─── Social Connections (per-business OAuth tokens) ─────────────────────────

class SocialConnection(Base):
    """Stores OAuth tokens for each business's connected social media accounts.

    Each business can have one connection per platform (twitter, facebook, instagram).
    Tokens are obtained via OAuth flows and refreshed automatically when possible.
    """
    __tablename__ = "social_connections"

    id = Column(Integer, primary_key=True, autoincrement=True)
    business_id = Column(Integer, ForeignKey("businesses.id"), nullable=False)
    platform = Column(String(30), nullable=False)  # "twitter", "facebook", "instagram"
    access_token = Column(Text, nullable=False)
    refresh_token = Column(Text, nullable=True)  # Required for token refresh (e.g., Twitter)
    token_expires_at = Column(DateTime, nullable=True)
    platform_user_id = Column(String(100), nullable=True)  # Platform-specific user/page ID
    platform_username = Column(String(100), nullable=True)  # Display name / @handle
    is_active = Column(Boolean, default=True)
    connected_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    business = relationship("Business", backref="social_connections")

    from sqlalchemy import UniqueConstraint
    __table_args__ = (UniqueConstraint("business_id", "platform", name="uq_business_platform"),)


async def init_db():
    """Create all tables."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db() -> AsyncSession:
    """Dependency to get a database session."""
    async with async_session() as session:
        yield session

