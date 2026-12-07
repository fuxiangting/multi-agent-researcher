"""A2A protocol: strict JSON envelopes, idempotency and heartbeat tracking.

The envelope is deliberately small and strict.  Four message types cover the
whole collaboration surface described in the interview document:

* ``task_dispatch`` -- supervisor -> worker
* ``task_result``   -- worker -> supervisor
* ``error``         -- either direction, with retryable semantics
* ``heartbeat``     -- worker -> supervisor, liveness only

Every message is serialized to JSON before crossing the queue boundary, which
is what makes the protocol work across processes (dict passing does not).
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class ProtocolError(ValueError):
    """Raised when an A2A message violates the wire schema."""


class MessageType(str, Enum):
    """The four A2A message types."""
    TASK_DISPATCH = "task_dispatch"
    TASK_RESULT = "task_result"
    ERROR = "error"
    HEARTBEAT = "heartbeat"


_REQUIRED = {"message_id", "msg_type", "sender", "receiver", "payload", "timestamp"}
_OPTIONAL = {"correlation_id", "reply_to", "priority", "ttl"}
_ALLOWED = _REQUIRED | _OPTIONAL


@dataclass
class A2AMessage:
    """Strict A2A JSON envelope with idempotency and correlation fields."""
    message_id: str
    msg_type: MessageType
    sender: str
    receiver: str
    payload: Dict[str, Any]
    timestamp: float = field(default_factory=time.time)
    correlation_id: Optional[str] = None
    reply_to: Optional[str] = None
    priority: int = 0
    ttl: Optional[float] = None

    # ------------------------------------------------------------------ schema
    def validate(self) -> None:
        """Validate inputs and raise on violations."""
        if not isinstance(self.message_id, str) or not self.message_id.strip():
            raise ProtocolError("message_id is required and must be a non-empty string")
        if not isinstance(self.msg_type, MessageType):
            raise ProtocolError(f"unknown msg_type: {self.msg_type!r}")
        for name in ("sender", "receiver"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ProtocolError(f"{name} is required and must be a non-empty string")
        if not isinstance(self.payload, dict):
            raise ProtocolError("payload must be a JSON object")
        if not isinstance(self.timestamp, (int, float)):
            raise ProtocolError("timestamp must be numeric")
        if self.priority is not None and not isinstance(self.priority, int):
            raise ProtocolError("priority must be an integer")
        if self.ttl is not None and not isinstance(self.ttl, (int, float)):
            raise ProtocolError("ttl must be numeric")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict."""
        return {
            "message_id": self.message_id,
            "msg_type": self.msg_type.value,
            "sender": self.sender,
            "receiver": self.receiver,
            "payload": self.payload,
            "timestamp": self.timestamp,
            "correlation_id": self.correlation_id,
            "reply_to": self.reply_to,
            "priority": self.priority,
            "ttl": self.ttl,
        }

    def to_json(self) -> str:
        """Convert to json."""
        self.validate()
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "A2AMessage":
        """Build from dict."""
        if not isinstance(data, dict):
            raise ProtocolError("message must be a JSON object")
        missing = _REQUIRED - set(data)
        if missing:
            raise ProtocolError(f"missing required fields: {sorted(missing)}")
        unknown = set(data) - _ALLOWED
        if unknown:
            raise ProtocolError(f"unknown fields rejected by strict schema: {sorted(unknown)}")
        try:
            msg_type = MessageType(data["msg_type"])
        except ValueError as exc:
            raise ProtocolError(f"unknown msg_type: {data['msg_type']!r}") from exc
        message = cls(
            message_id=str(data["message_id"]),
            msg_type=msg_type,
            sender=str(data["sender"]),
            receiver=str(data["receiver"]),
            payload=data["payload"],
            timestamp=float(data["timestamp"]),
            correlation_id=data.get("correlation_id"),
            reply_to=data.get("reply_to"),
            priority=int(data.get("priority") or 0),
            ttl=data.get("ttl"),
        )
        message.validate()
        return message

    @classmethod
    def from_json(cls, raw: str) -> "A2AMessage":
        """Build from json."""
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProtocolError(f"invalid JSON: {exc}") from exc
        return cls.from_dict(data)

    # -------------------------------------------------------------- factories
    def reply(
        self,
        msg_type: MessageType,
        payload: Dict[str, Any],
        *,
        sender: Optional[str] = None,
    ) -> "A2AMessage":
        """Reply."""
        return A2AMessage(
            message_id=f"msg_{uuid.uuid4().hex[:12]}",
            msg_type=msg_type,
            sender=sender or self.receiver,
            receiver=self.sender,
            payload=payload,
            correlation_id=self.correlation_id or self.message_id,
            reply_to=self.message_id,
        )


