"""
State Manager — manages session states and transitions.
"""

import json
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import (
    BusinessProfile,
    GeneratedContent,
    Image,
    Message,
    Session,
    User,
    async_session,
    utcnow,
)
from app.models.schemas import SessionState

logger = logging.getLogger(__name__)


async def get_or_create_user(phone_number: str, name: str | None = None) -> User:
    """Get existing user or create a new one."""
    async with async_session() as db:
        result = await db.execute(
            select(User).where(User.phone_number == phone_number)
        )
        user = result.scalar_one_or_none()

        if not user:
            user = User(phone_number=phone_number, name=name)
            db.add(user)
            await db.commit()
            await db.refresh(user)
            logger.info(f"Created new user: {phone_number}")

        return user


async def get_or_create_session(phone_number: str, name: str | None = None) -> Session:
    """Get the active session for a user, or create a new one."""
    user = await get_or_create_user(phone_number, name)

    async with async_session() as db:
        # Find the most recent session
        result = await db.execute(
            select(Session)
            .where(Session.user_id == user.id)
            .order_by(Session.created_at.desc())
            .limit(1)
        )
        session = result.scalar_one_or_none()

        if not session:
            session = Session(user_id=user.id, state=SessionState.NEW.value)
            db.add(session)
            await db.commit()
            await db.refresh(session)
            logger.info(f"Created new session for user {phone_number}: session_id={session.id}")

        return session


async def get_state(session_id: int) -> SessionState:
    """Get the current state of a session."""
    async with async_session() as db:
        result = await db.execute(select(Session).where(Session.id == session_id))
        session = result.scalar_one_or_none()
        if session:
            return SessionState(session.state)
        return SessionState.NEW


async def transition(session_id: int, new_state: SessionState) -> None:
    """Transition a session to a new state."""
    async with async_session() as db:
        result = await db.execute(select(Session).where(Session.id == session_id))
        session = result.scalar_one_or_none()
        if session:
            old_state = session.state
            session.state = new_state.value
            session.updated_at = utcnow()
            await db.commit()
            logger.info(f"Session {session_id}: {old_state} → {new_state.value}")


async def save_image(session_id: int, file_path: str, media_id: str | None = None) -> Image:
    """Save an image record for a session."""
    async with async_session() as db:
        image = Image(
            session_id=session_id,
            file_path=file_path,
            original_media_id=media_id,
        )
        db.add(image)
        await db.commit()
        await db.refresh(image)
        return image


async def get_session_images(session_id: int) -> list[str]:
    """Get all image file paths for a session."""
    async with async_session() as db:
        result = await db.execute(
            select(Image.file_path).where(Image.session_id == session_id)
        )
        return [row[0] for row in result.all()]


async def save_business_profile(
    session_id: int,
    category: str,
    products: list[str],
    brand_tone: str,
    target_audience: str,
    key_selling_points: list[str],
    raw_analysis: str,
) -> BusinessProfile:
    """Save or update the business profile for a session."""
    async with async_session() as db:
        # Check if profile exists
        result = await db.execute(
            select(BusinessProfile).where(BusinessProfile.session_id == session_id)
        )
        profile = result.scalar_one_or_none()

        if profile:
            profile.category = category
            profile.products = json.dumps(products)
            profile.brand_tone = brand_tone
            profile.target_audience = target_audience
            profile.key_selling_points = json.dumps(key_selling_points)
            profile.raw_analysis = raw_analysis
        else:
            profile = BusinessProfile(
                session_id=session_id,
                category=category,
                products=json.dumps(products),
                brand_tone=brand_tone,
                target_audience=target_audience,
                key_selling_points=json.dumps(key_selling_points),
                raw_analysis=raw_analysis,
            )
            db.add(profile)

        await db.commit()
        await db.refresh(profile)
        return profile


async def get_business_profile(session_id: int) -> BusinessProfile | None:
    """Get the business profile for a session."""
    async with async_session() as db:
        result = await db.execute(
            select(BusinessProfile).where(BusinessProfile.session_id == session_id)
        )
        return result.scalar_one_or_none()


async def save_generated_content(
    session_id: int,
    content_type: str,
    content: str,
    tone: str | None = None,
) -> GeneratedContent:
    """Save generated content for a session."""
    async with async_session() as db:
        gc = GeneratedContent(
            session_id=session_id,
            content_type=content_type,
            content=content,
            tone=tone,
        )
        db.add(gc)
        await db.commit()
        await db.refresh(gc)
        return gc


async def save_message(
    session_id: int,
    role: str,
    content: str,
    media_id: str | None = None,
) -> Message:
    """Save a conversation message."""
    async with async_session() as db:
        msg = Message(
            session_id=session_id,
            role=role,
            content=content,
            media_id=media_id,
        )
        db.add(msg)
        await db.commit()
        await db.refresh(msg)
        return msg


async def reset_session(phone_number: str) -> Session:
    """Create a fresh session for a user (used when they want to start over)."""
    user = await get_or_create_user(phone_number)

    async with async_session() as db:
        session = Session(user_id=user.id, state=SessionState.NEW.value)
        db.add(session)
        await db.commit()
        await db.refresh(session)
        logger.info(f"Reset session for {phone_number}: new session_id={session.id}")
        return session
