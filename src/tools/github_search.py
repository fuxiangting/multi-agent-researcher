"""GitHub repository search via the public Search API.

Unauthenticated requests are limited to ~10 searches/minute.  Set
``GITHUB_TOKEN`` for a higher limit.  Repository search is read-only and does
not need any GitHub credentials for low-volume use.
"""

from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, Literal, Optional

import httpx

from ..config import Settings
from ..core.tools import tool
from ..utils.logger import get_logger
from .search import SearchCache

logger = get_logger("GitHubSearch")


def parse_github_repositories(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Parse github repositories."""
    results: List[Dict[str, Any]] = []
    for item in data.get("items", []) or []:
        results.append(
            {
                "title": item.get("full_name", ""),
                "url": item.get("html_url", ""),
                "snippet": item.get("description") or "",
                "stars": item.get("stargazers_count", 0),
                "forks": item.get("forks_count", 0),
                "language": item.get("language") or "",
                "updated_at": item.get("updated_at") or "",
                "topics": item.get("topics", []) or [],
                "provider": "github",
            }
        )
    return results


async def _github_search(
    query: str,
    max_results: int,
    sort: str,
    timeout: float,
) -> Dict[str, Any]:
    """Call the GitHub repository search API."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "multi-agent-researcher/2.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    params = {
        "q": query,
        "sort": sort,
        "order": "desc",
        "per_page": max_results,
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.get("https://api.github.com/search/repositories", params=params, headers=headers)
    if response.status_code in (403, 429):
        reset = response.headers.get("x-ratelimit-reset", "")
        raise RuntimeError(
            f"GitHub rate limited (status {response.status_code}, reset={reset}). "
            "Set GITHUB_TOKEN for a higher limit."
        )
    response.raise_for_status()
    data = response.json()
    return {
        "provider": "github",
        "query": query,
        "sort": sort,
        "results": parse_github_repositories(data)[:max_results],
    }


def make_github_search_tool(settings: Settings, cache: Optional[SearchCache] = None) -> Callable:
    """Create github search tool."""
    cache = cache or SearchCache(settings.search.cache_size, settings.search.cache_ttl)

    @tool(
        name="github_search",
        description="搜索 GitHub 仓库（按 star / fork / 更新时间排序），返回仓库名、URL、描述、star 数。",
        category="network",
        rate_limit=(8, 60),
        retries=1,
    )
    async def github_search(
        query: str,
        max_results: int = 5,
        sort: Literal["stars", "forks", "updated"] = "stars",
    ) -> Dict[str, Any]:
        """Search GitHub repositories and return normalized results."""
        max_results = max(1, min(10, int(max_results)))
        key = f"github|{query}|{max_results}|{sort}"
        cached = await cache.get(key)
        if cached is not None:
            result = dict(cached)
            result["cached"] = True
            return result
        result = await _github_search(
            query, max_results, sort, settings.search.request_timeout
        )
        result["cached"] = False
        await cache.set(key, result)
        return result

    return github_search
