"""Tool registration, schema validation, permission control and auditing.

Design rule borrowed from the interview document: *the LLM decides, code
enforces*.  A model may emit any tool call it likes; this layer validates the
arguments against a JSON schema, checks the caller's permission, applies rate
limits and circuit breaking, retries transient failures, normalizes the output
and writes an audit record.  A rejected call is returned to the model as an
observation, which is how ReAct learns to change strategy.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import time
import traceback
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import (
    Any,
    Callable,
    Deque,
    Dict,
    List,
    Literal,
    Optional,
    Tuple,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)

from ..utils.logger import get_logger
from ..utils.tokens import count_tokens

logger = get_logger("ToolRegistry")


class ToolError(Exception):
    """Base exception for tool-layer failures."""
    pass


class PermissionDenied(ToolError):
    """Raised when an agent is not allowed to call a tool."""
    pass


class ValidationError(ToolError):
    """Raised when tool arguments violate the JSON schema."""
    pass


class RateLimitExceeded(ToolError):
    """Raised when a tool exceeds its per-agent rate limit."""
    pass


class CircuitOpen(ToolError):
    """Raised when a tool circuit breaker is open."""
    pass


def _json_type(annotation: Any) -> Tuple[str, Optional[list]]:
    """Map a Python annotation to a JSON-schema type."""
    if annotation is inspect.Parameter.empty or annotation is Any:
        return "string", None
    origin = get_origin(annotation)
    if origin is Literal:
        values = list(get_args(annotation))
        return "string", values
    if origin in (list, List):
        return "array", None
    if origin in (dict, Dict):
        return "object", None
    if origin is Union:
        args = [a for a in get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return _json_type(args[0])
        return "string", None
    if annotation is str:
        return "string", None
    if annotation is int:
        return "integer", None
    if annotation is float:
        return "number", None
    if annotation is bool:
        return "boolean", None
    if annotation is list:
        return "array", None
    if annotation is dict:
        return "object", None
    return "string", None


def build_schema(func: Callable) -> Dict[str, Any]:
    """Build schema."""
    sig = inspect.signature(func)
    # ``from __future__ import annotations`` turns annotations into strings;
    # resolve them so the JSON schema gets integer/number/array, not "string".
    try:
        hints = get_type_hints(func)
    except Exception:  # noqa: BLE001 - closures with local types
        hints = {}
    properties: Dict[str, Any] = {}
    required: List[str] = []
    for name, param in sig.parameters.items():
        if name in ("self", "self_agent", "ctx"):
            continue
        annotation = hints.get(name, param.annotation)
        json_type, enum = _json_type(annotation)
        schema: Dict[str, Any] = {"type": json_type}
        if enum:
            schema["enum"] = enum
        if param.default is not inspect.Parameter.empty:
            schema["default"] = param.default
            if param.default is None:
                schema["nullable"] = True
        else:
            required.append(name)
        properties[name] = schema
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def _type_ok(value: Any, json_type: str) -> bool:
    """Check a value against a JSON-schema primitive type."""
    if value is None:
        return True
    if json_type == "string":
        return isinstance(value, str)
    if json_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if json_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if json_type == "boolean":
        return isinstance(value, bool)
    if json_type == "array":
        return isinstance(value, list)
    if json_type == "object":
        return isinstance(value, dict)
    return True


def validate_arguments(schema: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """Validate inputs and raise on violations."""
    if not isinstance(args, dict):
        raise ValidationError("arguments must be a JSON object")
    props: Dict[str, Any] = schema.get("properties", {})
    required = set(schema.get("required", []))
    unknown = set(args) - set(props)
    if unknown and not schema.get("additionalProperties", False):
        raise ValidationError(f"unknown arguments: {sorted(unknown)}")
    missing = required - set(args)
    if missing:
        raise ValidationError(f"missing required arguments: {sorted(missing)}")
    clean: Dict[str, Any] = {}
    for name, value in args.items():
        prop = props.get(name, {})
        if value is None and not prop.get("nullable"):
            if name in required:
                raise ValidationError(f"{name} may not be null")
            continue
        if value is not None and not _type_ok(value, prop.get("type", "string")):
            raise ValidationError(f"{name} must be {prop.get('type')}, got {type(value).__name__}")
        enum = prop.get("enum")
        if enum and value not in enum:
            raise ValidationError(f"{name} must be one of {enum}")
        clean[name] = value
    return clean


@dataclass
class ToolSpec:
    """Tool metadata plus its OpenAI function schema."""
    name: str
    description: str
    parameters: Dict[str, Any]
    func: Callable
    category: str = "read"
    dangerous: bool = False
    permissions: Optional[List[str]] = None
    rate_limit: Optional[Tuple[int, float]] = None  # (calls, seconds)
    retries: int = 0
    fallback: Optional[str] = None
    cost: float = 0.0
    max_output_chars: int = 12000

    def openai_schema(self) -> Dict[str, Any]:
        """Openai schema."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


