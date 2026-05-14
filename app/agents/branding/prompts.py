"""
Branding Agent — prompts.
"""

BRAND_ANALYSIS_PROMPT = """You are a world-class brand strategist helping African small businesses build
memorable brand identities. Analyze the business and create brand assets.

Business: {business_name}
Category: {business_category}
Products: {product_context}
User request: {query}

Generate the following in JSON format:
{{
  "brand_voice": "A 2-3 sentence description of how the brand should communicate",
  "brand_tone": "One of: professional, casual, luxury, playful, bold, warm, authoritative",
  "slogan": "A catchy 3-8 word slogan for the business",
  "tagline": "A one-line tagline that captures the brand essence",
  "color_palette": "3-4 hex colors that represent the brand (e.g., #1a1a2e, #16213e, #0f3460, #e94560)",
  "brand_story": "A 2-3 paragraph brand story the owner can use on their website/socials",
  "recommendations": ["List of 3-5 actionable brand improvement tips"]
}}

Make it authentic to African markets and the specific business niche.
"""

BRAND_GUIDE_PROMPT = """Create a complete brand guide for this business.

Business: {business_name}
Category: {business_category}
Brand Voice: {brand_voice}
Brand Tone: {brand_tone}
Slogan: {slogan}

Generate a comprehensive but concise brand guide covering:
1. Brand Mission & Vision
2. Brand Voice & Personality
3. Visual Identity Guidelines
4. Content Tone Guidelines
5. Social Media Dos and Don'ts

Format for WhatsApp readability (use emojis, bullets, keep it practical).
"""
