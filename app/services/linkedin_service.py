"""
LinkedIn Service — post content via the LinkedIn API.

Uses OAuth 2.0 (3-legged) for user authorization and the
v2 UGC Posts API for creating posts (stable, no version header needed).
"""

import logging
from urllib.parse import urlencode

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# ─── OAuth 2.0 Endpoints ────────────────────────────────────────────────────

LINKEDIN_AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
LINKEDIN_TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
LINKEDIN_USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
LINKEDIN_UGC_URL = "https://api.linkedin.com/v2/ugcPosts"

# Scopes: OpenID profile + ability to post
SCOPES = ["openid", "profile", "w_member_social"]


def generate_oauth_url(state: str) -> str:
    """Generate a LinkedIn OAuth 2.0 authorization URL.

    Args:
        state: Opaque state string (encodes business_id for the callback).

    Returns:
        Authorization URL to redirect the user to.
    """
    callback_url = f"{settings.base_url}/auth/linkedin/callback"

    params = {
        "response_type": "code",
        "client_id": settings.linkedin_client_id,
        "redirect_uri": callback_url,
        "scope": " ".join(SCOPES),
        "state": state,
    }

    return f"{LINKEDIN_AUTH_URL}?{urlencode(params)}"


async def exchange_code_for_token(code: str) -> dict:
    """Exchange an authorization code for an access token.

    Args:
        code: The authorization code from the callback.

    Returns:
        Dict with access_token, expires_in, etc.
    """
    callback_url = f"{settings.base_url}/auth/linkedin/callback"

    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": callback_url,
        "client_id": settings.linkedin_client_id,
        "client_secret": settings.linkedin_client_secret,
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            LINKEDIN_TOKEN_URL,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if response.status_code != 200:
            logger.error(f"LinkedIn token exchange failed [{response.status_code}]: {response.text}")
        response.raise_for_status()
        result = response.json()
        logger.info(f"LinkedIn token exchange successful, expires_in={result.get('expires_in')}")
        return result


async def get_user_info(access_token: str) -> dict:
    """Get the authenticated user's LinkedIn profile.

    Returns:
        Dict with sub (user ID), name, etc.
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(
            LINKEDIN_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if response.status_code != 200:
            logger.warning(f"LinkedIn userinfo failed [{response.status_code}]: {response.text}")
            return {}
        return response.json()


async def post_text(access_token: str, author_urn: str, text: str) -> dict:
    """Publish a text post to LinkedIn using the v2 UGC Posts API.

    Args:
        access_token: The user's OAuth access token.
        author_urn: The author URN, e.g., "urn:li:person:abc123".
        text: Post text content.

    Returns:
        Dict with the post ID.
    """
    payload = {
        "author": author_urn,
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": {
                "shareCommentary": {
                    "text": text,
                },
                "shareMediaCategory": "NONE",
            },
        },
        "visibility": {
            "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC",
        },
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            LINKEDIN_UGC_URL,
            json=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
                "X-Restli-Protocol-Version": "2.0.0",
            },
        )
        if response.status_code not in (200, 201):
            logger.error(f"LinkedIn post failed [{response.status_code}]: {response.text}")
        response.raise_for_status()

        result = response.json()
        post_id = result.get("id", response.headers.get("x-restli-id", ""))
        logger.info(f"LinkedIn post published: {post_id}")
        return {"id": post_id}


async def post_with_link(
    access_token: str,
    author_urn: str,
    text: str,
    link_url: str,
) -> dict:
    """Publish a post with a link to LinkedIn.

    Args:
        access_token: The user's OAuth access token.
        author_urn: The author URN.
        text: Post text content.
        link_url: URL to include (LinkedIn will auto-generate preview).

    Returns:
        Dict with the post ID.
    """
    payload = {
        "author": author_urn,
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": {
                "shareCommentary": {
                    "text": text,
                },
                "shareMediaCategory": "ARTICLE",
                "media": [
                    {
                        "status": "READY",
                        "originalUrl": link_url,
                    },
                ],
            },
        },
        "visibility": {
            "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC",
        },
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            LINKEDIN_UGC_URL,
            json=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
                "X-Restli-Protocol-Version": "2.0.0",
            },
        )
        if response.status_code not in (200, 201):
            logger.error(f"LinkedIn link post failed [{response.status_code}]: {response.text}")
        response.raise_for_status()

        result = response.json()
        post_id = result.get("id", response.headers.get("x-restli-id", ""))
        logger.info(f"LinkedIn link post published: {post_id}")
        return {"id": post_id}


async def register_image_upload(access_token: str, author_urn: str) -> dict:
    """Register an image upload with LinkedIn.

    Returns the upload URL and asset URN needed for the upload.
    """
    payload = {
        "registerUploadRequest": {
            "recipes": ["urn:li:digitalmediaRecipe:feedshare-image"],
            "owner": author_urn,
            "serviceRelationships": [
                {
                    "relationshipType": "OWNER",
                    "identifier": "urn:li:userGeneratedContent",
                }
            ],
        }
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            "https://api.linkedin.com/v2/assets?action=registerUpload",
            json=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
                "X-Restli-Protocol-Version": "2.0.0",
            },
        )
        if response.status_code not in (200, 201):
            logger.error(f"LinkedIn register upload failed [{response.status_code}]: {response.text}")
        response.raise_for_status()

        data = response.json()
        upload_info = data["value"]
        upload_url = upload_info["uploadMechanism"][
            "com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest"
        ]["uploadUrl"]
        asset = upload_info["asset"]

        logger.info(f"LinkedIn upload registered: {asset}")
        return {"upload_url": upload_url, "asset": asset}


async def upload_image(access_token: str, upload_url: str, image_path: str) -> None:
    """Upload an image binary to LinkedIn's upload URL."""
    from pathlib import Path

    file_path = Path(image_path)
    if not file_path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    async with httpx.AsyncClient(timeout=60.0) as client:
        with open(file_path, "rb") as f:
            response = await client.put(
                upload_url,
                content=f.read(),
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/octet-stream",
                },
            )
        if response.status_code not in (200, 201):
            logger.error(f"LinkedIn image upload failed [{response.status_code}]: {response.text}")
        response.raise_for_status()
        logger.info("LinkedIn image uploaded successfully")


async def post_with_image(
    access_token: str,
    author_urn: str,
    text: str,
    image_path: str,
) -> dict:
    """Publish a post with an image to LinkedIn.

    Three-step process: register upload → upload binary → create post.

    Args:
        access_token: The user's OAuth access token.
        author_urn: The author URN.
        text: Post text content.
        image_path: Local path to the image file.

    Returns:
        Dict with the post ID.
    """
    # Step 1: Register upload
    upload_data = await register_image_upload(access_token, author_urn)

    # Step 2: Upload image binary
    await upload_image(access_token, upload_data["upload_url"], image_path)

    # Step 3: Create post with the uploaded media
    payload = {
        "author": author_urn,
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": {
                "shareCommentary": {
                    "text": text,
                },
                "shareMediaCategory": "IMAGE",
                "media": [
                    {
                        "status": "READY",
                        "media": upload_data["asset"],
                    },
                ],
            },
        },
        "visibility": {
            "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC",
        },
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            LINKEDIN_UGC_URL,
            json=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
                "X-Restli-Protocol-Version": "2.0.0",
            },
        )
        if response.status_code not in (200, 201):
            logger.error(f"LinkedIn image post failed [{response.status_code}]: {response.text}")
        response.raise_for_status()

        result = response.json()
        post_id = result.get("id", response.headers.get("x-restli-id", ""))
        logger.info(f"LinkedIn image post published: {post_id}")
        return {"id": post_id}
