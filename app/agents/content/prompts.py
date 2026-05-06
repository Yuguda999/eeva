"""
Content Agent — prompts.
"""

CONTENT_CALENDAR_PROMPT = """You are a social media content strategist for African small businesses.
Create a {num_days}-day content calendar for this business.

Business: {business_name}
Category: {business_category}
Products: {product_context}
Brand Voice: {brand_voice}
Brand Tone: {brand_tone}
Platforms: {platforms}
User request: {query}

Generate a JSON array of content entries. Each entry should have:
{{
  "day": 1,
  "date_label": "Day 1",
  "platform": "instagram|facebook|whatsapp",
  "content_type": "post|story|reel|broadcast",
  "caption": "The full caption text with emojis and hashtags",
  "hashtags": "#hashtag1 #hashtag2",
  "media_prompt": "A detailed prompt to generate an AI image for this post (describe the visual scene)",
  "theme": "product_showcase|behind_the_scenes|customer_testimony|tips|promotion|engagement"
}}

Rules:
- Mix content types: product showcases, tips, behind-the-scenes, promotions, engagement posts
- Use Nigerian/African cultural context where relevant
- Include emojis naturally
- Hashtags should be a mix of niche + broad reach
- Media prompts should be specific enough for AI image generation
- Vary between platforms
- Include at least one promotional post and one engagement post per week
"""

SINGLE_POST_PROMPT = """Create a social media post for this business.

Business: {business_name}
Category: {business_category}
Products: {product_context}
Brand Voice: {brand_voice}
Platform: {platform}
Request: {query}

Generate:
1. A compelling caption (platform-appropriate length)
2. Relevant hashtags
3. An AI image generation prompt for the visual
4. Suggested posting time

Format as JSON:
{{
  "caption": "...",
  "hashtags": "...",
  "media_prompt": "...",
  "suggested_time": "e.g., 10:00 AM WAT",
  "content_type": "post|story|reel"
}}
"""
