"""
Leads Agent — manages leads, sales funnels, and auto-replies.

Workflow: gather_context → interpret_intent → execute → respond

Uses the LLM for intent classification — no keyword matching.
"""

import json
import logging
from typing import Any, Optional

from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph

from app.agents.base import BaseAgent, get_business_for_phone
from app.agents.leads.state import LeadsState
from app.agents.leads.prompts import LEAD_SCORING_PROMPT, FUNNEL_CREATION_PROMPT

logger = logging.getLogger(__name__)

# ─── LLM-powered intent classification prompt ─────────────────────────────

CLASSIFY_INTENT_PROMPT = """You are an intent classifier for a lead management system.
Analyze the user's request and determine what they want to do.

User request: "{query}"

Current state:
- Leads in database: {lead_count}
- Active funnels: {funnel_count}
- Auto-reply rules: {reply_count}

Return a JSON object with:
{{
  "action": "<one of: view, create_funnel, auto_reply, score, add_lead>",
  "reasoning": "<brief explanation of why you chose this action>"
}}

Action descriptions:
- "view": The user wants to see their leads, funnels, or auto-reply overview
- "create_funnel": The user wants to build a new sales funnel, automated flow, or drip sequence
- "auto_reply": The user wants to set up or manage automatic responses to customer messages
- "score": The user wants to score, qualify, rank, prioritize, or assess their leads
- "add_lead": The user wants to add or import a new lead

Only return the JSON, nothing else.
"""


class LeadsAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            name="Leads",
            description="Manages leads, sales funnels, auto-replies, and lead scoring",
        )

    def _build_graph(self):
        graph = StateGraph(LeadsState)

        graph.add_node("gather_context", self._gather_context)
        graph.add_node("interpret_intent", self._interpret_intent)
        graph.add_node("execute_action", self._execute_action)
        graph.add_node("format_response", self._format_response)

        graph.set_entry_point("gather_context")
        graph.add_edge("gather_context", "interpret_intent")
        graph.add_edge("interpret_intent", "execute_action")
        graph.add_edge("execute_action", "format_response")
        graph.add_edge("format_response", END)

        return graph.compile()

    def _create_initial_state(self, query, phone_number, context):
        return {"query": query, "phone_number": phone_number, "response": ""}

    def _extract_response(self, final_state):
        return final_state.get("response", "Lead management complete!")

    async def _gather_context(self, state: LeadsState) -> dict:
        business = await get_business_for_phone(state["phone_number"])
        if not business:
            return {"error": "No business found."}

        from sqlalchemy import select
        from app.models.database import async_session, Lead, LeadFunnel, AutoReply

        async with async_session() as session:
            leads_result = await session.execute(
                select(Lead).where(Lead.business_id == business.id).limit(50)
            )
            leads = [
                {"id": l.id, "phone": l.phone, "name": l.name, "status": l.status,
                 "score": l.score, "source": l.source}
                for l in leads_result.scalars().all()
            ]

            funnels_result = await session.execute(
                select(LeadFunnel).where(LeadFunnel.business_id == business.id)
            )
            funnels = [
                {"id": f.id, "name": f.name, "trigger": f.trigger_keyword,
                 "active": f.is_active, "entries": f.total_entries}
                for f in funnels_result.scalars().all()
            ]

            replies_result = await session.execute(
                select(AutoReply).where(AutoReply.business_id == business.id)
            )
            auto_replies = [
                {"id": r.id, "trigger_type": r.trigger_type, "trigger_value": r.trigger_value,
                 "active": r.is_active, "times_triggered": r.times_triggered}
                for r in replies_result.scalars().all()
            ]

        return {
            "business_id": business.id,
            "business_name": business.business_name,
            "leads": leads,
            "funnels": funnels,
            "auto_replies": auto_replies,
        }

    async def _interpret_intent(self, state: LeadsState) -> dict:
        """Use the LLM to classify the user's intent — no keyword matching."""
        if state.get("error"):
            return {}

        prompt = CLASSIFY_INTENT_PROMPT.format(
            query=state["query"],
            lead_count=len(state.get("leads", [])),
            funnel_count=len(state.get("funnels", [])),
            reply_count=len(state.get("auto_replies", [])),
        )

        try:
            response = await self.llm.ainvoke([HumanMessage(content=prompt)])
            content = response.content

            json_str = content
            if "```json" in content:
                json_str = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                json_str = content.split("```")[1].split("```")[0].strip()

            result = json.loads(json_str)
            action = result.get("action", "view")

            # Validate the action
            valid_actions = {"view", "create_funnel", "auto_reply", "score", "add_lead"}
            if action not in valid_actions:
                action = "view"

            return {"action": action}

        except Exception as e:
            logger.warning(f"Intent classification failed, defaulting to view: {e}")
            return {"action": "view"}

    async def _execute_action(self, state: LeadsState) -> dict:
        if state.get("error"):
            return {}

        action = state.get("action", "view")

        if action == "create_funnel":
            return await self._create_funnel(state)
        elif action == "score":
            return await self._score_leads(state)
        elif action == "auto_reply":
            return await self._setup_auto_reply(state)
        # For "view" and "add_lead", data already gathered or handled by format
        return {}

    async def _create_funnel(self, state: LeadsState) -> dict:
        prompt = FUNNEL_CREATION_PROMPT.format(
            business_name=state.get("business_name", "Business"),
            business_category="General",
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
                funnel_data = json.loads(json_str)

                # Save to DB
                from app.models.database import async_session, LeadFunnel
                async with async_session() as session:
                    funnel = LeadFunnel(
                        business_id=state["business_id"],
                        name=funnel_data.get("name", "New Funnel"),
                        trigger_keyword=funnel_data.get("trigger_keyword"),
                    )
                    funnel.set_steps(funnel_data.get("steps", []))
                    session.add(funnel)
                    await session.commit()

                return {"funnels": [funnel_data]}
            except (json.JSONDecodeError, IndexError):
                return {"response": content}
        except Exception as e:
            return {"error": str(e)}

    async def _score_leads(self, state: LeadsState) -> dict:
        leads = state.get("leads", [])
        if not leads:
            return {"response": "No leads to score yet."}

        prompt = LEAD_SCORING_PROMPT.format(
            business_name=state.get("business_name", "Business"),
            leads_data=json.dumps(leads[:20]),
        )
        try:
            response = await self.llm.ainvoke([HumanMessage(content=prompt)])
            return {"response": response.content}
        except Exception as e:
            return {"error": str(e)}

    async def _setup_auto_reply(self, state: LeadsState) -> dict:
        """Use LLM to generate auto-reply rules based on the user's request."""
        prompt = f"""You are an auto-reply configuration assistant.
The user wants to set up automatic responses for their business.

Business: {state.get('business_name', 'Business')}
User request: {state['query']}
Existing auto-replies: {json.dumps(state.get('auto_replies', []))}

Suggest auto-reply rules. For each rule, explain:
- What triggers it (keyword, time-based, first message, etc.)
- What the automated response should say
- When it should be active

Format for WhatsApp readability (use emojis, be concise).
"""
        try:
            response = await self.llm.ainvoke([HumanMessage(content=prompt)])
            return {"response": response.content}
        except Exception as e:
            return {"error": str(e)}

    async def _format_response(self, state: LeadsState) -> dict:
        if state.get("error"):
            return {"response": f"❌ {state['error']}"}

        if state.get("response"):
            return {}

        action = state.get("action", "view")
        leads = state.get("leads", [])
        funnels = state.get("funnels", [])
        auto_replies = state.get("auto_replies", [])

        parts = ["👥 *Lead Management*\n"]

        parts.append(f"📊 *Leads:* {len(leads)}")
        if leads:
            by_status = {}
            for l in leads:
                s = l.get("status", "NEW")
                by_status[s] = by_status.get(s, 0) + 1
            for status, count in by_status.items():
                parts.append(f"  • {status}: {count}")

        parts.append(f"\n🔄 *Funnels:* {len(funnels)}")
        for f in funnels[:3]:
            parts.append(f"  • {f.get('name', 'Unnamed')} (trigger: {f.get('trigger', 'N/A')})")

        parts.append(f"\n🤖 *Auto-Replies:* {len(auto_replies)}")

        if action == "create_funnel" and funnels:
            parts.append(f"\n✅ New funnel created: *{funnels[0].get('name', 'Funnel')}*")

        return {"response": "\n".join(parts)}
