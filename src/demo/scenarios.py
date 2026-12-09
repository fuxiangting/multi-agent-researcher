"""Runnable demo scenarios.

Each scenario returns a small result object ``{title, passed, lines}`` so the
top-level runner can print a consistent report and a final pass/fail summary.
Everything runs offline by default; the same code paths are used in real mode.
"""

from __future__ import annotations

import asyncio
import copy
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..config import MemorySettings, Settings, load_settings
from ..core.agent import AgentConfig, BaseAgent
from ..core.bus import MessageBus
from ..core.evolution import Playbook, PlaybookStore, SelfEvolutionEngine, apply_playbook
from ..core.memory import LayeredMemory, LocalHashEmbedding
from ..core.protocol import A2AMessage, MessageType, ProtocolError
from ..core.tools import tool
from ..evaluation.evaluator import EvaluationReport, Evaluator
from ..runtime.checkpoint import Checkpointer
from ..runtime.events import EventBus
from ..runtime.graph import WorkflowGraph
from ..runtime.harness import HarnessRuntime
from ..runtime.llm import MockLLM, MockContext, LLMResponse, mock_final, mock_tool
from ..runtime.model_router import ModelRouter
from . import fixtures


@dataclass
class ScenarioResult:
    """Result of one demo scenario."""
    title: str
    passed: bool
    lines: List[str]

    def render(self) -> str:
        """Render the object for display."""
        head = f"[{'PASS' if self.passed else 'FAIL'}] {self.title}"
        return head + "\n" + "\n".join(f"  {line}" for line in self.lines)


def _slug(text: str, limit: int = 24) -> str:
    """Create a filesystem-safe slug."""
    cleaned = re.sub(r"[^0-9A-Za-z一-鿿]+", "_", text or "topic").strip("_")
    return (cleaned or "topic")[:limit]


def _prepare(base: Settings, name: str) -> Settings:
    """Clone settings and redirect output/checkpoint/trace paths."""
    settings = copy.deepcopy(base)
    root = Path(base.harness.output_dir) / name
    settings.harness.output_dir = str(root)
    settings.harness.checkpoint_dir = str(root / "checkpoints")
    settings.harness.trace_dir = str(root / "traces")
    settings.harness.audit_file = str(root / "audit.jsonl")
    settings.ensure_dirs()
    return settings


# ---------------------------------------------------------------------------
# 1. research: plan -> parallel workers (A2A/MQ) -> writer -> verify/eval
# ---------------------------------------------------------------------------

async def run_research_demo(base: Settings, topic: str = "RAG 技术最新进展") -> ScenarioResult:
    """Run research demo."""
    settings = _prepare(base, "01_research")
    rt = HarnessRuntime(settings, run_id=f"demo_research_{int(time.time())}")
    result, report = await rt.research_and_evaluate(topic, workers=3)
    events = rt.event_bus.history()
    a2a = [e for e in events if e.type == "a2a_sent"]
    tools = [e for e in events if e.type == "tool_call"]
    heartbeats = [e for e in events if e.type == "heartbeat"]
    lines = [
        f"topic: {topic}",
        f"plan source: {result.plan.source}; subquestions: {len(result.plan.subquestions)}",
        "subquestions: " + " | ".join(q.question for q in result.plan.subquestions),
        "routing: "
        + " | ".join(f"{q.id}:{q.difficulty}->{q.model}" for q in result.plan.subquestions),
        f"A2A messages: {len(a2a)} sent, {len(heartbeats)} heartbeats",
        f"tool calls: {len(tools)}; sources: {len(result.sources)}; citation errors: {len(result.citation_errors)}",
        f"worker results: {[(w.get('agent'), w.get('tokens'), w.get('steps')) for w in result.worker_results]}",
        f"tokens: {result.metrics.get('counters', {}).get('tokens', 0)}; "
        f"cost: ${result.metrics.get('cost_usd', 0):.5f}; wall: {result.metrics.get('wall_time', 0):.2f}s",
        "",
        "--- report (first 1400 chars) ---",
        result.report[:1400],
        "",
        report.format_markdown(),
        f"saved: {Path(settings.harness.output_dir) / 'reports' / (rt.run_id + '.md')}",
    ]
    passed = (
        report.success
        and len(result.sources) >= 2
        and len(result.plan.subquestions) >= 2
        and len(tools) >= 4
        and not result.citation_errors
    )
    return ScenarioResult("多 Agent 调研（Planner → 并行 Worker → Writer）", passed, lines)


