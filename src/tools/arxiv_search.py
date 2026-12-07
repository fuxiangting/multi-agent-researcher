"""arXiv paper search via the public Atom API (no key required)."""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Literal, Optional

import httpx

from ..config import Settings
from ..core.tools import tool
from ..utils.logger import get_logger
from .search import SearchCache

logger = get_logger("ArxivSearch")

_ARXIV_API = "https://export.arxiv.org/api/query"


def parse_arxiv_feed(xml_text: str) -> List[Dict[str, Any]]:
    """Parse arxiv feed."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(xml_text, "xml")
    results: List[Dict[str, Any]] = []
    for entry in soup.find_all("entry"):
        title_node = entry.find("title")
        id_node = entry.find("id")
        summary_node = entry.find("summary")
        published_node = entry.find("published")
        title = re.sub(r"\s+", " ", title_node.get_text(" ", strip=True)) if title_node else ""
        url = id_node.get_text(strip=True) if id_node else ""
        if not title or not url:
            continue
        authors = [
            a.find("name").get_text(strip=True)
            for a in entry.find_all("author")
            if a.find("name")
        ]
        categories = [
            c.get("term", "")
            for c in entry.find_all("category")
            if c.get("term")
        ]
        results.append(
            {
                "title": title,
                "url": url,
                "snippet": re.sub(r"\s+", " ", summary_node.get_text(" ", strip=True))[:600]
                if summary_node
                else "",
                "authors": authors,
                "published": published_node.get_text(strip=True) if published_node else "",
                "categories": categories,
                "provider": "arxiv",
            }
        )
    return results


async def _arxiv_search(
    query: str,
    max_results: int,
    sort_by: str,
    timeout: float,
) -> Dict[str, Any]:
    """Call the arXiv Atom API."""
    params = {
        "search_query": f'all:"{query}"',
        "start": 0,
        "max_results": max_results,
        "sortBy": sort_by,
        "sortOrder": "descending",
    }
    async with httpx.AsyncClient(
        timeout=timeout,
        headers={"User-Agent": "multi-agent-researcher/2.0"},
    ) as client:
        response = await client.get(_ARXIV_API, params=params)
    response.raise_for_status()
    return {
        "provider": "arxiv",
        "query": query,
        "sort_by": sort_by,
        "results": parse_arxiv_feed(response.text)[:max_results],
    }


def make_arxiv_search_tool(settings: Settings, cache: Optional[SearchCache] = None) -> Callable:
    """Create arxiv search tool."""
    cache = cache or SearchCache(settings.search.cache_size, settings.search.cache_ttl)

    @tool(
        name="arxiv_search",
        description="搜索 arXiv 学术论文，返回标题、作者、摘要、arXiv 链接与发布时间。",
        category="network",
        rate_limit=(8, 60),
        retries=1,
    )
    async def arxiv_search(
        query: str,
        max_results: int = 5,
        sort_by: Literal["relevance", "submittedDate"] = "relevance",
    ) -> Dict[str, Any]:
        """Search arXiv papers and return normalized results."""
        max_results = max(1, min(10, int(max_results)))
        key = f"arxiv|{query}|{max_results}|{sort_by}"
        cached = await cache.get(key)
        if cached is not None:
            result = dict(cached)
            result["cached"] = True
            return result
        result = await _arxiv_search(
            query, max_results, sort_by, settings.search.request_timeout
        )
        result["cached"] = False
        await cache.set(key, result)
        return result

    return arxiv_search
