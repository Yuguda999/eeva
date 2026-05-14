"""
Research Tools — web search and deep research for the orchestrator.

- web_search: Quick search for current info (prices, news, trends, etc.)
- research_topic: Deep research that runs multiple queries, synthesizes findings,
                   and returns a structured research brief.
"""

import json
import logging
from typing import Optional

from langchain_core.tools import tool

from app.config import settings

logger = logging.getLogger(__name__)


@tool
async def web_search(query: str) -> str:
    """Search the web for current information.

    Use this for any question that needs up-to-date data: prices, news,
    trends, competitor info, market data, how-to guides, etc.

    Args:
        query: The search query. Be specific for best results.
    """
    if not settings.tavily_api_key:
        return json.dumps({
            "success": False,
            "error": "Web search is not configured. Add TAVILY_API_KEY to .env (free at tavily.com).",
        })

    from app.services import search_service

    try:
        results = await search_service.search(query, max_results=5)

        # Format for the LLM
        sources = []
        for r in results.get("results", []):
            sources.append(f"• {r['title']}: {r['content'][:200]}... ({r['url']})")

        return json.dumps({
            "success": True,
            "query": query,
            "answer": results.get("answer", ""),
            "sources": sources,
            "source_count": results.get("result_count", 0),
        })

    except Exception as e:
        logger.error(f"Web search failed: {e}", exc_info=True)
        return json.dumps({
            "success": False,
            "error": f"Search failed: {str(e)}",
        })


@tool
async def research_topic(phone_number: str, topic: str, depth: Optional[str] = "standard") -> str:
    """Do deep research on a topic for the business.

    Runs multiple targeted searches, then synthesizes the findings into
    a structured research brief. Use this for market research, competitor
    analysis, trend reports, or any topic that needs thorough investigation.

    Args:
        phone_number: The business owner's phone number.
        topic: The research topic. Be descriptive for better results.
        depth: "quick" (3 queries) or "standard" (5 queries). Default: "standard".
    """
    if not settings.tavily_api_key:
        return json.dumps({
            "success": False,
            "error": "Research is not configured. Add TAVILY_API_KEY to .env (free at tavily.com).",
        })

    from app.services import search_service

    # Generate sub-queries for thorough coverage
    num_queries = 3 if depth == "quick" else 5
    sub_queries = _generate_research_queries(topic, num_queries)

    try:
        # Run all searches
        all_results = await search_service.search_multiple(
            sub_queries,
            max_results_per=3,
        )

        # Compile findings
        findings = []
        all_sources = []

        for i, result in enumerate(all_results):
            if isinstance(result, Exception):
                logger.warning(f"Sub-query failed: {sub_queries[i]} — {result}")
                continue

            if result.get("answer"):
                findings.append(f"**{sub_queries[i]}**: {result['answer']}")

            for r in result.get("results", []):
                source = {
                    "title": r["title"],
                    "url": r["url"],
                    "snippet": r["content"][:300],
                }
                all_sources.append(source)

        # Deduplicate sources by URL
        seen_urls = set()
        unique_sources = []
        for s in all_sources:
            if s["url"] not in seen_urls:
                seen_urls.add(s["url"])
                unique_sources.append(s)

        return json.dumps({
            "success": True,
            "topic": topic,
            "sub_queries": sub_queries,
            "findings": findings,
            "sources": unique_sources[:15],  # Cap sources for token efficiency
            "source_count": len(unique_sources),
            "message": f"Research complete on '{topic}'. Found {len(findings)} key findings from {len(unique_sources)} sources.",
        })

    except Exception as e:
        logger.error(f"Research failed: {e}", exc_info=True)
        return json.dumps({
            "success": False,
            "error": f"Research failed: {str(e)}",
        })


def _generate_research_queries(topic: str, count: int = 5) -> list[str]:
    """Generate diverse sub-queries for comprehensive research coverage.

    Uses simple query expansion patterns to cover different angles.
    """
    base = topic.strip()

    # Generate diverse angles
    patterns = [
        base,  # Original query
        f"{base} latest trends 2026",
        f"{base} best practices tips",
        f"{base} market analysis statistics",
        f"{base} case studies examples",
        f"{base} tools platforms comparison",
        f"how to {base} for small business",
    ]

    return patterns[:count]
