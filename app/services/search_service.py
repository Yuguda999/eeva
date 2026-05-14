"""
Search Service — web search via Tavily API.

Tavily is purpose-built for AI agents: returns clean, relevant results
with extracted content rather than just URLs.

Free tier: 1000 searches/month — https://tavily.com
"""

import logging

from tavily import AsyncTavilyClient

from app.config import settings

logger = logging.getLogger(__name__)


async def search(
    query: str,
    max_results: int = 5,
    search_depth: str = "basic",
    include_answer: bool = True,
) -> dict:
    """Search the web using Tavily.

    Args:
        query: The search query.
        max_results: Number of results to return (1-10).
        search_depth: "basic" (fast) or "advanced" (thorough).
        include_answer: Whether to include an AI-generated answer summary.

    Returns:
        Dict with 'answer' (summary), 'results' (list of sources),
        and 'query' (the original query).
    """
    if not settings.tavily_api_key:
        raise ValueError("Tavily API key not configured. Add TAVILY_API_KEY to your .env")

    client = AsyncTavilyClient(api_key=settings.tavily_api_key)

    response = await client.search(
        query=query,
        max_results=min(max_results, 10),
        search_depth=search_depth,
        include_answer=include_answer,
    )

    results = []
    for r in response.get("results", []):
        results.append({
            "title": r.get("title", ""),
            "url": r.get("url", ""),
            "content": r.get("content", "")[:500],  # Trim for token efficiency
        })

    return {
        "query": query,
        "answer": response.get("answer", ""),
        "results": results,
        "result_count": len(results),
    }


async def search_multiple(queries: list[str], max_results_per: int = 3) -> list[dict]:
    """Run multiple searches in parallel.

    Args:
        queries: List of search queries.
        max_results_per: Results per query.

    Returns:
        List of search results, one per query.
    """
    import asyncio

    tasks = [search(q, max_results=max_results_per) for q in queries]
    return await asyncio.gather(*tasks, return_exceptions=True)
