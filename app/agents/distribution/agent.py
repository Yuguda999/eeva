"""
Distribution Agent — posts content to social platforms.

Workflow: check_credentials → gather_context → plan_distribution → execute → respond

Gracefully skips platforms where credentials are missing.
"""

import json
import logging
from typing import Any, Optional

from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph

from app.agents.base import BaseAgent, get_business_for_phone
from app.agents.distribution.state import DistributionState
from app.agents.distribution.prompts import DISTRIBUTION_PLAN_PROMPT
from app.config import settings

logger = logging.getLogger(__name__)


class DistributionAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="Distribution",
            description="Posts content to Instagram, Facebook, WhatsApp and other platforms",
        )

    def _build_graph(self):
        graph = StateGraph(DistributionState)

        graph.add_node("check_credentials", self._check_credentials)
        graph.add_node("gather_context", self._gather_context)
        graph.add_node("plan_distribution", self._plan_distribution)
        graph.add_node("execute_distribution", self._execute_distribution)
        graph.add_node("format_response", self._format_response)

        graph.set_entry_point("check_credentials")
        graph.add_edge("check_credentials", "gather_context")
        graph.add_edge("gather_context", "plan_distribution")
        graph.add_edge("plan_distribution", "execute_distribution")
        graph.add_edge("execute_distribution", "format_response")
        graph.add_edge("format_response", END)

        return graph.compile()

    def _create_initial_state(self, query, phone_number, context):
        return {
            "query": query,
            "phone_number": phone_number,
            "content_to_post": context.get("content", ""),
            "response": "",
        }

    def _extract_response(self, final_state):
        return final_state.get("response", "Distribution complete!")

    # ─── Nodes ──────────────────────────────────────────────────────────

    async def _check_credentials(self, state: DistributionState) -> dict:
        """Check which platform APIs are available."""
        return {
            "ig_available": bool(settings.instagram_access_token and settings.instagram_business_account_id),
            "fb_available": bool(settings.facebook_page_access_token and settings.facebook_page_id),
            "wa_available": bool(settings.whatsapp_access_token),
        }

    async def _gather_context(self, state: DistributionState) -> dict:
        """Fetch business info."""
        business = await get_business_for_phone(state["phone_number"])
        if not business:
            return {"error": "No business found."}

        return {
            "business_id": business.id,
            "business_name": business.business_name,
        }

    async def _plan_distribution(self, state: DistributionState) -> dict:
        """Plan how to distribute content across available platforms."""
        if state.get("error"):
            return {}

        available = []
        if state.get("wa_available"):
            available.append("whatsapp")
        if state.get("ig_available"):
            available.append("instagram")
        if state.get("fb_available"):
            available.append("facebook")

        if not available:
            return {"error": "No distribution channels configured. Please add API credentials."}

        prompt = DISTRIBUTION_PLAN_PROMPT.format(
            business_name=state.get("business_name", "Business"),
            available_platforms=", ".join(available),
            content=state.get("content_to_post", state["query"]),
            query=state["query"],
        )

        try:
            response = await self.llm.ainvoke([HumanMessage(content=prompt)])
            content = response.content
            try:
                if "```json" in content:
                    json_str = content.split("```json")[1].split("```")[0].strip()
                elif "```" in content:
                    json_str = content.split("```")[1].split("```")[0].strip()
                else:
                    json_str = content
                plan = json.loads(json_str)
                return {"post_result": plan}
            except (json.JSONDecodeError, IndexError):
                return {"post_result": {"summary": content, "posts": []}}
        except Exception as e:
            logger.error(f"Distribution planning failed: {e}")
            return {"error": str(e)}

    async def _execute_distribution(self, state: DistributionState) -> dict:
        """Execute the distribution plan (post to available platforms)."""
        if state.get("error"):
            return {}

        plan = state.get("post_result", {})
        posts = plan.get("posts", [])
        results = []

        for post in posts:
            platform = post.get("platform", "").lower()
            content = post.get("content", "")

            if platform == "whatsapp" and state.get("wa_available"):
                # WhatsApp distribution handled via scheduled messages
                results.append({"platform": "whatsapp", "status": "ready_to_schedule", "content_preview": content[:80]})
            elif platform == "instagram" and state.get("ig_available"):
                # TODO: Implement IG posting via Meta Graph API
                results.append({"platform": "instagram", "status": "planned", "note": "Instagram posting coming soon"})
            elif platform == "facebook" and state.get("fb_available"):
                # TODO: Implement FB posting via Meta Graph API
                results.append({"platform": "facebook", "status": "planned", "note": "Facebook posting coming soon"})
            else:
                results.append({"platform": platform, "status": "skipped", "reason": "No API credentials"})

        return {"post_result": {**plan, "execution_results": results}}

    async def _format_response(self, state: DistributionState) -> dict:
        """Format distribution results for WhatsApp."""
        if state.get("error"):
            return {"response": f"❌ {state['error']}"}

        plan = state.get("post_result", {})
        parts = ["📤 *Distribution Plan*\n"]

        # Platform availability
        platforms = []
        if state.get("wa_available"):
            platforms.append("✅ WhatsApp")
        if state.get("ig_available"):
            platforms.append("✅ Instagram")
        else:
            platforms.append("⏸️ Instagram (no API key)")
        if state.get("fb_available"):
            platforms.append("✅ Facebook")
        else:
            platforms.append("⏸️ Facebook (no API key)")

        parts.append("*Available Channels:*")
        parts.extend([f"  {p}" for p in platforms])

        # Posts
        posts = plan.get("posts", [])
        if posts:
            parts.append(f"\n*{len(posts)} post(s) planned:*")
            for post in posts[:5]:
                emoji = {"whatsapp": "💬", "instagram": "📸", "facebook": "👥"}.get(post.get("platform", ""), "📱")
                parts.append(f"  {emoji} {post.get('platform', 'social').title()}: {post.get('content', '')[:60]}...")

        # Summary
        if plan.get("summary"):
            parts.append(f"\n📋 {plan['summary']}")

        return {"response": "\n".join(parts)}
