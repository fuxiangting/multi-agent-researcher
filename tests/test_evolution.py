from __future__ import annotations

from src.core.evolution import Playbook, PlaybookStore, SelfEvolutionEngine, apply_playbook


def _report(success: bool, quality: float, coverage: float, citation: float, cost: float = 0.01):
    """Internal helper: report."""
    return {
        "success": success,
        "quality": {"score": quality, "coverage": coverage, "citation_traceability": citation},
        "tool_efficiency": 1.0,
        "stability": {"max_steps_reached": 0, "loop_detections": 0},
        "efficiency": {"wall_time": 1.0, "cost_usd": cost},
    }


def test_diagnose_propose_promote(settings, tmp_path):
    """Test diagnose propose promote."""
    engine = SelfEvolutionEngine()
    current = Playbook(version=0, workers=1, plan_angles=2, require_citation=False)
    weak = [_report(False, 0.5, 0.5, 0.1), _report(False, 0.55, 0.6, 0.1)]
    actions = engine.diagnose(weak)
    keys = {a.key for a in actions}
    assert "plan_angles" in keys
    assert "require_citation" in keys
    assert "workers" in keys

    candidate = engine.propose(current, actions)
    assert candidate.version == 1
    assert candidate.plan_angles == 3
    assert candidate.require_citation is True
    assert candidate.lessons

    strong = [_report(True, 0.95, 0.95, 1.0), _report(True, 0.93, 0.9, 1.0)]
    decision = engine.decide(weak, strong)
    assert decision["promoted"]


def test_apply_playbook(settings):
    """Test apply playbook."""
    playbook = Playbook(workers=3, plan_angles=4, max_steps=9, repeat_limit=3, require_citation=True, lessons=["L1"])
    applied = apply_playbook(settings, playbook)
    assert applied.harness.max_workers == 3
    assert applied.harness.max_react_steps == 9
    assert applied.harness.repeat_limit == 3
    assert applied.harness.require_citation is True
    assert applied.lessons == ["L1"]
    # original is untouched
    assert settings.lessons != ["L1"] or settings.lessons == []


def test_playbook_store_roundtrip(tmp_path):
    """Test playbook store roundtrip."""
    store = PlaybookStore(str(tmp_path / "playbook.json"))
    playbook = Playbook(version=3, workers=2, lessons=["x"])
    store.save(playbook, promoted=True, reason="test")
    loaded = store.load()
    assert loaded is not None
    assert loaded.version == 3
    assert loaded.workers == 2
