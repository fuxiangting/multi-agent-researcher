from __future__ import annotations

import time

from fastapi.testclient import TestClient

from web.server import app


def _wait(client: TestClient, run_id: str, timeout: float = 20.0) -> dict:
    """Poll a run until it reaches a terminal state."""
    deadline = time.time() + timeout
    status = {}
    while time.time() < deadline:
        status = client.get(f"/api/runs/{run_id}").json()
        if status.get("status") in ("completed", "failed"):
            return status
        time.sleep(0.05)
    return status


def test_index_and_config():
    """The dashboard shell and masked config are served."""
    with TestClient(app) as client:
        index = client.get("/")
        assert index.status_code == 200
        assert "Multi-Agent Research Harness" in index.text
        config = client.get("/api/config")
        assert config.status_code == 200
        payload = config.json()
        assert payload["config"]["mode"] in ("offline", "real")
        assert payload["topics"]


def test_offline_research_via_web_api():
    """A dashboard research run completes offline and returns a cited report."""
    with TestClient(app) as client:
        created = client.post(
            "/api/runs",
            json={
                "kind": "research",
                "mode": "offline",
                "topic": "RAG 技术最新进展",
                "architecture": "mq",
                "workers": 2,
                "plan_angles": 2,
            },
        )
        assert created.status_code == 200
        run_id = created.json()["run_id"]
        status = _wait(client, run_id)
        assert status["status"] == "completed", status
        result = status["result"]
        assert "[S" in result["report"]
        assert result["evaluation"]["success"] is True
        assert result["sources"]
        assert all(s.get("id") and s.get("url") for s in result["sources"])
        refs = result["evaluation"]["quality"]["details"]["references"]
        assert refs
        assert not result["evaluation"]["quality"]["details"]["invalid_references"]


def test_evolution_via_web_api():
    """The dashboard evolution endpoint returns a promoted A/B result."""
    with TestClient(app) as client:
        created = client.post("/api/runs", json={"kind": "evolution", "mode": "offline"})
        assert created.status_code == 200
        run_id = created.json()["run_id"]
        status = _wait(client, run_id, timeout=30.0)
        assert status["status"] == "completed", status
        result = status["result"]
        assert result["decision"]["promoted"] is True
        assert result["candidate"]["summary"]["success_rate"] >= result["baseline"]["summary"]["success_rate"]
        assert result["candidate"]["summary"]["quality"] > result["baseline"]["summary"]["quality"]
        assert result["actions"]
        assert result["active_version"] == 1


def test_offline_software_via_web_api():
    """The dashboard software chain returns a passing review verdict."""
    with TestClient(app) as client:
        created = client.post(
            "/api/runs",
            json={
                "kind": "software",
                "mode": "offline",
                "requirement": "实现告警分析函数，统计 CPU 超阈值次数并按设备聚合",
            },
        )
        assert created.status_code == 200
        run_id = created.json()["run_id"]
        status = _wait(client, run_id, timeout=30.0)
        assert status["status"] == "completed", status
        assert status["result"]["verdict"]["pass"] is True
        assert status["result"]["iterations"] >= 2
