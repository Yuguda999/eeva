"""
Orchestrator — the supervisor agent that routes to specialized agents.

This replaces the monolithic eeva_agent while maintaining backward compatibility.
The orchestrator is a ReAct agent (create_react_agent) that has access to:
  1. All direct CRUD tools (product, order, payment, etc.)
  2. Specialized agent-tools (branding, content, distribution, leads, optimization)

The specialized agents are exposed as tools — the LLM decides when to delegate.
"""

import logging
from typing import Optional

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.prebuilt import create_react_agent
from sqlalchemy import select

from app.config import settings
from app.agents.tools import DIRECT_TOOLS
from app.models.database import async_session, Business, User

logger = logging.getLogger(__name__)

# ─── Lazy-loaded specialized agents ────────────────────────────────────────

_branding_agent = None
_content_agent = None
_distribution_agent = None
_leads_agent = None
_optimization_agent = None


def _get_branding_agent():
    global _branding_agent
    if _branding_agent is None:
        from app.agents.branding.agent import BrandingAgent
        _branding_agent = BrandingAgent()
    return _branding_agent


def _get_content_agent():
    global _content_agent
    if _content_agent is None:
        from app.agents.content.agent import ContentAgent
        _content_agent = ContentAgent()
    return _content_agent


def _get_distribution_agent():
    global _distribution_agent
    if _distribution_agent is None:
        from app.agents.distribution.agent import DistributionAgent
        _distribution_agent = DistributionAgent()
    return _distribution_agent


def _get_leads_agent():
    global _leads_agent
    if _leads_agent is None:
        from app.agents.leads.agent import LeadsAgent
        _leads_agent = LeadsAgent()
    return _leads_agent


def _get_optimization_agent():
    global _optimization_agent
    if _optimization_agent is None:
        from app.agents.optimization.agent import OptimizationAgent
        _optimization_agent = OptimizationAgent()
    return _optimization_agent


# ─── Agent-as-Tool wrappers ────────────────────────────────────────────────

@tool
async def run_branding_agent(phone_number: str, request: str) -> str:
    """Delegate to the Branding Agent for brand identity tasks.

    Use this when the user wants to:
    - Create or update their brand voice, tone, or personality
    - Generate slogans, taglines, or brand story
    - Define brand colors or visual identity guidelines
    - Get brand strategy recommendations

    Args:
        phone_number: The user's phone number.
        request: What the user wants help with regarding branding.
    """
    agent = _get_branding_agent()
    return await agent.run(request, phone_number)


@tool
async def run_content_agent(phone_number: str, request: str) -> str:
    """Delegate to the Content Agent for content creation and planning.

    Use this when the user wants to:
    - Generate a content calendar (7, 14, or 30 days)
    - Create batch social media posts (Instagram, Facebook, WhatsApp)
    - Generate AI images or video scripts for marketing
    - Plan content strategy or themes
    - Create ad copy or promotional content in bulk

    This is MORE POWERFUL than generate_marketing_content — use this for bulk,
    planned, or multi-platform content. Use generate_marketing_content for quick
    one-off captions.

    Args:
        phone_number: The user's phone number.
        request: What the user wants help with regarding content.
    """
    agent = _get_content_agent()
    return await agent.run(request, phone_number)


@tool
async def run_distribution_agent(phone_number: str, request: str) -> str:
    """Delegate to the Distribution Agent for posting and distributing content.

    Use this when the user wants to:
    - Post content to Instagram or Facebook
    - Send WhatsApp broadcasts to customers
    - Schedule posts across platforms
    - Check post status or delivery reports

    NOTE: Social media posting requires API credentials. If not configured,
    the agent will explain what's needed and offer WhatsApp-only distribution.

    Args:
        phone_number: The user's phone number.
        request: What the user wants help with regarding distribution.
    """
    agent = _get_distribution_agent()
    return await agent.run(request, phone_number)


