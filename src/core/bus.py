"""Asynchronous A2A message bus.

Every message is JSON-serialized on publish and strictly parsed on receive, so
the queue boundary behaves like a real cross-process boundary.  The bus adds:

* per-agent mailboxes (decoupling -- no direct method calls),
* request/reply futures keyed by ``correlation_id``,
* exactly-once execution keyed by ``message_id`` (idempotency),
* heartbeat publication and dead-agent detection.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..utils.logger import get_logger
from .protocol import (
    A2AMessage,
    HeartbeatMonitor,
    IdempotencyStore,
    MessageType,
    ProtocolError,
    new_message,
)

logger = get_logger("MessageBus")


@dataclass
class Endpoint:
    """A registered agent mailbox and its background tasks."""
    name: str
    agent: Any
    mailbox: asyncio.Queue = field(default_factory=asyncio.Queue)
    consumer: Optional[asyncio.Task] = None
    heartbeat: Optional[asyncio.Task] = None
    heartbeat_enabled: bool = True


class MessageBus:
    """Async A2A mailbox/request-reply bus with idempotency and heartbeats."""
    def __init__(
        self,
        event_bus: Any = None,
        *,
        idempotency_path: Optional[str] = None,
        heartbeat_timeout: float = 1.2,
        heartbeat_interval: float = 0.4,
        default_timeout: float = 120.0,
    ):
        """Initialize MessageBus."""
        self.event_bus = event_bus
        self.endpoints: Dict[str, Endpoint] = {}
        self.idempotency = IdempotencyStore(idempotency_path)
        self.heartbeat = HeartbeatMonitor(heartbeat_timeout)
        self.heartbeat_timeout = heartbeat_timeout
        self.heartbeat_interval = heartbeat_interval
        self.default_timeout = default_timeout
        self._pending: Dict[str, asyncio.Future] = {}
        self._monitor_task: Optional[asyncio.Task] = None
        self._running = False
        self._dead_reported: set[str] = set()

    # -------------------------------------------------------------- lifecycle
    async def start(self) -> None:
        """Start background tasks."""
        self._running = True
        if self._monitor_task is None:
            self._monitor_task = asyncio.create_task(self._monitor_loop(), name="heartbeat-monitor")

    async def stop(self) -> None:
        """Stop background tasks and release resources."""
        self._running = False
        for endpoint in self.endpoints.values():
            for task in (endpoint.consumer, endpoint.heartbeat):
                if task and not task.done():
                    task.cancel()
        if self._monitor_task and not self._monitor_task.done():
            self._monitor_task.cancel()
        self.endpoints.clear()
        self._pending.clear()

    async def register(self, agent: Any, *, heartbeat: bool = True) -> Endpoint:
        """Register register."""
        name = agent.name
        if name in self.endpoints:
            return self.endpoints[name]
        endpoint = Endpoint(name=name, agent=agent, heartbeat_enabled=heartbeat)
        self.endpoints[name] = endpoint
        self.heartbeat.register(name)
        endpoint.consumer = asyncio.create_task(self._consume(endpoint), name=f"consumer:{name}")
        if heartbeat:
            endpoint.heartbeat = asyncio.create_task(self._heartbeat_loop(name), name=f"heartbeat:{name}")
        # When heartbeat=False no loop is started, so last_seen is never
        # refreshed and the monitor will report this agent dead.  That is the
        # deliberate failure path used by the demo.
        return endpoint

    # -------------------------------------------------------------- messaging
    async def publish(self, message: A2AMessage) -> Dict[str, Any]:
        """Serialize -> validate -> route.  Returns the parsed envelope."""
        raw = message.to_json()  # validates before leaving the sender
        wire = A2AMessage.from_json(raw)  # validates the receiver-side contract
        self._emit("a2a_sent", message_id=wire.message_id, msg_type=wire.msg_type.value,
                   sender=wire.sender, receiver=wire.receiver)

        # Heartbeats never enter a mailbox; they only refresh liveness.
        if wire.msg_type == MessageType.HEARTBEAT:
            self.heartbeat.touch(wire.sender)
            self._emit("heartbeat", agent=wire.sender)
            return wire.to_dict()

        # Only an actual reply resolves an awaiting request.  The outbound
        # request itself also carries correlation_id, so matching on that alone
        # would resolve the future immediately with the dispatch message.
        if (
            wire.correlation_id
            and wire.correlation_id in self._pending
            and wire.msg_type in (MessageType.TASK_RESULT, MessageType.ERROR)
        ):
            future = self._pending.pop(wire.correlation_id)
            if not future.done():
                future.set_result(wire)
            return wire.to_dict()

        if wire.receiver == "*":
            for name, endpoint in self.endpoints.items():
                if name != wire.sender:
                    await endpoint.mailbox.put(wire)
            return wire.to_dict()

        endpoint = self.endpoints.get(wire.receiver)
        if endpoint is None:
            raise ProtocolError(f"unknown receiver: {wire.receiver}")
        await endpoint.mailbox.put(wire)
        return wire.to_dict()

    async def request(
        self,
        msg_type: MessageType,
        sender: str,
        receiver: str,
        payload: Dict[str, Any],
        *,
        timeout: Optional[float] = None,
        correlation_id: Optional[str] = None,
        message_id: Optional[str] = None,
    ) -> A2AMessage:
        """Send a request and await its correlated reply."""
        cid = correlation_id or f"corr_{int(time.time() * 1000)}_{len(self._pending)}"
        message = new_message(msg_type, sender, receiver, payload, correlation_id=cid)
        if message_id:
            message.message_id = message_id
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        self._pending[cid] = future
        try:
            await self.publish(message)
        except Exception:
            self._pending.pop(cid, None)
            raise
        try:
            return await asyncio.wait_for(future, timeout=timeout or self.default_timeout)
        except asyncio.TimeoutError:
            self._pending.pop(cid, None)
            raise

    async def send_task(
        self,
        sender: str,
        receiver: str,
        payload: Dict[str, Any],
        *,
        message_id: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> A2AMessage:
        """Dispatch a task and await the worker result."""
        correlation_id = message_id or f"corr_{int(time.time() * 1000)}_{len(self._pending)}"
        return await self.request(
            MessageType.TASK_DISPATCH,
            sender,
            receiver,
            payload,
            timeout=timeout,
            correlation_id=correlation_id,
            message_id=message_id,
        )

    def dead_agents(self) -> List[str]:
        """Dead agents."""
        return self.heartbeat.dead_agents()

    def alive(self, agent: str) -> bool:
        """Alive."""
        return self.heartbeat.alive(agent)

    # -------------------------------------------------------------- internals
    async def _consume(self, endpoint: Endpoint) -> None:
        """Consume one agent mailbox until the bus stops."""
        while self._running:
            try:
                message: A2AMessage = await endpoint.mailbox.get()
            except asyncio.CancelledError:
                break
            try:
                await self._handle(endpoint, message)
            except asyncio.CancelledError:
                break
            except Exception as exc:  # noqa: BLE001 - keep consumer alive
                logger.exception("consumer %s failed: %s", endpoint.name, exc)
                self._emit("a2a_consumer_error", agent=endpoint.name, error=str(exc))

    async def _handle(self, endpoint: Endpoint, message: A2AMessage) -> None:
        """Apply idempotency, invoke the agent and publish its reply."""
        self._emit("a2a_received", message_id=message.message_id, msg_type=message.msg_type.value,
                   sender=message.sender, receiver=endpoint.name)
        if message.msg_type == MessageType.HEARTBEAT:
            return

        if message.msg_type == MessageType.TASK_DISPATCH:
            status, cached = await self.idempotency.begin(message.message_id)
            if status == "done":
                self._emit("a2a_duplicate", message_id=message.message_id, agent=endpoint.name)
                await self._publish_reply(message, MessageType.TASK_RESULT, cached or {})
                return
            if status == "inflight":
                self._emit("a2a_duplicate", message_id=message.message_id, agent=endpoint.name,
                           state="inflight")
                cached = await self.idempotency.wait(message.message_id, timeout=self.default_timeout)
                await self._publish_reply(message, MessageType.TASK_RESULT, cached or {})
                return

        try:
            response = await endpoint.agent.handle_message(message)
        except Exception as exc:  # noqa: BLE001
            await self.idempotency.fail(message.message_id, str(exc))
            self._emit("a2a_error", agent=endpoint.name, error=str(exc), message_id=message.message_id)
            await self._publish_reply(
                message,
                MessageType.ERROR,
                {"error": str(exc), "retryable": True, "agent": endpoint.name},
            )
            return

        if response is None:
            return

        if message.msg_type == MessageType.TASK_DISPATCH and response.msg_type != MessageType.ERROR:
            await self.idempotency.complete(message.message_id, response.payload)
        await self.publish(response)

    async def _publish_reply(self, original: A2AMessage, msg_type: MessageType, payload: Dict[str, Any]) -> None:
        """Publish a reply to an original message."""
        reply = original.reply(msg_type, payload)
        await self.publish(reply)

    async def _heartbeat_loop(self, name: str) -> None:
        """Publish periodic heartbeats for one agent."""
        while self._running:
            try:
                await asyncio.sleep(self.heartbeat_interval)
                message = new_message(MessageType.HEARTBEAT, name, "supervisor", {"ts": time.time()})
                await self.publish(message)
            except asyncio.CancelledError:
                break
            except Exception as exc:  # noqa: BLE001
                logger.debug("heartbeat failed for %s: %s", name, exc)

    async def _monitor_loop(self) -> None:
        """Detect agents that stopped heartbeating."""
        while self._running:
            try:
                await asyncio.sleep(0.1)
                for dead in self.heartbeat.check():
                    if dead not in self._dead_reported:
                        self._dead_reported.add(dead)
                        self._emit("agent_dead", agent=dead, reason="heartbeat timeout")
            except asyncio.CancelledError:
                break
            except Exception as exc:  # noqa: BLE001
                logger.debug("monitor error: %s", exc)

    def _emit(self, type_: str, **data: Any) -> None:
        """Emit an event if an event bus is attached."""
        if self.event_bus:
            agent = data.pop("agent", "")
            self.event_bus.emit(type_, agent=agent, **data)

    def stats(self) -> Dict[str, Any]:
        """Stats."""
        return {
            "endpoints": sorted(self.endpoints),
            "pending_requests": len(self._pending),
            "idempotency": self.idempotency.stats(),
            "heartbeat": self.heartbeat.stats(),
        }
