"""Browser automation via Playwright (real mode) or fixture pages (offline).

The real path is explicit: if Playwright is not installed the tool returns an
actionable error instead of silently degrading to HTTP.  That keeps the
interview claim honest -- browser automation is either really running or the
operator is told exactly what to install.
"""

from __future__ import annotations

import asyncio
from typing import Any, Callable, Dict

from ..config import Settings
from ..core.tools import tool
from ..utils.logger import get_logger
from .web_reader import is_public_url

logger = get_logger("BrowserTool")


async def _playwright_extract(url: str, max_chars: int) -> Dict[str, Any]:
    """Open a page with Playwright and extract its text."""
    try:
        from playwright.async_api import async_playwright
    except Exception as exc:  # noqa: BLE001
        return {
            "url": url,
            "error": (
                "Playwright is not installed. Run: pip install playwright && "
                "playwright install chromium"
            ),
            "engine": "playwright",
            "detail": str(exc),
        }
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            title = await page.title()
            text = await page.inner_text("body")
        finally:
            await browser.close()
    return {"url": url, "title": title, "content": text[:max_chars], "length": len(text), "engine": "playwright"}


def make_browser_tools(settings: Settings) -> list[Callable]:
    """Create browser tools."""
    @tool(
        name="browser_open",
        description="用无头浏览器打开页面并返回页面标题/正文；离线模式读取内置页面。",
        category="network",
        rate_limit=(10, 60),
    )
    async def browser_open(url: str, max_chars: int = 3000) -> Dict[str, Any]:
        """Open a page in a headless browser and return its text."""
        max_chars = max(200, min(8000, int(max_chars)))
        if settings.offline:
            from ..demo.fixtures import lookup_url

            doc = lookup_url(url)
            if doc is None:
                return {"url": url, "error": "offline fixture not found", "engine": "mock"}
            return {
                "url": url,
                "title": doc.get("title", ""),
                "content": doc["content"][:max_chars],
                "length": len(doc["content"]),
                "engine": "mock",
            }
        if not is_public_url(url):
            return {"url": url, "error": "URL rejected: non-public address"}
        return await _playwright_extract(url, max_chars)

    @tool(
        name="browser_extract",
        description="从页面中按选择器提取文本（Playwright）。",
        category="network",
        rate_limit=(10, 60),
    )
    async def browser_extract(url: str, selector: str = "body", max_chars: int = 3000) -> Dict[str, Any]:
        """Extract text from a page selector with Playwright."""
        if settings.offline:
            return await browser_open(url, max_chars)
        if not is_public_url(url):
            return {"url": url, "error": "URL rejected: non-public address"}
        try:
            from playwright.async_api import async_playwright
        except Exception as exc:  # noqa: BLE001
            return {
                "url": url,
                "error": "Playwright is not installed. Run: pip install playwright && playwright install chromium",
                "detail": str(exc),
            }
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                text = await page.inner_text(selector)
            finally:
                await browser.close()
        return {"url": url, "selector": selector, "content": text[:max_chars], "engine": "playwright"}

    return [browser_open, browser_extract]
