"""Planner: task decomposition, orchestration and result aggregation.

Three architectures are implemented to mirror the project's evolution:

``single``
    One agent owns search + reading + writing.  Baseline.
``direct``
    Planner calls worker agents directly (generation 2).  Tight coupling.
``mq``
    Planner publishes A2A task messages into worker mailboxes, workers publish
    results back (generation 3).  Idempotency, heartbeats and retries live on
    this path.

The planner never trusts a plan blindly: the JSON is schema-checked and falls
back to a deterministic decomposition when the model returns something invalid.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ..config import Settings
from ..runtime.budget import CostBudget
from ..runtime.events import EventBus, MetricsCollector
from ..runtime.llm import LLMClient, MockLLM
from ..runtime.model_router import ModelRouter
from ..utils.logger import get_logger
from .bus import MessageBus
from .memory import Embedder, build_embedder
from .protocol import MessageType, new_message

logger = get_logger("Planner")


@dataclass
class SubQuestion:
    """One planned sub-question with its worker, difficulty and model route."""
    id: str
    question: str
    worker: str = "searcher_1"
    depends_on: List[str] = field(default_factory=list)
    difficulty: str = "medium"
    tier: str = ""
    model: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict."""
        return {
            "id": self.id,
            "question": self.question,
            "worker": self.worker,
            "depends_on": self.depends_on,
            "difficulty": self.difficulty,
            "tier": self.tier,
            "model": self.model,
        }


@dataclass
class Plan:
    """A topic decomposition produced by the planner."""
    topic: str
    subquestions: List[SubQuestion]
    strategy: str = "parallel"
    source: str = "llm"  # llm | heuristic
    raw: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict."""
        return {
            "topic": self.topic,
            "strategy": self.strategy,
            "source": self.source,
            "subquestions": [q.to_dict() for q in self.subquestions],
        }


@dataclass
class ResearchResult:
    """Complete output of one research run."""
    topic: str
    report: str
    plan: Plan
    findings: List[Dict[str, Any]]
    sources: List[Dict[str, Any]]
    worker_results: List[Dict[str, Any]]
    architecture: str
    citation_errors: List[str] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)
    elapsed: float = 0.0
    run_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict."""
        return {
            "topic": self.topic,
            "report": self.report,
            "plan": self.plan.to_dict(),
            "findings": self.findings,
            "sources": self.sources,
            "worker_results": self.worker_results,
            "architecture": self.architecture,
            "citation_errors": self.citation_errors,
            "metrics": self.metrics,
            "elapsed": self.elapsed,
            "run_id": self.run_id,
        }


