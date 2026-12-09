"""Event bus, JSONL tracing and run metrics.

Everything observable in the harness goes through :class:`EventBus`.  The
metrics collector is intentionally simple: it aggregates counters that the
evaluator and the self-evolution engine consume.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional


@dataclass
class Event:
    """One observability event."""
    type: str
    run_id: str = ""
    agent: str = ""
    data: Dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict."""
        return {
            "ts": round(self.ts, 4),
            "run_id": self.run_id,
            "type": self.type,
            "agent": self.agent,
            "data": self.data,
        }


class EventBus:
    """Async pub/sub with an optional JSONL trace sink."""

    def __init__(self, run_id: str = "", trace_path: Optional[str] = None):
        """Initialize EventBus."""
        self.run_id = run_id
        self._subscribers: List[Callable[[Event], Any]] = []
        self._events: List[Event] = []
        self._trace_path = Path(trace_path) if trace_path else None
        if self._trace_path:
            self._trace_path.parent.mkdir(parents=True, exist_ok=True)

    def subscribe(self, callback: Callable[[Event], Any]) -> None:
        """Subscribe."""
        self._subscribers.append(callback)

    def emit(self, type_: str, *, agent: str = "", **data: Any) -> Event:
        """Publish an event to subscribers and the optional trace sink."""
        event = Event(type=type_, run_id=self.run_id, agent=agent, data=data)
        self._events.append(event)
        if self._trace_path:
            with open(self._trace_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(event.to_dict(), ensure_ascii=False) + "\n")
        for callback in list(self._subscribers):
            result = callback(event)
            if asyncio.iscoroutine(result):
                try:
                    asyncio.get_running_loop().create_task(result)
                except RuntimeError:
                    pass
        return event

    def history(self, type_: Optional[str] = None) -> List[Event]:
        """History."""
        return [e for e in self._events if type_ is None or e.type == type_]


class MetricsCollector:
    """Counters derived from events plus explicit instrumentation helpers."""

    def __init__(self) -> None:
        """Initialize MetricsCollector."""
        self.counters: Counter = Counter()
        self.by_agent: Dict[str, Counter] = defaultdict(Counter)
        self.latencies: List[float] = []
        self.llm_latencies: List[float] = []
        self.tool_latencies: List[float] = []
        self.events: List[Event] = []
        self.started_at = time.time()
        self.finished_at: Optional[float] = None

    def observe(self, event: Event) -> None:
        """Aggregate one event into counters, tokens, cost and latency."""
        self.events.append(event)
        self.counters[event.type] += 1
        if event.agent:
            self.by_agent[event.agent][event.type] += 1
        if event.type == "llm_call":
            self.counters["llm_calls"] += 1
            self.counters["prompt_tokens"] += int(event.data.get("prompt_tokens", 0))
            self.counters["completion_tokens"] += int(event.data.get("completion_tokens", 0))
            self.counters["tokens"] += int(event.data.get("total_tokens", 0))
            self.counters["cost_micro_usd"] += int(round(float(event.data.get("cost_usd", 0)) * 1_000_000))
            self.llm_latencies.append(float(event.data.get("latency", 0)))
        elif event.type == "tool_call":
            self.counters["tool_calls"] += 1
            self.counters["tool_failures"] += 0 if event.data.get("ok") else 1
            self.tool_latencies.append(float(event.data.get("latency", 0)))
        elif event.type == "tool_denied":
            pass  # already counted under the event name
        elif event.type == "tool_invalid":
            pass
        elif event.type == "loop_detected":
            self.counters["loop_detections"] += 1
        elif event.type == "context_truncated":
            self.counters["context_truncations"] += 1
        elif event.type == "memory_compacted":
            self.counters["memory_compactions"] += 1
        elif event.type == "a2a_sent":
            pass
        elif event.type == "a2a_received":
            pass
        elif event.type == "a2a_duplicate":
            self.counters["a2a_duplicates"] += 1
        elif event.type == "heartbeat_miss":
            self.counters["heartbeat_misses"] += 1
        elif event.type == "retry":
            self.counters["retries"] += 1
        elif event.type == "node_finished":
            self.counters["nodes_done"] += 1
        elif event.type == "checkpoint_saved":
            self.counters["checkpoints"] += 1
        elif event.type == "budget_exceeded":
            pass
        elif event.type == "citation_unsupported":
            pass
        elif event.type == "agent_dead":
            self.counters["agents_dead"] += 1

    def finish(self) -> None:
        """Mark the run as finished."""
        self.finished_at = time.time()

    @property
    def cost_usd(self) -> float:
        """Cost usd."""
        return self.counters.get("cost_micro_usd", 0) / 1_000_000

    @property
    def wall_time(self) -> float:
        """Wall time."""
        return (self.finished_at or time.time()) - self.started_at

    def snapshot(self) -> Dict[str, Any]:
        """Return a point-in-time metrics/health snapshot."""
        return {
            "counters": dict(self.counters),
            "cost_usd": round(self.cost_usd, 6),
            "wall_time": round(self.wall_time, 3),
            "avg_llm_latency": round(sum(self.llm_latencies) / max(1, len(self.llm_latencies)), 4),
            "avg_tool_latency": round(sum(self.tool_latencies) / max(1, len(self.tool_latencies)), 4),
            "by_agent": {agent: dict(c) for agent, c in self.by_agent.items()},
        }
