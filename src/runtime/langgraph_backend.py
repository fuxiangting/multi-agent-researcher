"""Optional LangGraph backend for the architect -> coder -> reviewer -> tuner chain.

The primary orchestrator in this repository is the self-built ``WorkflowGraph``
(SQLite checkpoints, explicit loop bounds, no framework dependency).  This
adapter exists to show the same multi-agent chain expressed with LangGraph's
``StateGraph`` + conditional edges + checkpointer, which is the mapping most
interviewers expect when they ask "why not LangGraph?".

It is optional: ``langgraph`` is not imported unless this backend is used.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, TypedDict

from ..config import Settings
from ..utils.logger import get_logger
from .events import EventBus
from .llm import LLMClient

logger = get_logger("LangGraphBackend")


class SoftwareState(TypedDict, total=False):
    """Data model for SoftwareState."""
    requirement: str
    iteration: int
    max_loops: int
    verdict: Dict[str, Any]
    review_issues: list
    history: list
    design_output: str
    code_output: str
    review_output: str
    tuner_output: str


def build_software_graph(settings: Settings, llm: LLMClient, event_bus: EventBus, run_id: str):
    """Build software graph."""
    try:
        from langgraph.checkpoint.memory import MemorySaver
        from langgraph.graph import END, StateGraph
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "langgraph is not installed. Run: pip install langgraph"
        ) from exc

    from ..agents.architect_agent import ArchitectAgent
    from ..agents.coder_agent import CoderAgent
    from ..agents.reviewer_agent import ReviewerAgent
    from ..agents.tuner_agent import TunerAgent

    architect = ArchitectAgent(settings, llm, event_bus, run_id=run_id)
    coder = CoderAgent(settings, llm, event_bus, run_id=run_id)
    reviewer = ReviewerAgent(settings, llm, event_bus, run_id=run_id)
    tuner = TunerAgent(settings, llm, event_bus, run_id=run_id)
    max_loops = settings.harness.max_loop_iterations

    def append(state: SoftwareState, node: str) -> list:
        """Append."""
        return list(state.get("history", [])) + [{"node": node, "ts": time.time(), "orchestrator": "langgraph"}]

    async def architect_node(state: SoftwareState) -> Dict[str, Any]:
        """Architect node."""
        task = (
            f"需求：{state.get('requirement', '')}\n"
            "请先 inspect_schema 了解业务库，再把设计与验收标准写入 design.md。"
        )
        run = await architect.run_react(task)
        return {"design_output": run.output, "history": append(state, "architect")}

    async def coder_node(state: SoftwareState) -> Dict[str, Any]:
        """Coder node."""
        iteration = int(state.get("iteration", 0)) + 1
        issues = state.get("review_issues") or []
        suffix = ""
        if issues:
            suffix = "\n审查意见（必须修复）：\n" + "\n".join(f"- {i}" for i in issues)
        task = (
            "请根据 design.md 实现 solution.py，并用 code_exec 运行自测。"
            f"当前是第 {iteration} 轮实现。{suffix}"
        )
        run = await coder.run_react(task)
        return {
            "iteration": iteration,
            "code_output": run.output,
            "history": append(state, "coder"),
        }

    async def review_node(state: SoftwareState) -> Dict[str, Any]:
        """Review node."""
        task = (
            "请审查 workspace 中的 solution.py 是否符合 design.md 与验收标准。"
            "运行边界测试，最后输出 JSON 判决。"
            f"审查轮次：{state.get('iteration', 1)}"
        )
        run = await reviewer.run_react(task)
        verdict = ReviewerAgent.parse_verdict(run.output)
        return {
            "review_output": run.output,
            "verdict": verdict,
            "review_issues": verdict.get("issues", []),
            "history": append(state, "review"),
        }

    async def tuner_node(state: SoftwareState) -> Dict[str, Any]:
        """Tuner node."""
        task = (
            "请根据 design.md 与 review 意见优化实现，写出 solution_optimized.py，"
            "并用 code_exec 复跑测试。"
        )
        run = await tuner.run_react(task)
        return {"tuner_output": run.output, "history": append(state, "tuner")}

    def route_review(state: SoftwareState) -> str:
        """Route review."""
        if state.get("verdict", {}).get("pass", False):
            return "tuner"
        if int(state.get("iteration", 1)) < int(state.get("max_loops", max_loops)):
            return "coder"
        return "tuner"

    graph = StateGraph(SoftwareState)
    graph.add_node("architect", architect_node)
    graph.add_node("coder", coder_node)
    graph.add_node("review", review_node)
    graph.add_node("tuner", tuner_node)
    graph.set_entry_point("architect")
    graph.add_edge("architect", "coder")
    graph.add_edge("coder", "review")
    graph.add_conditional_edges("review", route_review, {"coder": "coder", "tuner": "tuner"})
    graph.add_edge("tuner", END)
    return graph.compile(checkpointer=MemorySaver())


async def run_software_langgraph(
    settings: Settings,
    llm: LLMClient,
    event_bus: EventBus,
    run_id: str,
    requirement: str,
) -> Dict[str, Any]:
    """Run software langgraph."""
    app = build_software_graph(settings, llm, event_bus, run_id)
    initial: SoftwareState = {
        "requirement": requirement,
        "iteration": 0,
        "max_loops": settings.harness.max_loop_iterations,
        "verdict": {},
        "review_issues": [],
        "history": [],
    }
    started = time.perf_counter()
    state = await app.ainvoke(
        initial,
        config={
            "configurable": {"thread_id": run_id},
            "recursion_limit": 30,
        },
    )
    workspace = Path(settings.harness.output_dir) / "workspace"
    artifacts = sorted(
        str(p.relative_to(workspace))
        for p in workspace.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    )
    return {
        "run_id": run_id,
        "orchestrator": "langgraph",
        "requirement": requirement,
        "verdict": state.get("verdict", {}),
        "iterations": state.get("iteration", 0),
        "artifacts": artifacts,
        "history": state.get("history", []),
        "elapsed": round(time.perf_counter() - started, 3),
    }
