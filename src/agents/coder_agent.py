"""Coder: implements the architect's design and runs a smoke test."""

from __future__ import annotations

from pathlib import Path

from ..config import Settings
from ..core.agent import AgentConfig, BaseAgent
from ..runtime.events import EventBus
from ..runtime.llm import LLMClient
from ..tools.code_exec import make_code_exec_tool
from ..tools.file_io import make_file_tools
from ..tools.sqlite_db import make_sqlite_tools


class CoderAgent(BaseAgent):
    """Implements the design, writes solution.py and runs smoke tests."""
    def __init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str = ""):
        """Initialize CoderAgent."""
        config = AgentConfig(
            name="coder",
            role="编码工程师",
            goal="根据 design.md 实现 solution.py，并运行测试证明可用。",
            model=settings.llm.worker_model if not settings.offline else settings.llm.model,
            temperature=0.1,
            max_steps=6,
            repeat_limit=2,
        )
        super().__init__(config, settings, llm, event_bus, run_id=run_id)

    def system_prompt(self) -> str:
        """Build the role-specific system prompt for this agent."""
        return (
            "你是编码工程师。先读 design.md，再写 solution.py，最后用 code_exec 运行自测。"
            "代码必须可运行、有输入校验、错误处理；不要依赖未授权的 import。"
            "交付时说明文件路径、运行方式、测试结果。"
        )

    def _register_tools(self) -> None:
        """Register the tools this agent is allowed to use."""
        workspace = str(Path(self.settings.harness.output_dir) / "workspace")
        self.add_tool(make_code_exec_tool(cwd=workspace))
        for tool_fn in make_file_tools(self.settings):
            self.add_tool(tool_fn)
        for tool_fn in make_sqlite_tools(self.settings):
            self.add_tool(tool_fn)
