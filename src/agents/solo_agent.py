"""Single-agent baseline: one context owns search, reading and writing.

Used for the single-vs-multi evaluation baseline.  It deliberately has a small
step budget so the cost of cramming everything into one context is visible.
"""

from __future__ import annotations

from ..config import Settings
from ..core.agent import AgentConfig, BaseAgent
from ..runtime.events import EventBus
from ..runtime.llm import LLMClient
from ..tools.arxiv_search import make_arxiv_search_tool
from ..tools.browser import make_browser_tools
from ..tools.github_search import make_github_search_tool
from ..tools.search import SearchCache, make_search_tool
from ..tools.verify import make_verify_tools
from ..tools.web_reader import make_reader_tool


class SoloResearchAgent(BaseAgent):
    """Single-agent baseline that owns search, reading and writing."""
    def __init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str = ""):
        """Initialize SoloResearchAgent."""
        config = AgentConfig(
            name="solo_agent",
            role="独立研究员",
            goal="在单一上下文内完成检索、阅读与写作。",
            model=settings.llm.worker_model if not settings.offline else settings.llm.model,
            temperature=0.2,
            max_steps=max(3, min(5, settings.harness.max_react_steps // 2)),
            repeat_limit=2,
        )
        super().__init__(config, settings, llm, event_bus, run_id=run_id)

    def system_prompt(self) -> str:
        """Build the role-specific system prompt for this agent."""
        return (
            "你是独立研究员，所有工作都在同一个上下文里完成。"
            "先搜索、再读 1-2 个页面、然后直接写报告。"
            "报告中的事实要带 URL 或 [S#] 引用；不确定的内容标注“证据不足”。"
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
        for verify_tool in make_verify_tools():
            self.add_tool(verify_tool)
