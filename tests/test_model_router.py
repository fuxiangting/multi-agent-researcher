from __future__ import annotations

from src.config import TierSettings
from src.runtime.model_router import ModelRouter


def _router(settings):
    """Internal helper: router."""
    settings.llm.difficulty_routing = True
    settings.llm.easy_threshold = 0.30
    settings.llm.hard_threshold = 0.60
    settings.llm.easy_model = "easy-model"
    settings.llm.medium_model = "medium-model"
    settings.llm.hard_model = "hard-model"
    settings.llm.tiers = {}
    return ModelRouter(settings)


def test_router_easy_question(settings):
    """Test router easy question."""
    route = _router(settings).classify("RAG 是什么？")
    assert route.difficulty == "easy"
    assert route.model == "easy-model"


def test_router_medium_question(settings):
    """Test router medium question."""
    route = _router(settings).classify("对比 BM25 与向量检索的架构取舍，并说明为什么这样设计")
    assert route.difficulty == "medium"
    assert route.model == "medium-model"


def test_router_hard_planning_task(settings):
    """Test router hard planning task."""
    text = (
        "设计一个支持幂等、心跳、崩溃恢复的多 Agent 编排系统，"
        "说明并发竞态、一致性验证、成本上限和评测闭环如何落地"
    )
    route = _router(settings).classify(text, "plan")
    assert route.difficulty == "hard"
    assert route.model == "hard-model"


def test_router_can_be_disabled(settings):
    """Test router can be disabled."""
    settings.llm.difficulty_routing = False
    settings.llm.worker_model = "worker-default"
    settings.llm.planner_model = "planner-default"
    settings.llm.tiers = {}
    router = ModelRouter(settings)
    assert router.classify("任意问题", "react").model == "worker-default"
    assert router.classify("规划任务", "plan").model == "planner-default"
    assert router.classify("任意问题").difficulty == "disabled"


def test_tier_tool_model_override(settings):
    """Test tier tool model override."""
    settings.llm.tiers = {
        "hard": TierSettings(
            provider="deepseek",
            base_url="https://api.deepseek.com/v1",
            api_key="test-key",
            model="deepseek-v4-pro",
            tool_model="deepseek-flash",
        )
    }
    settings.llm.hard_threshold = 0.60
    router = ModelRouter(settings)
    hard_text = (
        "设计一个支持幂等、心跳、崩溃恢复的多 Agent 编排系统，"
        "说明并发竞态、一致性验证、成本上限和评测闭环如何落地"
    )
    assert router.classify(hard_text, "plan").model == "deepseek-v4-pro"
    assert router.classify(hard_text, "react").model == "deepseek-flash"


async def test_routing_llm_dispatches_by_tier(settings):
    """Test routing llm dispatches by tier."""
    from src.runtime.llm import LLMResponse, RoutingLLM

    class Fake:
        """Fake."""
        def __init__(self, name):
            """Initialize Fake."""
            self.name = name
            self.calls = []

        async def chat(self, messages, tools=None, **kwargs):
            """Chat."""
            self.calls.append(kwargs)
            return LLMResponse(content=self.name, model=kwargs.get("model", ""))

    default = Fake("default")
    easy = Fake("easy")
    settings.llm.tiers = {}
    llm = RoutingLLM(default, {"easy": easy}, settings.llm)
    result = await llm.chat([], tier="easy", model="m-easy")
    assert result.content == "easy"
    result = await llm.chat([], tier="hard", model="m-hard")
    assert result.content == "default"
    assert easy.calls[0]["tier"] == "easy"
    assert default.calls[0]["tier"] == "hard"
