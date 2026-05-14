"""Leads Agent — prompts."""

LEAD_SCORING_PROMPT = """You are a lead qualification expert for small businesses.
Score and categorize these leads based on their interaction history.

Business: {business_name}
Leads data: {leads_data}

For each lead, assign:
- score (0-100): based on engagement level, recency, purchase history
- status recommendation: NEW, CONTACTED, QUALIFIED, CONVERTED, LOST
- suggested action: what the business should do next

Return JSON array of lead assessments.
"""

FUNNEL_CREATION_PROMPT = """Create a WhatsApp sales funnel for this business.

Business: {business_name}
Category: {business_category}
Request: {query}

Design a multi-step funnel with:
- Trigger keyword (what starts the funnel)
- 3-5 automated message steps
- Each step should have a delay and response

Format as JSON:
{{
  "name": "Funnel name",
  "trigger_keyword": "keyword",
  "steps": [
    {{
      "order": 1,
      "message": "Welcome message...",
      "delay_minutes": 0,
      "action": "send_message|ask_question|offer_product"
    }}
  ]
}}
"""
