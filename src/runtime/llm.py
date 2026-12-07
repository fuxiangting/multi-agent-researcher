"""LLM abstraction.

The harness never talks to a vendor SDK directly.  Agents receive an
:class:`LLMClient`; the real implementation is a thin async OpenAI adapter and
the offline demo uses :class:`MockLLM`, which produces the same response shape
(including tool calls) so every harness mechanism is exercised identically.
"""

from __future__ import annotations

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
    name: str
    arguments: Dict[str, Any]
    id: str = field(default_factory=lambda: f"call_{uuid.uuid4().hex[:8]}")

    def to_openai(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "type": "function",
            "function": {"name": self.name, "arguments": json.dumps(self.arguments, ensure_ascii=False)},
        }

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "name": self.name, "arguments": self.arguments}


@dataclass
class LLMResponse:
    content: str = ""
    tool_calls: List[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""
    latency: float = 0.0
    cost_usd: float = 0.0
    raw: Any = None

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def wants_tool(self) -> bool:
        return bool(self.tool_calls)


class LLMClient(ABC):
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
    ) -> LLMResponse: ...


class OpenAILLM(LLMClient):
    """Async OpenAI-compatible chat-completions client."""

    def __init__(self, settings: LLMSettings):
        from openai import AsyncOpenAI

        self.settings = settings
        self._client = AsyncOpenAI(
            api_key=settings.api_key,
            base_url=settings.base_url,
            timeout=settings.timeout,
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
    ) -> LLMResponse:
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
            latency=time.perf_counter() - started,
            cost_usd=cost,
            raw=response,
        )


@dataclass
class MockContext:
    agent: str
    purpose: str
    messages: List[Dict[str, Any]]
    tools: List[Dict[str, Any]]
    model: str

    @property
    def last_user(self) -> str:
        for msg in reversed(self.messages):
            if msg.get("role") == "user":
                return str(msg.get("content", ""))
        return ""


MockHandler = Callable[[MockContext], LLMResponse]


class MockLLM(LLMClient):
    """Deterministic, scriptable LLM used by the offline demo and tests."""

    def __init__(self, settings: LLMSettings):
        self.settings = settings
        self.handlers: Dict[str, MockHandler] = {}
        self._default: Optional[MockHandler] = None
        self.calls: List[Dict[str, Any]] = []

    def register(self, agent: str, handler: MockHandler) -> None:
        self.handlers[agent] = handler

    def set_default(self, handler: MockHandler) -> None:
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
    ) -> LLMResponse:
        started = time.perf_counter()
        ctx = MockContext(
            agent=agent,
            purpose=purpose,
            messages=messages,
            tools=tools or [],
            model=model or self.settings.model,
        )
        self.calls.append({"agent": agent, "purpose": purpose})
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
        response.latency = time.perf_counter() - started
        response.cost_usd = (
            prompt_tokens / 1_000_000 * self.settings.prompt_price
            + completion_tokens / 1_000_000 * self.settings.completion_price
        )
        return response


def build_llm(settings: Settings) -> LLMClient:
    if settings.offline:
        return MockLLM(settings.llm)
    return OpenAILLM(settings.llm)


def mock_final(content: str) -> LLMResponse:
    return LLMResponse(content=content)


def mock_tool(name: str, **arguments: Any) -> LLMResponse:
    return LLMResponse(content=f"(mock) call {name}", tool_calls=[ToolCall(name=name, arguments=arguments)])
