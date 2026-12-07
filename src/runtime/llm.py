"""LLM abstraction.

The harness never talks to a vendor SDK directly.  Agents receive an
:class:`LLMClient`; the real implementation is a thin async OpenAI adapter and
the offline demo uses :class:`MockLLM`, which produces the same response shape
(including tool calls) so every harness mechanism is exercised identically.
"""

from __future__ import annotations

import copy
import json
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional

from ..config import LLMSettings, Settings
from ..utils.tokens import count_message_tokens, count_tokens


@dataclass
class ToolCall:
    """One normalized tool call from the LLM."""
    name: str
    arguments: Dict[str, Any]
    id: str = field(default_factory=lambda: f"call_{uuid.uuid4().hex[:8]}")

    def to_openai(self) -> Dict[str, Any]:
        """Convert to openai."""
        return {
            "id": self.id,
            "type": "function",
            "function": {"name": self.name, "arguments": json.dumps(self.arguments, ensure_ascii=False)},
        }

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict."""
        return {"id": self.id, "name": self.name, "arguments": self.arguments}


@dataclass
class LLMResponse:
    """Normalized LLM response, usage, provider and tier metadata."""
    content: str = ""
    tool_calls: List[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""
    provider: str = ""
    tier: str = ""
    latency: float = 0.0
    cost_usd: float = 0.0
    raw: Any = None

    @property
    def total_tokens(self) -> int:
        """Return prompt plus completion tokens."""
        return self.prompt_tokens + self.completion_tokens

    @property
    def wants_tool(self) -> bool:
        """Return whether the response contains tool calls."""
        return bool(self.tool_calls)


class LLMClient(ABC):
    """Abstract async chat-completion client."""
    @abstractmethod
    async def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        *,
        agent: str = "",
        purpose: str = "",
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tier: Optional[str] = None,
    ) -> LLMResponse:
        """Send a chat completion request and return a normalized response."""
        ...


class OpenAILLM(LLMClient):
    """Async OpenAI-compatible chat-completions client."""

    def __init__(self, settings: LLMSettings):
        """Initialize OpenAILLM."""
        from openai import AsyncOpenAI

        self.settings = settings
        self._client = AsyncOpenAI(
            api_key=settings.api_key,
            base_url=settings.base_url,
            timeout=settings.timeout,
            max_retries=settings.max_retries,
        )

    async def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        *,
        agent: str = "",
        purpose: str = "",
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tier: Optional[str] = None,
    ) -> LLMResponse:
        """Send a chat completion to an OpenAI-compatible endpoint."""
        model = model or self.settings.model
        started = time.perf_counter()
        clean_messages = []
        for msg in messages:
            item: Dict[str, Any] = {"role": msg["role"]}
            if msg.get("content") is not None:
                item["content"] = msg["content"]
            if msg.get("name"):
                item["name"] = msg["name"]
            if msg.get("tool_calls"):
                item["tool_calls"] = msg["tool_calls"]
            if msg.get("tool_call_id"):
                item["tool_call_id"] = msg["tool_call_id"]
            clean_messages.append(item)

        kwargs: Dict[str, Any] = {
            "model": model,
            "messages": clean_messages,
            "temperature": self.settings.temperature if temperature is None else temperature,
            "max_tokens": self.settings.max_tokens if max_tokens is None else max_tokens,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        try:
            response = await self._client.chat.completions.create(**kwargs)
        except Exception:
            raise

        choice = response.choices[0].message
        calls: List[ToolCall] = []
        for call in choice.tool_calls or []:
            try:
                args = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {"_raw": call.function.arguments}
            calls.append(ToolCall(name=call.function.name, arguments=args, id=call.id))

        usage = response.usage
        prompt_tokens = getattr(usage, "prompt_tokens", 0) if usage else 0
        completion_tokens = getattr(usage, "completion_tokens", 0) if usage else 0
        cost = (
            prompt_tokens / 1_000_000 * self.settings.prompt_price
            + completion_tokens / 1_000_000 * self.settings.completion_price
        )
        return LLMResponse(
            content=choice.content or "",
            tool_calls=calls,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            model=model,
            provider=self.settings.provider,
            tier=tier or "",
            latency=time.perf_counter() - started,
            cost_usd=cost,
            raw=response,
        )


@dataclass
class MockContext:
    """Context passed to deterministic mock LLM handlers."""
    agent: str
    purpose: str
    messages: List[Dict[str, Any]]
    tools: List[Dict[str, Any]]
    model: str
    tier: str = ""

    @property
    def last_user(self) -> str:
        """Return the last user message content."""
        for msg in reversed(self.messages):
            if msg.get("role") == "user":
                return str(msg.get("content", ""))
        return ""


MockHandler = Callable[[MockContext], LLMResponse]


class MockLLM(LLMClient):
    """Deterministic, scriptable LLM used by the offline demo and tests."""

    def __init__(self, settings: LLMSettings):
        """Initialize MockLLM."""
        self.settings = settings
        self.handlers: Dict[str, MockHandler] = {}
        self._default: Optional[MockHandler] = None
        self.calls: List[Dict[str, Any]] = []

    def register(self, agent: str, handler: MockHandler) -> None:
        """Register register."""
        self.handlers[agent] = handler

    def set_default(self, handler: MockHandler) -> None:
        """Set default."""
        self._default = handler

    async def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        *,
        agent: str = "",
        purpose: str = "",
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tier: Optional[str] = None,
    ) -> LLMResponse:
        """Return a deterministic mock response for offline tests."""
        started = time.perf_counter()
        ctx = MockContext(
            agent=agent,
            purpose=purpose,
            messages=messages,
            tools=tools or [],
            model=model or self.settings.model,
            tier=tier or "",
        )
        self.calls.append({"agent": agent, "purpose": purpose, "model": ctx.model, "tier": ctx.tier})
        handler = self.handlers.get(agent) or self._default
        if handler is None:
            response = LLMResponse(content="[mock] no handler registered", model=ctx.model)
        else:
            response = handler(ctx)

        prompt_tokens = count_message_tokens(messages, ctx.model)
        completion_text = response.content + json.dumps(
            [c.to_dict() for c in response.tool_calls], ensure_ascii=False
        )
        completion_tokens = count_tokens(completion_text, ctx.model)
        response.prompt_tokens = prompt_tokens
        response.completion_tokens = completion_tokens
        response.model = ctx.model
        response.provider = "mock"
        response.tier = ctx.tier
        response.latency = time.perf_counter() - started
        response.cost_usd = (
            prompt_tokens / 1_000_000 * self.settings.prompt_price
            + completion_tokens / 1_000_000 * self.settings.completion_price
        )
        return response


class RoutingLLM(LLMClient):
    """Dispatch each call to the provider configured for its difficulty tier.

    The default client handles untiered calls.  Tier clients may use completely
    different ``base_url`` / ``api_key`` / ``model`` values (for example
    DeepSeek for easy/medium and OpenAI for hard).
    """

    def __init__(self, default: LLMClient, clients: Dict[str, LLMClient], settings: LLMSettings):
        """Initialize RoutingLLM."""
        self.default = default
        self.clients = clients
        self.settings = settings

    async def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        *,
        agent: str = "",
        purpose: str = "",
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tier: Optional[str] = None,
    ) -> LLMResponse:
        """Dispatch the call to the provider configured for the tier."""
        client = self.clients.get(tier or "", self.default)
        if model is None:
            model = self.settings.model_for_tier(
                tier or "medium", "react" if tools else "question"
            )
        response = await client.chat(
            messages,
            tools=tools,
            agent=agent,
            purpose=purpose,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            tier=tier,
        )
        if not response.tier:
            response.tier = tier or ""
        return response


def _tier_settings(base: LLMSettings, cfg) -> LLMSettings:
    """Internal helper: tier settings."""
    clone = copy.copy(base)
    clone.provider = cfg.provider or base.provider
    clone.base_url = cfg.base_url or base.base_url
    clone.api_key = cfg.api_key or base.api_key
    clone.model = cfg.model or base.model
    clone.temperature = cfg.temperature
    clone.max_tokens = cfg.max_tokens
    clone.prompt_price = cfg.prompt_price or base.prompt_price
    clone.completion_price = cfg.completion_price or base.completion_price
    clone.tiers = {}
    return clone


def build_llm(settings: Settings) -> LLMClient:
    """Build llm."""
    if settings.offline:
        return MockLLM(settings.llm)
    tier_clients: Dict[str, LLMClient] = {}
    for tier, cfg in settings.llm.tiers.items():
        if not (cfg.base_url or cfg.api_key or cfg.model or cfg.tool_model):
            continue
        if not settings.llm.tier_active(tier):
            # No usable key for this tier; let it fall back to the default
            # client/model instead of constructing an unauthenticated client.
            continue
        tier_clients[tier] = OpenAILLM(_tier_settings(settings.llm, cfg))

    default_cfg = settings.llm
    if not settings.llm.api_key.strip():
        # A DeepSeek-only setup may leave the top-level OpenAI key empty.
        # Use the first configured tier as the default provider rather than
        # constructing a client with an empty key.
        fallback = (
            settings.llm.tiers.get("medium")
            or settings.llm.tiers.get("easy")
            or settings.llm.tiers.get("hard")
        )
        if fallback:
            default_cfg = _tier_settings(settings.llm, fallback)
    if not default_cfg.api_key.strip() and not tier_clients:
        raise RuntimeError(
            "No LLM API key configured. Put OPENAI_API_KEY / DEEPSEEK_API_KEY "
            "in .env or configure llm.tiers."
        )
    default = OpenAILLM(default_cfg)
    if tier_clients:
        return RoutingLLM(default, tier_clients, settings.llm)
    return default


def mock_final(content: str) -> LLMResponse:
    """Mock final."""
    return LLMResponse(content=content)


def mock_tool(name: str, **arguments: Any) -> LLMResponse:
    """Mock tool."""
    return LLMResponse(content=f"(mock) call {name}", tool_calls=[ToolCall(name=name, arguments=arguments)])
