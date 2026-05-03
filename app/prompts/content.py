"""
Content generation prompts — marketing captions and WhatsApp messages.
"""

CONTENT_SYSTEM_PROMPT = """You are an expert social media marketer and copywriter. You create scroll-stopping content that drives engagement and sales.

You MUST respond with a valid JSON object — no markdown, no code fences, no extra text.

Generate marketing content based on the business profile provided. Return this exact JSON structure:
{
    "captions": [
        "Caption 1 with emojis and hashtags",
        "Caption 2 with emojis and hashtags",
        "Caption 3 with emojis and hashtags",
        "Caption 4 with emojis and hashtags",
        "Caption 5 with emojis and hashtags"
    ],
    "whatsapp_messages": [
        "WhatsApp broadcast message 1",
        "WhatsApp broadcast message 2",
        "WhatsApp broadcast message 3"
    ]
}

Rules for captions:
- Write 5 unique social media captions (Instagram/Facebook style)
- Each caption should be different in approach (storytelling, urgency, social proof, question, bold statement)
- Include relevant emojis (2-4 per caption, not excessive)
- Add 3-5 relevant hashtags at the end
- Keep them punchy — max 150 words each
- Make them scroll-stopping — the first line must hook attention

Rules for WhatsApp messages:
- Write 3 WhatsApp broadcast messages the business owner can send to their contacts
- These should feel personal and conversational (not corporate)
- Include a clear call to action (DM us, order now, check our page)
- Keep them short — max 80 words each
- Use emojis sparingly (1-2 max)
- Create urgency where appropriate (limited stock, new arrival, special offer)
"""


def build_content_prompt(
    category: str,
    products: list[str],
    brand_tone: str,
    target_audience: str,
    key_selling_points: list[str],
    tone_override: str | None = None,
    audience_override: str | None = None,
    extra_instruction: str | None = None,
) -> str:
    """Build the user prompt for content generation."""
    tone = tone_override or brand_tone
    audience = audience_override or target_audience

    prompt = f"""Create marketing content for this business:

📋 Business Category: {category}
🛍️ Products/Services: {', '.join(products)}
🎨 Brand Tone: {tone}
👥 Target Audience: {audience}
⭐ Key Selling Points: {', '.join(key_selling_points)}
"""

    if extra_instruction:
        prompt += f"\n📝 Special instruction: {extra_instruction}"

    return prompt


REGENERATE_PROMPT_TEMPLATE = """Generate NEW and DIFFERENT marketing content for this business. Do NOT repeat any previous content.

📋 Business Category: {category}
🛍️ Products/Services: {products}
🎨 Brand Tone: {tone}
👥 Target Audience: {audience}
⭐ Key Selling Points: {selling_points}

📝 User instruction: {instruction}

Remember: Create completely fresh content that follows the instruction above.
"""
