"""Self-evolution with guardrails.

The engine does **not** rewrite code or prompts freely.  It diagnoses evaluation
reports, proposes a small, versioned policy update (the "playbook"), and only
promotes it when an A/B run improves the objective without blowing the cost or
latency budget.  Lessons are persisted and injected into future prompts.

This is deliberately a closed loop:

    run -> evaluate -> diagnose -> propose -> A/B evaluate -> promote/rollback
"""

from __future__ import annotations

import copy
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..utils.logger import get_logger

logger = get_logger("Evolution")


@dataclass
class Playbook:
    """Versioned self-evolution policy."""
    version: int = 0
    workers: int = 1
    plan_angles: int = 2
    max_steps: int = 4
    repeat_limit: int = 2
    search_max_results: int = 2
    require_citation: bool = False
    worker_model: str = "gpt-4o-mini"
    lessons: List[str] = field(default_factory=list)
    changelog: List[str] = field(default_factory=list)
    parent: Optional[int] = None
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Playbook":
        """Build from dict."""
        allowed = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in data.items() if k in allowed})


@dataclass
class EvolutionAction:
    """One diagnosed policy change."""
    key: str
    value: Any
    reason: str
    lesson: str = ""


def apply_playbook(settings, playbook: Playbook):
    """Return a deep-copied settings with the playbook applied."""
    clone = copy.deepcopy(settings)
    clone.harness.max_react_steps = playbook.max_steps
    clone.harness.repeat_limit = playbook.repeat_limit
    clone.harness.require_citation = playbook.require_citation
    clone.harness.max_workers = playbook.workers
    clone.search.max_results = playbook.search_max_results
    clone.lessons = list(playbook.lessons)
    if playbook.worker_model:
        clone.llm.worker_model = playbook.worker_model
    return clone


