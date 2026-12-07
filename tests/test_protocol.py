from __future__ import annotations

import asyncio

import pytest

from src.core.protocol import (
    A2AMessage,
    HeartbeatMonitor,
    IdempotencyStore,
    MessageType,
    ProtocolError,
    new_message,
)


def test_strict_schema_rejects_missing_and_unknown_fields():
    """Test strict schema rejects missing and unknown fields."""
    with pytest.raises(ProtocolError):
        A2AMessage.from_dict({"message_id": "m", "sender": "a", "receiver": "b", "payload": {}})
    valid = {
        "message_id": "m1",
        "msg_type": "task_dispatch",
        "sender": "a",
        "receiver": "b",
        "payload": {"task": "x"},
        "timestamp": 1.0,
        "unexpected": True,
    }
    with pytest.raises(ProtocolError):
        A2AMessage.from_dict(valid)


def test_json_roundtrip():
    """Test json roundtrip."""
    message = new_message(MessageType.TASK_DISPATCH, "planner", "worker", {"task": "x"})
    clone = A2AMessage.from_json(message.to_json())
    assert clone.message_id == message.message_id
    assert clone.msg_type == MessageType.TASK_DISPATCH
    assert clone.payload == {"task": "x"}


async def test_idempotency_store_replays_cached_result():
    """Test idempotency store replays cached result."""
    store = IdempotencyStore()
    status, _ = await store.begin("m1")
    assert status == "new"
    await store.complete("m1", {"answer": 42})
    status, cached = await store.begin("m1")
    assert status == "done"
    assert cached == {"answer": 42}
    assert await store.wait("m1") == {"answer": 42}


def test_heartbeat_monitor():
    """Test heartbeat monitor."""
    monitor = HeartbeatMonitor(timeout=0.2)
    monitor.register("a")
    monitor.register("b")
    monitor.touch("a")
    monitor._last_seen["b"] -= 1.0
    dead = monitor.check()
    assert dead == ["b"]
    assert monitor.alive("a")
    assert not monitor.alive("b")
