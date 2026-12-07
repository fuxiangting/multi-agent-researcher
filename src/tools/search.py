"""Web search with a response cache, retries and provider fallback."""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

from ..config import Settings
from ..core.tools import tool
from ..utils.logger import get_logger

logger = get_logger("SearchTool")


class SearchCache:
    """LRU + TTL cache for search responses."""
    def __init__(self, max_size: int = 256, ttl: float = 900.0):
        """Initialize SearchCache."""
        self.max_size = max_size
        self.ttl = ttl
        self._data: "OrderedDict[str, Tuple[float, Any]]" = OrderedDict()
        self._lock = asyncio.Lock()
        self.hits = 0
        self.misses = 0

    async def get(self, key: str) -> Optional[Any]:
        """Return a cached response if present and unexpired."""
        async with self._lock:
            item = self._data.get(key)
            if not item:
                self.misses += 1
                return None
            ts, value = item
            if time.time() - ts > self.ttl:
                self._data.pop(key, None)
                self.misses += 1
                return None
            self._data.move_to_end(key)
            self.hits += 1
            return value

    async def set(self, key: str, value: Any) -> None:
        """Store a response and evict the least-recently-used entry."""
        async with self._lock:
            self._data[key] = (time.time(), value)
            self._data.move_to_end(key)
            while len(self._data) > self.max_size:
                self._data.popitem(last=False)

    def stats(self) -> Dict[str, Any]:
        """Stats."""
        total = self.hits + self.misses
        return {
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": round(self.hits / total, 3) if total else 0.0,
            "size": len(self._data),
        }


async def _tavily(
    query: str,
    max_results: int,
    api_key: str,
    timeout: float,
    include_domains: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Search via the Tavily HTTP API."""
    payload: Dict[str, Any] = {
        "api_key": api_key,
        "query": query,
        "max_results": max_results,
        "include_answer": False,
        "include_raw_content": False,
    }
    if include_domains:
        payload["include_domains"] = include_domains
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post("https://api.tavily.com/search", json=payload)
        resp.raise_for_status()
        data = resp.json()
    return [
        {"title": r.get("title", ""), "url": r.get("url", ""),
         "snippet": r.get("content", ""), "source": "tavily"}
        for r in data.get("results", [])
    ]


async def _duckduckgo(
    query: str,
    max_results: int,
    include_domains: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Search via the DuckDuckGo (ddgs) client."""
    def run() -> List[Dict[str, Any]]:
        # The package was renamed to ``ddgs``; keep the old import as a fallback
        # for environments that still have duckduckgo-search installed.
        """Run the main workflow."""
        try:
            from ddgs import DDGS  # type: ignore
        except ImportError:  # pragma: no cover
            from duckduckgo_search import DDGS  # type: ignore

        effective_query = query
        if include_domains:
            effective_query += " (" + " OR ".join(f"site:{d}" for d in include_domains) + ")"
        rows = list(DDGS().text(effective_query, max_results=max_results))
        return [
            {"title": r.get("title", ""), "url": r.get("href", "") or r.get("url", ""),
             "snippet": r.get("body", "") or r.get("snippet", ""), "source": "duckduckgo"}
            for r in rows
        ]

    try:
        return await asyncio.to_thread(run)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "DuckDuckGo search failed. This network may block DuckDuckGo; "
            "set TAVILY_API_KEY and search.provider=tavily for reliable live search. "
            f"Underlying error: {exc}"
        ) from exc


def make_search_tool(settings: Settings, cache: Optional[SearchCache] = None) -> Callable:
    """Create search tool."""
    cache = cache or SearchCache(settings.search.cache_size, settings.search.cache_ttl)

    @tool(
        name="search",
        description=(
            "搜索网络，返回标题、URL 和摘要。可用 include_domains 限定站点，"
            "例如 ['github.com'] 或 ['arxiv.org']。离线模式下返回内置语料。"
        ),
        category="network",
        rate_limit=(20, 60),
        retries=1,
    )
    async def search(
        query: str,
        max_results: int = 4,
        include_domains: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Search the configured provider and return normalized results."""
        max_results = max(1, min(8, int(max_results)))
        if settings.search.max_results:
            max_results = max(1, min(max_results, int(settings.search.max_results)))
        domains = [d.strip().lower() for d in (include_domains or []) if d and d.strip()]
        key = f"{settings.resolved_mode}|{query}|{max_results}|{','.join(domains)}"
        cached = await cache.get(key)
        if cached is not None:
            result = dict(cached)
            result["cached"] = True
            return result

        provider = settings.search.provider
        if settings.offline or provider == "mock":
            from ..demo.fixtures import mock_search

            results = mock_search(query, max_results)
            if domains:
                filtered = []
                for result in results:
                    url = result.get("url", "")
                    host = url.split("/")[2] if "//" in url else ""
                    if any(host.endswith(domain) for domain in domains):
                        filtered.append(result)
                results = filtered
            used = "mock"
        elif provider == "tavily" or (provider == "auto" and settings.search.tavily_api_key):
            results = await _tavily(
                query,
                max_results,
                settings.search.tavily_api_key,
                settings.search.request_timeout,
                include_domains=domains or None,
            )
            used = "tavily"
        else:
            results = await _duckduckgo(query, max_results, include_domains=domains or None)
            used = "duckduckgo"

        result = {
            "query": query,
            "provider": used,
            "include_domains": domains,
            "cached": False,
            "results": results[:max_results],
        }
        await cache.set(key, result)
        return result

    search.cache = cache  # type: ignore[attr-defined]
    return search
