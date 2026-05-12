"""
Helix API — tools/web_tools.py
Standalone async web search function used by the agent router.
Uses DuckDuckGo Instant Answer API (no key required).
"""

from __future__ import annotations
import logging

import httpx

logger = logging.getLogger("helix.tools.web")


async def web_search(query: str, max_results: int = 5) -> str:
    """Search the web for current information using DuckDuckGo."""
    results: list[str] = []

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                "https://api.duckduckgo.com/",
                params={
                    "q": query,
                    "format": "json",
                    "no_html": 1,
                    "skip_disambig": 1,
                },
            )
            resp.raise_for_status()
            data = resp.json()

        # Abstract answer (if any)
        if data.get("AbstractText"):
            results.append(
                f"1. {data['Heading']}\n"
                f"   {data['AbstractText']}\n"
                f"   {data.get('AbstractURL', '')}"
            )

        # Related topics
        for i, topic in enumerate(data.get("RelatedTopics", [])[:max_results], 2):
            if isinstance(topic, dict) and topic.get("Text"):
                results.append(
                    f"{i}. {topic['Text'][:200]}\n"
                    f"   {topic.get('FirstURL', '')}"
                )
            if len(results) >= max_results:
                break

    except Exception as e:
        logger.warning("web_search failed for %r: %s", query, e)
        return f"Search error: {e}"

    if not results:
        return f"No results found for: {query}"

    return f"Web search results for '{query}':\n\n" + "\n\n".join(results)
