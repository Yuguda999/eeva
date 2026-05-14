"""
Twitter/X Service — post tweets and manage tokens via X API v2.

Uses httpx directly (no tweepy dependency) for OAuth 2.0 with PKCE
and the v2 tweet creation endpoint.
"""

import hashlib
import logging
import secrets
from datetime import datetime, timezone, timedelta
from urllib.parse import urlencode

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# ─── OAuth 2.0 Endpoints ────────────────────────────────────────────────────

TWITTER_AUTH_URL = "https://twitter.com/i/oauth2/authorize"
TWITTER_TOKEN_URL = "https://api.twitter.com/2/oauth2/token"
TWITTER_TWEET_URL = "https://api.twitter.com/2/tweets"
TWITTER_USER_URL = "https://api.twitter.com/2/users/me"

# Scopes needed: write tweets, read own profile, offline for refresh tokens
SCOPES = ["tweet.write", "tweet.read", "users.read", "offline.access"]


def generate_oauth_url(state: str) -> tuple[str, str]:
    """Generate a Twitter OAuth 2.0 authorization URL with PKCE.

    Args:
        state: Opaque state string (encodes business_id for the callback).

    Returns:
        Tuple of (authorization_url, code_verifier).
        The code_verifier must be stored server-side for the token exchange.
    """
    # PKCE: generate code_verifier and code_challenge
    code_verifier = secrets.token_urlsafe(64)
    code_challenge = hashlib.sha256(code_verifier.encode()).digest()
    import base64
    code_challenge_b64 = base64.urlsafe_b64encode(code_challenge).rstrip(b"=").decode()

    callback_url = f"{settings.base_url}/auth/twitter/callback"

    params = {
        "response_type": "code",
        "client_id": settings.twitter_client_id,
        "redirect_uri": callback_url,
        "scope": " ".join(SCOPES),
        "state": state,
        "code_challenge": code_challenge_b64,
        "code_challenge_method": "S256",
    }

    auth_url = f"{TWITTER_AUTH_URL}?{urlencode(params)}"
    return auth_url, code_verifier


async def exchange_code_for_token(code: str, code_verifier: str) -> dict:
    """Exchange an authorization code for access + refresh tokens.

    Args:
        code: The authorization code from the callback.
        code_verifier: The PKCE code verifier from the authorization step.

    Returns:
        Dict with access_token, refresh_token, expires_in, etc.
    """
    callback_url = f"{settings.base_url}/auth/twitter/callback"

    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": callback_url,
        "code_verifier": code_verifier,
    }

    auth = (settings.twitter_client_id, settings.twitter_client_secret)

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            TWITTER_TOKEN_URL,
            data=data,
            auth=auth,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        response.raise_for_status()
        result = response.json()
        logger.info(f"Twitter token exchange successful, expires_in={result.get('expires_in')}")
        return result


async def refresh_access_token(refresh_token: str) -> dict:
    """Refresh an expired Twitter access token.

    Args:
        refresh_token: The refresh token from the initial authorization.

    Returns:
        Dict with new access_token, refresh_token, expires_in, etc.
    """
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }

    auth = (settings.twitter_client_id, settings.twitter_client_secret)

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            TWITTER_TOKEN_URL,
            data=data,
            auth=auth,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        response.raise_for_status()
        result = response.json()
        logger.info("Twitter token refreshed successfully")
        return result


async def get_user_info(access_token: str) -> dict:
    """Get the authenticated user's Twitter profile.

    Returns:
        Dict with id, name, username (@handle).
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(
            TWITTER_USER_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        response.raise_for_status()
        return response.json().get("data", {})


async def post_tweet(access_token: str, text: str) -> dict:
    """Post a tweet using the user's access token.

    Args:
        access_token: The user's OAuth 2.0 access token.
        text: Tweet text (max 280 characters).

    Returns:
        API response with the tweet ID.
    """
    if len(text) > 280:
        text = text[:277] + "..."

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            TWITTER_TWEET_URL,
            json={"text": text},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
        )
        if response.status_code != 201:
            logger.error(f"Tweet failed [{response.status_code}]: {response.text}")
        response.raise_for_status()
        result = response.json()
        tweet_id = result.get("data", {}).get("id")
        logger.info(f"Tweet posted: {tweet_id}")
        return result


async def upload_media(access_token: str, image_path: str) -> str:
    """Upload an image to Twitter for use in tweets.

    Uses the v1.1 media upload endpoint (still required for media).

    Args:
        access_token: The user's OAuth access token.
        image_path: Local path to the image file.

    Returns:
        The media_id string.
    """
    import mimetypes
    from pathlib import Path

    file_path = Path(image_path)
    if not file_path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    mime_type = mimetypes.guess_type(str(file_path))[0] or "image/png"

    async with httpx.AsyncClient(timeout=30.0) as client:
        with open(file_path, "rb") as f:
            response = await client.post(
                "https://upload.twitter.com/1.1/media/upload.json",
                headers={"Authorization": f"Bearer {access_token}"},
                files={"media": (file_path.name, f, mime_type)},
            )
        if response.status_code != 200:
            logger.error(f"Twitter media upload failed [{response.status_code}]: {response.text}")
        response.raise_for_status()

        media_id = response.json().get("media_id_string")
        logger.info(f"Twitter media uploaded: {media_id}")
        return media_id


async def post_tweet_with_image(
    access_token: str,
    text: str,
    image_path: str,
) -> dict:
    """Post a tweet with an image attached.

    Args:
        access_token: The user's OAuth 2.0 access token.
        text: Tweet text (max 280 characters).
        image_path: Local path to the image file.

    Returns:
        API response with the tweet ID.
    """
    if len(text) > 280:
        text = text[:277] + "..."

    # Upload the image first
    media_id = await upload_media(access_token, image_path)

    # Post tweet with media
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            TWITTER_TWEET_URL,
            json={
                "text": text,
                "media": {"media_ids": [media_id]},
            },
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
        )
        if response.status_code != 201:
            logger.error(f"Tweet with image failed [{response.status_code}]: {response.text}")
        response.raise_for_status()
        result = response.json()
        tweet_id = result.get("data", {}).get("id")
        logger.info(f"Tweet with image posted: {tweet_id}")
        return result
