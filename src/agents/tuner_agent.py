"""Tuner: apply review feedback and optimize the implementation."""

from __future__ import annotations

from pathlib import Path

from ..config import Settings
from ..core.agent import AgentConfig, BaseAgent
from ..runtime.events import EventBus
from ..runtime.llm import LLMClient
from ..tools.code_exec import make_code_exec_tool
from ..tools.file_io import make_file_tools
from ..tools.sqlite_db import make_sqlite_tools


class TunerAgent(BaseAgent):
    """Applies review feedback and writes an optimized implementation."""
    def __init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str = ""):
        """Initialize TunerAgent."""
        config = AgentConfig(
            name="tuner",
            role="性能调优工程师",
            goal="按 review 意见修改实现，做性能与健壮性优化，并复跑测试。",
            model=settings.llm.worker_model if not settings.offline else settings.llm.model,
            temperature=0.1,
            max_steps=5,
            repeat_limit=2,
        )
        super().__init__(config, settings, llm, event_bus, run_id=run_id)

    def system_prompt(self) -> str:
        """Build the role-specific system prompt for this agent."""
        return (
            "你是性能与稳定性调优工程师。读取 solution.py 与 review 意见，"
            "修复问题并做必要的优化（缓存、索引、边界处理），"
            "把最终版本写到 solution_optimized.py，并用 code_exec 复跑测试。"
        )

    def _register_tools(self) -> None:
        """Register the tools this agent is allowed to use."""
        workspace = str(Path(self.settings.harness.output_dir) / "workspace")
        self.add_tool(make_code_exec_tool(cwd=workspace))
        for tool_fn in make_file_tools(self.settings):
            self.add_tool(tool_fn)
        for tool_fn in make_sqlite_tools(self.settings):
            self.add_tool(tool_fn)
