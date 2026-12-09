"""Base agent: ReAct loop with three deterministic guards.

Guards (all implemented in code, never delegated to the model):

1. **max steps** -- hard cap on ReAct iterations.
2. **repeat detection** -- the same ``(tool, canonical arguments)`` repeated
   more than ``repeat_limit`` times is treated as a loop; execution is skipped,
   a warning observation is injected, and after a second warning the harness
   forces convergence.
3. **token budget / layered truncation** -- context is compacted before every
   model call; when the per-task token budget is exhausted the agent is forced
   to answer without tools.

The agent also records sources from tool observations, so the writer can emit
traceable citations and the evaluator can detect unsupported claims.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ..config import Settings
from ..runtime.budget import TokenBudget
from ..runtime.events import EventBus, MetricsCollector
from ..runtime.llm import LLMClient, LLMResponse, ToolCall
from ..runtime.model_router import ModelRouter
from ..utils.logger import get_logger
from ..utils.tokens import count_tokens
from .memory import Embedder, LayeredMemory, LLMSummarizer, build_embedder
from .protocol import A2AMessage, MessageType
from .tools import ToolRegistry

logger = get_logger("Agent")


@dataclass
class AgentConfig:
    """Configuration for a single agent."""
    name: str
    role: str
    goal: str
    model: str = "gpt-4o-mini"
    temperature: float = 0.2
    max_steps: int = 8
    repeat_limit: int = 2
    heartbeat_enabled: bool = True
    persist_memory: bool = False


@dataclass
class AgentRunResult:
    """Result of one ReAct run, including sources and guard flags."""
    output: str
    steps: int
    tokens: int
    tool_calls: int
    sources: List[Dict[str, Any]] = field(default_factory=list)
    loop_detected: bool = False
    max_steps_reached: bool = False
    budget_exceeded: bool = False
    truncated: bool = False
    confidence: float = 0.7
    model: str = ""
    tier: str = ""
    trace: List[Dict[str, Any]] = field(default_factory=list)

    def to_payload(self, task_id: str = "") -> Dict[str, Any]:
        """Convert to payload."""
        return {
            "task_id": task_id,
            "result": self.output,
            "success": bool(self.output),
            "steps": self.steps,
            "tokens": self.tokens,
            "tool_calls": self.tool_calls,
            "sources": self.sources,
            "loop_detected": self.loop_detected,
            "max_steps_reached": self.max_steps_reached,
            "budget_exceeded": self.budget_exceeded,
            "truncated": self.truncated,
            "confidence": self.confidence,
            "model": self.model,
            "tier": self.tier,
        }


class BaseAgent(ABC):
    """Agent base class: memory, tool registry, ReAct loop and deterministic guards."""
    def __init__(
        self,
        config: AgentConfig,
        settings: Settings,
        llm: LLMClient,
        event_bus: EventBus,
        *,
        run_id: str = "",
        embedder: Optional[Embedder] = None,
    ):
        """Initialize BaseAgent."""
        self.config = config
        self.name = config.name
        self.settings = settings
        self.llm = llm
        self.event_bus = event_bus
        self.run_id = run_id
        self.heartbeat_enabled = config.heartbeat_enabled
        self.model = config.model
        self.model_router = ModelRouter(settings)
        self.metrics = MetricsCollector()
        self.event_bus.subscribe(self.metrics.observe)

        self.tools = ToolRegistry(
            settings.permissions,
            audit_path=settings.harness.audit_file,
            event_bus=event_bus,
        )
        memory_path = None
        if config.persist_memory:
            memory_path = str(
                __import__("pathlib").Path(settings.harness.output_dir) / "memory" / f"{self.name}"
            )
        self.memory = LayeredMemory(
            settings.memory,
            embedder or build_embedder(settings),
            system_prompt=self.system_prompt(),
            summary_fn=LLMSummarizer(llm, config.model),
            event_bus=event_bus,
            model=config.model,
            long_term_path=memory_path,
            agent=self.name,
        )
        self.sources: List[Dict[str, Any]] = []
        self._source_ids: set[str] = set()
        self._register_tools()

    # ------------------------------------------------------------- interface
    def system_prompt(self) -> str:
        """Build the role-specific system prompt for this agent."""
        lessons = ""
        if getattr(self.settings, "lessons", None):
            lessons = "\n历史经验（来自自进化）：\n" + "\n".join(f"- {x}" for x in self.settings.lessons[-6:])
        return (
            f"你是 {self.config.role}。\n"
            f"目标：{self.config.goal}\n"
            f"规则：只使用你有权限的工具；参数必须符合 schema；"
            f"信息不足时明确说明，不要编造；给出结论时标注来源编号。"
            f"{lessons}"
        )

    @abstractmethod
    def _register_tools(self) -> None:
        """Subclass registers its tools with ``self.add_tool``."""

    def add_tool(self, func) -> None:
        """Add tool."""
        spec = getattr(func, "_tool_spec", None)
        if spec is None:
            raise ValueError(f"{func!r} is not decorated with @tool")
        self.tools.register(spec)

    # ------------------------------------------------------------- messaging
    async def handle_message(self, message: A2AMessage) -> Optional[A2AMessage]:
        """Handle an A2A message and return a correlated reply."""
        if message.msg_type == MessageType.TASK_DISPATCH:
            payload = message.payload
            task = payload.get("task") or payload.get("question") or ""
            task_id = str(payload.get("task_id") or message.message_id)
            context = payload.get("context") or ""
            if context:
                task = f"{task}\n\n执行上下文：\n{context}"
            model = payload.get("model") or None
            tier = payload.get("tier") or None
            result = await self.run_react(task, model=model, tier=tier)
            return message.reply(MessageType.TASK_RESULT, result.to_payload(task_id))
        if message.msg_type == MessageType.ERROR:
            self.event_bus.emit(
                "agent_received_error",
                agent=self.name,
                error=message.payload.get("error", ""),
            )
            return None
        return None

    # ---------------------------------------------------------------- ReAct
    async def run_react(
        self,
        task: str,
        *,
        max_steps: Optional[int] = None,
        token_limit: Optional[int] = None,
        model: Optional[str] = None,
        tier: Optional[str] = None,
    ) -> AgentRunResult:
        """Run the ReAct loop with max-step, repeat-pattern and token-budget guards."""
        started = time.perf_counter()
        max_steps = max_steps or self.config.max_steps
        route = self.model_router.classify(task, "react")
        active_tier = tier or (route.difficulty if route.difficulty != "disabled" else "")
        active_model = model or route.model
        self.event_bus.emit(
            "model_routed",
            agent=self.name,
            tier=active_tier,
            difficulty=route.difficulty,
            model=active_model,
            score=route.score,
            reasons=route.reasons,
            explicit=bool(model),
        )
        budget = TokenBudget(token_limit or self.settings.harness.token_budget_per_task)
        self.sources = []
        self._source_ids = set()
        self.memory.clear()
        self.memory.system_prompt = self.system_prompt()

        # Long-term recall before the first turn.
        hits = await self.memory.recall(task)
        if hits:
            note = "\n".join(f"- {r.content[:240]}" for r, _ in hits)
            self.memory.append("system", f"[长期记忆召回]\n{note}")

        self.memory.append("user", task)
        trace: List[Dict[str, Any]] = []
        repeat_counts: Dict[str, int] = {}
        loop_detected = False
        budget_exceeded = False
        max_steps_reached = False
        tool_call_count = 0
        total_tokens = 0
        steps_done = 0
        final_content = ""
        confidence = 0.7

        for step in range(max_steps):
            steps_done = step + 1
            await self.memory.compact(reason="react_step")

            messages = self.memory.get_messages()
            if budget.exhausted:
                budget_exceeded = True
                self.event_bus.emit("budget_exceeded", agent=self.name, kind="token", used=budget.used)
                final_content = await self._force_final(
                    messages, "token budget exhausted", model=active_model, tier=active_tier
                )
                break

            response = await self._chat(
                messages, purpose="react", with_tools=True, model=active_model, tier=active_tier
            )
            total_tokens += response.total_tokens
            if not budget.charge(response.total_tokens):
                budget_exceeded = True
                self.event_bus.emit("budget_exceeded", agent=self.name, kind="token", used=budget.used)
                final_content = await self._force_final(
                    messages, "token budget exhausted", model=active_model, tier=active_tier
                )
                break

            if not response.tool_calls:
                final_content = response.content.strip()
                self.memory.append("assistant", final_content)
                trace.append({"step": step + 1, "action": "final", "content": final_content[:400]})
                break

            # model asked for tools
            assistant_message = {
                "role": "assistant",
                "content": response.content or "",
                "tool_calls": [tc.to_openai() for tc in response.tool_calls],
            }
            self.memory.append_message(assistant_message)
            trace.append(
                {
                    "step": step + 1,
                    "action": "tool_calls",
                    "calls": [tc.to_dict() for tc in response.tool_calls],
                }
            )

            hard_loop = False
            for call in response.tool_calls:
                tool_call_count += 1
                signature = f"{call.name}:{self._canonical(call.arguments)}"
                repeat_counts[signature] = repeat_counts.get(signature, 0) + 1
                if repeat_counts[signature] > self.config.repeat_limit:
                    loop_detected = True
                    self.event_bus.emit(
                        "loop_detected",
                        agent=self.name,
                        tool=call.name,
                        arguments=call.arguments,
                        count=repeat_counts[signature],
                    )
                    observation = (
                        "[LOOP DETECTED] 同一工具与参数已重复调用 "
                        f"{repeat_counts[signature]} 次。不要再次调用，"
                        "请改用其他策略，或基于已有观察直接给出结论。"
                    )
                    self.memory.append("tool", observation, tool_call_id=call.id)
                    if repeat_counts[signature] > self.config.repeat_limit + 1:
                        hard_loop = True
                    continue

                result = await self.tools.execute(
                    self.name,
                    call.name,
                    call.arguments,
                    call_id=call.id,
                    run_id=self.run_id,
                )
                # Pages actually read and structured repository/paper results
                # count as evidence.  Generic search snippets are only leads,
                # so they are excluded to keep citation traceability honest.
                if call.name in (
                    "read_page", "browser_open", "browser_extract",
                    "github_search", "arxiv_search",
                ):
                    self._collect_sources(call.name, result.output)
                self.memory.append("tool", result.observation(), tool_call_id=call.id)
                trace.append(
                    {
                        "step": step + 1,
                        "action": "tool_result",
                        "tool": call.name,
                        "ok": result.ok,
                        "latency": round(result.latency, 4),
                        "output": result.output[:400],
                    }
                )

            if hard_loop:
                self.event_bus.emit("react_forced_convergence", agent=self.name, reason="hard_loop")
                final_content = await self._force_final(
                    self.memory.get_messages(), "detected a hard loop",
                    model=active_model, tier=active_tier,
                )
                break
        else:
            max_steps_reached = True
            self.event_bus.emit("max_steps_reached", agent=self.name, max_steps=max_steps)
            final_content = await self._force_final(
                self.memory.get_messages(), "max steps reached",
                model=active_model, tier=active_tier,
            )

        if not final_content:
            final_content = await self._force_final(
                self.memory.get_messages(), "no final answer",
                model=active_model, tier=active_tier,
            )
        confidence = self._estimate_confidence(final_content)
        result = AgentRunResult(
            output=final_content,
            steps=steps_done,
            tokens=total_tokens,
            tool_calls=tool_call_count,
            sources=list(self.sources),
            loop_detected=loop_detected,
            max_steps_reached=max_steps_reached,
            budget_exceeded=budget_exceeded,
            truncated=self.metrics.counters.get("context_truncations", 0) > 0,
            confidence=confidence,
            model=active_model,
            tier=active_tier,
            trace=trace,
        )
        self.event_bus.emit(
            "agent_finished",
            agent=self.name,
            steps=steps_done,
            tokens=total_tokens,
            tool_calls=tool_call_count,
            loop_detected=loop_detected,
            sources=len(self.sources),
            model=active_model,
            tier=active_tier,
            latency=time.perf_counter() - started,
        )
        return result

    async def _chat(
        self,
        messages: List[Dict[str, Any]],
        *,
        purpose: str,
        with_tools: bool,
        model: Optional[str] = None,
        tier: Optional[str] = None,
    ) -> LLMResponse:
        """Call the LLM and emit an llm_call trace event."""
        tools = self.tools.schemas(self.name) if with_tools else None
        response = await self.llm.chat(
            messages,
            tools=tools,
            agent=self.name,
            purpose=purpose,
            model=model or self.model,
            temperature=self.config.temperature,
            tier=tier,
        )
        self.event_bus.emit(
            "llm_call",
            agent=self.name,
            purpose=purpose,
            model=response.model,
            provider=response.provider,
            tier=response.tier or (tier or ""),
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            total_tokens=response.total_tokens,
            cost_usd=response.cost_usd,
            latency=response.latency,
            tool_calls=[c.name for c in response.tool_calls],
        )
        return response

    async def _force_final(
        self,
        messages: List[Dict[str, Any]],
        reason: str,
        *,
        model: Optional[str] = None,
        tier: Optional[str] = None,
    ) -> str:
        """Force a no-tool final answer when a guard triggers."""
        self.event_bus.emit("forced_final", agent=self.name, reason=reason)
        messages = list(messages)
        messages.append(
            {
                "role": "user",
                "content": (
                    f"[HARNESS] 收敛原因：{reason}。不要再调用任何工具。"
                    "请基于当前已有信息给出最终答案；信息不足时明确标注不确定之处，"
                    "并用 [S1] 形式标注来源。"
                ),
            }
        )
        response = await self._chat(messages, purpose="final", with_tools=False, model=model, tier=tier)
        content = response.content.strip()
        if content:
            self.memory.append("assistant", content)
        return content

    # -------------------------------------------------------------- sources
    def _collect_sources(self, tool_name: str, output: str) -> None:
        """Collect read/structured sources from a tool observation."""
        data = None
        try:
            data = json.loads(output)
        except Exception:
            return
        items: List[Dict[str, Any]] = []
        if isinstance(data, dict):
            if isinstance(data.get("results"), list):
                items = data["results"]
            elif data.get("url"):
                items = [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url", ""))
            title = str(item.get("title", "") or url)
            if not url or url in self._source_ids:
                continue
            self._source_ids.add(url)
            sid = f"S{len(self.sources) + 1}"
            self.sources.append({"id": sid, "title": title, "url": url, "tool": tool_name})

    @staticmethod
    def _canonical(args: Dict[str, Any]) -> str:
        """Canonicalize tool arguments for repeat detection."""
        try:
            return json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
        except Exception:
            return str(args)

    @staticmethod
    def _estimate_confidence(text: str) -> float:
        """Estimate confidence from the final answer text."""
        match = re.search(r"置信度[:：]\s*(0?\.\d+|1(?:\.0+)?|[01])", text)
        if match:
            try:
                return max(0.0, min(1.0, float(match.group(1))))
            except ValueError:
                pass
        lower = text.lower()
        if any(word in lower for word in ["不确定", "没有足够", "无法确认", "insufficient"]):
            return 0.45
        return 0.72

    def memory_snapshot(self) -> Dict[str, Any]:
        """Memory snapshot."""
        return self.memory.snapshot()

    def tool_names(self) -> List[str]:
        """Tool names."""
        return self.tools.names()