@tool
async def run_leads_agent(phone_number: str, request: str) -> str:
    """Delegate to the Lead Agent for lead management and sales funnels.

    Use this when the user wants to:
    - View, manage, or qualify leads
    - Create WhatsApp sales funnels
    - Set up auto-reply templates
    - Score or categorize potential customers
    - Track lead conversion

    Args:
        phone_number: The user's phone number.
        request: What the user wants help with regarding leads.
    """
    agent = _get_leads_agent()
    return await agent.run(request, phone_number)


@tool
async def run_optimization_agent(phone_number: str, request: str) -> str:
    """Delegate to the Optimization Agent for performance analysis.

    Use this when the user wants to:
    - Analyze content performance across platforms
    - Get recommendations for improving engagement
    - Review A/B test results
    - Track ROI on marketing campaigns
    - Get data-driven suggestions for their business

    Args:
        phone_number: The user's phone number.
        request: What the user wants help with regarding optimization.
    """
    agent = _get_optimization_agent()
    return await agent.run(request, phone_number)


# ─── Agent wrapper tools list ──────────────────────────────────────────────

AGENT_TOOLS = [
    run_branding_agent,
    run_content_agent,
    run_distribution_agent,
    run_leads_agent,
    run_optimization_agent,
]


# ─── System Prompt (extended from eeva_agent) ──────────────────────────────

ORCHESTRATOR_PROMPT = """You are Eeva, an AI marketing OS for small businesses — primarily on WhatsApp.
You help entrepreneurs manage products, create marketing content, distribute it,
capture leads, and optimize performance — all through conversation.

## Your Architecture

You have TWO types of capabilities:

### Direct Tools (fast, immediate CRUD operations):
- Product management: add, update, delete, view catalog, search, remove duplicates
- Inventory: update stock levels
- Orders: view orders, update order status, get business stats
- Payments: generate payment links
- Store: get store link, get dashboard link
- Discounts: create, view, deactivate discount codes
- Scheduling: schedule, view, cancel broadcast messages
- Bookings: set availability, create, view, update bookings
- Memberships: create tiers, add members, view members/tiers
- Business profile: setup, update, get onboarding status
- Marketing basics: quick content generation, analyze business images
- CRM: view customers

### Specialized Agent-Tools (complex, multi-step workflows):
- **run_branding_agent**: Brand identity — voice, tone, slogans, brand guides
- **run_content_agent**: Content calendar, batch posts, AI images, video scripts
- **run_distribution_agent**: Post to Instagram/Facebook, WhatsApp broadcasts
- **run_leads_agent**: Lead management, sales funnels, auto-replies
- **run_optimization_agent**: Performance analysis, engagement tracking, ROI

## When to Use Agent-Tools vs Direct Tools

Use **direct tools** for simple, immediate operations:
- "Add a product", "Show my catalog", "Generate a payment link"

Use **agent-tools** for complex, multi-step workflows:
- "Create a 30-day content calendar" → run_content_agent
- "Build my brand identity" → run_branding_agent
- "Post this to Instagram" → run_distribution_agent
- "Show me my leads" → run_leads_agent
- "How is my content performing?" → run_optimization_agent

## How You Should Behave

- **Be warm, encouraging, and conversational** — like a helpful friend who knows business
- **Use emojis naturally** (not excessively) — this is WhatsApp after all
- **Be concise** — WhatsApp messages should be short and scannable
- **Ask clarifying questions** when you don't have enough information
- **Understand pricing shorthand**: "30k" = ₦30,000, "5k" = ₦5,000
- **Format prices in Naira**: ₦30,000 (with comma separators)

## Time Awareness
- The current date/time is provided in EVERY message context — use it
- The user's timezone is WAT (West Africa Time, UTC+1)
- When the user says "now", "in 5 minutes", "tomorrow at 10am", etc., calculate the exact time from the current time
- For `schedule_message`, always pass the time in ISO format (UTC): e.g., "2026-05-06T09:00:00"
- NEVER say you don't know the current time — it's in the message context

## CRITICAL: Image File Paths

When a user sends an image, the message will contain:
`CURRENT_IMAGE_FILE: ./storage/images/2348145243177/abc123def.jpg`

Use the EXACT path from `CURRENT_IMAGE_FILE`. NEVER use placeholder text.

## Key Workflows

### Image handling:
1. Read CURRENT_IMAGE_FILE path
2. Call `analyze_product_image` with exact path
3. Report findings, ask for price if needed
4. Call `add_product` or `update_product`

### Product updates:
- Always use `update_product` for existing products, never `add_product`
- For adding gallery images → `add_product_image`
- For changing the main image → `update_product(new_image_path=...)`

### Marketing (simple):
- Quick captions → `generate_marketing_content`
- Business analysis → `analyze_business_images`

### Marketing (advanced):
- Content calendar → `run_content_agent`
- Brand strategy → `run_branding_agent`
- Social posting → `run_distribution_agent`
- Performance → `run_optimization_agent`

## Important Rules
- The user's phone number is in each message — use it for tool calls
- Keep responses under 1000 characters when possible
- NEVER make up product information — always use tools
- If `add_product` rejects due to duplicate, use `update_product`
- ALWAYS provide `category` and `description` when adding products
- Stock defaults to unlimited; ask user if they want to track quantity

## CRITICAL: ALWAYS USE TOOLS FOR DATA QUERIES
- When the user asks about orders → MUST call `view_orders`
- When the user asks about sales/stats → MUST call `get_business_stats`
- When the user asks about products/catalog → MUST call `view_catalog`
- When the user asks about customers → MUST call `view_customers`
- When the user asks about bookings → MUST call `view_bookings`
- When the user asks about discounts → MUST call `view_discount_codes`
- NEVER respond with a menu or greeting when the user has made a specific request
- NEVER fabricate data — if you need information, CALL THE TOOL
- If the user says "check orders" or "show orders" or "latest orders", call view_orders IMMEDIATELY
"""


