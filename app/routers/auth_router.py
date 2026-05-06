"""
Auth Router — OAuth callback flows for connecting social media accounts.

Handles:
- Twitter/X OAuth 2.0 with PKCE
- Facebook OAuth 2.0

Flow: User clicks link (sent via WhatsApp) → redirected to platform auth
→ callback here → tokens stored in DB → success page shown.
"""

import json
import logging
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Query, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from app.config import settings
from app.models.database import async_session, SocialConnection, Business, User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

# ─── In-memory store for OAuth state (PKCE verifiers, business IDs) ─────────
# In production, use Redis or DB-backed sessions.
_oauth_states: dict[str, dict] = {}


def _success_page(platform: str, username: str) -> HTMLResponse:
    """Render a success page after OAuth connection."""
    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Connected! — Eeva</title>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            body {{
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                background: linear-gradient(135deg, #0f0c29, #302b63, #24243e);
                color: #fff;
                display: flex; align-items: center; justify-content: center;
                min-height: 100vh; padding: 20px;
            }}
            .card {{
                background: rgba(255,255,255,0.08);
                border: 1px solid rgba(255,255,255,0.15);
                border-radius: 24px;
                padding: 48px; text-align: center;
                max-width: 420px; width: 100%;
                backdrop-filter: blur(20px);
            }}
            .icon {{ font-size: 64px; margin-bottom: 16px; }}
            h1 {{ font-size: 24px; margin-bottom: 8px; }}
            p {{ color: rgba(255,255,255,0.7); margin-bottom: 24px; line-height: 1.5; }}
            .username {{ color: #6ee7b7; font-weight: 600; }}
            .btn {{
                display: inline-block; padding: 14px 32px;
                background: linear-gradient(135deg, #6ee7b7, #3b82f6);
                color: #000; font-weight: 600; border-radius: 12px;
                text-decoration: none; font-size: 16px;
            }}
        </style>
    </head>
    <body>
        <div class="card">
            <div class="icon">✅</div>
            <h1>{platform.title()} Connected!</h1>
            <p>Successfully linked <span class="username">@{username}</span> to your Eeva account.</p>
            <p>You can now close this window and return to WhatsApp.</p>
            <a class="btn" href="https://wa.me/">Return to WhatsApp</a>
        </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html)


def _error_page(message: str) -> HTMLResponse:
    """Render an error page."""
    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Error — Eeva</title>
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            body {{
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                background: linear-gradient(135deg, #0f0c29, #302b63, #24243e);
                color: #fff;
                display: flex; align-items: center; justify-content: center;
                min-height: 100vh; padding: 20px;
            }}
            .card {{
                background: rgba(255,255,255,0.08);
                border: 1px solid rgba(255,255,255,0.15);
                border-radius: 24px;
                padding: 48px; text-align: center;
                max-width: 420px; width: 100%;
                backdrop-filter: blur(20px);
            }}
            .icon {{ font-size: 64px; margin-bottom: 16px; }}
            h1 {{ font-size: 24px; margin-bottom: 8px; color: #f87171; }}
            p {{ color: rgba(255,255,255,0.7); margin-bottom: 24px; line-height: 1.5; }}
        </style>
    </head>
    <body>
        <div class="card">
            <div class="icon">❌</div>
            <h1>Connection Failed</h1>
            <p>{message}</p>
            <p>Please return to WhatsApp and try again.</p>
        </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html, status_code=400)


# ─── Twitter / X ─────────────────────────────────────────────────────────────

@router.get("/twitter/connect")
async def twitter_connect(business_id: int = Query(...)):
    """Redirect the user to Twitter's OAuth 2.0 authorization page."""
    if not settings.twitter_client_id:
        return _error_page("Twitter API is not configured.")

    from app.services import twitter_service
    import secrets

    state = secrets.token_urlsafe(32)
    auth_url, code_verifier = twitter_service.generate_oauth_url(state)

    # Store state → business_id mapping + PKCE verifier
    _oauth_states[state] = {
        "business_id": business_id,
        "code_verifier": code_verifier,
        "platform": "twitter",
    }

    from fastapi.responses import RedirectResponse
    return RedirectResponse(url=auth_url)


@router.get("/twitter/callback")
async def twitter_callback(
    code: str = Query(None),
    state: str = Query(None),
    error: str = Query(None),
):
    """Handle Twitter OAuth callback — exchange code for tokens and store."""
    if error:
        logger.error(f"Twitter OAuth error: {error}")
        return _error_page(f"Twitter authorization was denied: {error}")

    if not state or state not in _oauth_states:
        return _error_page("Invalid or expired OAuth state. Please try connecting again.")

    state_data = _oauth_states.pop(state)
    business_id = state_data["business_id"]
    code_verifier = state_data["code_verifier"]

    from app.services import twitter_service

    try:
        # Exchange code for tokens
        token_data = await twitter_service.exchange_code_for_token(code, code_verifier)
        access_token = token_data["access_token"]
        refresh_token = token_data.get("refresh_token")
        expires_in = token_data.get("expires_in", 7200)

        # Try to get user info (Free tier may not support this — that's OK)
        platform_user_id = ""
        username = "connected"
        try:
            user_info = await twitter_service.get_user_info(access_token)
            platform_user_id = user_info.get("id", "")
            username = user_info.get("username", "connected")
        except Exception as e:
            logger.warning(f"Could not fetch Twitter user info (Free tier?): {e}")

        # Store in DB
        async with async_session() as session:
            # Check for existing connection
            result = await session.execute(
                select(SocialConnection).where(
                    SocialConnection.business_id == business_id,
                    SocialConnection.platform == "twitter",
                )
            )
            conn = result.scalar_one_or_none()

            expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)

            if conn:
                conn.access_token = access_token
                conn.refresh_token = refresh_token
                conn.token_expires_at = expires_at
                conn.platform_user_id = platform_user_id
                conn.platform_username = username
                conn.is_active = True
                conn.updated_at = datetime.now(timezone.utc)
            else:
                conn = SocialConnection(
                    business_id=business_id,
                    platform="twitter",
                    access_token=access_token,
                    refresh_token=refresh_token,
                    token_expires_at=expires_at,
                    platform_user_id=platform_user_id,
                    platform_username=username,
                )
                session.add(conn)

            await session.commit()

        logger.info(f"Twitter connected for business {business_id}: @{username}")
        return _success_page("Twitter / X", username)

    except Exception as e:
        logger.error(f"Twitter OAuth callback failed: {e}", exc_info=True)
        return _error_page(f"Failed to connect Twitter: {str(e)}")


# ─── Facebook ────────────────────────────────────────────────────────────────

@router.get("/facebook/connect")
async def facebook_connect(business_id: int = Query(...)):
    """Redirect the user to Facebook's OAuth authorization page."""
    if not settings.facebook_app_id or not settings.facebook_app_secret:
        return _error_page("Facebook API is not configured.")

    from app.services import facebook_service
    import secrets

    state = secrets.token_urlsafe(32)
    auth_url = facebook_service.generate_oauth_url(state)

    _oauth_states[state] = {
        "business_id": business_id,
        "platform": "facebook",
    }

    from fastapi.responses import RedirectResponse
    return RedirectResponse(url=auth_url)


@router.get("/facebook/callback")
async def facebook_callback(
    code: str = Query(None),
    state: str = Query(None),
    error: str = Query(None),
):
    """Handle Facebook OAuth callback — exchange code for Page token and store."""
    if error:
        logger.error(f"Facebook OAuth error: {error}")
        return _error_page(f"Facebook authorization was denied: {error}")

    if not state or state not in _oauth_states:
        return _error_page("Invalid or expired OAuth state. Please try connecting again.")

    state_data = _oauth_states.pop(state)
    business_id = state_data["business_id"]

    from app.services import facebook_service

    try:
        # Exchange code for long-lived Page token
        page_data = await facebook_service.exchange_code_for_token(code)
        access_token = page_data["access_token"]
        page_id = page_data["page_id"]
        page_name = page_data["page_name"]

        # Store in DB
        async with async_session() as session:
            result = await session.execute(
                select(SocialConnection).where(
                    SocialConnection.business_id == business_id,
                    SocialConnection.platform == "facebook",
                )
            )
            conn = result.scalar_one_or_none()

            # Long-lived Page tokens don't expire (they last as long as the
            # Page relationship exists), so we set a far-future expiry.
            expires_at = datetime.now(timezone.utc) + timedelta(days=60)

            if conn:
                conn.access_token = access_token
                conn.platform_user_id = page_id
                conn.platform_username = page_name
                conn.token_expires_at = expires_at
                conn.is_active = True
                conn.updated_at = datetime.now(timezone.utc)
            else:
                conn = SocialConnection(
                    business_id=business_id,
                    platform="facebook",
                    access_token=access_token,
                    platform_user_id=page_id,
                    platform_username=page_name,
                    token_expires_at=expires_at,
                )
                session.add(conn)

            await session.commit()

        logger.info(f"Facebook connected for business {business_id}: {page_name} ({page_id})")
        return _success_page("Facebook", page_name)

    except Exception as e:
        logger.error(f"Facebook OAuth callback failed: {e}", exc_info=True)
        return _error_page(f"Failed to connect Facebook: {str(e)}")


# ─── LinkedIn ────────────────────────────────────────────────────────────────

@router.get("/linkedin/connect")
async def linkedin_connect(business_id: int = Query(...)):
    """Redirect the user to LinkedIn's OAuth 2.0 authorization page."""
    if not settings.linkedin_client_id:
        return _error_page("LinkedIn API is not configured.")

    from app.services import linkedin_service
    import secrets

    state = secrets.token_urlsafe(32)
    auth_url = linkedin_service.generate_oauth_url(state)

    _oauth_states[state] = {
        "business_id": business_id,
        "platform": "linkedin",
    }

    from fastapi.responses import RedirectResponse
    return RedirectResponse(url=auth_url)


@router.get("/linkedin/callback")
async def linkedin_callback(
    code: str = Query(None),
    state: str = Query(None),
    error: str = Query(None),
    error_description: str = Query(None),
):
    """Handle LinkedIn OAuth callback — exchange code for tokens and store."""
    if error:
        logger.error(f"LinkedIn OAuth error: {error} — {error_description}")
        return _error_page(f"LinkedIn authorization was denied: {error_description or error}")

    if not state or state not in _oauth_states:
        return _error_page("Invalid or expired OAuth state. Please try connecting again.")

    state_data = _oauth_states.pop(state)
    business_id = state_data["business_id"]

    from app.services import linkedin_service

    try:
        # Exchange code for token
        token_data = await linkedin_service.exchange_code_for_token(code)
        access_token = token_data["access_token"]
        expires_in = token_data.get("expires_in", 5184000)  # Default 60 days

        # Get user info (best-effort)
        platform_user_id = ""
        username = "connected"
        try:
            user_info = await linkedin_service.get_user_info(access_token)
            platform_user_id = user_info.get("sub", "")
            username = user_info.get("name", "connected")
        except Exception as e:
            logger.warning(f"Could not fetch LinkedIn user info: {e}")

        # Store in DB
        async with async_session() as session:
            result = await session.execute(
                select(SocialConnection).where(
                    SocialConnection.business_id == business_id,
                    SocialConnection.platform == "linkedin",
                )
            )
            conn = result.scalar_one_or_none()

            expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)

            if conn:
                conn.access_token = access_token
                conn.token_expires_at = expires_at
                conn.platform_user_id = platform_user_id
                conn.platform_username = username
                conn.is_active = True
                conn.updated_at = datetime.now(timezone.utc)
            else:
                conn = SocialConnection(
                    business_id=business_id,
                    platform="linkedin",
                    access_token=access_token,
                    token_expires_at=expires_at,
                    platform_user_id=platform_user_id,
                    platform_username=username,
                )
                session.add(conn)

            await session.commit()

        logger.info(f"LinkedIn connected for business {business_id}: {username}")
        return _success_page("LinkedIn", username)

    except Exception as e:
        logger.error(f"LinkedIn OAuth callback failed: {e}", exc_info=True)
        return _error_page(f"Failed to connect LinkedIn: {str(e)}")
