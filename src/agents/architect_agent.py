"""Architect: turns a requirement into a design and an implementation plan."""

from __future__ import annotations

from ..config import Settings
from ..core.agent import AgentConfig, BaseAgent
from ..runtime.events import EventBus
from ..runtime.llm import LLMClient
from ..tools.file_io import make_file_tools
from ..tools.sqlite_db import make_sqlite_tools
from ..tools.verify import make_verify_tools


class ArchitectAgent(BaseAgent):
    """Turns a requirement into a design and acceptance criteria."""
    def __init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str = ""):
        """Initialize ArchitectAgent."""
        config = AgentConfig(
            name="architect",
            role="架构师",
            goal="把需求拆成模块、接口、数据流与验收标准，并写入 design.md。",
            model=settings.llm.planner_model if not settings.offline else settings.llm.model,
            temperature=0.2,
            max_steps=5,
            repeat_limit=2,
        )
        super().__init__(config, settings, llm, event_bus, run_id=run_id)

    def system_prompt(self) -> str:
        """Build the role-specific system prompt for this agent."""
        return (
            "你是架构师。读取现有 workspace 与业务库 schema，产出 design.md："
            "目标、模块划分、接口、数据流、边界与失败处理、验收标准。"
            "设计要能直接交给编码 Agent 实现；不要写大段代码。"
        )

    def _register_tools(self) -> None:
        """Register the tools this agent is allowed to use."""
        for tool_fn in make_file_tools(self.settings):
            self.add_tool(tool_fn)
        for tool_fn in make_sqlite_tools(self.settings):
            self.add_tool(tool_fn)
        for tool_fn in make_verify_tools():
            self.add_tool(tool_fn)