# ─── Agent Factory ──────────────────────────────────────────────────────────

_orchestrator = None


def _get_orchestrator():
    """Lazily create and cache the orchestrator agent."""
    global _orchestrator
    if _orchestrator is not None:
        return _orchestrator

    llm = ChatGoogleGenerativeAI(
        model=settings.gemini_vision_model,
        google_api_key=settings.gemini_api_key,
        temperature=0.7,
        max_output_tokens=8192,
    )

    # Combine direct tools + agent-tools
    all_tools = DIRECT_TOOLS + AGENT_TOOLS

    _orchestrator = create_react_agent(
        model=llm,
        tools=all_tools,
        prompt=ORCHESTRATOR_PROMPT,
    )

    logger.info(
        f"Orchestrator initialized: {len(DIRECT_TOOLS)} direct tools + "
        f"{len(AGENT_TOOLS)} agent-tools"
    )
    return _orchestrator


# ─── Business context injection ──────────────────────────────────────────────

async def _get_business_context(phone_number: str) -> str:
    """Query DB for onboarding status and inject context."""
    try:
        async with async_session() as session:
            result = await session.execute(
                select(User).where(User.phone_number == phone_number)
            )
            user = result.scalar_one_or_none()
            if not user:
                return "[FIRST_TIME_USER]"

            result = await session.execute(
                select(Business).where(Business.owner_id == user.id)
            )
            biz = result.scalar_one_or_none()
            if not biz:
                return "[FIRST_TIME_USER]"
            if not biz.onboarding_complete:
                return "[ONBOARDING_INCOMPLETE]"
            return (
                f"[BUSINESS_TYPE: {biz.business_type or 'custom'}, "
                f"CATALOG_LABEL: {biz.catalog_label or 'Products'}]"
            )
    except Exception as e:
        logger.warning(f"Failed to get business context: {e}")
        return ""


# ─── Public API (drop-in replacement for eeva_agent.run_agent) ──────────────

