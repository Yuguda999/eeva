"""
Webhook Router — receives WhatsApp messages and passes them to the Eeva agent.

This is a thin shell. All intelligence lives in the LangGraph agent.
"""

import logging
import time
import traceback

from fastapi import APIRouter, BackgroundTasks, Request, Response
from sqlalchemy import select, func, delete

from app.config import settings
from app.models.database import async_session, Message, Session, User
from app.services import media_service, whatsapp_service
from app.agents.orchestrator import run_agent

logger = logging.getLogger(__name__)

router = APIRouter()

# Maximum conversation history messages to send to the agent
MAX_HISTORY = 20

# After this many messages, prune old ones (keep only the last MAX_HISTORY)
PRUNE_THRESHOLD = 50

# Maximum retries for agent execution
MAX_RETRIES = 2

# ─── Deduplication Cache ────────────────────────────────────────────────────
# WhatsApp retries webhook delivery if we're slow to ACK. This cache prevents
# the same message from being processed multiple times.
_processed_messages: dict[str, float] = {}  # message_id -> timestamp
_DEDUP_TTL_SECONDS = 300  # 5 minutes


def _is_duplicate(message_id: str | None) -> bool:
    """Check if a message has already been processed. Evicts stale entries."""
    if not message_id:
        return False

    now = time.time()

    # Evict expired entries (keep cache from growing forever)
    stale = [k for k, t in _processed_messages.items() if now - t > _DEDUP_TTL_SECONDS]
    for k in stale:
        del _processed_messages[k]

    if message_id in _processed_messages:
        return True

    _processed_messages[message_id] = now
    return False


# ─── Webhook Verification ───────────────────────────────────────────────────

@router.get("/webhook")
async def verify_webhook(request: Request):
    """Meta sends a GET request to verify the webhook URL."""
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")

    if mode == "subscribe" and token == settings.whatsapp_verify_token:
        logger.info("Webhook verified successfully ✅")
        return Response(content=challenge, media_type="text/plain")

    logger.warning(f"Webhook verification failed: mode={mode}, token={token}")
    return Response(content="Forbidden", status_code=403)


# ─── Webhook Receiver ───────────────────────────────────────────────────────

@router.post("/webhook")
async def receive_webhook(request: Request, background_tasks: BackgroundTasks):
    """Receive incoming WhatsApp messages and process them in the background."""
    try:
        payload = await request.json()
    except Exception:
        return {"status": "ok"}

    messages = whatsapp_service.parse_incoming_webhook(payload)

    if not messages:
        return {"status": "ok"}

    for msg in messages:
        # Deduplicate — WhatsApp retries if we're slow to respond
        if _is_duplicate(msg.message_id):
            logger.info(f"Skipping duplicate message {msg.message_id} from {msg.phone_number}")
            continue

        logger.info(
            f"Received from {msg.phone_number}: "
            f"text={msg.message_text!r}, media_id={msg.media_id}, type={msg.media_type}"
        )
        background_tasks.add_task(
            handle_message,
            phone_number=msg.phone_number,
            name=msg.name,
            text=msg.message_text,
            media_id=msg.media_id,
            media_type=msg.media_type,
        )

    return {"status": "ok"}


# ─── Voice Transcription ────────────────────────────────────────────────────

async def _transcribe_voice(audio_path: str) -> str | None:
    """Transcribe a voice note using Gemini's audio understanding.

    Gemini natively supports audio input, so we send the audio file
    as inline data for transcription.
    """
    try:
        import base64
        import mimetypes
        import pathlib
        from langchain_google_genai import ChatGoogleGenerativeAI
        from langchain_core.messages import HumanMessage

        mime_type, _ = mimetypes.guess_type(audio_path)
        if not mime_type:
            mime_type = "audio/ogg"  # WhatsApp voice notes are typically ogg/opus

        audio_bytes = pathlib.Path(audio_path).read_bytes()
        b64 = base64.b64encode(audio_bytes).decode("utf-8")

        llm = ChatGoogleGenerativeAI(
            model=settings.gemini_vision_model,
            google_api_key=settings.gemini_api_key,
            temperature=0.0,
        )

        message = HumanMessage(content=[
            {
                "type": "media",
                "mime_type": mime_type,
                "data": b64,
            },
            {
                "type": "text",
                "text": (
                    "Transcribe this voice message word for word. "
                    "If it's not in English, transcribe in the original language. "
                    "Return ONLY the transcription, no labels or quotes."
                ),
            },
        ])

        result = await llm.ainvoke([message])
        transcript = result.content.strip()
        logger.info(f"Voice transcription ({len(audio_bytes)} bytes): {transcript[:100]}...")
        return transcript

    except Exception as e:
        logger.error(f"Voice transcription failed: {e}", exc_info=True)
        return None


# ─── Core Message Handler ───────────────────────────────────────────────────