# ---------------------------------------------------------------------------
# 1b. difficulty-aware model routing
# ---------------------------------------------------------------------------

async def run_routing_demo(base: Settings) -> ScenarioResult:
    """Run routing demo."""
    settings = copy.deepcopy(base)
    settings.llm.difficulty_routing = True
    settings.llm.tiers = {}  # show the model-tier mapping without provider overrides
    settings.llm.easy_model = "gpt-4o-mini"
    settings.llm.medium_model = "gpt-4o-mini"
    settings.llm.hard_model = "gpt-4o"  # illustrative; set to a model you can access
    router = ModelRouter(settings)
    samples = [
        ("RAG 是什么？", "question"),
        ("对比 BM25 与向量检索的架构取舍，并说明为什么这样设计", "question"),
        (
            "设计一个支持幂等、心跳、崩溃恢复的多 Agent 编排系统，"
            "并说明并发竞态、一致性验证和成本上限如何落地",
            "plan",
        ),
    ]
    lines = []
    difficulties = set()
    for text, kind in samples:
        route = router.classify(text, kind)
        difficulties.add(route.difficulty)
        lines.append(
            f"[{route.difficulty}] score={route.score:.2f} model={route.model} kind={kind}"
        )
        lines.append(f"  question: {text}")
        lines.append(f"  reasons : {route.reasons}")
    lines.append("")
    lines.append("规则：easy/medium 用便宜模型，hard/planning 用强模型；阈值可在 config.yaml 调整。")
    passed = {"easy", "medium", "hard"} <= difficulties and any(
        router.classify(text, kind).model == settings.llm.hard_model for text, kind in samples
    )
    return ScenarioResult("模型路由：按问题难度选择 easy/medium/hard 模型", passed, lines)


# ---------------------------------------------------------------------------
# 2. A2A guarantees: idempotency, strict schema, heartbeat/dead detection
# ---------------------------------------------------------------------------

class _DummyWorker:
    """Minimal A2A worker used by the A2A demo."""
    def __init__(self, name: str, heartbeat: bool = True):
        """Initialize _DummyWorker."""
        self.name = name
        self.heartbeat_enabled = heartbeat
        self.count = 0

    async def handle_message(self, message: A2AMessage) -> A2AMessage:
        """Handle message."""
        self.count += 1
        await asyncio.sleep(0.05)
        return message.reply(MessageType.TASK_RESULT, {"result": "ok", "executions": self.count})


async def run_a2a_demo(base: Settings) -> ScenarioResult:
    """Run a2a demo."""
    settings = _prepare(base, "02_a2a")
    event_bus = EventBus("demo_a2a", str(Path(settings.harness.trace_dir) / "a2a.jsonl"))
    bus = MessageBus(event_bus, heartbeat_timeout=0.8, heartbeat_interval=0.2)
    await bus.start()
    worker = _DummyWorker("worker_live")
    dead = _DummyWorker("worker_dead", heartbeat=False)
    await bus.register(worker, heartbeat=True)
    await bus.register(dead, heartbeat=False)

    first = await bus.send_task("planner", "worker_live", {"task": "x"}, message_id="demo-dup-1")
    second = await bus.send_task("planner", "worker_live", {"task": "x"}, message_id="demo-dup-1")
    await asyncio.sleep(0.9)
    dead_agents = bus.dead_agents()
    heartbeats = event_bus.history("heartbeat")

    schema_rejected = False
    schema_error = ""
    try:
        A2AMessage.from_dict({"message_id": "m1", "sender": "a", "receiver": "b", "payload": {}})
    except ProtocolError as exc:
        schema_rejected = True
        schema_error = str(exc)

    lines = [
        f"duplicate message_id=demo-dup-1 executed {worker.count} time(s) (expected 1)",
        f"first result={first.payload.get('result')} executions={first.payload.get('executions')}",
        f"duplicate result={second.payload.get('result')} executions={second.payload.get('executions')}",
        f"heartbeats observed: {len(heartbeats)}",
        f"dead agents after timeout: {dead_agents}",
        f"strict schema rejection: {schema_rejected} ({schema_error})",
        f"bus stats: {json.dumps(bus.stats(), ensure_ascii=False)}",
    ]
    await bus.stop()
    passed = worker.count == 1 and schema_rejected and "worker_dead" in dead_agents and len(heartbeats) > 0
    return ScenarioResult("A2A 协议：消息幂等 / 严格 schema / 心跳失联", passed, lines)


