"""A small self-built workflow / loop-graph engine.

It mirrors the concepts people know from LangGraph without hiding them:

* nodes are async functions over a shared state dict,
* conditional edges select the next node,
* cycles are explicit and bounded by ``max_visits``,
* every node transition is checkpointed, so a crash can resume at the last
  ``next_node`` instead of restarting the run.

The engine is deliberately generic: the research pipeline and the
architect -> coder -> reviewer -> tuner chain are both expressed as graphs.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional

from ..utils.logger import get_logger
from .checkpoint import Checkpointer
from .events import EventBus

logger = get_logger("Graph")

NodeFn = Callable[[Dict[str, Any]], Awaitable[Optional[Dict[str, Any]]]]
Condition = Callable[[Dict[str, Any]], bool]


class GraphLoopError(RuntimeError):
    """Raised when a graph node exceeds its visit limit."""
    pass


@dataclass
class GraphNode:
    """One workflow node with retry/timeout/visit bounds."""
    name: str
    fn: NodeFn
    retries: int = 1
    timeout: float = 120.0
    max_visits: int = 8
    description: str = ""


@dataclass
class GraphEdge:
    """A directed edge with an optional state condition."""
    source: str
    target: Optional[str]
    condition: Optional[Condition] = None
    label: str = ""


class WorkflowGraph:
    """Self-built workflow/loop graph with checkpoints and resume."""
    def __init__(
        self,
        name: str,
        *,
        entry: Optional[str] = None,
        checkpointer: Optional[Checkpointer] = None,
        event_bus: Optional[EventBus] = None,
        run_id: str = "",
    ):
        """Initialize WorkflowGraph."""
        self.name = name
        self.entry = entry
        self.nodes: Dict[str, GraphNode] = {}
        self.edges: Dict[str, List[GraphEdge]] = {}
        self.checkpointer = checkpointer
        self.event_bus = event_bus
        self.run_id = run_id

    def add_node(
        self,
        name: str,
        fn: NodeFn,
        *,
        retries: int = 1,
        timeout: float = 120.0,
        max_visits: int = 8,
        description: str = "",
    ) -> "WorkflowGraph":
        """Add node."""
        self.nodes[name] = GraphNode(name, fn, retries, timeout, max_visits, description)
        self.edges.setdefault(name, [])
        if self.entry is None:
            self.entry = name
        return self

    def add_edge(
        self,
        source: str,
        target: Optional[str],
        *,
        condition: Optional[Condition] = None,
        label: str = "",
    ) -> "WorkflowGraph":
        """Add edge."""
        self.edges.setdefault(source, []).append(GraphEdge(source, target, condition, label))
        return self

    def _next(self, node: str, state: Dict[str, Any]) -> Optional[str]:
        """Internal helper: next."""
        for edge in self.edges.get(node, []):
            if edge.condition is None or edge.condition(state):
                return edge.target
        return None

    async def run(
        self,
        initial_state: Optional[Dict[str, Any]] = None,
        *,
        resume: bool = False,
    ) -> Dict[str, Any]:
        """Execute the graph with checkpointing, loops and optional resume."""
        state: Dict[str, Any] = dict(initial_state or {})
        current = self.entry
        status = "running"

        if resume and self.checkpointer:
            latest = self.checkpointer.latest(self.run_id)
            if latest:
                state = latest["state"] or state
                current = latest["next_node"] or latest["node"]
                status = latest["status"]
                self._emit(
                    "graph_resumed",
                    node=current,
                    from_status=status,
                    history=len(self.checkpointer.history(self.run_id)),
                )
                if status == "finished":
                    return state

        if current is None:
            raise ValueError("graph has no entry node")

        visits: Dict[str, int] = {}
        state.setdefault("_history", [])
        self._emit("graph_started", graph=self.name, entry=current)
        if self.checkpointer:
            self.checkpointer.save_run(self.run_id, kind=self.name, status="running", state=state)

        while current:
            node = self.nodes.get(current)
            if node is None:
                raise ValueError(f"unknown node: {current}")
            visits[current] = visits.get(current, 0) + 1
            if visits[current] > node.max_visits:
                raise GraphLoopError(
                    f"node {current} visited {visits[current]} times (max {node.max_visits})"
                )

            if self.checkpointer:
                self.checkpointer.save_checkpoint(
                    self.run_id, node=current, next_node=current, status="running", state=state
                )
            self._emit("node_started", node=current, visit=visits[current])

            result = await self._execute(node, state)
            if result:
                state.update(result)
            state["_history"].append({"node": current, "ts": time.time()})
            self._emit("node_finished", node=current, keys=sorted((result or {}).keys()))

            nxt = self._next(current, state)
            status = "finished" if nxt is None else "running"
            if self.checkpointer:
                self.checkpointer.save_checkpoint(
                    self.run_id, node=current, next_node=nxt, status=status, state=state
                )
            current = nxt

        if self.checkpointer:
            self.checkpointer.save_run(self.run_id, kind=self.name, status="finished", state=state)
        self._emit("graph_finished", graph=self.name, nodes_visited=len(state["_history"]))
        return state

    async def _execute(self, node: GraphNode, state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Internal helper: execute."""
        last_error: Optional[Exception] = None
        for attempt in range(node.retries + 1):
            try:
                return await asyncio.wait_for(node.fn(state), timeout=node.timeout)
            except asyncio.TimeoutError as exc:
                last_error = exc
                self._emit("node_failed", node=node.name, error="timeout", attempt=attempt + 1)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                self._emit("node_failed", node=node.name, error=str(exc), attempt=attempt + 1)
                if attempt < node.retries:
                    self._emit("retry", node=node.name, attempt=attempt + 1)
                    await asyncio.sleep(0.05 * (2**attempt))
        if self.checkpointer:
            self.checkpointer.save_checkpoint(
                self.run_id, node=node.name, next_node=node.name, status="failed", state=state
            )
        raise RuntimeError(f"node {node.name} failed: {last_error}")

    def mermaid(self) -> str:
        """Mermaid."""
        lines = ["flowchart TD"]
        for name, node in self.nodes.items():
            label = node.description or name
            lines.append(f"    {name}[\"{label}\"]")
        for source, edges in self.edges.items():
            for edge in edges:
                target = edge.target or "END"
                if edge.label:
                    lines.append(f"    {source} -->|\"{edge.label}\"| {target}")
                else:
                    lines.append(f"    {source} --> {target}")
        return "\n".join(lines)

    def _emit(self, type_: str, **data: Any) -> None:
        """Emit an event if an event bus is attached."""
        if self.event_bus:
            self.event_bus.emit(type_, agent=f"graph:{self.name}", **data)