def new_message(
    msg_type: MessageType,
    sender: str,
    receiver: str,
    payload: Dict[str, Any],
    *,
    correlation_id: Optional[str] = None,
    reply_to: Optional[str] = None,
) -> A2AMessage:
    """New message."""
    message = A2AMessage(
        message_id=f"msg_{uuid.uuid4().hex[:12]}",
        msg_type=msg_type,
        sender=sender,
        receiver=receiver,
        payload=payload,
        correlation_id=correlation_id,
        reply_to=reply_to,
    )
    message.validate()
    return message


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------

class IdempotencyStore:
    """Exactly-once execution ledger keyed by ``message_id``.

    ``begin`` returns ``("new", None)`` for the first delivery,
    ``("done", result)`` for a replay, or ``("inflight", None)`` when the
    original is still running.  Results are cached so a retry never re-pays for
    an LLM call.
    """

    def __init__(self, path: Optional[str] = None):
        """Initialize IdempotencyStore."""
        self._lock = asyncio.Lock()
        self._status: Dict[str, str] = {}
        self._results: Dict[str, Any] = {}
        self._futures: Dict[str, asyncio.Future] = {}
        self._path = path
        self._db: Optional[sqlite3.Connection] = None
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(path)
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS idempotency ("
                "message_id TEXT PRIMARY KEY, status TEXT, result TEXT, updated_at REAL)"
            )
            self._db.commit()

    async def begin(self, message_id: str) -> Tuple[str, Any]:
        """Begin."""
        async with self._lock:
            if self._db:
                row = self._db.execute(
                    "SELECT status, result FROM idempotency WHERE message_id=?",
                    (message_id,),
                ).fetchone()
                if row:
                    status, result = row
                    return status, (json.loads(result) if result else None)
            if message_id in self._status:
                status = self._status[message_id]
                if status == "done":
                    return "done", self._results.get(message_id)
                if status == "inflight":
                    return "inflight", None
            self._status[message_id] = "inflight"
            self._futures[message_id] = asyncio.get_running_loop().create_future()
            return "new", None

    async def complete(self, message_id: str, result: Any) -> None:
        """Complete."""
        async with self._lock:
            self._status[message_id] = "done"
            self._results[message_id] = result
            if self._db:
                self._db.execute(
                    "INSERT OR REPLACE INTO idempotency VALUES (?,?,?,?)",
                    (message_id, "done", json.dumps(result, ensure_ascii=False, default=str), time.time()),
                )
                self._db.commit()
            future = self._futures.pop(message_id, None)
            if future and not future.done():
                future.set_result(result)

    async def fail(self, message_id: str, error: str) -> None:
        """Fail."""
        async with self._lock:
            self._status[message_id] = "failed"
            if self._db:
                self._db.execute(
                    "INSERT OR REPLACE INTO idempotency VALUES (?,?,?,?)",
                    (message_id, "failed", json.dumps({"error": error}, ensure_ascii=False), time.time()),
                )
                self._db.commit()
            future = self._futures.pop(message_id, None)
            if future and not future.done():
                future.set_exception(RuntimeError(error))

    async def wait(self, message_id: str, timeout: float = 120.0) -> Any:
        """Wait."""
        async with self._lock:
            future = self._futures.get(message_id)
            if future is None:
                return self._results.get(message_id)
        return await asyncio.wait_for(future, timeout=timeout)

    def stats(self) -> Dict[str, int]:
        """Stats."""
        return {
            "entries": len(self._status),
            "done": sum(1 for s in self._status.values() if s == "done"),
            "inflight": sum(1 for s in self._status.values() if s == "inflight"),
            "failed": sum(1 for s in self._status.values() if s == "failed"),
        }


# ---------------------------------------------------------------------------
# Heartbeat
# ---------------------------------------------------------------------------

class HeartbeatMonitor:
    """Tracks worker liveness and reports agents that stop heartbeating."""

    def __init__(self, timeout: float = 1.2):
        """Initialize HeartbeatMonitor."""
        self.timeout = timeout
        self._last_seen: Dict[str, float] = {}
        self._dead: set[str] = set()
        self._registered: set[str] = set()

    def register(self, agent: str) -> None:
        """Register register."""
        self._registered.add(agent)
        self._last_seen[agent] = time.time()
        self._dead.discard(agent)

    def touch(self, agent: str) -> None:
        """Touch."""
        self._last_seen[agent] = time.time()
        self._dead.discard(agent)

    def alive(self, agent: str) -> bool:
        """Alive."""
        return agent not in self._dead

    def check(self, now: Optional[float] = None) -> List[str]:
        """Check."""
        now = now or time.time()
        newly_dead: List[str] = []
        for agent, last in self._last_seen.items():
            if agent not in self._dead and now - last > self.timeout:
                self._dead.add(agent)
                newly_dead.append(agent)
        return newly_dead

    def dead_agents(self) -> List[str]:
        """Dead agents."""
        return sorted(self._dead)

    def stats(self) -> Dict[str, Any]:
        """Stats."""
        return {
            "registered": sorted(self._registered),
            "dead": sorted(self._dead),
            "timeout": self.timeout,
        }
