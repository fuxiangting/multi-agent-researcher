"""Reader agent: page reading and claim extraction."""

from __future__ import annotations

from ..config import Settings
from ..core.agent import AgentConfig, BaseAgent
from ..runtime.events import EventBus
from ..runtime.llm import LLMClient
from ..tools.browser import make_browser_tools
from ..tools.http_api import make_http_tool
from ..tools.verify import make_verify_tools
from ..tools.web_reader import make_reader_tool


class ReaderAgent(BaseAgent):
    """Reads pages and extracts grounded claims."""
    def __init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str = ""):
        """Initialize ReaderAgent."""
        config = AgentConfig(
            name="reader",
            role="阅读与分析专家",
            goal="读取页面，抽取带证据的结论，并标记不确定内容。",
            model=settings.llm.worker_model if not settings.offline else settings.llm.model,
            temperature=0.1,
            max_steps=settings.harness.max_react_steps,
            repeat_limit=settings.harness.repeat_limit,
        )
        super().__init__(config, settings, llm, event_bus, run_id=run_id)

    def system_prompt(self) -> str:
        """Build the role-specific system prompt for this agent."""
        return (
            "你是阅读专家。用 read_page / browser_open 读取给定页面，"
            "提取与问题直接相关的证据句；用 extract_claims 找带数字的断言。"
            "输出要点时保留原文出处，不要把推测写成事实。"
        )

    def _register_tools(self) -> None:
        """Register the tools this agent is allowed to use."""
        self.add_tool(make_reader_tool(self.settings))
        for browser_tool in make_browser_tools(self.settings):
            self.add_tool(browser_tool)
        self.add_tool(make_http_tool())
        for verify_tool in make_verify_tools():
            self.add_tool(verify_tool)
