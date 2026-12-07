"""Writer: composes the final report from grounded findings."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from ..config import Settings
from ..core.agent import AgentConfig, BaseAgent
from ..core.tools import tool
from ..runtime.events import EventBus
from ..runtime.llm import LLMClient
from ..utils.logger import get_logger
from ..tools.verify import make_verify_tools

logger = get_logger("WriterAgent")


class WriterAgent(BaseAgent):
    """Composes a cited report from findings and sources."""
    def __init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str = ""):
        """Initialize WriterAgent."""
        config = AgentConfig(
            name="writer",
            role="技术写作专家",
            goal="把多个 worker 的证据组织成结构清晰、引用可溯源的报告。",
            model=settings.llm.planner_model if not settings.offline else settings.llm.model,
            temperature=0.3,
            max_steps=4,
            repeat_limit=2,
        )
        super().__init__(config, settings, llm, event_bus, run_id=run_id)

    def system_prompt(self) -> str:
        """Build the role-specific system prompt for this agent."""
        if self.settings.harness.require_citation:
            citation_rule = (
                "每个事实性结论必须带 [S#] 引用，编号只能来自给定 sources；"
                "参考来源必须包含 URL。"
            )
        else:
            citation_rule = "报告末尾列出参考来源即可，可以不逐句标注引用。"
        return (
            "你是技术写作专家。基于给定的 findings 和 sources 写报告。\n"
            "要求：结构为 摘要 / 关键发现 / 技术细节 / 风险与不确定性 / 参考来源；\n"
            f"{citation_rule}\n"
            "不要把 findings 里没有的内容写成事实；信息不足处明确写“证据不足”。"
        )

    def _register_tools(self) -> None:
        """Register the tools this agent is allowed to use."""
        for verify_tool in make_verify_tools():
            self.add_tool(verify_tool)

        @tool(name="save_report", description="保存报告到 reports 目录。", category="write", dangerous=True)
        async def save_report(filename: str, content: str) -> Dict[str, Any]:
            """Persist report."""
            safe = "".join(ch for ch in filename if ch.isalnum() or ch in "-_")[:60] or "report"
            path = Path(self.settings.harness.output_dir) / "reports" / f"{safe}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            return {"ok": True, "path": str(path), "chars": len(content)}

        self.add_tool(save_report)

    async def compose(self, writer_input: Dict[str, Any], *, repair: bool = False) -> str:
        """Compose the final report from findings and sources."""
        topic = writer_input.get("topic", "")
        sources = writer_input.get("sources", [])
        findings = writer_input.get("findings", [])
        errors = writer_input.get("citation_errors", [])

        source_lines = [
            f"[{s.get('id')}] {s.get('title')} — {s.get('url')}" for s in sources
        ] or ["(无可用来源)"]
        finding_lines = []
        for f in findings:
            finding_lines.append(
                f"- 子问题：{f.get('question')}\n  结论：{f.get('output', '')[:1800]}\n"
                f"  置信度：{f.get('confidence', 0)}"
            )
        prompt = (
            f"调研主题：{topic}\n\n"
            f"子问题：\n" + "\n".join(f"- {q}" for q in writer_input.get("subquestions", [])) + "\n\n"
            f"可用来源（只能引用这些编号）：\n" + "\n".join(source_lines) + "\n\n"
            f"Worker findings：\n" + "\n".join(finding_lines) + "\n\n"
        )
        if repair:
            prompt += f"上一版存在无效引用：{errors}。请修正，只使用给定来源编号。\n"
        if self.settings.harness.require_citation:
            prompt += (
                "请输出 Markdown 报告。每个事实性结论后加 [S#]；"
                "没有来源支持的判断必须标注“证据不足”。最后给出带 URL 的“参考来源”列表。"
            )
        else:
            prompt += (
                "请输出 Markdown 报告。没有来源支持的判断必须标注“证据不足”。"
                "最后给出“参考来源”列表（标题即可）。"
            )
        route = self.model_router.classify(prompt, "write")
        response = await self._chat(
            [{"role": "system", "content": self.system_prompt()}, {"role": "user", "content": prompt}],
            purpose="write",
            with_tools=False,
            model=route.model,
            tier=route.difficulty if route.difficulty != "disabled" else None,
        )
        return response.content.strip()