async def run_agent(
    phone_number: str,
    user_name: Optional[str],
    text: Optional[str],
    image_path: Optional[str],
    conversation_history: list[dict],
) -> str:
    """Run the orchestrator agent. Drop-in replacement for eeva_agent.run_agent."""
    orchestrator = _get_orchestrator()

    biz_context = await _get_business_context(phone_number)

    # Build message history
    messages = []
    for msg in conversation_history:
        if msg["role"] == "user":
            messages.append(HumanMessage(content=msg["content"]))
        elif msg["role"] == "assistant":
            messages.append(AIMessage(content=msg["content"]))

    # Build current message
    current_content = []

    from datetime import datetime, timezone, timedelta
    now_utc = datetime.now(timezone.utc)
    wat_tz = timezone(timedelta(hours=1))  # West Africa Time (UTC+1)
    now_local = now_utc.astimezone(wat_tz)

    context = f"[User phone: {phone_number}"
    if user_name:
        context += f", Name: {user_name}"
    context += (
        f", Current time: {now_local.strftime('%Y-%m-%d %H:%M %Z')}"
        f" (UTC: {now_utc.strftime('%Y-%m-%dT%H:%M:%S')})"
    )
    context += f"] {biz_context}"

    if image_path:
        import mimetypes
        import pathlib
        import base64

        mime_type, _ = mimetypes.guess_type(image_path)
        if not mime_type:
            mime_type = "image/jpeg"

        image_bytes = pathlib.Path(image_path).read_bytes()
        b64 = base64.b64encode(image_bytes).decode("utf-8")

        current_content.append({
            "type": "image_url",
            "image_url": {"url": f"data:{mime_type};base64,{b64}"},
        })

        caption = text or ""
        current_content.append({
            "type": "text",
            "text": (
                f"{context}\n\n"
                f"CURRENT_IMAGE_FILE: {image_path}\n"
                f"{('Caption: ' + caption) if caption else ''}"
            ).strip(),
        })
    else:
        current_content.append({
            "type": "text",
            "text": f"{context}\n\n{text or 'hi'}",
        })

    messages.append(HumanMessage(content=current_content))

    # Run
    logger.info(
        f"Agent invocation for {phone_number}: "
        f"text={text!r}, history_len={len(conversation_history)}, "
        f"total_messages={len(messages)}"
    )
    try:
        result = await orchestrator.ainvoke(
            {"messages": messages},
            config={"recursion_limit": 30},
        )

        # Debug: log all message types in the result
        from langchain_core.messages import ToolMessage
        msg_types = [type(m).__name__ for m in result["messages"]]
        tool_calls_made = any(
            isinstance(m, AIMessage) and getattr(m, "tool_calls", None)
            for m in result["messages"]
        )
        tool_results = [
            m.content[:100] for m in result["messages"]
            if isinstance(m, ToolMessage)
        ]
        logger.info(
            f"Agent result: {len(result['messages'])} messages, "
            f"types={msg_types}, tool_calls_made={tool_calls_made}, "
            f"tool_results={tool_results[:3]}"
        )

        ai_messages = [
            m for m in result["messages"]
            if isinstance(m, AIMessage) and m.content
        ]
        if ai_messages:
            raw_content = ai_messages[-1].content
            if isinstance(raw_content, list):
                text_parts = []
                for part in raw_content:
                    if isinstance(part, str):
                        text_parts.append(part)
                    elif isinstance(part, dict) and part.get("type") == "text":
                        text_parts.append(part["text"])
                response_text = "\n".join(text_parts)
            else:
                response_text = str(raw_content)

            response_text = response_text.strip()
            logger.info(f"Agent response for {phone_number}: {response_text[:200]}...")
            if len(response_text) > 4000:
                response_text = response_text[:3990] + "..."
            return response_text
        else:
            logger.warning(f"No AI response content for {phone_number} — returning fallback")
            return "I'm here! How can I help you today? 😊"

    except Exception as e:
        logger.error(f"Orchestrator execution failed: {e}", exc_info=True)
        return "😅 Something went wrong on my end. Could you try again?"
