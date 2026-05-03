"""
Paystack Service — payment link generation and verification.
"""

import logging
import uuid

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

PAYSTACK_BASE = "https://api.paystack.co"
HEADERS = {
    "Authorization": f"Bearer {settings.paystack_secret_key}",
    "Content-Type": "application/json",
}


async def initialize_transaction(
    amount: float,
    email: str,
    reference: str | None = None,
    metadata: dict | None = None,
    callback_url: str | None = None,
) -> dict:
    """Initialize a Paystack transaction and get a payment link.
    
    Args:
        amount: Amount in Naira (will be converted to kobo).
        email: Customer email.
        reference: Unique payment reference.
        metadata: Additional data (product info, order ID, etc.).
        callback_url: URL to redirect after payment.
    
    Returns:
        Dict with 'authorization_url', 'access_code', 'reference'.
    """
    if not reference:
        reference = f"ava_{uuid.uuid4().hex[:12]}"

    if not callback_url:
        callback_url = f"{settings.base_url}/paystack/callback"

    payload = {
        "amount": int(amount * 100),  # Convert to kobo
        "email": email,
        "reference": reference,
        "callback_url": callback_url,
        "metadata": metadata or {},
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            response = await client.post(
                f"{PAYSTACK_BASE}/transaction/initialize",
                headers=HEADERS,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

            if data.get("status"):
                result = data["data"]
                logger.info(f"Paystack transaction initialized: {result['reference']}")
                return result
            else:
                logger.error(f"Paystack error: {data.get('message')}")
                raise Exception(f"Paystack: {data.get('message')}")

        except httpx.HTTPStatusError as e:
            logger.error(f"Paystack API error: {e.response.status_code} — {e.response.text}")
            raise
        except Exception as e:
            logger.error(f"Failed to initialize Paystack transaction: {e}")
            raise


async def verify_transaction(reference: str) -> dict:
    """Verify a Paystack transaction status.
    
    Returns:
        Transaction data including status, amount, customer info.
    """
    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            response = await client.get(
                f"{PAYSTACK_BASE}/transaction/verify/{reference}",
                headers=HEADERS,
            )
            response.raise_for_status()
            data = response.json()

            if data.get("status"):
                logger.info(f"Paystack verify: {reference} → {data['data']['status']}")
                return data["data"]
            else:
                logger.error(f"Paystack verify error: {data.get('message')}")
                raise Exception(f"Paystack: {data.get('message')}")

        except Exception as e:
            logger.error(f"Failed to verify transaction {reference}: {e}")
            raise
