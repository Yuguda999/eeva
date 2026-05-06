"""
WhatsApp Service — send messages via WhatsApp Cloud API.
"""

import logging

import httpx

from app.config import settings
from app.models.schemas import WhatsAppMessage

logger = logging.getLogger(__name__)


WHATSAPP_API_URL = (
    f"https://graph.facebook.com/{settings.whatsapp_api_version}"
    f"/{settings.whatsapp_phone_number_id}/messages"
)

HEADERS = {
    "Authorization": f"Bearer {settings.whatsapp_access_token}",
    "Content-Type": "application/json",
}


async def send_text_message(phone_number: str, text: str) -> dict:
    """Send a text message to a WhatsApp user.
    
    Args:
        phone_number: Recipient's phone number (with country code, no +).
        text: Message text to send.
        
    Returns:
        WhatsApp API response dict.
    """
    payload = {
        "messaging_product": "whatsapp",
        "to": phone_number,
        "type": "text",
        "text": {"body": text},
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            response = await client.post(
                WHATSAPP_API_URL,
                headers=HEADERS,
                json=payload,
            )
            response.raise_for_status()
            result = response.json()
            logger.info(f"Sent message to {phone_number}: {text[:50]}...")
            return result
        except httpx.HTTPStatusError as e:
            logger.error(f"WhatsApp API error: {e.response.status_code} — {e.response.text}")
            raise
        except Exception as e:
            logger.error(f"Failed to send message: {e}")
            raise


async def send_image_message(
    phone_number: str,
    image_path: str,
    caption: str = "",
) -> dict:
    """Send an image message to a WhatsApp user.

    Uploads the image to WhatsApp's media endpoint first, then sends it.

    Args:
        phone_number: Recipient's phone number.
        image_path: Local file path to the image.
        caption: Optional caption text for the image.

    Returns:
        WhatsApp API response dict.
    """
    import mimetypes
    from pathlib import Path

    file_path = Path(image_path)
    if not file_path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    mime_type = mimetypes.guess_type(str(file_path))[0] or "image/png"

    # Step 1: Upload media to WhatsApp
    upload_url = (
        f"https://graph.facebook.com/{settings.whatsapp_api_version}"
        f"/{settings.whatsapp_phone_number_id}/media"
    )

    async with httpx.AsyncClient(timeout=30.0) as client:
        # Upload the image file
        with open(file_path, "rb") as f:
            upload_response = await client.post(
                upload_url,
                headers={"Authorization": f"Bearer {settings.whatsapp_access_token}"},
                data={"messaging_product": "whatsapp", "type": mime_type},
                files={"file": (file_path.name, f, mime_type)},
            )
        upload_response.raise_for_status()
        media_id = upload_response.json().get("id")
        logger.info(f"Uploaded media {file_path.name}: {media_id}")

        # Step 2: Send image message
        payload = {
            "messaging_product": "whatsapp",
            "to": phone_number,
            "type": "image",
            "image": {"id": media_id},
        }
        if caption:
            payload["image"]["caption"] = caption

        response = await client.post(
            WHATSAPP_API_URL,
            headers=HEADERS,
            json=payload,
        )
        response.raise_for_status()
        result = response.json()
        logger.info(f"Sent image to {phone_number}: {file_path.name}")
        return result


async def send_long_message(phone_number: str, text: str, max_length: int = 4096) -> list[dict]:
    """Send a long message, splitting into chunks if necessary.
    
    WhatsApp has a 4096 character limit per message.
    """
    if len(text) <= max_length:
        return [await send_text_message(phone_number, text)]

    # Split at newlines or sentences
    results = []
    chunks = []
    current_chunk = ""

    for line in text.split("\n"):
        if len(current_chunk) + len(line) + 1 > max_length:
            if current_chunk:
                chunks.append(current_chunk)
            current_chunk = line
        else:
            current_chunk = current_chunk + "\n" + line if current_chunk else line

    if current_chunk:
        chunks.append(current_chunk)

    for chunk in chunks:
        result = await send_text_message(phone_number, chunk)
        results.append(result)

    return results


async def send_button_message(
    phone_number: str,
    body: str,
    buttons: list[dict],
    header: str | None = None,
    footer: str | None = None,
) -> dict:
    """Send an interactive message with reply buttons (max 3 buttons).
    
    Args:
        phone_number: Recipient phone number.
        body: Main message body text.
        buttons: List of dicts with 'id' and 'title' keys. Max 3 buttons, title max 20 chars.
        header: Optional header text.
        footer: Optional footer text.
    """
    action_buttons = [
        {"type": "reply", "reply": {"id": btn["id"], "title": btn["title"][:20]}}
        for btn in buttons[:3]
    ]

    interactive = {
        "type": "button",
        "body": {"text": body},
        "action": {"buttons": action_buttons},
    }

    if header:
        interactive["header"] = {"type": "text", "text": header}
    if footer:
        interactive["footer"] = {"text": footer}

    payload = {
        "messaging_product": "whatsapp",
        "to": phone_number,
        "type": "interactive",
        "interactive": interactive,
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            response = await client.post(WHATSAPP_API_URL, headers=HEADERS, json=payload)
            response.raise_for_status()
            result = response.json()
            logger.info(f"Sent button message to {phone_number}")
            return result
        except httpx.HTTPStatusError as e:
            logger.error(f"WhatsApp button API error: {e.response.status_code} — {e.response.text}")
            raise


async def send_list_message(
    phone_number: str,
    body: str,
    button_text: str,
    sections: list[dict],
    header: str | None = None,
    footer: str | None = None,
) -> dict:
    """Send an interactive list message with selectable options.
    
    Args:
        phone_number: Recipient phone number.
        body: Main message body text.
        button_text: Text on the list open button (max 20 chars).
        sections: List of section dicts, each with 'title' and 'rows'.
                  Each row has 'id', 'title' (max 24 chars), and optional 'description'.
        header: Optional header text.
        footer: Optional footer text.
    """
    interactive = {
        "type": "list",
        "body": {"text": body},
        "action": {
            "button": button_text[:20],
            "sections": sections,
        },
    }

    if header:
        interactive["header"] = {"type": "text", "text": header}
    if footer:
        interactive["footer"] = {"text": footer}

    payload = {
        "messaging_product": "whatsapp",
        "to": phone_number,
        "type": "interactive",
        "interactive": interactive,
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            response = await client.post(WHATSAPP_API_URL, headers=HEADERS, json=payload)
            response.raise_for_status()
            result = response.json()
            logger.info(f"Sent list message to {phone_number}")
            return result
        except httpx.HTTPStatusError as e:
            logger.error(f"WhatsApp list API error: {e.response.status_code} — {e.response.text}")
            raise


def parse_incoming_webhook(payload: dict) -> list[WhatsAppMessage]:
    """Parse an incoming WhatsApp webhook payload into structured messages.
    
    WhatsApp sends webhook events in a nested format:
    {
        "entry": [{
            "changes": [{
                "value": {
                    "messages": [...],
                    "contacts": [...]
                }
            }]
        }]
    }
    
    Returns:
        List of parsed WhatsAppMessage objects.
    """
    messages = []

    try:
        entries = payload.get("entry", [])
        for entry in entries:
            changes = entry.get("changes", [])
            for change in changes:
                value = change.get("value", {})
                wa_messages = value.get("messages", [])
                contacts = value.get("contacts", [])

                # Build a contact name lookup
                contact_names = {}
                for contact in contacts:
                    wa_id = contact.get("wa_id", "")
                    name = contact.get("profile", {}).get("name", "")
                    contact_names[wa_id] = name

                for msg in wa_messages:
                    phone = msg.get("from", "")
                    msg_type = msg.get("type", "")
                    msg_id = msg.get("id", "")
                    timestamp = msg.get("timestamp", "")
                    name = contact_names.get(phone, None)

                    parsed = WhatsAppMessage(
                        phone_number=phone,
                        name=name,
                        message_id=msg_id,
                        timestamp=timestamp,
                    )

                    if msg_type == "text":
                        parsed.message_text = msg.get("text", {}).get("body", "")

                    elif msg_type == "image":
                        parsed.media_id = msg.get("image", {}).get("id")
                        parsed.media_type = "image"
                        # Image may have a caption
                        caption = msg.get("image", {}).get("caption", "")
                        if caption:
                            parsed.message_text = caption

                    elif msg_type == "video":
                        parsed.media_id = msg.get("video", {}).get("id")
                        parsed.media_type = "video"

                    elif msg_type == "document":
                        parsed.media_id = msg.get("document", {}).get("id")
                        parsed.media_type = "document"

                    elif msg_type == "audio":
                        parsed.media_id = msg.get("audio", {}).get("id")
                        parsed.media_type = "audio"
                        # Voice notes may have a caption (rare but possible)
                        caption = msg.get("audio", {}).get("caption", "")
                        if caption:
                            parsed.message_text = caption

                    elif msg_type == "interactive":
                        # User tapped a button or selected from a list
                        interactive = msg.get("interactive", {})
                        interactive_type = interactive.get("type", "")

                        if interactive_type == "button_reply":
                            parsed.message_text = interactive.get("button_reply", {}).get("id", "")
                        elif interactive_type == "list_reply":
                            parsed.message_text = interactive.get("list_reply", {}).get("id", "")

                    messages.append(parsed)

    except Exception as e:
        logger.error(f"Failed to parse webhook payload: {e}")

    return messages