class PlannerAgent:
    """Plans sub-questions, dispatches workers, merges results and composes the report."""
    def __init__(
        self,
        settings: Settings,
        llm: LLMClient,
        event_bus: EventBus,
        *,
        run_id: str = "",
        metrics: Optional[MetricsCollector] = None,
    ):
        """Initialize PlannerAgent."""
        self.settings = settings
        self.llm = llm
        self.event_bus = event_bus
        self.run_id = run_id
        self.metrics = metrics or MetricsCollector()
        if metrics is None:
            self.event_bus.subscribe(self.metrics.observe)
        self.embedder = build_embedder(settings)
        self.model_router = ModelRouter(settings)
        self.workers: List[Any] = []
        self.writer: Any = None
        self.solo: Any = None
        self.bus: Optional[MessageBus] = None
        self._worker_index = 0
        self.cost_budget = CostBudget(settings.harness.cost_budget_usd)
        self._dead_emitted: set[str] = set()

    # ------------------------------------------------------------------ setup
    def _make_workers(self, count: int, run_id: str) -> List[Any]:
        """Create the searcher worker pool for one run."""
        from ..agents.searcher_agent import SearcherAgent

        workers = []
        for i in range(count):
            workers.append(
                SearcherAgent(
                    self.settings,
                    self.llm,
                    self.event_bus,
                    run_id=run_id,
                    name=f"searcher_{i + 1}",
                    heartbeat_enabled=True,
                )
            )
        return workers

    def _make_writer(self, run_id: str) -> Any:
        """Create the writer agent for one run."""
        from ..agents.writer_agent import WriterAgent

        return WriterAgent(self.settings, self.llm, self.event_bus, run_id=run_id)

    async def _setup_mq(self, worker_count: int, run_id: str) -> None:
        """Create the message bus, workers and writer for MQ mode."""
        self.bus = MessageBus(
            self.event_bus,
            idempotency_path=f"{self.settings.harness.output_dir}/idempotency.db",
            heartbeat_timeout=self.settings.harness.heartbeat_timeout,
            heartbeat_interval=self.settings.harness.heartbeat_interval,
            default_timeout=self.settings.harness.node_timeout,
        )
        await self.bus.start()
        self.workers = self._make_workers(worker_count, run_id)
        self.writer = self._make_writer(run_id)
        for worker in self.workers:
            await self.bus.register(worker)
        await self.bus.register(self.writer)

    async def _teardown_mq(self) -> None:
        """Stop the message bus and background tasks."""
        if self.bus:
            await self.bus.stop()
            self.bus = None

    # ------------------------------------------------------------- planning
    async def plan(self, topic: str, worker_count: int = 3, max_angles: Optional[int] = None) -> Plan:
        """Decompose a topic into routed sub-questions."""
        prompt = (
            "你是任务规划器。把调研主题拆成 3-5 个互不重复、可独立检索的子问题。\n"
            "只输出 JSON：{\"strategy\":\"parallel\",\"subquestions\":[{\"id\":\"q1\","
            "\"question\":\"...\"}]}\n"
            f"主题：{topic}"
        )
        try:
            plan_route = self.model_router.classify(topic, "plan")
            response = await self.llm.chat(
                [{"role": "system", "content": prompt}],
                agent="planner",
                purpose="plan",
                model=plan_route.model,
                tier=plan_route.difficulty,
                temperature=0.1,
                max_tokens=900,
            )
            self.event_bus.emit(
                "llm_call",
                agent="planner",
                purpose="plan",
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
                total_tokens=response.total_tokens,
                cost_usd=response.cost_usd,
                latency=response.latency,
                model=response.model,
                provider=response.provider,
                tier=response.tier,
                tool_calls=[],
            )
            plan = self._parse_plan(topic, response.content, worker_count)
            if plan:
                if max_angles:
                    plan.subquestions = plan.subquestions[:max_angles]
                return self._annotate_routes(plan)
        except Exception as exc:  # noqa: BLE001
            logger.warning("planner LLM failed, using heuristic decomposition: %s", exc)

        plan = self._heuristic_plan(topic, worker_count)
        if max_angles:
            plan.subquestions = plan.subquestions[:max_angles]
        return self._annotate_routes(plan)

    def _annotate_routes(self, plan: Plan) -> Plan:
        """Attach difficulty, tier and model to every sub-question."""
        for sub in plan.subquestions:
            route = self.model_router.classify(sub.question, "react")
            sub.difficulty = route.difficulty
            sub.tier = route.difficulty if route.difficulty != "disabled" else ""
            sub.model = route.model
        return plan

    def _parse_plan(self, topic: str, content: str, worker_count: int) -> Optional[Plan]:
        """Parse and validate the planner JSON, or return None."""
        text = content.strip()
        if "```" in text:
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        items = data.get("subquestions") or data.get("tasks") or []
        if not isinstance(items, list) or not items:
            return None
        subs: List[SubQuestion] = []
        for i, item in enumerate(items[:6]):
            if not isinstance(item, dict):
                continue
            question = str(item.get("question") or item.get("description") or "").strip()
            if not question:
                continue
            subs.append(
                SubQuestion(
                    id=str(item.get("id") or f"q{i + 1}"),
                    question=question,
                    worker=f"searcher_{(i % max(1, worker_count)) + 1}",
                )
            )
        if not subs:
            return None
        strategy = str(data.get("strategy", "parallel"))
        return Plan(topic=topic, subquestions=subs, strategy=strategy, source="llm", raw=data)

    @staticmethod
    def _heuristic_plan(topic: str, worker_count: int) -> Plan:
        """Deterministic fallback decomposition when the LLM plan is invalid."""
        templates = [
            ("q1", f"{topic} 的核心概念、最新进展与代表性工作"),
            ("q2", f"{topic} 的关键技术路线、架构与实现要点"),
            ("q3", f"{topic} 的工程挑战、失败模式与最佳实践"),
        ]
        subs = [
            SubQuestion(id=qid, question=q, worker=f"searcher_{(i % max(1, worker_count)) + 1}")
            for i, (qid, q) in enumerate(templates)
        ]
        return Plan(topic=topic, subquestions=subs, strategy="parallel", source="heuristic")

    # --------------------------------------------------------------- research
    async def research(
        self,
        topic: str,
        *,
        architecture: str = "mq",
        worker_count: int = 3,
        plan_angles: int = 3,
    ) -> ResearchResult:
        """Run the full research pipeline with the selected architecture."""
        started = time.perf_counter()
        self.event_bus.emit("run_started", agent="planner", topic=topic, architecture=architecture)
        plan = await self.plan(topic, worker_count, max_angles=plan_angles)
        self.event_bus.emit(
            "plan_created",
            agent="planner",
            source=plan.source,
            subquestions=[q.to_dict() for q in plan.subquestions],
        )

        if architecture == "single":
            result = await self._research_single(topic, plan)
        elif architecture == "direct":
            result = await self._research_direct(topic, plan, worker_count)
        else:
            result = await self._research_mq(topic, plan, worker_count)

        result.elapsed = time.perf_counter() - started
        result.run_id = self.run_id
        self.metrics.finish()
        result.metrics = self.metrics.snapshot()
        self.event_bus.emit(
            "run_finished",
            agent="planner",
            architecture=architecture,
            elapsed=result.elapsed,
            sources=len(result.sources),
            citation_errors=len(result.citation_errors),
            **{k: v for k, v in result.metrics.get("counters", {}).items()},
        )
        return result

    async def _research_single(self, topic: str, plan: Plan) -> ResearchResult:
        """Run the single-agent baseline."""
        from ..agents.solo_agent import SoloResearchAgent

        self.solo = SoloResearchAgent(self.settings, self.llm, self.event_bus, run_id=self.run_id)
        task = (
            f"调研主题：{topic}\n"
            "请依次完成这些子问题，然后直接写一份带引用编号的完整报告：\n"
            + "\n".join(f"- {q.question}" for q in plan.subquestions)
        )
        solo_route = self.model_router.classify(task, "react")
        run = await self.solo.run_react(
            task,
            model=self.settings.llm.model_for_tier(solo_route.difficulty, "react"),
            tier=solo_route.difficulty if solo_route.difficulty != "disabled" else "",
        )
        sources = await self._canonical_sources([{"agent": "solo_agent", "sources": run.sources}])
        findings = [{"task_id": "solo", "agent": "solo_agent", "output": run.output, "confidence": run.confidence}]
        errors = self._verify_citations(run.output, sources)
        return ResearchResult(
            topic=topic,
            report=run.output,
            plan=plan,
            findings=findings,
            sources=sources,
            worker_results=[{"agent": "solo_agent", "steps": run.steps, "tokens": run.tokens}],
            architecture="single",
            citation_errors=errors,
        )

    async def _research_direct(self, topic: str, plan: Plan, worker_count: int) -> ResearchResult:
        """Run workers via direct method calls (generation 2)."""
        workers = self._make_workers(worker_count, self.run_id)
        self.workers = workers
        sem = asyncio.Semaphore(worker_count)

        async def run_one(sub: SubQuestion, worker) -> Dict[str, Any]:
            """Run one."""
            async with sem:
                result = await worker.run_react(
                    sub.question, model=sub.model or None, tier=sub.tier or None
                )
                return {
                    "task_id": sub.id,
                    "question": sub.question,
                    "agent": worker.name,
                    "output": result.output,
                    "sources": result.sources,
                    "confidence": result.confidence,
                    "steps": result.steps,
                    "tokens": result.tokens,
                    "model": result.model,
                    "tier": result.tier,
                    "difficulty": sub.difficulty,
                    "loop_detected": result.loop_detected,
                }

        results = await asyncio.gather(
            *(run_one(sub, workers[i % len(workers)]) for i, sub in enumerate(plan.subquestions))
        )
        return await self._compose(topic, plan, results, "direct")

    async def _research_mq(self, topic: str, plan: Plan, worker_count: int) -> ResearchResult:
        """Dispatch tasks through the A2A message bus and collect results."""
        await self._setup_mq(worker_count, self.run_id)
        assert self.bus is not None
        sem = asyncio.Semaphore(worker_count)

        async def dispatch(sub: SubQuestion, attempt: int = 0) -> Dict[str, Any]:
            """Dispatch."""
            async with sem:
                worker = self._pick_worker()
                start = time.perf_counter()
                try:
                    response = await self.bus.send_task(
                        "planner",
                        worker.name,
                        {
                            "task_id": sub.id,
                            "question": sub.question,
                            "task": sub.question,
                            "model": sub.model,
                            "tier": sub.tier,
                            "difficulty": sub.difficulty,
                        },
                        timeout=self.settings.harness.node_timeout,
                    )
                    payload = response.payload
                    if payload.get("success") is False:
                        raise RuntimeError(payload.get("error") or "worker returned failure")
                    return {
                        "task_id": sub.id,
                        "question": sub.question,
                        "agent": worker.name,
                        "output": payload.get("result", ""),
                        "sources": payload.get("sources", []),
                        "confidence": float(payload.get("confidence", 0.7)),
                        "steps": int(payload.get("steps", 0)),
                        "tokens": int(payload.get("tokens", 0)),
                        "model": payload.get("model", sub.model),
                        "tier": payload.get("tier", sub.tier),
                        "difficulty": sub.difficulty,
                        "loop_detected": bool(payload.get("loop_detected")),
                        "elapsed": time.perf_counter() - start,
                    }
                except Exception as exc:  # noqa: BLE001
                    self.event_bus.emit(
                        "worker_failed",
                        agent=worker.name,
                        task_id=sub.id,
                        attempt=attempt,
                        error=str(exc),
                    )
                    if attempt < self.settings.harness.max_retries:
                        self.event_bus.emit("retry", agent="planner", task_id=sub.id, attempt=attempt + 1)
                        await asyncio.sleep(0.05)
                        return await dispatch(sub, attempt + 1)
                    return {
                        "task_id": sub.id,
                        "question": sub.question,
                        "agent": worker.name,
                        "output": "",
                        "sources": [],
                        "confidence": 0.0,
                        "steps": 0,
                        "tokens": 0,
                        "error": str(exc),
                    }

        results = await asyncio.gather(*(dispatch(sub) for sub in plan.subquestions))
        await self._teardown_mq()
        return await self._compose(topic, plan, results, "mq")

    def _pick_worker(self) -> Any:
        """Choose the next alive worker, degrading if all are dead."""
        if not self.workers:
            raise RuntimeError("no workers configured")
        if self.bus:
            alive = [w for w in self.workers if self.bus.alive(w.name)]
            if not alive:
                # Degrade: revive the least-recently-used worker rather than
                # failing the whole run.
                self.event_bus.emit("degrade", agent="planner", reason="all workers dead")
                alive = self.workers
        else:
            alive = self.workers
        worker = alive[self._worker_index % len(alive)]
        self._worker_index += 1
        return worker

    # --------------------------------------------------------------- compose
    async def _compose(
        self,
        topic: str,
        plan: Plan,
        results: List[Dict[str, Any]],
        architecture: str,
    ) -> ResearchResult:
        # dedupe by task id, keeping the highest-confidence copy
        """Deduplicate results, canonicalize sources and compose the report."""
        deduped: Dict[str, Dict[str, Any]] = {}
        for item in results:
            key = str(item.get("task_id") or item.get("question"))
            old = deduped.get(key)
            if old is None or item.get("confidence", 0) > old.get("confidence", 0):
                deduped[key] = item
        unique = list(deduped.values())

        sources = await self._canonical_sources(unique)
        findings = [
            {
                "task_id": r.get("task_id"),
                "question": r.get("question"),
                "agent": r.get("agent"),
                "output": r.get("output", ""),
                "confidence": r.get("confidence", 0.0),
                "sources": r.get("sources", []),
            }
            for r in unique
        ]

        writer = self._make_writer(self.run_id)
        writer_input = {
            "topic": topic,
            "subquestions": [q.question for q in plan.subquestions],
            "findings": findings,
            "sources": sources,
        }
        report = await writer.compose(writer_input)
        errors = self._verify_citations(report, sources)
        if errors and self.settings.harness.require_citation:
            self.event_bus.emit("citation_repair", agent="writer", errors=errors[:8])
            repair_input = dict(writer_input)
            repair_input["citation_errors"] = errors
            report = await writer.compose(repair_input, repair=True)
            errors = self._verify_citations(report, sources)

        return ResearchResult(
            topic=topic,
            report=report,
            plan=plan,
            findings=findings,
            sources=sources,
            worker_results=results,
            architecture=architecture,
            citation_errors=errors,
        )

    async def _canonical_sources(self, results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Deduplicate sources by URL and assign S1..Sn ids."""
        seen: Dict[str, Dict[str, Any]] = {}
        for result in results:
            for src in result.get("sources", []) or []:
                url = str(src.get("url", ""))
                if not url or url in seen:
                    continue
                seen[url] = {
                    "title": src.get("title") or url,
                    "url": url,
                    "agent": result.get("agent", ""),
                }
        sources = []
        for i, (url, item) in enumerate(seen.items(), 1):
            item["id"] = f"S{i}"
            sources.append(item)
        return sources

    @staticmethod
    def _verify_citations(report: str, sources: List[Dict[str, Any]]) -> List[str]:
        """Return citation ids that do not exist in the source list."""
        valid = {s["id"] for s in sources}
        refs = set(re.findall(r"\[(S\d+)\]", report))
        return sorted(refs - valid)
