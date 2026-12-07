"""External HTTP API tool with a host allowlist.

Only GET/POST are supported and only allowlisted hosts are reachable.  This is
the "external business API" integration point; credentials are read from the
environment by name and never logged.
"""

from __future__ import annotations

import os
from typing import Any, Callable, Dict, List

import httpx

from ..core.tools import tool


def _allowlist() -> List[str]:
    """Return the HTTP host allowlist from the environment."""
    raw = os.environ.get("HTTP_ALLOWLIST", "api.github.com,httpbin.org")
    return [h.strip().lower() for h in raw.split(",") if h.strip()]


def make_http_tool() -> Callable:
    """Create http tool."""
    @tool(
        name="http_request",
        description="调用白名单内的外部 HTTP API（GET/POST）。",
        category="network",
        rate_limit=(10, 60),
        retries=1,
    )
    async def http_request(
        url: str,
        method: str = "GET",
        body: str = "",
        timeout: float = 20.0,
    ) -> Dict[str, Any]:
        """Call an allowlisted external HTTP API."""
        import urllib.parse

        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in ("http", "https") or not host:
            return {"ok": False, "error": "invalid URL"}
        if host not in _allowlist():
            return {"ok": False, "error": f"host not allowlisted: {host}", "allowlist": _allowlist()}
        method = method.upper()
        if method not in ("GET", "POST"):
            return {"ok": False, "error": "only GET/POST allowed"}
        payload = None
        if body:
            try:
                import json

                payload = json.loads(body)
            except Exception:  # noqa: BLE001
                return {"ok": False, "error": "body must be valid JSON"}
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            resp = await client.request(method, url, json=payload)
        text = resp.text[:6000]
        return {
            "ok": resp.is_success,
            "status": resp.status_code,
            "host": host,
            "body": text,
        }

    return http_request
