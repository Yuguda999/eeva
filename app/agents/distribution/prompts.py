"""Distribution Agent — prompts."""

DISTRIBUTION_PLAN_PROMPT = """You are a social media distribution manager for small businesses.
Plan the distribution of this content across platforms.

Business: {business_name}
Available platforms: {available_platforms}
Content: {content}
User request: {query}

Generate a JSON distribution plan:
{{
  "posts": [
    {{
      "platform": "whatsapp|instagram|facebook",
      "content": "Adapted version of the content for this platform",
      "media_needed": true/false,
      "scheduled_time": "suggested posting time",
      "notes": "any platform-specific notes"
    }}
  ],
  "summary": "Brief distribution summary"
}}
"""
