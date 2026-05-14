"""
Social Tools — connect accounts and post to social media platforms.

SaaS model: each business connects their own accounts via OAuth.
Tokens are stored per-business in the social_connections table.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Optional

from langchain_core.tools import tool
from sqlalchemy import select

from app.config import settings
from app.models.database import async_session, SocialConnection
from app.agents.tools._helpers import get_or_create_business

logger = logging.getLogger(__name__)


# ─── Helpers ─────────────────────────────────────────────────────────────────

async def _get_connection(business_id: int, platform: str) -> SocialConnection | None:
    """Get an active social connection for a business + platform."""
    async with async_session() as session:
        result = await session.execute(
            select(SocialConnection).where(
                SocialConnection.business_id == business_id,
                SocialConnection.platform == platform,
                SocialConnection.is_active == True,
            )
        )
        return result.scalar_one_or_none()


async def _ensure_valid_twitter_token(conn: SocialConnection) -> str:
    """Check if Twitter token is expired and refresh if needed.

    Returns a valid access token.
    """
    now_utc = datetime.utcnow()
    expires = conn.token_expires_at.replace(tzinfo=None) if conn.token_expires_at else None
    if expires and expires < now_utc:
        if not conn.refresh_token:
            raise ValueError("Twitter token expired and no refresh token available. Please reconnect.")

        from app.services import twitter_service
        token_data = await twitter_service.refresh_access_token(conn.refresh_token)

        async with async_session() as session:
            result = await session.execute(
                select(SocialConnection).where(SocialConnection.id == conn.id)
            )
            db_conn = result.scalar_one()
            db_conn.access_token = token_data["access_token"]
            if "refresh_token" in token_data:
                db_conn.refresh_token = token_data["refresh_token"]
            from datetime import timedelta
            db_conn.token_expires_at = datetime.now(timezone.utc) + timedelta(
                seconds=token_data.get("expires_in", 7200)
            )
            await session.commit()

        logger.info(f"Twitter token refreshed for connection {conn.id}")
        return token_data["access_token"]

    return conn.access_token


# ─── Connection Management Tools ─────────────────────────────────────────────

@tool
async def connect_social_account(phone_number: str, platform: str) -> str:
    """Generate a link for the user to connect their social media account.

    Use this when a user wants to connect their Twitter/X, Facebook, or Instagram account.
    The user will click the link, authorize the app, and their account will be connected.
    Note: Instagram connects through Facebook OAuth (same Meta ecosystem).

    Args:
        phone_number: The business owner's phone number.
        platform: The platform to connect. Must be "twitter", "facebook", or "instagram".
    """
    platform = platform.lower().strip()
    if platform in ("x", "x.com"):
        platform = "twitter"
    if platform in ("ig", "insta"):
        platform = "instagram"

    if platform not in ("twitter", "facebook", "instagram", "linkedin"):
        return json.dumps({
            "success": False,
            "error": f"Unsupported platform: '{platform}'. Supported: twitter, facebook, instagram, linkedin.",
        })

    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found."})

    # Check if already connected
    existing = await _get_connection(business.id, platform)
    if existing:
        return json.dumps({
            "success": True,
            "already_connected": True,
            "platform": platform,
            "username": existing.platform_username,
            "message": f"Your {platform.title()} account (@{existing.platform_username}) is already connected! You can post directly.",
        })

    # Generate OAuth URL
    if platform == "twitter":
        if not settings.twitter_client_id:
            return json.dumps({"success": False, "error": "Twitter API is not configured."})
        connect_url = f"{settings.base_url}/auth/twitter/connect?business_id={business.id}"
    elif platform in ("facebook", "instagram"):
        # Instagram connects through the Facebook OAuth flow (same Meta ecosystem)
        if not settings.facebook_app_id:
            return json.dumps({"success": False, "error": "Facebook/Meta API is not configured."})
        connect_url = f"{settings.base_url}/auth/facebook/connect?business_id={business.id}"
        if platform == "instagram":
            return json.dumps({
                "success": True,
                "platform": "instagram",
                "connect_url": connect_url,
                "message": f"Instagram connects through Facebook (same Meta account). Click below to connect:\n{connect_url}",
            })
    elif platform == "linkedin":
        if not settings.linkedin_client_id:
            return json.dumps({"success": False, "error": "LinkedIn API is not configured."})
        connect_url = f"{settings.base_url}/auth/linkedin/connect?business_id={business.id}"

    return json.dumps({
        "success": True,
        "platform": platform,
        "connect_url": connect_url,
        "message": f"Click the link below to connect your {platform.title()} account:\n{connect_url}",
    })


@tool
async def disconnect_social_account(phone_number: str, platform: str) -> str:
    """Disconnect a social media account from the business.

    Args:
        phone_number: The business owner's phone number.
        platform: The platform to disconnect. Must be "twitter" or "facebook".
    """
    platform = platform.lower().strip()
    if platform in ("x", "x.com"):
        platform = "twitter"

    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found."})

    async with async_session() as session:
        result = await session.execute(
            select(SocialConnection).where(
                SocialConnection.business_id == business.id,
                SocialConnection.platform == platform,
            )
        )
        conn = result.scalar_one_or_none()

        if not conn:
            return json.dumps({
                "success": False,
                "error": f"No {platform.title()} account is connected.",
            })

        conn.is_active = False
        await session.commit()

    return json.dumps({
        "success": True,
        "platform": platform,
        "message": f"{platform.title()} account disconnected successfully.",
    })


@tool
async def view_social_connections(phone_number: str) -> str:
    """View all connected social media accounts for the business.

    Args:
        phone_number: The business owner's phone number.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found."})

    async with async_session() as session:
        result = await session.execute(
            select(SocialConnection).where(
                SocialConnection.business_id == business.id,
                SocialConnection.is_active == True,
            )
        )
        connections = result.scalars().all()

    if not connections:
        return json.dumps({
            "success": True,
            "connections": [],
            "message": "No social media accounts connected yet. Use 'connect my Twitter' or 'connect my Facebook' to get started!",
        })

    conn_data = []
    for c in connections:
        conn_data.append({
            "platform": c.platform,
            "username": c.platform_username or "Unknown",
            "connected_at": c.connected_at.strftime("%Y-%m-%d") if c.connected_at else "",
            "token_expires": c.token_expires_at.strftime("%Y-%m-%d") if c.token_expires_at else "Never",
        })

    return json.dumps({
        "success": True,
        "connections": conn_data,
        "count": len(conn_data),
    })


