"""
Branding Agent — builds brand identity for businesses.

Workflow:  gather_context → analyze_brand → generate_assets → save_assets → respond
"""

import json
import logging
from typing import Any, Optional

from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph

from app.agents.base import BaseAgent, get_business_for_phone
from app.agents.branding.state import BrandingState
from app.agents.branding.prompts import BRAND_ANALYSIS_PROMPT, BRAND_GUIDE_PROMPT

logger = logging.getLogger(__name__)


class BrandingAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="Branding",
            description="Creates brand voice, tone, slogan, color palette, and brand guides",
        )

    def _build_graph(self):
        graph = StateGraph(BrandingState)

        graph.add_node("gather_context", self._gather_context)
        graph.add_node("analyze_brand", self._analyze_brand)
        graph.add_node("save_assets", self._save_assets)
        graph.add_node("format_response", self._format_response)

        graph.set_entry_point("gather_context")
        graph.add_edge("gather_context", "analyze_brand")
        graph.add_edge("analyze_brand", "save_assets")
        graph.add_edge("save_assets", "format_response")
        graph.add_edge("format_response", END)

        return graph.compile()

    def _create_initial_state(self, query, phone_number, context):
        return {
            "query": query,
            "phone_number": phone_number,
            "business_id": context.get("business_id"),
            "business_name": context.get("business_name"),
            "business_category": context.get("business_category"),
            "product_context": context.get("product_context"),
            "response": "",
        }

    def _extract_response(self, final_state):
        return final_state.get("response", "Brand analysis complete!")

    # ─── Nodes ──────────────────────────────────────────────────────────

    async def _gather_context(self, state: BrandingState) -> dict:
        """Fetch business info and products for brand inference."""
        from sqlalchemy import select
        from app.models.database import async_session, Product

        business = await get_business_for_phone(state["phone_number"])
        if not business:
            return {"error": "No business found. Please set up your business first."}

        async with async_session() as session:
            result = await session.execute(
                select(Product)
                .where(Product.business_id == business.id, Product.in_stock == True)
            )
            products = result.scalars().all()

        product_names = [p.name for p in products[:20]]
        return {
            "business_id": business.id,
            "business_name": business.business_name,
            "business_category": business.category or "General",
            "product_context": ", ".join(product_names) if product_names else "No products yet",
        }

    async def _analyze_brand(self, state: BrandingState) -> dict:
        """Use LLM to generate brand assets."""
        if state.get("error"):
            return {}

        prompt = BRAND_ANALYSIS_PROMPT.format(
            business_name=state.get("business_name", "Business"),
            business_category=state.get("business_category", "General"),
            product_context=state.get("product_context", ""),
            query=state["query"],
        )

        try:
            response = await self.llm.ainvoke([HumanMessage(content=prompt)])
            content = response.content

            # Try to parse JSON from response
            try:
                # Extract JSON from markdown code block if present
                if "```json" in content:
                    json_str = content.split("```json")[1].split("```")[0].strip()
                elif "```" in content:
                    json_str = content.split("```")[1].split("```")[0].strip()
                else:
                    json_str = content

                data = json.loads(json_str)
                return {
                    "brand_voice": data.get("brand_voice", ""),
                    "brand_tone": data.get("brand_tone", ""),
                    "slogan": data.get("slogan", ""),
                    "tagline": data.get("tagline", ""),
                    "color_palette": data.get("color_palette", ""),
                    "brand_guide": json.dumps(data),
                }
            except (json.JSONDecodeError, IndexError):
                # If JSON parsing fails, use the raw text
                return {
                    "brand_guide": content,
                    "brand_voice": "",
                    "brand_tone": "",
                    "slogan": "",
                }

        except Exception as e:
            logger.error(f"Brand analysis failed: {e}")
            return {"error": str(e)}

    async def _save_assets(self, state: BrandingState) -> dict:
        """Save generated brand assets to the database."""
        if state.get("error") or not state.get("business_id"):
            return {}

        from app.models.database import async_session, BrandAsset
        from sqlalchemy import select

        business_id = state["business_id"]
        assets_to_save = {
            "brand_voice": state.get("brand_voice"),
            "brand_tone": state.get("brand_tone"),
            "slogan": state.get("slogan"),
            "tagline": state.get("tagline"),
            "color_palette": state.get("color_palette"),
            "brand_guide": state.get("brand_guide"),
        }

        async with async_session() as session:
            for asset_type, content in assets_to_save.items():
                if not content:
                    continue

                # Check if asset already exists
                result = await session.execute(
                    select(BrandAsset).where(
                        BrandAsset.business_id == business_id,
                        BrandAsset.asset_type == asset_type,
                        BrandAsset.is_active == True,
                    )
                )
                existing = result.scalar_one_or_none()

                if existing:
                    existing.content = str(content)
                    existing.version += 1
                else:
                    asset = BrandAsset(
                        business_id=business_id,
                        asset_type=asset_type,
                        content=str(content),
                    )
                    session.add(asset)

            await session.commit()

        return {}

    async def _format_response(self, state: BrandingState) -> dict:
        """Format the brand analysis into a WhatsApp-friendly response."""
        if state.get("error"):
            return {"response": f"❌ {state['error']}"}

        parts = [f"🎨 *Brand Identity for {state.get('business_name', 'your business')}*\n"]

        if state.get("slogan"):
            parts.append(f'💡 *Slogan:* "{state["slogan"]}"')
        if state.get("tagline"):
            parts.append(f'📝 *Tagline:* "{state["tagline"]}"')
        if state.get("brand_voice"):
            parts.append(f"\n🗣️ *Brand Voice:*\n{state['brand_voice']}")
        if state.get("brand_tone"):
            parts.append(f"\n🎭 *Tone:* {state['brand_tone']}")
        if state.get("color_palette"):
            parts.append(f"\n🎨 *Colors:* {state['color_palette']}")

        # Try to extract recommendations from brand_guide
        if state.get("brand_guide"):
            try:
                data = json.loads(state["brand_guide"])
                if "recommendations" in data:
                    recs = data["recommendations"]
                    if recs:
                        parts.append("\n✅ *Recommendations:*")
                        for r in recs[:5]:
                            parts.append(f"  • {r}")
                if "brand_story" in data:
                    parts.append(f"\n📖 *Brand Story:*\n{data['brand_story'][:500]}")
            except (json.JSONDecodeError, TypeError):
                pass

        parts.append("\n💾 _All brand assets saved to your profile._")

        return {"response": "\n".join(parts)}
