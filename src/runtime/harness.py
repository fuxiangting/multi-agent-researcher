"""HarnessRuntime: the composition root for a single run.

It owns the run-scoped event bus, metrics, checkpointer, LLM and orchestrators.
A runtime is intentionally *per run*: that keeps traces, costs and evaluation
numbers isolated and makes the A/B comparison in self-evolution honest.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..config import Settings
from ..core.agent import BaseAgent
from ..core.evolution import Playbook, apply_playbook
from ..core.planner import PlannerAgent, ResearchResult
from ..evaluation.evaluator import EvaluationReport, Evaluator
from ..evaluation.judge import HeuristicJudge
from ..demo.fixtures import expected_for_topic
from ..utils.logger import get_logger
from .checkpoint import Checkpointer
from .events import EventBus, MetricsCollector
from .graph import WorkflowGraph
from .llm import LLMClient, MockLLM, build_llm
from .monitor import RuntimeMonitor

logger = get_logger("Harness")


class HarnessRuntime:
    """Run-scoped composition root: events, metrics, checkpoint, research/software."""
    def __init__(
        self,
        settings: Settings,
        *,
        run_id: Optional[str] = None,
        llm: Optional[LLMClient] = None,
        resume: bool = False,
    ):
        """Initialize HarnessRuntime."""
        self.settings = settings
        self.run_id = run_id or f"run_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        trace_path = str(Path(settings.harness.trace_dir) / f"{self.run_id}.jsonl")
        self.event_bus = EventBus(self.run_id, trace_path)
        self.metrics = MetricsCollector()
        self.event_bus.subscribe(self.metrics.observe)
        self.checkpointer = Checkpointer(str(Path(settings.harness.checkpoint_dir) / "harness.db"))
        self.llm = llm or build_llm(settings)
        if isinstance(self.llm, MockLLM):
            from ..demo.mocks import install_mock_handlers

            install_mock_handlers(self.llm)
        self.monitor = RuntimeMonitor(self.event_bus, self.metrics)
        self._started_at = time.time()
        self._resume = resume

    # --------------------------------------------------------------- research
    async def research(
        self,
        topic: str,
        *,
        architecture: str = "mq",
        workers: int = 3,
        plan_angles: int = 3,
        save: bool = True,
    ) -> ResearchResult:
        """Run the research pipeline for this run."""
        planner = PlannerAgent(
            self.settings,
            self.llm,
            self.event_bus,
            run_id=self.run_id,
            metrics=self.metrics,
        )
        self.checkpointer.save_run(self.run_id, kind="research", status="running", state={"topic": topic})
        try:
            result = await planner.research(
                topic,
                architecture=architecture,
                worker_count=max(1, workers),
                plan_angles=max(1, plan_angles),
            )
        except Exception as exc:  # noqa: BLE001
            self.checkpointer.save_run(
                self.run_id, kind="research", status="failed", state={"topic": topic, "error": str(exc)}
            )
            raise
        self.checkpointer.save_run(
            self.run_id, kind="research", status="finished", state={"topic": topic}, result=result.to_dict()
        )
        if save:
            self._save_research(result)
        return result

    async def evaluate(
        self,
        result: ResearchResult,
        *,
        expected: Optional[Dict[str, Any]] = None,
        use_llm_judge: bool = False,
    ) -> EvaluationReport:
        """Evaluate."""
        judge = None
        if use_llm_judge and not self.settings.offline:
            from ..evaluation.judge import LLMJudge

            judge = LLMJudge(self.llm, fallback=HeuristicJudge(self.settings.harness.require_citation))
        evaluator = Evaluator(
            judge=judge,
            require_citation=self.settings.harness.require_citation,
            threshold=self.settings.harness.quality_threshold,
        )
        report = await evaluator.evaluate(
            topic=result.topic,
            report=result.report,
            sources=result.sources,
            metrics=result.metrics,
            expected=expected or expected_for_topic(result.topic),
            architecture=result.architecture,
            run_id=self.run_id,
        )
        self.event_bus.emit(
            "evaluation_finished",
            agent="evaluator",
            success=report.success,
            score=report.quality.get("score", 0),
            coverage=report.quality.get("coverage", 0),
            citation=report.quality.get("citation_traceability", 0),
        )
        return report

    async def research_and_evaluate(
        self,
        topic: str,
        *,
        architecture: str = "mq",
        workers: int = 3,
        plan_angles: int = 3,
        expected: Optional[Dict[str, Any]] = None,
    ) -> Tuple[ResearchResult, EvaluationReport]:
        """Research and evaluate."""
        result = await self.research(topic, architecture=architecture, workers=workers, plan_angles=plan_angles)
        report = await self.evaluate(result, expected=expected)
        return result, report

    # --------------------------------------------------------------- software
    async def software(self, requirement: str, *, resume: bool = False) -> Dict[str, Any]:
        """Run the architect -> coder -> reviewer -> tuner graph."""
        from ..agents.architect_agent import ArchitectAgent
        from ..agents.coder_agent import CoderAgent
        from ..agents.reviewer_agent import ReviewerAgent
        from ..agents.tuner_agent import TunerAgent

        architect = ArchitectAgent(self.settings, self.llm, self.event_bus, run_id=self.run_id)
        coder = CoderAgent(self.settings, self.llm, self.event_bus, run_id=self.run_id)
        reviewer = ReviewerAgent(self.settings, self.llm, self.event_bus, run_id=self.run_id)
        tuner = TunerAgent(self.settings, self.llm, self.event_bus, run_id=self.run_id)

        graph = WorkflowGraph(
            "software",
            entry="architect",
            checkpointer=self.checkpointer,
            event_bus=self.event_bus,
            run_id=self.run_id,
        )

        async def architect_node(state: Dict[str, Any]) -> Dict[str, Any]:
            """Architect node."""
            task = (
                f"需求：{state.get('requirement', requirement)}\n"
                "请先 inspect_schema 了解业务库，再把设计与验收标准写入 design.md。"
            )
            run = await architect.run_react(task)
            return {"design_output": run.output, "design_sources": run.sources}

        async def coder_node(state: Dict[str, Any]) -> Dict[str, Any]:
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
                "code_steps": run.steps,
                "code_tools": run.tool_calls,
            }

        async def review_node(state: Dict[str, Any]) -> Dict[str, Any]:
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
                "review_steps": run.steps,
            }

        async def tuner_node(state: Dict[str, Any]) -> Dict[str, Any]:
            """Tuner node."""
            task = (
                "请根据 design.md 与 review 意见优化实现，写出 solution_optimized.py，"
                "并用 code_exec 复跑测试。"
            )
            run = await tuner.run_react(task)
            return {"tuner_output": run.output, "final_tuned": True}

        graph.add_node("architect", architect_node, retries=1, timeout=self.settings.harness.node_timeout, max_visits=2)
        graph.add_node("coder", coder_node, retries=1, timeout=self.settings.harness.node_timeout, max_visits=4)
        graph.add_node("review", review_node, retries=1, timeout=self.settings.harness.node_timeout, max_visits=4)
        graph.add_node("tuner", tuner_node, retries=1, timeout=self.settings.harness.node_timeout, max_visits=2)
        max_loops = self.settings.harness.max_loop_iterations

        graph.add_edge("architect", "coder")
        graph.add_edge("coder", "review")
        graph.add_edge(
            "review",
            "coder",
            condition=lambda s: not s.get("verdict", {}).get("pass", False)
            and int(s.get("iteration", 1)) < int(s.get("max_loops", max_loops)),
            label="issues -> fix",
        )
        graph.add_edge(
            "review",
            "tuner",
            condition=lambda s: s.get("verdict", {}).get("pass", False),
            label="pass",
        )
        graph.add_edge(
            "review",
            "tuner",
            condition=lambda s: True,
            label="max loops -> degrade",
        )
        graph.add_edge("tuner", None)

        self.checkpointer.save_run(
            self.run_id, kind="software", status="running", state={"requirement": requirement}
        )
        initial = {
            "requirement": requirement,
            "iteration": 0,
            "max_loops": max_loops,
            "verdict": {},
            "review_issues": [],
        }
        try:
            state = await graph.run(initial, resume=resume)
        except Exception as exc:  # noqa: BLE001
            self.checkpointer.save_run(
                self.run_id,
                kind="software",
                status="failed",
                state={"requirement": requirement, "error": str(exc)},
            )
            raise

        workspace = Path(self.settings.harness.output_dir) / "workspace"
        artifacts = sorted(
            str(p.relative_to(workspace))
            for p in workspace.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        )
        result = {
            "run_id": self.run_id,
            "requirement": requirement,
            "verdict": state.get("verdict", {}),
            "iterations": state.get("iteration", 0),
            "artifacts": artifacts,
            "graph": graph.mermaid(),
            "history": state.get("_history", []),
            "metrics": self.metrics.snapshot(),
        }
        self.checkpointer.save_run(self.run_id, kind="software", status="finished", state=state, result=result)
        self._save_json(f"software_{self.run_id}.json", result)
        return result

    async def software_langgraph(self, requirement: str) -> Dict[str, Any]:
        """Same software chain, orchestrated by LangGraph instead of WorkflowGraph."""
        from .langgraph_backend import run_software_langgraph

        self.checkpointer.save_run(
            self.run_id, kind="software_langgraph", status="running", state={"requirement": requirement}
        )
        try:
            result = await run_software_langgraph(
                self.settings, self.llm, self.event_bus, self.run_id, requirement
            )
        except Exception as exc:  # noqa: BLE001
            self.checkpointer.save_run(
                self.run_id,
                kind="software_langgraph",
                status="failed",
                state={"requirement": requirement, "error": str(exc)},
            )
            raise
        result["metrics"] = self.metrics.snapshot()
        self.checkpointer.save_run(
            self.run_id, kind="software_langgraph", status="finished", state=result
        )
        self._save_json(f"software_langgraph_{self.run_id}.json", result)
        return result

    # ---------------------------------------------------------------- helpers
    def health(self) -> Dict[str, Any]:
        """Return a runtime health snapshot."""
        return self.monitor.snapshot()

    def apply_playbook(self, playbook: Playbook) -> None:
        """Apply playbook."""
        self.settings = apply_playbook(self.settings, playbook)

    def _save_research(self, result: ResearchResult) -> None:
        """Internal helper: save research."""
        self._save_json(f"research_{self.run_id}.json", result.to_dict())
        report_dir = Path(self.settings.harness.output_dir) / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / f"{self.run_id}.md").write_text(result.report, encoding="utf-8")

    def _save_json(self, name: str, data: Dict[str, Any]) -> None:
        """Internal helper: save json."""
        path = Path(self.settings.harness.output_dir) / "runs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