# ---------------------------------------------------------------------------
# 3. layered memory: short-term -> semantic -> FAISS long-term recall
# ---------------------------------------------------------------------------

async def run_memory_demo(base: Settings) -> ScenarioResult:
    """Run memory demo."""
    memory_settings = MemorySettings(
        short_term_tokens=320,
        semantic_tokens=220,
        context_tokens=520,
        long_term_top_k=3,
        embedding_dim=128,
    )
    memory = LayeredMemory(memory_settings, LocalHashEmbedding(128), agent="memory_demo")
    for i in range(26):
        memory.append(
            "user" if i % 2 == 0 else "assistant",
            f"第{i}轮：RAG 混合检索、BM25 与 FAISS 向量长期记忆的讨论；"
            f"结论 {i} 需要保留来源与不确定性。" * 2,
        )
    before = memory.snapshot()
    compaction = await memory.compact(reason="demo")
    after = memory.snapshot()
    hits = await memory.recall("FAISS 向量 长期记忆 召回", 3)
    context = memory.get_messages()
    lines = [
        f"before: {before}",
        f"compaction: removed={compaction.removed_messages}, long_term_added={compaction.long_term_added}, "
        f"tokens {compaction.tokens_before} -> {compaction.tokens_after}",
        f"summary: {compaction.summary[:180]}",
        f"after: {after}",
        f"recall top-k: {[(h[0].content[:46], round(h[1], 3)) for h in hits]}",
        f"context messages={len(context)}, tokens={memory.tokens(context)} (budget {memory_settings.context_tokens})",
        f"recent messages preserved verbatim: {[m.get('content', '')[:36] for m in context[-2:]]}",
    ]
    passed = (
        compaction.compacted
        and after["long_term_records"] > 0
        and after["short_term_messages"] < before["short_term_messages"]
        and len(hits) > 0
        and memory.tokens(context) <= memory_settings.context_tokens + 80
    )
    return ScenarioResult("多级记忆：短期原文 / 语义摘要 / FAISS 长期召回", passed, lines)


# ---------------------------------------------------------------------------
# 4. ReAct guards: repeated tool pattern + token budget convergence
# ---------------------------------------------------------------------------

class _LoopAgent(BaseAgent):
    """Minimal tool-using agent used by the guard demo."""
    def _register_tools(self) -> None:
        """Register the tools this agent is allowed to use."""
        @tool(name="ping", description="ping")
        async def ping(value: str) -> str:
            """Ping."""
            return "pong"

        self.add_tool(ping)


