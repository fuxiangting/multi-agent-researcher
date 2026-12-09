from __future__ import annotations

from src.core.agent import AgentConfig, BaseAgent
from src.core.tools import tool
from src.runtime.events import EventBus
from src.runtime.llm import MockLLM, mock_final, mock_tool


class LoopAgent(BaseAgent):
    """LoopAgent."""
    def _register_tools(self) -> None:
        """Internal helper: register tools."""
        @tool(name="ping", description="ping")
        async def ping(value: str) -> str:
            """Ping."""
            return "pong"

        self.add_tool(ping)


async def test_repeat_pattern_guard(settings):
    """Test repeat pattern guard."""
    llm = MockLLM(settings.llm)

    def handler(ctx):
        """Handler."""
        if ctx.purpose == "final":
            return mock_final("收敛：已基于现有观察给出结论。置信度: 0.5")
        return mock_tool("ping", value="same")

    llm.register("loop_agent", handler)
    settings.permissions["loop_agent"] = ["ping"]
    agent = LoopAgent(
        AgentConfig(name="loop_agent", role="t", goal="t", max_steps=7, repeat_limit=2),
        settings,
        llm,
        EventBus("t"),
    )
    result = await agent.run_react("loop")
    assert result.loop_detected
    assert result.steps <= 7
    assert result.output


async def test_token_budget_guard(settings):
    """Test token budget guard."""
    llm = MockLLM(settings.llm)

    def handler(ctx):
        """Handler."""
        if ctx.purpose == "final":
            return mock_final("预算耗尽，已收敛。置信度: 0.4")
        return mock_tool("ping", value="x" * 80)

    llm.register("budget_agent", handler)
    settings.permissions["budget_agent"] = ["ping"]
    agent = LoopAgent(
        AgentConfig(name="budget_agent", role="t", goal="t", max_steps=8, repeat_limit=99),
        settings,
        llm,
        EventBus("t"),
    )
    result = await agent.run_react("budget", token_limit=1)
    assert result.budget_exceeded
    assert "收敛" in result.output
