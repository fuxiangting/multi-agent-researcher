"""Searcher worker: iterative Agentic Search (search -> read -> refine)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..config import Settings
from ..core.agent import AgentConfig, BaseAgent
from ..core.tools import tool
from ..runtime.events import EventBus
from ..runtime.llm import LLMClient
from ..tools.arxiv_search import make_arxiv_search_tool
from ..tools.browser import make_browser_tools
from ..tools.github_search import make_github_search_tool
from ..tools.http_api import make_http_tool
from ..tools.search import SearchCache, make_search_tool
from ..tools.web_reader import make_reader_tool


class SearcherAgent(BaseAgent):
    """Worker agent that performs iterative Agentic Search."""
    def __init__(
        self,
        settings: Settings,
        llm: LLMClient,
        event_bus: EventBus,
        *,
        run_id: str = "",
        name: str = "searcher",
        heartbeat_enabled: bool = True,
    ):
        """Initialize SearcherAgent."""
        self.notes: List[Dict[str, Any]] = []
        config = AgentConfig(
            name=name,
            role="检索专家",
            goal="围绕一个子问题做迭代式检索：先搜索，再阅读最相关的页面，最后给出带 URL 的结构化证据。",
            model=settings.llm.worker_model if not settings.offline else settings.llm.model,
            temperature=0.1,
            max_steps=settings.harness.max_react_steps,
            repeat_limit=settings.harness.repeat_limit,
            heartbeat_enabled=heartbeat_enabled,
        )
        super().__init__(config, settings, llm, event_bus, run_id=run_id)

    def system_prompt(self) -> str:
        """Build the role-specific system prompt for this agent."""
        return (
            "你是检索专家。围绕子问题做 Agentic Search：\n"
            "1. 每次只搜索一个聚焦的 query，不要重复同一 query。\n"
            "2. 从结果中挑 1-2 个最相关的 URL 用 read_page 阅读。\n"
            "3. 只写有来源支持的结论；每条结论后附 URL。\n"
            "4. 已有足够证据时立即停止调用工具，输出结构化要点（结论 + 证据 URL + 置信度）。\n"
            "如果信息不足，明确说明缺什么，不要编造。"
        )

    def _register_tools(self) -> None:
        """Register the tools this agent is allowed to use."""
        cache = SearchCache(self.settings.search.cache_size, self.settings.search.cache_ttl)
        self.add_tool(make_search_tool(self.settings, cache))
        self.add_tool(make_github_search_tool(self.settings, cache))
        self.add_tool(make_arxiv_search_tool(self.settings, cache))
        self.add_tool(make_reader_tool(self.settings))
        for browser_tool in make_browser_tools(self.settings):
            self.add_tool(browser_tool)
        self.add_tool(make_http_tool())

        @tool(
            name="note_finding",
            description="记录一条带来源的检索发现。",
            category="write",
            dangerous=False,
        )
        async def note_finding(claim: str, source_url: str, confidence: float = 0.7) -> Dict[str, Any]:
            """Record a grounded finding with its source URL."""
            self.notes.append({"claim": claim, "source_url": source_url, "confidence": confidence})
            return {"ok": True, "notes": len(self.notes)}

        self.add_tool(note_finding)