async def run_loop_demo(base: Settings) -> ScenarioResult:
    """Run loop demo."""
    settings = copy.deepcopy(base)
    settings.permissions["loop_agent"] = ["ping"]
    settings.permissions["budget_agent"] = ["ping"]

    llm = MockLLM(settings.llm)

    def loop_handler(ctx: MockContext) -> LLMResponse:
        """Loop handler."""
        if ctx.purpose == "final":
            return mock_final("已收敛：同一工具重复调用被检测到，基于已有信息给出结论。置信度: 0.55")
        return mock_tool("ping", value="same-args")

    llm.register("loop_agent", loop_handler)
    event_bus = EventBus("demo_loop")
    agent = _LoopAgent(
        AgentConfig(
            name="loop_agent",
            role="loop测试",
            goal="复现死循环并验证确定性拦截",
            max_steps=7,
            repeat_limit=2,
        ),
        settings,
        llm,
        event_bus,
    )
    loop_result = await agent.run_react("重复调用同一工具")
    loop_events = [e for e in event_bus.history() if e.type in ("loop_detected", "react_forced_convergence")]

    def budget_handler(ctx: MockContext) -> LLMResponse:
        """Budget handler."""
        if ctx.purpose == "final":
            return mock_final("预算耗尽，已强制收敛并标注不确定。置信度: 0.5")
        return mock_tool("ping", value="fill-token-budget" * 4)

    llm.register("budget_agent", budget_handler)
    budget_agent = _LoopAgent(
        AgentConfig(name="budget_agent", role="budget测试", goal="验证 token 预算", max_steps=8, repeat_limit=99),
        settings,
        llm,
        EventBus("demo_budget"),
    )
    budget_agent.config.name = "budget_agent"
    budget_agent.name = "budget_agent"
    budget_result = await budget_agent.run_react("耗尽 token 预算", token_limit=40)

    lines = [
        f"loop agent: loop_detected={loop_result.loop_detected}, steps={loop_result.steps}, "
        f"output={loop_result.output[:56]}",
        f"loop guard events: {[e.type for e in loop_events]}",
        f"budget agent: budget_exceeded={budget_result.budget_exceeded}, steps={budget_result.steps}, "
        f"tokens={budget_result.tokens}, output={budget_result.output[:56]}",
    ]
    passed = (
        loop_result.loop_detected
        and loop_result.steps <= 7
        and budget_result.budget_exceeded
        and bool(budget_result.output)
    )
    return ScenarioResult("ReAct 三层闸：最大步数 / 重复模式 / token 预算", passed, lines)


# ---------------------------------------------------------------------------
# 5. software chain: architect -> coder -> reviewer -> (loop) -> tuner
# ---------------------------------------------------------------------------

async def run_software_demo(base: Settings) -> ScenarioResult:
    """Run software demo."""
    settings = _prepare(base, "05_software")
    rt = HarnessRuntime(settings, run_id=f"demo_software_{int(time.time())}")
    result = await rt.software("实现告警分析函数，统计 CPU 超阈值次数并按设备聚合")
    history = [h["node"] for h in result.get("history", [])]
    lines = [
        f"graph: {' -> '.join(history)}",
        f"review loop observed: coder/review repeated {history.count('coder')} times",
        f"verdict: {result.get('verdict')}",
        f"artifacts: {result.get('artifacts')}",
        "mermaid:",
        result.get("graph", ""),
    ]
    passed = (
        result.get("verdict", {}).get("pass") is True
        and history.count("coder") >= 2
        and any(a.endswith("design.md") for a in result.get("artifacts", []))
        and any("solution_optimized.py" in a for a in result.get("artifacts", []))
    )
    return ScenarioResult("架构师 → 编码 → 审查 → 调优（带审查回环）", passed, lines)


# ---------------------------------------------------------------------------
# 6. checkpoint crash recovery
# ---------------------------------------------------------------------------

async def run_langgraph_demo(base: Settings) -> ScenarioResult:
    """Run langgraph demo."""
    settings = _prepare(base, "05b_langgraph")
    rt = HarnessRuntime(settings, run_id=f"demo_langgraph_{int(time.time())}")
    try:
        result = await rt.software_langgraph("实现告警分析函数，统计 CPU 超阈值次数并按设备聚合")
    except Exception as exc:  # noqa: BLE001
        return ScenarioResult(
            "LangGraph 编排后端（对照自研 WorkflowGraph）",
            False,
            [f"langgraph backend unavailable: {exc}", "install with: pip install langgraph"],
        )
    history = [h["node"] for h in result.get("history", [])]
    lines = [
        f"orchestrator: {result.get('orchestrator')}",
        f"graph: {' -> '.join(history)}",
        f"review loop observed: coder/review repeated {history.count('coder')} times",
        f"verdict: {result.get('verdict')}",
        f"artifacts: {result.get('artifacts')}",
        f"elapsed: {result.get('elapsed')}s",
        "mapping: LangGraph StateGraph + add_conditional_edges + MemorySaver; "
        "durable SQLite checkpoints remain in the self-built WorkflowGraph.",
    ]
    passed = (
        result.get("verdict", {}).get("pass") is True
        and history.count("coder") >= 2
        and "langgraph" in str(result.get("orchestrator", ""))
    )
    return ScenarioResult("LangGraph 编排后端（对照自研 WorkflowGraph）", passed, lines)


