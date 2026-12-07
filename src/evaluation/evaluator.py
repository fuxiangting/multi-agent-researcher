"""Five-part evaluation: completion, quality, tool efficiency, stability, cost."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from .judge import DEFAULT_SECTIONS, HeuristicJudge, LLMJudge, QualityScore


@dataclass
class EvaluationReport:
    """Five-part evaluation report."""
    topic: str
    success: bool
    completion: Dict[str, Any]
    quality: Dict[str, Any]
    tool_efficiency: float
    stability: Dict[str, Any]
    efficiency: Dict[str, Any]
    architecture: str = ""
    run_id: str = ""
    threshold: float = 0.72

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict."""
        return asdict(self)

    @property
    def score(self) -> float:
        """Score."""
        return 0.55 * (1.0 if self.success else 0.0) + 0.45 * float(self.quality.get("score", 0))

    def format_markdown(self) -> str:
        """Format markdown."""
        q = self.quality
        e = self.efficiency
        s = self.stability
        lines = [
            f"### 评测：{self.topic}",
            f"- 成功：{'✅' if self.success else '❌'}（质量阈值 {self.threshold}）",
            f"- 质量总分：{q.get('score', 0):.3f} "
            f"(coverage {q.get('coverage', 0):.2f} / relevance {q.get('relevance', 0):.2f} / "
            f"citation {q.get('citation_traceability', 0):.2f} / structure {q.get('structure_completeness', 0):.2f})",
            f"- 工具有效率：{self.tool_efficiency:.2f} | "
            f"LLM 调用：{e.get('llm_calls', 0)} | tokens：{e.get('tokens', 0)} | "
            f"成本：${e.get('cost_usd', 0):.4f} | 墙钟：{e.get('wall_time', 0):.2f}s",
            f"- 稳定性：loop={s.get('loop_detections', 0)}, max_steps={s.get('max_steps_reached', 0)}, "
            f"retry={s.get('retries', 0)}, denied={s.get('tool_denied', 0)}, "
            f"invalid={s.get('tool_invalid', 0)}, citation_errors={s.get('citation_unsupported', 0)}",
        ]
        return "\n".join(lines)


class Evaluator:
    """Five-part evaluation: completion, quality, tool efficiency, stability, cost."""
    def __init__(self, judge: Optional[Any] = None, require_citation: bool = True, threshold: float = 0.72):
        """Initialize Evaluator."""
        self.judge = judge or HeuristicJudge(require_citation=require_citation)
        self.require_citation = require_citation
        self.threshold = threshold

    async def evaluate(
        self,
        *,
        topic: str,
        report: str,
        sources: List[Dict[str, Any]],
        metrics: Dict[str, Any],
        expected: Optional[Dict[str, Any]] = None,
        architecture: str = "",
        run_id: str = "",
    ) -> EvaluationReport:
        """Compute the five-part evaluation report."""
        expected = expected or {}
        counters = metrics.get("counters", {}) if metrics else {}
        if isinstance(self.judge, HeuristicJudge):
            quality: QualityScore = self.judge.judge(topic, report, sources, expected)
        else:
            quality = await self.judge.judge(topic, report, sources, expected)

        sections = expected.get("sections", DEFAULT_SECTIONS)
        section_hits = [s for s in sections if s in (report or "")]
        completion = {
            "has_report": bool(report and len(report) > 200),
            "sections_found": section_hits,
            "sections_required": sections,
            "complete": bool(report and len(report) > 200 and len(section_hits) >= 3),
        }

        tool_calls = int(counters.get("tool_calls", 0))
        bad_tools = sum(
            int(counters.get(k, 0)) for k in ("tool_failures", "tool_denied", "tool_invalid")
        )
        tool_efficiency = 1.0 if tool_calls == 0 else max(0.0, 1.0 - bad_tools / max(1, tool_calls))

        stability = {
            "loop_detections": int(counters.get("loop_detections", 0)),
            "max_steps_reached": int(counters.get("max_steps_reached", 0)),
            "retries": int(counters.get("retries", 0)),
            "tool_denied": int(counters.get("tool_denied", 0)),
            "tool_invalid": int(counters.get("tool_invalid", 0)),
            "budget_exceeded": int(counters.get("budget_exceeded", 0)),
            "agents_dead": int(counters.get("agents_dead", 0)),
            "citation_unsupported": len(quality.details.get("invalid_references", [])),
            "loop_rate": round(int(counters.get("loop_detections", 0)) / max(1, tool_calls), 3),
        }

        efficiency = {
            "wall_time": float(metrics.get("wall_time", 0)),
            "tokens": int(counters.get("tokens", 0)),
            "cost_usd": float(metrics.get("cost_usd", 0)),
            "llm_calls": int(counters.get("llm_calls", 0)),
            "tool_calls": tool_calls,
            "avg_llm_latency": float(metrics.get("avg_llm_latency", 0)),
        }

        success = (
            completion["complete"]
            and quality.score >= self.threshold
            and (not self.require_citation or quality.citation_traceability >= 0.6)
            and stability["budget_exceeded"] == 0
        )
        return EvaluationReport(
            topic=topic,
            success=success,
            completion=completion,
            quality=quality.to_dict(),
            tool_efficiency=tool_efficiency,
            stability=stability,
            efficiency=efficiency,
            architecture=architecture,
            run_id=run_id,
            threshold=self.threshold,
        )

    @staticmethod
    def success_rate(reports: List[EvaluationReport]) -> float:
        """Success rate."""
        if not reports:
            return 0.0
        return sum(1 for r in reports if r.success) / len(reports)

    @staticmethod
    def average_score(reports: List[EvaluationReport]) -> float:
        """Average score."""
        if not reports:
            return 0.0
        return sum(r.score for r in reports) / len(reports)

    @staticmethod
    def compare(name_a: str, reports_a: List[EvaluationReport], name_b: str, reports_b: List[EvaluationReport]) -> Dict[str, Any]:
        """Compare."""
        return {
            "a": {
                "name": name_a,
                "success_rate": round(Evaluator.success_rate(reports_a), 3),
                "avg_score": round(Evaluator.average_score(reports_a), 3),
                "avg_tokens": round(sum(r.efficiency["tokens"] for r in reports_a) / max(1, len(reports_a))),
                "avg_wall_time": round(sum(r.efficiency["wall_time"] for r in reports_a) / max(1, len(reports_a)), 2),
            },
            "b": {
                "name": name_b,
                "success_rate": round(Evaluator.success_rate(reports_b), 3),
                "avg_score": round(Evaluator.average_score(reports_b), 3),
                "avg_tokens": round(sum(r.efficiency["tokens"] for r in reports_b) / max(1, len(reports_b))),
                "avg_wall_time": round(sum(r.efficiency["wall_time"] for r in reports_b) / max(1, len(reports_b)), 2),
            },
        }
