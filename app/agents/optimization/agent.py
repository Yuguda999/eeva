"""
Optimization Agent — analyzes performance and recommends improvements.

Workflow: gather_data → analyze → recommend → respond
"""

import json
import logging
from typing import Any, Optional

from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph
from sqlalchemy import select

from app.agents.base import BaseAgent, get_business_for_phone
from app.agents.optimization.state import OptimizationState
from app.agents.optimization.prompts import PERFORMANCE_ANALYSIS_PROMPT

logger = logging.getLogger(__name__)


class OptimizationAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="Optimization",
            description="Analyzes content performance, tracks engagement, and recommends improvements",
        )

    def _build_graph(self):
        graph = StateGraph(OptimizationState)

        graph.add_node("gather_data", self._gather_data)
        graph.add_node("analyze", self._analyze)
        graph.add_node("format_response", self._format_response)

        graph.set_entry_point("gather_data")
        graph.add_edge("gather_data", "analyze")
        graph.add_edge("analyze", "format_response")
        graph.add_edge("format_response", END)

        return graph.compile()

    def _create_initial_state(self, query, phone_number, context):
        return {"query": query, "phone_number": phone_number, "response": ""}

    def _extract_response(self, final_state):
        return final_state.get("response", "Analysis complete!")

    async def _gather_data(self, state: OptimizationState) -> dict:
        """Gather performance, content, and order data."""
        from app.models.database import (
            async_session, ContentPerformance, ContentCalendar, Order, Product,
        )

        business = await get_business_for_phone(state["phone_number"])
        if not business:
            return {"error": "No business found."}

        async with async_session() as session:
            # Content performance
            perf_result = await session.execute(
                select(ContentPerformance)
                .where(ContentPerformance.business_id == business.id)
                .order_by(ContentPerformance.recorded_at.desc())
                .limit(50)
            )
            performance = [
                {
                    "platform": p.platform,
                    "impressions": p.impressions,
                    "clicks": p.clicks,
                    "engagement": p.engagement_count,
                    "conversions": p.conversions,
                    "revenue": p.revenue_attributed,
                    "engagement_rate": p.engagement_rate,
                    "click_rate": p.click_rate,
                }
                for p in perf_result.scalars().all()
            ]

            # Content calendar
            cal_result = await session.execute(
                select(ContentCalendar)
                .where(ContentCalendar.business_id == business.id)
                .order_by(ContentCalendar.created_at.desc())
                .limit(30)
            )
            content = [
                {
                    "date": c.scheduled_date,
                    "platform": c.platform,
                    "type": c.content_type,
                    "status": c.status,
                }
                for c in cal_result.scalars().all()
            ]

            # Order stats
            from sqlalchemy.orm import selectinload
            orders_result = await session.execute(
                select(Order)
                .where(Order.business_id == business.id)
                .options(selectinload(Order.product))
                .order_by(Order.created_at.desc())
                .limit(100)
            )
            orders = orders_result.scalars().all()
            total_revenue = sum(o.total_amount for o in orders if o.status in ("PAID", "CONFIRMED", "DELIVERED"))
            total_orders = len([o for o in orders if o.status in ("PAID", "CONFIRMED", "DELIVERED")])

        return {
            "business_id": business.id,
            "business_name": business.business_name,
            "performance_data": performance,
            "content_entries": content,
            "order_stats": {
                "total_revenue": total_revenue,
                "total_orders": total_orders,
                "avg_order_value": total_revenue / total_orders if total_orders else 0,
            },
        }

    async def _analyze(self, state: OptimizationState) -> dict:
        if state.get("error"):
            return {}

        prompt = PERFORMANCE_ANALYSIS_PROMPT.format(
            business_name=state.get("business_name", "Business"),
            performance_data=json.dumps(state.get("performance_data", [])[:20]),
            content_data=json.dumps(state.get("content_entries", [])[:15]),
            order_stats=json.dumps(state.get("order_stats", {})),
            query=state["query"],
        )

        try:
            response = await self.llm.ainvoke([HumanMessage(content=prompt)])
            return {"analysis": response.content}
        except Exception as e:
            return {"error": str(e)}

    async def _format_response(self, state: OptimizationState) -> dict:
        if state.get("error"):
            return {"response": f"❌ {state['error']}"}

        parts = ["📊 *Performance Analysis*\n"]

        # Stats summary
        stats = state.get("order_stats", {})
        if stats:
            parts.append(f"💰 Revenue: ₦{stats.get('total_revenue', 0):,.0f}")
            parts.append(f"📦 Orders: {stats.get('total_orders', 0)}")
            avg = stats.get('avg_order_value', 0)
            parts.append(f"📈 Avg Order: ₦{avg:,.0f}")

        perf = state.get("performance_data", [])
        if perf:
            total_impressions = sum(p.get("impressions", 0) for p in perf)
            total_clicks = sum(p.get("clicks", 0) for p in perf)
            total_engagement = sum(p.get("engagement", 0) for p in perf)
            parts.append(f"\n👁️ Impressions: {total_impressions:,}")
            parts.append(f"🖱️ Clicks: {total_clicks:,}")
            parts.append(f"❤️ Engagements: {total_engagement:,}")

        # AI analysis
        if state.get("analysis"):
            parts.append(f"\n{state['analysis']}")

        content = state.get("content_entries", [])
        if not perf and not content:
            parts.append("\n💡 _No performance data yet. Start posting content to see analytics!_")

        return {"response": "\n".join(parts)}