async def run_recovery_demo(base: Settings) -> ScenarioResult:
    """Run recovery demo."""
    settings = _prepare(base, "06_recovery")
    checkpoint = Checkpointer(str(Path(settings.harness.checkpoint_dir) / "recovery.db"))
    event_bus = EventBus("demo_recovery")
    run_id = "recovery_demo"

    async def node_a(state: Dict[str, Any]) -> Dict[str, Any]:
        """Node a."""
        return {"a": True}

    async def node_b(state: Dict[str, Any]) -> Dict[str, Any]:
        """Node b."""
        if not state.get("allow_b"):
            raise RuntimeError("simulated crash in node_b")
        return {"b": True}

    async def node_c(state: Dict[str, Any]) -> Dict[str, Any]:
        """Node c."""
        return {"c": True}

    graph = WorkflowGraph("recovery", entry="a", checkpointer=checkpoint, event_bus=event_bus, run_id=run_id)
    graph.add_node("a", node_a).add_node("b", node_b, retries=0, max_visits=2).add_node("c", node_c)
    graph.add_edge("a", "b").add_edge("b", "c").add_edge("c", None)

    crashed = False
    try:
        await graph.run({"allow_b": False})
    except Exception:
        crashed = True
    latest = checkpoint.latest(run_id)
    history_before = checkpoint.history(run_id)
    state = dict(latest["state"]) if latest else {}
    state["allow_b"] = True
    if latest:
        checkpoint.save_checkpoint(
            run_id, node=latest["node"], next_node=latest["next_node"], status="failed", state=state
        )
    final_state = await graph.run({"allow_b": True}, resume=True)
    history_after = checkpoint.history(run_id)

    lines = [
        f"first run crashed: {crashed}",
        f"checkpoint before resume: node={latest['node']} next={latest['next_node']} status={latest['status']}",
        f"checkpoint records before resume: {[h['node'] for h in history_before]}",
        f"resumed state keys: {sorted(k for k in final_state if not k.startswith('_'))}",
        f"nodes executed after resume: {[h['node'] for h in final_state['_history']]}",
        f"checkpoint records after resume: {[h['node'] for h in history_after]}",
    ]
    passed = crashed and latest is not None and latest["next_node"] == "b" and bool(final_state.get("c"))
    return ScenarioResult("状态持久化与崩溃恢复（checkpoint + resume）", passed, lines)


# ---------------------------------------------------------------------------
# 7. single vs multi baseline
# ---------------------------------------------------------------------------

def _avg(reports: List[EvaluationReport], attr: str) -> float:
    """Average an evaluation metric across reports."""
    if not reports:
        return 0.0
    if attr == "quality":
        return sum(r.quality.get("score", 0) for r in reports) / len(reports)
    if attr == "tokens":
        return sum(r.efficiency.get("tokens", 0) for r in reports) / len(reports)
    if attr == "wall":
        return sum(r.efficiency.get("wall_time", 0) for r in reports) / len(reports)
    if attr == "citation":
        return sum(r.quality.get("citation_traceability", 0) for r in reports) / len(reports)
    return 0.0


