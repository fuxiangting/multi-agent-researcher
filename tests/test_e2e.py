from __future__ import annotations

from src.runtime.harness import HarnessRuntime


async def test_offline_research_end_to_end(settings):
    """Test offline research end to end."""
    runtime = HarnessRuntime(settings, run_id="test_research")
    result, report = await runtime.research_and_evaluate("RAG 技术最新进展", workers=3)
    assert result.report
    assert "[S" in result.report
    assert result.sources
    assert not result.citation_errors
    assert report.success


async def test_offline_software_chain(settings):
    """Test offline software chain."""
    runtime = HarnessRuntime(settings, run_id="test_software")
    result = await runtime.software("实现告警分析函数，统计 CPU 超阈值次数并按设备聚合")
    assert result["verdict"]["pass"] is True
    assert result["iterations"] >= 2
    assert any(a.endswith("design.md") for a in result["artifacts"])
    assert any(a.endswith("solution_optimized.py") for a in result["artifacts"])
    nodes = [h["node"] for h in result["history"]]
    assert nodes.count("coder") >= 2