# ─── Posting Tools ───────────────────────────────────────────────────────────

@tool
async def post_to_twitter(phone_number: str, message: str, image_path: Optional[str] = None) -> str:
    """Post a tweet to the business's connected Twitter/X account.

    The business must have connected their Twitter account first via OAuth.
    Tweets are limited to 280 characters.

    Args:
        phone_number: The business owner's phone number.
        message: The tweet text. Will be truncated to 280 characters if too long.
        image_path: Optional. Local path to an image file to attach to the tweet.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found."})

    conn = await _get_connection(business.id, "twitter")
    if not conn:
        return json.dumps({
            "success": False,
            "error": "No Twitter account connected. Ask the user to connect their Twitter account first.",
            "needs_connection": True,
        })

    from app.services import twitter_service

    try:
        access_token = await _ensure_valid_twitter_token(conn)
        if image_path:
            result = await twitter_service.post_tweet_with_image(access_token, message, image_path)
        else:
            result = await twitter_service.post_tweet(access_token, message)
        tweet_id = result.get("data", {}).get("id", "unknown")

        return json.dumps({
            "success": True,
            "tweet_id": tweet_id,
            "platform": "twitter",
            "username": conn.platform_username,
            "message": f"Tweet posted successfully by @{conn.platform_username}! Tweet ID: {tweet_id}",
            "tweet_url": f"https://x.com/{conn.platform_username}/status/{tweet_id}",
        })

    except Exception as e:
        error_msg = str(e)
        logger.error(f"Twitter posting failed: {error_msg}", exc_info=True)

        if "401" in error_msg or "token" in error_msg.lower():
            return json.dumps({
                "success": False,
                "error": "Twitter token expired. Please reconnect your account.",
                "needs_connection": True,
            })

        return json.dumps({
            "success": False,
            "error": f"Twitter posting failed: {error_msg}",
        })


@tool
async def post_to_facebook(
    phone_number: str,
    message: str,
    image_path: Optional[str] = None,
) -> str:
    """Post content to the business's Facebook Page.

    The business must have connected their Facebook account first via OAuth,
    or have legacy credentials configured.

    Args:
        phone_number: The business owner's phone number.
        message: The post text / caption. Include emojis and hashtags as desired.
        image_path: Optional. Local path to an image file to include as a photo post.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found."})

    from app.services import facebook_service

    # Try per-business connection first, fall back to legacy .env
    conn = await _get_connection(business.id, "facebook")
    access_token = None
    page_id = None

    if conn:
        access_token = conn.access_token
        page_id = conn.platform_user_id
    elif settings.facebook_page_access_token and settings.facebook_page_id:
        access_token = settings.facebook_page_access_token
        page_id = settings.facebook_page_id
    else:
        return json.dumps({
            "success": False,
            "error": "No Facebook account connected. Ask the user to connect their Facebook account first.",
            "needs_connection": True,
        })

    try:
        if image_path:
            result = await facebook_service.post_photo_file(
                image_path, caption=message,
                access_token=access_token, page_id=page_id,
            )
        else:
            result = await facebook_service.post_text(
                message, access_token=access_token, page_id=page_id,
            )

        post_id = result.get("id") or result.get("post_id", "unknown")

        return json.dumps({
            "success": True,
            "post_id": post_id,
            "platform": "facebook",
            "message": f"Successfully posted to Facebook! Post ID: {post_id}",
        })

    except Exception as e:
        error_msg = str(e)
        logger.error(f"Facebook posting failed: {error_msg}", exc_info=True)

        if hasattr(e, "response"):
            try:
                err_data = e.response.json()
                error_msg = err_data.get("error", {}).get("message", error_msg)
            except Exception:
                pass

        return json.dumps({
            "success": False,
            "error": f"Facebook posting failed: {error_msg}",
        })