async def run_baseline_demo(base: Settings) -> ScenarioResult:
    """Run baseline demo."""
    topics = fixtures.demo_topics()[:2]
    single_reports: List[EvaluationReport] = []
    multi_reports: List[EvaluationReport] = []
    for topic in topics:
        name = _slug(topic)
        s1 = _prepare(base, f"07_single/{name}")
        rt1 = HarnessRuntime(s1, run_id=f"single_{int(time.time()*1000)}")
        _, r1 = await rt1.research_and_evaluate(topic, architecture="single")
        single_reports.append(r1)

        s2 = _prepare(base, f"07_multi/{name}")
        rt2 = HarnessRuntime(s2, run_id=f"multi_{int(time.time()*1000)}")
        _, r2 = await rt2.research_and_evaluate(topic, architecture="mq", workers=3)
        multi_reports.append(r2)

    lines = [
        "single-agent baseline:",
        f"  success_rate={Evaluator.success_rate(single_reports):.2f}, "
        f"quality={_avg(single_reports, 'quality'):.3f}, citation={_avg(single_reports, 'citation'):.2f}, "
        f"tokens={_avg(single_reports, 'tokens'):.0f}, wall={_avg(single_reports, 'wall'):.2f}s",
        "multi-agent (MQ):",
        f"  success_rate={Evaluator.success_rate(multi_reports):.2f}, "
        f"quality={_avg(multi_reports, 'quality'):.3f}, citation={_avg(multi_reports, 'citation'):.2f}, "
        f"tokens={_avg(multi_reports, 'tokens'):.0f}, wall={_avg(multi_reports, 'wall'):.2f}s",
        "comparison:",
        json.dumps(
            Evaluator.compare("single", single_reports, "multi_mq", multi_reports),
            ensure_ascii=False,
            indent=2,
        ),
    ]
    passed = (
        Evaluator.success_rate(multi_reports) > Evaluator.success_rate(single_reports)
        and _avg(multi_reports, "quality") > _avg(single_reports, "quality")
    )
    return ScenarioResult("单 Agent vs 多 Agent 基线对比", passed, lines)


# ---------------------------------------------------------------------------
# 8. self-evolution with A/B guardrail
# ---------------------------------------------------------------------------

async def _run_suite(base: Settings, playbook: Playbook, topics: List[str], tag: str) -> Tuple[List[Any], List[EvaluationReport]]:
    """Run a topic suite with one playbook."""
    results = []
    reports = []
    for i, topic in enumerate(topics):
        settings = apply_playbook(base, playbook)
        root = Path(base.harness.output_dir) / "08_evolution" / f"v{playbook.version}_{tag}_{i}"
        settings.harness.output_dir = str(root)
        settings.harness.checkpoint_dir = str(root / "checkpoints")
        settings.harness.trace_dir = str(root / "traces")
        settings.harness.audit_file = str(root / "audit.jsonl")
        settings.ensure_dirs()
        rt = HarnessRuntime(settings, run_id=f"evo_v{playbook.version}_{tag}_{i}_{int(time.time()*1000)}")
        result, report = await rt.research_and_evaluate(
            topic,
            workers=max(1, playbook.workers),
            plan_angles=max(1, playbook.plan_angles),
        )
        results.append(result)
        reports.append(report)
    return results, reports


def _summary_line(name: str, summary: Dict[str, Any]) -> str:
    """Format one suite summary for CLI/demo output."""
    return (
        f"{name}: success={summary['success_rate']:.2f}, "
        f"quality={summary['quality']:.3f}, coverage={summary['coverage']:.2f}, "
        f"citation={summary['citation']:.2f}, tokens={summary['tokens']}, "
        f"wall={summary['wall_time']:.2f}s"
    )


def _summary(reports: List[EvaluationReport]) -> Dict[str, Any]:
    """Aggregate one suite of evaluation reports for the UI."""
    n = max(1, len(reports))
    return {
        "success_rate": round(Evaluator.success_rate(reports), 3),
        "quality": round(_avg(reports, "quality"), 3),
        "coverage": round(sum(r.quality.get("coverage", 0) for r in reports) / n, 3),
        "citation": round(_avg(reports, "citation"), 3),
        "tokens": round(_avg(reports, "tokens")),
        "cost_usd": round(sum(r.efficiency.get("cost_usd", 0) for r in reports) / n, 6),
        "wall_time": round(_avg(reports, "wall"), 3),
    }


def _topic_rows(reports: List[EvaluationReport]) -> List[Dict[str, Any]]:
    """Per-topic rows for the evolution panel."""
    return [
        {
            "topic": r.topic,
            "success": r.success,
            "score": round(r.quality.get("score", 0), 3),
            "coverage": round(r.quality.get("coverage", 0), 3),
            "citation": round(r.quality.get("citation_traceability", 0), 3),
            "tokens": r.efficiency.get("tokens", 0),
            "wall_time": r.efficiency.get("wall_time", 0),
        }
        for r in reports
    ]