def tool(
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    category: str = "read",
    dangerous: bool = False,
    permissions: Optional[List[str]] = None,
    rate_limit: Optional[Tuple[int, float]] = None,
    retries: int = 0,
    fallback: Optional[str] = None,
    parameters: Optional[Dict[str, Any]] = None,
) -> Callable[[Callable], Callable]:
    """Tool."""
    def decorator(func: Callable) -> Callable:
        """Decorator."""
        spec = ToolSpec(
            name=name or func.__name__,
            description=description or (func.__doc__ or "").strip().split("\n")[0] or func.__name__,
            parameters=parameters or build_schema(func),
            func=func,
            category=category,
            dangerous=dangerous,
            permissions=permissions,
            rate_limit=rate_limit,
            retries=retries,
            fallback=fallback,
        )
        func._tool_spec = spec  # type: ignore[attr-defined]
        return func

    return decorator


@dataclass
class ToolResult:
    """Normalized result of one tool execution."""
    ok: bool
    tool: str
    output: str = ""
    error: str = ""
    denied: bool = False
    invalid: bool = False
    latency: float = 0.0
    cached: bool = False

    def observation(self) -> str:
        """Observation."""
        if self.ok:
            return self.output
        kind = "PERMISSION DENIED" if self.denied else "INVALID ARGUMENTS" if self.invalid else "TOOL ERROR"
        return f"[{kind}] {self.error}\nAdjust your next action accordingly."


