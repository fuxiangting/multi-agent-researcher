"""Reviewer: inspect code/design and return a structured verdict."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict

from ..config import Settings
from ..core.agent import AgentConfig, BaseAgent
from ..runtime.events import EventBus
from ..runtime.llm import LLMClient
from ..tools.code_exec import make_code_exec_tool
from ..tools.file_io import make_file_tools
from ..tools.sqlite_db import make_sqlite_tools
from ..tools.verify import make_verify_tools


class ReviewerAgent(BaseAgent):
    """Runs boundary tests and returns a structured review verdict."""
    def __init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str = ""):
        """Initialize ReviewerAgent."""
        config = AgentConfig(
            name="reviewer",
            role="代码审查员",
            goal="审查实现是否满足 design.md 与验收标准，运行测试并给出 JSON 判决。",
            model=settings.llm.planner_model if not settings.offline else settings.llm.model,
            temperature=0.1,
            max_steps=5,
            repeat_limit=2,
        )
        super().__init__(config, settings, llm, event_bus, run_id=run_id)

    def system_prompt(self) -> str:
        """Build the role-specific system prompt for this agent."""
        return (
            "你是代码审查员。读取 design.md 与 solution.py，运行测试，检查："
            "正确性、边界条件、安全（只读/参数校验）、可维护性。"
            "最后只输出 JSON：{\"pass\": true/false, \"score\": 0-1, \"issues\": [\"...\"]}。"
            "发现问题就 pass=false 并给出可执行的修改建议。"
        )

    def _register_tools(self) -> None:
        """Register the tools this agent is allowed to use."""
        workspace = str(Path(self.settings.harness.output_dir) / "workspace")
        self.add_tool(make_code_exec_tool(cwd=workspace))
        for tool_fn in make_file_tools(self.settings):
            self.add_tool(tool_fn)
        for tool_fn in make_sqlite_tools(self.settings):
            self.add_tool(tool_fn)
        for tool_fn in make_verify_tools():
            self.add_tool(tool_fn)

    @staticmethod
    def parse_verdict(output: str) -> Dict[str, Any]:
        """Parse verdict."""
        text = output.strip()
        if "```" in text:
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                return {
                    "pass": bool(data.get("pass", False)),
                    "score": float(data.get("score", 0.0)),
                    "issues": [str(i) for i in data.get("issues", [])],
                }
        except Exception:  # noqa: BLE001
            pass
        # be conservative: an unparseable review is a failed review
        return {"pass": False, "score": 0.0, "issues": ["reviewer output was not valid JSON"]}