async def run_evolution_experiment(base: Settings, progress=None) -> Dict[str, Any]:
    """Run baseline -> diagnose -> candidate -> A/B -> promote/reject.

    ``progress`` is an optional sync callback ``(phase, payload)`` used by the
    web dashboard to stream phase events.
    """
    topics = fixtures.demo_topics()
    store = PlaybookStore(str(Path(base.harness.output_dir) / "08_evolution" / "playbook.json"))
    engine = SelfEvolutionEngine(store)
    current = Playbook(
        version=0,
        workers=1,
        plan_angles=2,
        max_steps=4,
        repeat_limit=2,
        search_max_results=2,
        require_citation=False,
        worker_model=base.llm.worker_model,
        changelog=["initial baseline: 1 worker, 2 angles, no citation requirement"],
    )

    def emit(phase: str, payload: Dict[str, Any]) -> None:
        if progress:
            progress(phase, payload)

    emit("baseline_started", {"playbook": current.to_dict(), "topics": topics})
    _, current_reports = await _run_suite(base, current, topics, "baseline")
    emit("baseline_done", {
        "playbook": current.to_dict(),
        "summary": _summary(current_reports),
        "topics": _topic_rows(current_reports),
    })

    actions = engine.diagnose([r.to_dict() for r in current_reports])
    action_rows = [
        {"key": a.key, "value": a.value, "reason": a.reason, "lesson": a.lesson}
        for a in actions
    ]
    emit("diagnosed", {"actions": action_rows})

    candidate = engine.propose(current, actions)
    emit("candidate_started", {"playbook": candidate.to_dict()})
    _, candidate_reports = await _run_suite(base, candidate, topics, "candidate")
    emit("candidate_done", {
        "playbook": candidate.to_dict(),
        "summary": _summary(candidate_reports),
        "topics": _topic_rows(candidate_reports),
    })

    decision = engine.decide(
        [r.to_dict() for r in current_reports],
        [r.to_dict() for r in candidate_reports],
        max_cost_increase=0.9,
    )
    if decision["promoted"]:
        engine.promote(candidate, decision["reason"])
        active = candidate
    else:
        engine.reject(current, candidate, decision["reason"])
        active = current
    emit("decided", decision)

    passed = (
        decision["promoted"]
        and Evaluator.success_rate(candidate_reports) > Evaluator.success_rate(current_reports)
        and _avg(candidate_reports, "quality") > _avg(current_reports, "quality")
    )
    return {
        "passed": passed,
        "topics": topics,
        "baseline": {
            "playbook": current.to_dict(),
            "summary": _summary(current_reports),
            "topics": _topic_rows(current_reports),
        },
        "candidate": {
            "playbook": candidate.to_dict(),
            "summary": _summary(candidate_reports),
            "topics": _topic_rows(candidate_reports),
        },
        "actions": action_rows,
        "changelog": candidate.changelog,
        "lessons": candidate.lessons,
        "decision": decision,
        "active_version": active.version,
        "persisted": str(store.path),
    }


async def run_evolution_demo(base: Settings) -> ScenarioResult:
    """Run evolution demo."""
    data = await run_evolution_experiment(base)
    current = data["baseline"]
    candidate = data["candidate"]
    decision = data["decision"]
    lines = [
        _summary_line(f"v{current['playbook']['version']} baseline", current["summary"]),
        "",
        "diagnosis:",
        *[
            f"  - {a['key']}: {current['playbook'].get(a['key'])} -> {a['value']} ({a['reason']})"
            for a in data["actions"]
        ],
        "",
        "candidate changelog:",
        *[f"  - {c}" for c in data["changelog"]],
        f"candidate lessons: {data['lessons']}",
        "",
        _summary_line(f"v{candidate['playbook']['version']} candidate", candidate["summary"]),
        "",
        f"decision: {'PROMOTED' if decision['promoted'] else 'REJECTED'} ({decision['reason']})",
        f"active playbook: v{data['active_version']}",
        f"persisted: {data['persisted']}",
    ]
    return ScenarioResult("自进化：评测 → 诊断 → 提案 → A/B → 晋级/回滚", data["passed"], lines)
