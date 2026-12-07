"""Difficulty-aware model routing.

Role-based tiering (planner vs worker) is the default.  This router adds a
second axis: classify each sub-question / writing task as easy, medium or hard,
then choose the configured model tier.  The classifier is deterministic and
explainable; it can be extended with an LLM classifier without changing callers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List

from ..config import Settings

HARD_SIGNALS = [
    "设计", "架构", "权衡", "证明", "对比", "为什么", "多跳", "编排", "一致性",
    "幂等", "崩溃恢复", "评测", "优化", "推理", "推导", "实现", "协议", "系统",
    "实验", "消融", "形式化", "并发", "分布式",
]
EASY_SIGNALS = ["是什么", "定义", "介绍", "列出", "查询", "简述", "总结一下", "有哪些"]


@dataclass
class ModelRoute:
    """Difficulty classification plus the selected model and reasons."""
    difficulty: str
    model: str
    score: float
    reasons: List[str]

    def to_dict(self) -> dict:
        """Convert to dict."""
        return {
            "difficulty": self.difficulty,
            "model": self.model,
            "score": round(self.score, 3),
            "reasons": self.reasons,
        }


class ModelRouter:
    """Deterministic difficulty classifier and tier/model selector."""
    def __init__(self, settings: Settings):
        """Initialize ModelRouter."""
        self.settings = settings
        self.enabled = bool(settings.llm.difficulty_routing)

    def classify(self, text: str, kind: str = "question") -> ModelRoute:
        """Classify task difficulty and select a model tier."""
        text = text or ""
        score = 0.0
        reasons: List[str] = []

        length = len(text)
        if length >= 140:
            score += 0.25
            reasons.append("long-request")
        elif length >= 70:
            score += 0.12
            reasons.append("medium-length")

        hard_hits = [k for k in HARD_SIGNALS if k in text]
        if hard_hits:
            score += min(0.45, 0.10 * len(hard_hits))
            reasons.append("complex-signals:" + ",".join(hard_hits[:4]))

        easy_hits = [k for k in EASY_SIGNALS if k in text]
        if easy_hits:
            score -= min(0.22, 0.08 * len(easy_hits))
            reasons.append("simple-signals:" + ",".join(easy_hits[:3]))

        questions = text.count("?") + text.count("？")
        if questions >= 2:
            score += 0.10
            reasons.append("multi-question")
        if re.search(r"\d+|公式|代码|数据集|实验", text):
            score += 0.05
            reasons.append("technical-signal")

        if kind == "plan":
            score += 0.20
            reasons.append("planning-task")
        elif kind == "write":
            score += 0.10
            reasons.append("synthesis-task")
        elif kind == "summarize":
            score -= 0.20
            reasons.append("summarization-task")

        score = max(0.0, min(1.0, score))

        if not self.enabled:
            default = (
                self.settings.llm.planner_model
                if kind in ("plan", "write")
                else self.settings.llm.worker_model
            )
            if kind in ("react", "research") and self.settings.llm.tool_model:
                default = self.settings.llm.tool_model
            return ModelRoute("disabled", default, score, ["difficulty routing disabled"])

        easy_t = self.settings.llm.easy_threshold
        hard_t = self.settings.llm.hard_threshold
        if hard_t <= easy_t:
            hard_t = easy_t + 0.1
        if score >= hard_t:
            difficulty = "hard"
        elif score <= easy_t:
            difficulty = "easy"
        else:
            difficulty = "medium"
        model_kind = "react" if kind in ("react", "research") else kind
        model = self.settings.llm.model_for_tier(difficulty, model_kind)
        return ModelRoute(difficulty, model, score, reasons)

    def model_for(self, text: str, kind: str = "question") -> str:
        """Return the model selected for a task."""
        return self.classify(text, kind).model