class PlaybookStore:
    """Persists the current playbook and its history."""
    def __init__(self, path: str):
        """Initialize PlaybookStore."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> Optional[Playbook]:
        """Load persisted data."""
        if not self.path.exists():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            current = data.get("current")
            return Playbook.from_dict(current) if current else None
        except Exception as exc:  # noqa: BLE001
            logger.warning("failed to load playbook: %s", exc)
            return None

    def load_or_create(self) -> Playbook:
        """Load or create."""
        return self.load() or Playbook(changelog=["initial baseline"])

    def save(self, playbook: Playbook, *, promoted: bool = False, reason: str = "") -> None:
        """Persist data."""
        history = []
        if self.path.exists():
            try:
                history = json.loads(self.path.read_text(encoding="utf-8")).get("history", [])
            except Exception:  # noqa: BLE001
                history = []
        history.append(
            {
                "version": playbook.version,
                "promoted": promoted,
                "reason": reason,
                "playbook": playbook.to_dict(),
                "ts": time.time(),
            }
        )
        payload = {"current": playbook.to_dict(), "history": history[-30:]}
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


class SelfEvolutionEngine:
    """Diagnose -> propose -> A/B -> promote/reject."""
    def __init__(self, store: Optional[PlaybookStore] = None):
        """Initialize SelfEvolutionEngine."""
        self.store = store

    # ------------------------------------------------------------- diagnosis
    def diagnose(self, reports: List[Dict[str, Any]]) -> List[EvolutionAction]:
        """Turn evaluation metrics into policy actions."""
        if not reports:
            return []
        n = len(reports)
        quality = sum(float(r.get("quality", {}).get("score", 0)) for r in reports) / n
        coverage = sum(float(r.get("quality", {}).get("coverage", 0)) for r in reports) / n
        citation = sum(float(r.get("quality", {}).get("citation_traceability", 0)) for r in reports) / n
        tool_eff = sum(float(r.get("tool_efficiency", 0)) for r in reports) / n
        max_steps = sum(int(r.get("stability", {}).get("max_steps_reached", 0)) for r in reports)
        loops = sum(int(r.get("stability", {}).get("loop_detections", 0)) for r in reports)
        latency = sum(float(r.get("efficiency", {}).get("wall_time", 0)) for r in reports) / n
        success = sum(1 for r in reports if r.get("success")) / n

        actions: List[EvolutionAction] = []
        if coverage < 0.82:
            actions.append(
                EvolutionAction(
                    "plan_angles",
                    3,
                    f"coverage={coverage:.2f} below 0.82",
                    "覆盖不足时，规划要覆盖概念、技术路线、工程挑战三类角度",
                )
            )
            actions.append(
                EvolutionAction(
                    "search_max_results",
                    4,
                    f"coverage={coverage:.2f} below 0.82",
                    "每个子问题至少阅读两个来源，避免单一来源偏差",
                )
            )
        if citation < 0.82:
            actions.append(
                EvolutionAction(
                    "require_citation",
                    True,
                    f"citation_traceability={citation:.2f} below 0.82",
                    "每个事实性结论必须带 [S#] 引用，不能只列来源",
                )
            )
        if max_steps > 0:
            actions.append(
                EvolutionAction(
                    "max_steps",
                    min(12, 8),
                    f"{max_steps} tasks hit the ReAct step limit",
                    "检索两轮后必须收敛：已有证据优先于继续搜索",
                )
            )
        if loops > 0:
            actions.append(
                EvolutionAction(
                    "repeat_limit",
                    2,
                    f"{loops} loop detections",
                    "同一 query 不要重复搜索；重复调用会被代码拦截",
                )
            )
        if tool_eff < 0.85:
            actions.append(
                EvolutionAction(
                    "search_max_results",
                    min(6, 4),
                    f"tool_efficiency={tool_eff:.2f} below 0.85",
                    "调用工具前检查参数 schema，避免无效调用",
                )
            )
        if success < 0.8 or quality < 0.75:
            actions.append(
                EvolutionAction(
                    "workers",
                    min(4, 3),
                    f"success={success:.2f}, quality={quality:.2f}",
                    "并行 worker 能缩短墙钟时间，但不要超过子问题数量",
                )
            )
        if latency > 8.0 and success >= 0.8:
            actions.append(
                EvolutionAction(
                    "workers",
                    min(4, 3),
                    f"latency={latency:.1f}s is high",
                    "优先并行化独立子问题，减少串行等待",
                )
            )
        return actions

    # -------------------------------------------------------------- proposal
    def propose(self, current: Playbook, actions: List[EvolutionAction]) -> Playbook:
        """Create a candidate playbook from diagnosed actions."""
        candidate = Playbook.from_dict(current.to_dict())
        candidate.version = current.version + 1
        candidate.parent = current.version
        candidate.created_at = time.time()
        candidate.changelog = []
        lessons = list(current.lessons)
        for action in actions:
            setattr(candidate, action.key, action.value)
            entry = f"{action.key}: {getattr(current, action.key)} -> {action.value} ({action.reason})"
            candidate.changelog.append(entry)
            if action.lesson and action.lesson not in lessons:
                lessons.append(action.lesson)
        candidate.lessons = lessons[-8:]
        if not candidate.changelog:
            candidate.changelog.append("no change: metrics within targets")
        return candidate

    # --------------------------------------------------------------- decision
    @staticmethod
    def decide(
        current_reports: List[Dict[str, Any]],
        candidate_reports: List[Dict[str, Any]],
        *,
        min_delta: float = 0.02,
        max_cost_increase: float = 0.35,
    ) -> Dict[str, Any]:
        """Compare current/candidate reports with score and cost guardrails."""
        def score(reports: List[Dict[str, Any]]) -> Tuple[float, float, float]:
            """Score."""
            n = max(1, len(reports))
            success = sum(1 for r in reports if r.get("success")) / n
            quality = sum(float(r.get("quality", {}).get("score", 0)) for r in reports) / n
            cost = sum(float(r.get("efficiency", {}).get("cost_usd", 0)) for r in reports) / n
            return 0.55 * success + 0.45 * quality, cost, success

        current_score, current_cost, current_success = score(current_reports)
        candidate_score, candidate_cost, candidate_success = score(candidate_reports)
        cost_ratio = (candidate_cost + 1e-9) / (current_cost + 1e-9)
        promoted = (
            candidate_score >= current_score + min_delta
            and cost_ratio <= 1 + max_cost_increase
            and candidate_success >= current_success
        )
        reason = (
            f"score {current_score:.3f} -> {candidate_score:.3f}, "
            f"cost x{cost_ratio:.2f}, success {current_success:.2f} -> {candidate_success:.2f}"
        )
        return {
            "promoted": promoted,
            "reason": reason,
            "current_score": round(current_score, 4),
            "candidate_score": round(candidate_score, 4),
            "cost_ratio": round(cost_ratio, 3),
        }

    def promote(self, candidate: Playbook, reason: str) -> None:
        """Promote."""
        if self.store:
            self.store.save(candidate, promoted=True, reason=reason)

    def reject(self, current: Playbook, candidate: Playbook, reason: str) -> None:
        """Reject."""
        if self.store:
            # persist history but keep the current playbook as active
            self.store.save(current, promoted=False, reason=f"rejected v{candidate.version}: {reason}")
