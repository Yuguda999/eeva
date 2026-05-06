"""
Content Agent — generates content calendars and social media posts.

Workflow: gather_context → load_brand → interpret_request → generate_content → save_calendar → respond

Uses the LLM to understand the user's intent — no keyword matching.
"""

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph

from app.agents.base import BaseAgent, get_business_for_phone, get_brand_assets
from app.agents.content.state import ContentState
from app.agents.content.prompts import CONTENT_CALENDAR_PROMPT

logger = logging.getLogger(__name__)

# ─── LLM-powered intent extraction prompt ─────────────────────────────────

INTERPRET_REQUEST_PROMPT = """You are a request interpreter for a content management system.
Analyze the user's request and extract structured parameters.

User request: "{query}"

Return a JSON object with:
{{
  "num_days": <integer, how many days of content to generate. Default 7 if unspecified>,
  "platforms": <list of strings, which social platforms to target. Options: "instagram", "facebook", "whatsapp", "tiktok", "twitter". Default ["instagram", "whatsapp"] if unspecified>,
  "content_focus": <string, any specific topic/product/theme the user wants to focus on, or null if none>,
  "content_style": <string, any specific style preference like "funny", "educational", "promotional", or null if none>
}}

Interpret naturally — for example:
- "create posts for the next month" → num_days: 30
- "I need content for two weeks across all platforms" → num_days: 14, platforms: all
- "make me some Instagram reels about my shoes" → platforms: ["instagram"], content_focus: "shoes"
- "give me a week of WhatsApp broadcasts" → num_days: 7, platforms: ["whatsapp"]

Only return the JSON, nothing else.
"""


class ContentAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="Content",
            description="Generates content calendars, batch posts, AI image prompts, and video scripts",
        )

    def _build_graph(self):
        graph = StateGraph(ContentState)

        graph.add_node("gather_context", self._gather_context)
        graph.add_node("load_brand", self._load_brand)
        graph.add_node("interpret_request", self._interpret_request)
        graph.add_node("generate_content", self._generate_content)
        graph.add_node("save_calendar", self._save_calendar)
        graph.add_node("format_response", self._format_response)

        graph.set_entry_point("gather_context")
        graph.add_edge("gather_context", "load_brand")
        graph.add_edge("load_brand", "interpret_request")
        graph.add_edge("interpret_request", "generate_content")
        graph.add_edge("generate_content", "save_calendar")
        graph.add_edge("save_calendar", "format_response")
        graph.add_edge("format_response", END)

        return graph.compile()

    def _create_initial_state(self, query, phone_number, context):
        return {
            "query": query,
            "phone_number": phone_number,
            "num_days": 7,  # sensible default, will be overridden by LLM
            "platforms": ["instagram", "whatsapp"],  # will be overridden by LLM
            "response": "",
        }

    def _extract_response(self, final_state):
        return final_state.get("response", "Content generation complete!")

    # ─── Nodes ──────────────────────────────────────────────────────────

    async def _gather_context(self, state: ContentState) -> dict:
        """Fetch business info and products."""
        from sqlalchemy import select
        from app.models.database import async_session, Product

        business = await get_business_for_phone(state["phone_number"])
        if not business:
            return {"error": "No business found. Set up your business first."}

        async with async_session() as session:
            result = await session.execute(
                select(Product)
                .where(Product.business_id == business.id, Product.in_stock == True)
            )
            products = result.scalars().all()

        product_list = [
            f"{p.name} (₦{p.price:,.0f}) - {p.description or p.category or ''}"
            for p in products[:15]
        ]

        return {
            "business_id": business.id,
            "business_name": business.business_name,
            "business_category": business.category or "General",
            "product_context": "\n".join(product_list) if product_list else "No products yet",
        }

    async def _load_brand(self, state: ContentState) -> dict:
        """Load saved brand assets for consistent content generation."""
        if state.get("error") or not state.get("business_id"):
            return {}

        brand = await get_brand_assets(state["business_id"])
        return {
            "brand_voice": brand.get("brand_voice", "Friendly and professional"),
            "brand_tone": brand.get("brand_tone", "casual"),
        }

    async def _interpret_request(self, state: ContentState) -> dict:
        """Use the LLM to understand the user's request — no keyword matching."""
        if state.get("error"):
            return {}

        prompt = INTERPRET_REQUEST_PROMPT.format(query=state["query"])

        try:
            response = await self.llm.ainvoke([HumanMessage(content=prompt)])
            content = response.content

            # Extract JSON from response
            json_str = content
            if "```json" in content:
                json_str = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                json_str = content.split("```")[1].split("```")[0].strip()

            params = json.loads(json_str)

            # Clamp num_days to reasonable bounds
            num_days = min(max(int(params.get("num_days", 7)), 1), 30)

            # Validate platforms
            valid_platforms = {"instagram", "facebook", "whatsapp", "tiktok", "twitter"}
            platforms = [
                p for p in params.get("platforms", ["instagram", "whatsapp"])
                if p in valid_platforms
            ]
            if not platforms:
                platforms = ["instagram", "whatsapp"]

            return {
                "num_days": num_days,
                "platforms": platforms,
            }

        except Exception as e:
            logger.warning(f"Request interpretation failed, using defaults: {e}")
            # Graceful fallback — don't break the workflow
            return {}

    async def _generate_content(self, state: ContentState) -> dict:
        """Use LLM to generate the content calendar."""
        if state.get("error"):
            return {}

        prompt = CONTENT_CALENDAR_PROMPT.format(
            num_days=state.get("num_days", 7),
            business_name=state.get("business_name", "Business"),
            business_category=state.get("business_category", "General"),
            product_context=state.get("product_context", ""),
            brand_voice=state.get("brand_voice", "Friendly"),
            brand_tone=state.get("brand_tone", "casual"),
            platforms=", ".join(state.get("platforms", ["instagram"])),
            query=state["query"],
        )

        try:
            response = await self.llm.ainvoke([HumanMessage(content=prompt)])
            content = response.content

            # Parse JSON from response
            try:
                if "```json" in content:
                    json_str = content.split("```json")[1].split("```")[0].strip()
                elif "```" in content:
                    json_str = content.split("```")[1].split("```")[0].strip()
                else:
                    json_str = content

                entries = json.loads(json_str)
                if not isinstance(entries, list):
                    entries = [entries]

                return {
                    "calendar_entries": entries,
                    "media_prompts": [
                        e.get("media_prompt", "")
                        for e in entries
                        if e.get("media_prompt")
                    ],
                }
            except (json.JSONDecodeError, IndexError):
                return {
                    "calendar_entries": [],
                    "response": content,  # Return raw text if JSON fails
                }

        except Exception as e:
            logger.error(f"Content generation failed: {e}")
            return {"error": str(e)}

    async def _save_calendar(self, state: ContentState) -> dict:
        """Save generated content to the ContentCalendar table."""
        if state.get("error") or not state.get("business_id"):
            return {}

        entries = state.get("calendar_entries", [])
        if not entries:
            return {}

        from app.models.database import async_session, ContentCalendar

        today = datetime.now(timezone.utc).date()
        saved_count = 0

        async with async_session() as session:
            for i, entry in enumerate(entries):
                scheduled_date = (today + timedelta(days=i)).isoformat()

                cal = ContentCalendar(
                    business_id=state["business_id"],
                    scheduled_date=scheduled_date,
                    platform=entry.get("platform", "instagram"),
                    content_type=entry.get("content_type", "post"),
                    caption=entry.get("caption", ""),
                    hashtags=entry.get("hashtags", ""),
                    media_prompt=entry.get("media_prompt", ""),
                    status="DRAFT",
                )
                session.add(cal)
                saved_count += 1

            await session.commit()

        logger.info(f"Saved {saved_count} content calendar entries")
        return {}

    async def _format_response(self, state: ContentState) -> dict:
        """Format content calendar for WhatsApp display."""
        if state.get("error"):
            return {"response": f"❌ {state['error']}"}

        # If we already have a raw response (from failed JSON parse), use it
        if state.get("response") and not state.get("calendar_entries"):
            return {}

        entries = state.get("calendar_entries", [])
        if not entries:
            return {"response": "I wasn't able to generate the content calendar. Please try again."}

        num_days = state.get("num_days", 7)
        parts = [f"📅 *{num_days}-Day Content Calendar*\n"]

        # Show first 5 entries in detail, summarize the rest
        for i, entry in enumerate(entries[:5]):
            platform_emoji = {
                "instagram": "📸", "facebook": "👥",
                "whatsapp": "💬", "tiktok": "🎵"
            }
            emoji = platform_emoji.get(entry.get("platform", ""), "📱")
            caption_preview = entry.get("caption", "")[:120]
            if len(entry.get("caption", "")) > 120:
                caption_preview += "..."

            parts.append(
                f"*Day {entry.get('day', i+1)}* {emoji} {entry.get('platform', 'social').title()}\n"
                f"  _{entry.get('content_type', 'post').title()}_ | Theme: {entry.get('theme', 'general')}\n"
                f"  {caption_preview}\n"
            )

        if len(entries) > 5:
            parts.append(f"\n_...plus {len(entries) - 5} more posts_\n")

        media_prompts = state.get("media_prompts", [])
        if media_prompts:
            parts.append(f"\n🎨 {len(media_prompts)} AI image prompts generated and saved.")

        parts.append(f"\n💾 _{len(entries)} posts saved to your content calendar._")
        parts.append("_Say 'post this' to distribute or 'show my calendar' to view all._")

        return {"response": "\n".join(parts)}
