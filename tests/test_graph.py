from __future__ import annotations

import pytest

from src.runtime.checkpoint import Checkpointer
from src.runtime.graph import GraphLoopError, WorkflowGraph


async def test_checkpoint_resume(tmp_path):
    """Test checkpoint resume."""
    cp = Checkpointer(str(tmp_path / "cp.db"))

    async def a(state):
        """A."""
        return {"a": 1}

    async def b(state):
        """B."""
        if not state.get("allow_b"):
            raise RuntimeError("boom")
        return {"b": 1}

    async def c(state):
        """C."""
        return {"c": 1}

    graph = WorkflowGraph("g", entry="a", checkpointer=cp, run_id="r1")
    graph.add_node("a", a).add_node("b", b, retries=0, max_visits=2).add_node("c", c)
    graph.add_edge("a", "b").add_edge("b", "c").add_edge("c", None)

    with pytest.raises(RuntimeError):
        await graph.run({"allow_b": False})
    latest = cp.latest("r1")
    assert latest["next_node"] == "b"
    assert latest["status"] == "failed"

    state = dict(latest["state"])
    state["allow_b"] = True
    cp.save_checkpoint("r1", node="b", next_node="b", status="failed", state=state)
    final = await graph.run({"allow_b": True}, resume=True)
    assert final.get("c") == 1
    assert [h["node"] for h in final["_history"]] == ["a", "b", "c"]


async def test_loop_is_bounded():
    """Test loop is bounded."""
    async def a(state):
        """A."""
        return {"a": state.get("a", 0) + 1}

    async def b(state):
        """B."""
        return {"b": state.get("b", 0) + 1}

    graph = WorkflowGraph("loop", entry="a")
    graph.add_node("a", a, max_visits=2).add_node("b", b, max_visits=2)
    graph.add_edge("a", "b").add_edge("b", "a")
    with pytest.raises(GraphLoopError):
        await graph.run({})
