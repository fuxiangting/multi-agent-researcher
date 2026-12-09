"""Read a web page and extract clean text.

Real mode uses httpx + BeautifulSoup.  Offline mode looks up the fixture corpus.
URLs pointing at localhost/private ranges are rejected (basic SSRF guard).
"""

from __future__ import annotations

import ipaddress
import urllib.parse
from typing import Any, Callable, Dict

import httpx

from ..config import Settings
from ..core.tools import tool
from ..utils.logger import get_logger

logger = get_logger("WebReader")

_PRIVATE_HOSTS = ("localhost", "127.", "10.", "192.168.", "169.254.", "0.0.0.0")


def is_public_url(url: str) -> bool:
    """Return whether public url."""
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if any(host.startswith(p) for p in _PRIVATE_HOSTS):
        return False
    try:
        ip = ipaddress.ip_address(host)
        return not (ip.is_private or ip.is_loopback or ip.is_link_local)
    except ValueError:
        return True


def _extract(html: str) -> tuple[str, str]:
    """Extract the title and clean text from HTML."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    title = soup.title.get_text(strip=True) if soup.title else ""
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
        tag.decompose()
    text = soup.get_text(separator="\n", strip=True)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return title, "\n".join(lines)


def make_reader_tool(settings: Settings) -> Callable:
    """Create reader tool."""
    @tool(
        name="read_page",
        description="读取网页正文，返回标题、URL、正文和长度。",
        category="network",
        rate_limit=(20, 60),
        retries=1,
    )
    async def read_page(url: str, max_chars: int = 3000) -> Dict[str, Any]:
        """Fetch a page and return its clean text."""
        max_chars = max(200, min(8000, int(max_chars)))
        if settings.offline:
            from ..demo.fixtures import lookup_url

            doc = lookup_url(url)
            if doc is None:
                return {"url": url, "title": "", "content": "", "error": "offline fixture not found"}
            content = doc["content"][:max_chars]
            return {
                "url": url,
                "title": doc.get("title", ""),
                "content": content,
                "length": len(doc["content"]),
                "engine": "fixture",
            }

        if not is_public_url(url):
            return {"url": url, "title": "", "content": "", "error": "URL rejected: non-public address"}

        async with httpx.AsyncClient(
            timeout=settings.search.request_timeout,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (research-harness/2.0)"},
        ) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            try:
                html = resp.text
            except Exception:
                html = resp.content.decode("utf-8", errors="replace")
        title, text = _extract(html)
        return {
            "url": url,
            "title": title,
            "content": text[:max_chars],
            "length": len(text),
            "engine": "httpx",
        }

    return read_page