@tool
async def post_to_instagram(
    phone_number: str,
    caption: str,
    image_url: str,
) -> str:
    """Post a photo to the business's connected Instagram account.

    Instagram requires a publicly accessible image URL (not a local file).
    The business must have connected their Facebook account first (Instagram
    uses the same Meta OAuth connection).

    Args:
        phone_number: The business owner's phone number.
        caption: Post caption. Supports hashtags, emojis, mentions.
        image_url: A publicly accessible URL of the image to post.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found."})

    # Instagram uses the Facebook connection (same Meta ecosystem)
    conn = await _get_connection(business.id, "instagram")
    if not conn:
        # Check if there's a Facebook connection with an IG account
        fb_conn = await _get_connection(business.id, "facebook")
        if not fb_conn:
            return json.dumps({
                "success": False,
                "error": "No Instagram or Facebook account connected. Connect via Facebook OAuth first.",
                "needs_connection": True,
            })
        # Try to discover Instagram account from Facebook Page
        from app.services import instagram_service
        ig_id = await instagram_service.get_instagram_account_id(
            fb_conn.access_token, fb_conn.platform_user_id
        )
        if not ig_id:
            return json.dumps({
                "success": False,
                "error": "No Instagram Business account linked to your Facebook Page. Link your Instagram account to your Facebook Page first.",
            })
        # Save the discovered Instagram connection
        async with async_session() as session:
            from app.models.database import SocialConnection as SC
            ig_conn = SC(
                business_id=business.id,
                platform="instagram",
                access_token=fb_conn.access_token,
                platform_user_id=ig_id,
                platform_username=f"ig_{ig_id}",
            )
            session.add(ig_conn)
            await session.commit()
        conn = ig_conn

    from app.services import instagram_service

    try:
        result = await instagram_service.post_photo(
            access_token=conn.access_token,
            ig_user_id=conn.platform_user_id,
            image_url=image_url,
            caption=caption,
        )
        media_id = result.get("id", "unknown")

        return json.dumps({
            "success": True,
            "media_id": media_id,
            "platform": "instagram",
            "message": f"Successfully posted to Instagram! Media ID: {media_id}",
        })

    except Exception as e:
        error_msg = str(e)
        logger.error(f"Instagram posting failed: {error_msg}", exc_info=True)
        return json.dumps({
            "success": False,
            "error": f"Instagram posting failed: {error_msg}",
        })


@tool
async def post_to_linkedin(phone_number: str, message: str, image_path: Optional[str] = None) -> str:
    """Post content to the business's connected LinkedIn account.

    The business must have connected their LinkedIn account first via OAuth.
    Posts appear on the user's LinkedIn feed. Can include an image.

    Args:
        phone_number: The business owner's phone number.
        message: The post text. Supports hashtags, mentions, emojis, and links.
        image_path: Optional. Local path to an image file to include in the post.
    """
    business = await get_or_create_business(phone_number)
    if not business:
        return json.dumps({"success": False, "error": "No business found."})

    conn = await _get_connection(business.id, "linkedin")
    if not conn:
        return json.dumps({
            "success": False,
            "error": "No LinkedIn account connected. Ask the user to connect their LinkedIn account first.",
            "needs_connection": True,
        })

    if not conn.platform_user_id:
        return json.dumps({
            "success": False,
            "error": "LinkedIn connection is missing user ID. Please reconnect.",
            "needs_connection": True,
        })

    from app.services import linkedin_service

    try:
        author_urn = f"urn:li:person:{conn.platform_user_id}"
        if image_path:
            result = await linkedin_service.post_with_image(
                access_token=conn.access_token,
                author_urn=author_urn,
                text=message,
                image_path=image_path,
            )
        else:
            result = await linkedin_service.post_text(
                access_token=conn.access_token,
                author_urn=author_urn,
                text=message,
            )
        post_id = result.get("id", "unknown")

        return json.dumps({
            "success": True,
            "post_id": post_id,
            "platform": "linkedin",
            "username": conn.platform_username,
            "message": f"Successfully posted to LinkedIn! Post ID: {post_id}",
        })

    except Exception as e:
        error_msg = str(e)
        logger.error(f"LinkedIn posting failed: {error_msg}", exc_info=True)
        return json.dumps({
            "success": False,
            "error": f"LinkedIn posting failed: {error_msg}",
        })