async def handle_message(
    phone_number: str,
    name: str | None,
    text: str | None,
    media_id: str | None,
    media_type: str | None,
):
    """Handle an incoming message — download media, load history, run agent, send response."""
    try:
        # 1. Ensure user and session exist
        user = await _get_or_create_user(phone_number, name)
        session = await _get_or_create_session(user.id)

        # 2. Download media if present
        image_path = None
        voice_transcript = None

        if media_id:
            try:
                downloaded_path = await media_service.download_from_whatsapp(media_id, phone_number)
                logger.info(f"Downloaded media ({media_type}): {downloaded_path}")

                if media_type == "audio":
                    # Voice note → transcribe
                    voice_transcript = await _transcribe_voice(downloaded_path)
                    if voice_transcript:
                        # Use the transcription as the message text
                        text = f"[Voice message] {voice_transcript}"
                        logger.info(f"Voice transcribed for {phone_number}: {text[:80]}")
                    else:
                        text = text or "[Voice message — could not transcribe]"
                else:
                    # Image or other media
                    image_path = downloaded_path
            except Exception as e:
                logger.error(f"Media download failed: {e}")

        # 3. Save incoming message
        await _save_message(session.id, "user", text or "[image]", media_id)

        # 4. Load conversation history
        history = await _get_conversation_history(session.id, limit=MAX_HISTORY)

        # 5. Run the LangGraph agent with retry logic
        response = await _run_agent_with_retry(
            phone_number=phone_number,
            user_name=name,
            text=text,
            image_path=image_path,
            conversation_history=history,
        )

        # 6. Save agent response
        await _save_message(session.id, "assistant", response)

        # 7. Send response via WhatsApp
        await whatsapp_service.send_long_message(phone_number, response)

        # 8. Prune old messages if conversation is getting long
        await _maybe_prune_history(session.id)

    except Exception as e:
        logger.error(f"Error handling message from {phone_number}: {e}", exc_info=True)
        try:
            await whatsapp_service.send_text_message(
                phone_number,
                "😅 Something went wrong. Please try again!"
            )
        except Exception:
            pass


# ─── Agent Retry Logic ──────────────────────────────────────────────────────

async def _run_agent_with_retry(
    phone_number: str,
    user_name: str | None,
    text: str | None,
    image_path: str | None,
    conversation_history: list[dict],
) -> str:
    """Run the agent with retry logic for transient failures."""
    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = await run_agent(
                phone_number=phone_number,
                user_name=user_name,
                text=text,
                image_path=image_path,
                conversation_history=conversation_history,
            )
            return response

        except Exception as e:
            last_error = e
            logger.warning(
                f"Agent attempt {attempt}/{MAX_RETRIES} failed for {phone_number}: {e}"
            )

            if attempt < MAX_RETRIES:
                import asyncio
                await asyncio.sleep(1.0 * attempt)  # Linear backoff

                # On retry, try with less history (might be a token limit issue)
                if len(conversation_history) > 5:
                    conversation_history = conversation_history[-5:]
                    logger.info(f"Retrying with reduced history ({len(conversation_history)} msgs)")

    # All retries failed
    logger.error(
        f"Agent failed after {MAX_RETRIES} attempts for {phone_number}: {last_error}",
        exc_info=True,
    )
    return (
        "😅 I'm having some trouble processing your request right now. "
        "Please try again in a moment!"
    )


# ─── Conversation History Pruning ───────────────────────────────────────────

async def _maybe_prune_history(session_id: int) -> None:
    """Prune old conversation messages if the session has too many.

    Keeps only the last MAX_HISTORY messages, deleting the rest to prevent
    the database from growing unboundedly and keeping LLM context focused.
    """
    async with async_session() as db:
        # Count total messages in this session
        result = await db.execute(
            select(func.count(Message.id)).where(Message.session_id == session_id)
        )
        total = result.scalar() or 0

        if total <= PRUNE_THRESHOLD:
            return  # Not enough to prune

        # Find the ID cutoff — keep the newest MAX_HISTORY messages
        result = await db.execute(
            select(Message.id)
            .where(Message.session_id == session_id)
            .order_by(Message.created_at.desc())
            .limit(MAX_HISTORY)
        )
        keep_ids = [r[0] for r in result.all()]

        if not keep_ids:
            return

        # Delete everything older than the cutoff
        await db.execute(
            delete(Message).where(
                Message.session_id == session_id,
                Message.id.notin_(keep_ids),
            )
        )
        await db.commit()
        pruned_count = total - len(keep_ids)
        logger.info(f"Pruned {pruned_count} old messages from session {session_id} (kept {len(keep_ids)})")


# ─── DB Helpers (minimal, no state machine) ─────────────────────────────────

async def _get_or_create_user(phone_number: str, name: str | None = None) -> User:
    """Get or create a user."""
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


async def _get_or_create_session(user_id: int) -> Session:
    """Get the active session for a user, or create one."""
    async with async_session() as db:
        result = await db.execute(
            select(Session)
            .where(Session.user_id == user_id)
            .order_by(Session.created_at.desc())
            .limit(1)
        )
        session = result.scalar_one_or_none()
        if not session:
            session = Session(user_id=user_id, state="ACTIVE")
            db.add(session)
            await db.commit()
            await db.refresh(session)
        return session


async def _save_message(
    session_id: int, role: str, content: str, media_id: str | None = None
) -> None:
    """Save a message to the conversation history."""
    async with async_session() as db:
        msg = Message(
            session_id=session_id,
            role=role,
            content=content,
            media_id=media_id,
        )
        db.add(msg)
        await db.commit()


async def _get_conversation_history(session_id: int, limit: int = 20) -> list[dict]:
    """Load recent conversation messages for the agent."""
    async with async_session() as db:
        result = await db.execute(
            select(Message)
            .where(Message.session_id == session_id)
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
        messages = result.scalars().all()

    # Reverse to chronological order, exclude the message we just saved
    messages = list(reversed(messages))
    # Skip the last user message (it's the current one, we handle it separately)
    if messages and messages[-1].role == "user":
        messages = messages[:-1]

    return [{"role": m.role, "content": m.content} for m in messages]
