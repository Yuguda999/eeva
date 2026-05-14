"""
Instagram Service — publish content via the Instagram Graph API.

Instagram content publishing requires:
1. An Instagram Business or Creator account
2. Linked to a Facebook Page
3. A Page access token with instagram_content_publish permission

Publishing flow (two-step):
1. Create a media container (image_url + caption)
2. Publish the container

Note: Instagram API requires images at publicly accessible URLs.
Direct file upload is NOT supported — use a hosted URL.
"""

import logging
import asyncio

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

GRAPH_API_BASE = f"https://graph.facebook.com/{settings.whatsapp_api_version}"


async def get_instagram_account_id(page_access_token: str, page_id: str) -> str | None:
    """Discover the Instagram Business account linked to a Facebook Page.

    Args:
        page_access_token: The Page access token.
        page_id: The Facebook Page ID.

    Returns:
        Instagram Business Account ID, or None if not linked.
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(
            f"{GRAPH_API_BASE}/{page_id}",
            params={
                "fields": "instagram_business_account",
                "access_token": page_access_token,
            },
        )
        if response.status_code != 200:
            logger.error(f"Failed to get IG account [{response.status_code}]: {response.text}")
            return None

        data = response.json()
        ig_account = data.get("instagram_business_account", {})
        ig_id = ig_account.get("id")
        if ig_id:
            logger.info(f"Found Instagram Business Account: {ig_id}")
        else:
            logger.warning(f"No Instagram Business Account linked to Page {page_id}")
        return ig_id


async def post_photo(
    access_token: str,
    ig_user_id: str,
    image_url: str,
    caption: str = "",
) -> dict:
    """Publish a photo post to Instagram.

    Two-step process:
    1. Create media container with image URL
    2. Publish the container

    Args:
        access_token: Page access token with instagram_content_publish.
        ig_user_id: Instagram Business Account ID.
        image_url: Publicly accessible URL of the image.
        caption: Post caption (supports hashtags, emojis, mentions).

    Returns:
        API response with the published media ID.
    """
    async with httpx.AsyncClient(timeout=60.0) as client:
        # Step 1: Create media container
        container_params = {
            "image_url": image_url,
            "access_token": access_token,
        }
        if caption:
            container_params["caption"] = caption

        response = await client.post(
            f"{GRAPH_API_BASE}/{ig_user_id}/media",
            data=container_params,
        )
        if response.status_code != 200:
            logger.error(f"IG container creation failed [{response.status_code}]: {response.text}")
            response.raise_for_status()

        container_id = response.json().get("id")
        logger.info(f"Instagram media container created: {container_id}")

        # Wait for container to be ready (Instagram processes async)
        await asyncio.sleep(5)

        # Step 2: Publish the container
        response = await client.post(
            f"{GRAPH_API_BASE}/{ig_user_id}/media_publish",
            data={
                "creation_id": container_id,
                "access_token": access_token,
            },
        )
        if response.status_code != 200:
            logger.error(f"IG publish failed [{response.status_code}]: {response.text}")
            response.raise_for_status()

        result = response.json()
        media_id = result.get("id")
        logger.info(f"Instagram photo published: {media_id}")
        return result


async def post_carousel(
    access_token: str,
    ig_user_id: str,
    image_urls: list[str],
    caption: str = "",
) -> dict:
    """Publish a carousel (multi-image) post to Instagram.

    Args:
        access_token: Page access token.
        ig_user_id: Instagram Business Account ID.
        image_urls: List of publicly accessible image URLs (2-10 images).
        caption: Post caption.

    Returns:
        API response with the published media ID.
    """
    if len(image_urls) < 2:
        raise ValueError("Carousel requires at least 2 images.")
    if len(image_urls) > 10:
        image_urls = image_urls[:10]

    async with httpx.AsyncClient(timeout=60.0) as client:
        # Step 1: Create child containers for each image
        child_ids = []
        for url in image_urls:
            response = await client.post(
                f"{GRAPH_API_BASE}/{ig_user_id}/media",
                data={
                    "image_url": url,
                    "is_carousel_item": "true",
                    "access_token": access_token,
                },
            )
            if response.status_code != 200:
                logger.error(f"IG carousel child failed [{response.status_code}]: {response.text}")
                response.raise_for_status()
            child_ids.append(response.json()["id"])

        await asyncio.sleep(5)

        # Step 2: Create carousel container
        response = await client.post(
            f"{GRAPH_API_BASE}/{ig_user_id}/media",
            data={
                "media_type": "CAROUSEL",
                "children": ",".join(child_ids),
                "caption": caption,
                "access_token": access_token,
            },
        )
        if response.status_code != 200:
            logger.error(f"IG carousel container failed [{response.status_code}]: {response.text}")
            response.raise_for_status()

        container_id = response.json()["id"]
        await asyncio.sleep(5)

        # Step 3: Publish
        response = await client.post(
            f"{GRAPH_API_BASE}/{ig_user_id}/media_publish",
            data={
                "creation_id": container_id,
                "access_token": access_token,
            },
        )
        if response.status_code != 200:
            logger.error(f"IG carousel publish failed [{response.status_code}]: {response.text}")
            response.raise_for_status()

        result = response.json()
        logger.info(f"Instagram carousel published: {result.get('id')}")
        return result


async def post_reel(
    access_token: str,
    ig_user_id: str,
    video_url: str,
    caption: str = "",
    share_to_feed: bool = True,
) -> dict:
    """Publish a Reel to Instagram.

    Args:
        access_token: Page access token.
        ig_user_id: Instagram Business Account ID.
        video_url: Publicly accessible URL of the video.
        caption: Reel caption.
        share_to_feed: Whether to also share to the feed.

    Returns:
        API response with the published media ID.
    """
    async with httpx.AsyncClient(timeout=120.0) as client:
        # Step 1: Create reel container
        response = await client.post(
            f"{GRAPH_API_BASE}/{ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "share_to_feed": str(share_to_feed).lower(),
                "access_token": access_token,
            },
        )
        if response.status_code != 200:
            logger.error(f"IG reel container failed [{response.status_code}]: {response.text}")
            response.raise_for_status()

        container_id = response.json()["id"]
        logger.info(f"Reel container created: {container_id}")

        # Wait longer for video processing
        await asyncio.sleep(15)

        # Step 2: Publish
        response = await client.post(
            f"{GRAPH_API_BASE}/{ig_user_id}/media_publish",
            data={
                "creation_id": container_id,
                "access_token": access_token,
            },
        )
        if response.status_code != 200:
            logger.error(f"IG reel publish failed [{response.status_code}]: {response.text}")
            response.raise_for_status()

        result = response.json()
        logger.info(f"Instagram reel published: {result.get('id')}")
        return result