class AuditLog:
    """Append-only JSONL audit sink for tool calls."""
    def __init__(self, path: str):
        """Initialize AuditLog."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = asyncio.Lock()

    async def write(self, record: Dict[str, Any]) -> None:
        """Write the provided content and return a status."""
        async with self._lock:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


class RateLimiter:
    """Sliding-window per-agent rate limiter."""
    def __init__(self, calls: int, seconds: float):
        """Initialize RateLimiter."""
        self.calls = calls
        self.seconds = seconds
        self._events: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def acquire(self, key: str) -> None:
        """Acquire."""
        async with self._lock:
            now = time.monotonic()
            q = self._events[key]
            while q and now - q[0] > self.seconds:
                q.popleft()
            if len(q) >= self.calls:
                raise RateLimitExceeded(
                    f"rate limit exceeded for {key}: {self.calls} calls / {self.seconds}s"
                )
            q.append(now)


class ToolRegistry:
    """Tool schema validation, permissions, rate limits, retries, circuit breaker and audit."""
    def __init__(
        self,
        permissions: Dict[str, List[str]],
        audit_path: Optional[str] = None,
        event_bus: Any = None,
    ):
        """Initialize ToolRegistry."""
        self.permissions = permissions
        self._tools: Dict[str, ToolSpec] = {}
        self._limiters: Dict[str, RateLimiter] = {}
        self._failures: Dict[str, int] = defaultdict(int)
        self._circuit_open_until: Dict[str, float] = {}
        self.audit = AuditLog(audit_path) if audit_path else None
        self.event_bus = event_bus
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------- registry
    def register(self, spec: ToolSpec) -> None:
        """Register register."""
        if spec.name in self._tools:
            raise ToolError(f"duplicate tool: {spec.name}")
        self._tools[spec.name] = spec
        if spec.rate_limit:
            self._limiters[spec.name] = RateLimiter(*spec.rate_limit)

    def register_decorated(self, func: Callable) -> None:
        """Register decorated."""
        spec = getattr(func, "_tool_spec", None)
        if spec is None:
            raise ToolError(f"{func!r} is not decorated with @tool")
        self.register(spec)

    def get(self, name: str) -> Optional[ToolSpec]:
        """Return an item."""
        return self._tools.get(name)

    def names(self) -> List[str]:
        """Names."""
        return sorted(self._tools)

    def schemas(self, agent: str) -> List[Dict[str, Any]]:
        """Schemas."""
        return [spec.openai_schema() for name, spec in self._tools.items() if self.allowed(agent, name)]

    def _granted(self, agent: str) -> set:
        """Resolve the permission set for an agent (workers inherit searcher)."""
        granted = set(self.permissions.get(agent, []))
        if not granted and agent.startswith("searcher_"):
            # worker instances share the base "searcher" permission set
            granted = set(self.permissions.get("searcher", []))
        return granted

    def allowed(self, agent: str, tool_name: str) -> bool:
        """Allowed."""
        spec = self._tools.get(tool_name)
        if spec is None:
            return False
        granted = self._granted(agent)
        if tool_name in granted:
            return True
        if spec.dangerous:
            return False
        if "*" in granted:
            return True
        if spec.permissions:
            return any(p in granted for p in spec.permissions)
        return False

    def permission_matrix(self) -> Dict[str, List[str]]:
        """Permission matrix."""
        agents = set(self.permissions)
        agents.update({a for a in self.permissions if a == "searcher"})
        return {agent: sorted(t for t in self._tools if self.allowed(agent, t)) for agent in agents}

    # ------------------------------------------------------------ execution
    async def execute(
        self,
        agent: str,
        tool_name: str,
        args: Dict[str, Any],
        *,
        call_id: str = "",
        run_id: str = "",
    ) -> ToolResult:
        """Validate, authorize, rate-limit and execute a tool call."""
        started = time.perf_counter()
        spec = self._tools.get(tool_name)
        if spec is None:
            result = ToolResult(ok=False, tool=tool_name, error=f"unknown tool '{tool_name}'", invalid=True)
            self._emit("tool_invalid", agent=agent, tool=tool_name, error=result.error)
            await self._audit(agent, run_id, call_id, tool_name, args, result)
            return result

        if not self.allowed(agent, tool_name):
            result = ToolResult(
                ok=False,
                tool=tool_name,
                error=f"agent '{agent}' has no permission to call '{tool_name}'",
                denied=True,
                latency=time.perf_counter() - started,
            )
            self._emit("tool_denied", agent=agent, tool=tool_name, args=args)
            await self._audit(agent, run_id, call_id, tool_name, args, result)
            return result

        circuit_until = self._circuit_open_until.get(tool_name, 0)
        if time.monotonic() < circuit_until:
            result = ToolResult(ok=False, tool=tool_name, error=f"circuit open for {tool_name}")
            self._emit("circuit_open", agent=agent, tool=tool_name)
            await self._audit(agent, run_id, call_id, tool_name, args, result)
            return result

        try:
            clean = validate_arguments(spec.parameters, args)
        except ValidationError as exc:
            result = ToolResult(ok=False, tool=tool_name, error=str(exc), invalid=True)
            self._emit("tool_invalid", agent=agent, tool=tool_name, error=str(exc))
            await self._audit(agent, run_id, call_id, tool_name, args, result)
            return result

        limiter = self._limiters.get(tool_name)
        if limiter:
            try:
                await limiter.acquire(agent)
            except RateLimitExceeded as exc:
                result = ToolResult(ok=False, tool=tool_name, error=str(exc), denied=True)
                self._emit("tool_denied", agent=agent, tool=tool_name, reason="rate_limit")
                await self._audit(agent, run_id, call_id, tool_name, args, result)
                return result

        last_error: Optional[Exception] = None
        attempts = spec.retries + 1
        for attempt in range(attempts):
            try:
                if inspect.iscoroutinefunction(spec.func):
                    raw = await spec.func(**clean)
                else:
                    raw = await asyncio.to_thread(spec.func, **clean)
                output = self._normalize(raw, spec.max_output_chars)
                result = ToolResult(
                    ok=True,
                    tool=tool_name,
                    output=output,
                    latency=time.perf_counter() - started,
                )
                self._failures[tool_name] = 0
                self._emit("tool_call", agent=agent, tool=tool_name, ok=True, args=clean, latency=result.latency)
                await self._audit(agent, run_id, call_id, tool_name, clean, result)
                return result
            except Exception as exc:  # noqa: BLE001 - tool boundary intentionally broad
                last_error = exc
                logger.warning("tool %s attempt %d/%d failed: %s", tool_name, attempt + 1, attempts, exc)
                if attempt < attempts - 1:
                    self._emit("retry", agent=agent, tool=tool_name, attempt=attempt + 1, error=str(exc))
                    await asyncio.sleep(0.05 * (2**attempt))

        # fallback tool, if configured
        if spec.fallback and spec.fallback in self._tools:
            self._emit("tool_fallback", agent=agent, tool=tool_name, fallback=spec.fallback)
            fallback_result = await self.execute(agent, spec.fallback, args, call_id=call_id, run_id=run_id)
            if fallback_result.ok:
                fallback_result.tool = f"{tool_name}->{spec.fallback}"
                return fallback_result

        self._failures[tool_name] += 1
        if self._failures[tool_name] >= 3:
            self._circuit_open_until[tool_name] = time.monotonic() + 15.0
            self._emit("circuit_opened", agent=agent, tool=tool_name)

        result = ToolResult(
            ok=False,
            tool=tool_name,
            error=str(last_error) if last_error else "unknown tool error",
            latency=time.perf_counter() - started,
        )
        self._emit("tool_call", agent=agent, tool=tool_name, ok=False, error=result.error)
        await self._audit(agent, run_id, call_id, tool_name, clean, result)
        return result

    @staticmethod
    def _normalize(raw: Any, max_chars: int) -> str:
        """Lowercase and normalize fixture text."""
        if raw is None:
            return "null"
        if isinstance(raw, str):
            text = raw
        else:
            try:
                text = json.dumps(raw, ensure_ascii=False, default=str)
            except TypeError:
                text = str(raw)
        if len(text) > max_chars:
            text = text[:max_chars] + f"\n[truncated {len(text) - max_chars} chars]"
        return text

    def _emit(self, type_: str, **data: Any) -> None:
        """Emit an event if an event bus is attached."""
        if self.event_bus:
            agent = data.pop("agent", "")
            self.event_bus.emit(type_, agent=agent, **data)

    async def _audit(
        self,
        agent: str,
        run_id: str,
        call_id: str,
        tool_name: str,
        args: Dict[str, Any],
        result: ToolResult,
    ) -> None:
        """Write one tool audit record."""
        if not self.audit:
            return
        await self.audit.write(
            {
                "ts": time.time(),
                "run_id": run_id,
                "agent": agent,
                "call_id": call_id,
                "tool": tool_name,
                "args": args,
                "ok": result.ok,
                "denied": result.denied,
                "invalid": result.invalid,
                "error": result.error,
                "latency": round(result.latency, 4),
            }
        )
