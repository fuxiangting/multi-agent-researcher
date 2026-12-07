from __future__ import annotations

import asyncio

from src.core.bus import MessageBus
from src.core.protocol import MessageType
from src.runtime.events import EventBus


class Dummy:
    """Dummy."""
    def __init__(self, name: str, heartbeat: bool = True):
        """Initialize Dummy."""
        self.name = name
        self.heartbeat_enabled = heartbeat
        self.count = 0

    async def handle_message(self, message):
        """Handle message."""
        self.count += 1
        await asyncio.sleep(0.02)
        return message.reply(MessageType.TASK_RESULT, {"result": "ok", "count": self.count})


async def test_duplicate_message_id_executes_once():
    """Test duplicate message id executes once."""
    bus = MessageBus(EventBus("t"), heartbeat_timeout=1.0, heartbeat_interval=0.2)
    await bus.start()
    worker = Dummy("w")
    await bus.register(worker)
    r1 = await bus.send_task("planner", "w", {"task": "x"}, message_id="dup")
    r2 = await bus.send_task("planner", "w", {"task": "x"}, message_id="dup")
    assert worker.count == 1
    assert r1.payload["count"] == 1
    assert r2.payload["count"] == 1
    await bus.stop()


async def test_heartbeat_detects_dead_agent():
    """Test heartbeat detects dead agent."""
    bus = MessageBus(EventBus("t2"), heartbeat_timeout=0.25, heartbeat_interval=0.1)
    await bus.start()
    live = Dummy("live")
    dead = Dummy("dead", heartbeat=False)
    await bus.register(live, heartbeat=True)
    await bus.register(dead, heartbeat=False)
    await asyncio.sleep(0.55)
    assert "dead" in bus.dead_agents()
    await bus.stop()
