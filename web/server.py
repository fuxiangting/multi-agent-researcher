"""FastAPI backend for the interactive dashboard.

The server is deliberately thin: it starts one ``HarnessRuntime`` per run,
bridges its event bus into a replayable SSE stream, and returns the final
report/evaluation or software-chain result.  The engine itself is untouched.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from src.config import load_settings
from src.demo.fixtures import demo_topics
from src.demo.scenarios import run_evolution_experiment
from src.runtime.harness import HarnessRuntime

WEB_DIR = Path(__file__).resolve().parent
STATIC_DIR = WEB_DIR / "static"

app = FastAPI(title="Multi-Agent Research Harness", version="2.0.0")


class RunRequest(BaseModel):
    """Payload accepted by ``POST /api/runs``."""

    kind: str = Field(default="research", pattern="^(research|software|evolution)$")
    mode: str = Field(default="offline", pattern="^(offline|real)$")
    topic: str = "RAG 技术最新进展"
    architecture: str = Field(default="mq", pattern="^(single|direct|mq)$")
    workers: int = Field(default=3, ge=1, le=6)
    plan_angles: int = Field(default=3, ge=1, le=5)
    requirement: str = "实现告警分析函数，统计 CPU 超阈值次数并按设备聚合"


@dataclass
class WebRun:
    """In-memory state for one dashboard run."""

    run_id: str
    kind: str
    mode: str
    status: str = "running"
    queue: asyncio.Queue = field(default_factory=asyncio.Queue)
    events: List[Dict[str, Any]] = field(default_factory=list)
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    task: Optional[asyncio.Task] = None
    started_at: float = field(default_factory=time.time)


RUNS: Dict[str, WebRun] = {}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _masked_config(settings) -> Dict[str, Any]:
    """Return provider/model metadata without any secret values."""
    tiers = {}
    for name, cfg in settings.llm.tiers.items():
        tiers[name] = {
            "provider": cfg.provider or settings.llm.provider,
            "model": cfg.model,
            "tool_model": cfg.tool_model,
            "active": settings.llm.tier_active(name),
        }
    return {
        "mode": settings.resolved_mode,
        "provider": settings.llm.provider,
        "model": settings.llm.model,
        "planner_model": settings.llm.planner_model,
        "worker_model": settings.llm.worker_model,
        "easy_model": settings.llm.easy_model,
        "medium_model": settings.llm.medium_model,
        "hard_model": settings.llm.hard_model,
        "tiers": tiers,
        "embedding": {
            "provider": settings.embedding.provider,
            "model": settings.embedding.model,
        },
        "search_provider": settings.search.provider,
    }


def _push(run: WebRun, event: Dict[str, Any]) -> None:
    """Append an event for replay and wake up the SSE stream."""
    run.events.append(event)
    run.queue.put_nowait(event)


def _attach(run: WebRun, event_bus, settings) -> None:
    """Bridge the harness EventBus into the run's replayable event list."""

    def on_event(event) -> None:
        _push(run, event.to_dict())

    event_bus.subscribe(on_event)
    _push(run, {"type": "web_config", "ts": time.time(), "run_id": run.run_id,
                "data": _masked_config(settings)})


def _prepare_settings(mode: str, run_id: str):
    """Load settings and isolate all artifacts under output/web/<run_id>."""
    settings = load_settings(overrides={"mode": mode})
    root = Path(settings.harness.output_dir) / "web" / run_id
    settings.harness.output_dir = str(root)
    settings.harness.checkpoint_dir = str(root / "checkpoints")
    settings.harness.trace_dir = str(root / "traces")
    settings.harness.audit_file = str(root / "audit.jsonl")
    settings.ensure_dirs()
    return settings


async def _run_research(run: WebRun, req: RunRequest) -> None:
    """Execute one research run and publish its result."""
    try:
        settings = _prepare_settings(req.mode, run.run_id)
        runtime = HarnessRuntime(settings, run_id=run.run_id)
        _attach(run, runtime.event_bus, settings)
        result, report = await runtime.research_and_evaluate(
            req.topic,
            architecture=req.architecture,
            workers=req.workers,
            plan_angles=req.plan_angles,
        )
        payload = result.to_dict()
        payload["evaluation"] = report.to_dict()
        payload["config"] = _masked_config(settings)
        run.result = payload
        run.status = "completed"
        _push(run, {
            "type": "run_result",
            "ts": time.time(),
            "run_id": run.run_id,
            "kind": "research",
            "data": payload,
        })
    except Exception as exc:  # noqa: BLE001
        run.status = "failed"
        run.error = f"{type(exc).__name__}: {exc}"
        _push(run, {
            "type": "run_error",
            "ts": time.time(),
            "run_id": run.run_id,
            "data": {"error": run.error},
        })


async def _run_software(run: WebRun, req: RunRequest) -> None:
    """Execute the architect -> coder -> reviewer -> tuner graph."""
    try:
        settings = _prepare_settings(req.mode, run.run_id)
        runtime = HarnessRuntime(settings, run_id=run.run_id)
        _attach(run, runtime.event_bus, settings)
        result = await runtime.software(req.requirement)
        result["config"] = _masked_config(settings)
        run.result = result
        run.status = "completed"
        _push(run, {
            "type": "run_result",
            "ts": time.time(),
            "run_id": run.run_id,
            "kind": "software",
            "data": result,
        })
    except Exception as exc:  # noqa: BLE001
        run.status = "failed"
        run.error = f"{type(exc).__name__}: {exc}"
        _push(run, {
            "type": "run_error",
            "ts": time.time(),
            "run_id": run.run_id,
            "data": {"error": run.error},
        })


async def _run_evolution(run: WebRun, req: RunRequest) -> None:
    """Run the offline self-evolution A/B experiment and stream its phases."""
    try:
        settings = _prepare_settings("offline", run.run_id)
        _push(run, {
            "type": "web_config",
            "ts": time.time(),
            "run_id": run.run_id,
            "data": _masked_config(settings),
        })

        def progress(phase: str, payload: Dict[str, Any]) -> None:
            _push(run, {
                "type": f"evolution_{phase}",
                "ts": time.time(),
                "run_id": run.run_id,
                "data": payload,
            })

        data = await run_evolution_experiment(settings, progress=progress)
        data["config"] = _masked_config(settings)
        run.result = data
        run.status = "completed"
        _push(run, {
            "type": "run_result",
            "ts": time.time(),
            "run_id": run.run_id,
            "kind": "evolution",
            "data": data,
        })
    except Exception as exc:  # noqa: BLE001
        run.status = "failed"
        run.error = f"{type(exc).__name__}: {exc}"
        _push(run, {
            "type": "run_error",
            "ts": time.time(),
            "run_id": run.run_id,
            "data": {"error": run.error},
        })


def _analyze_events(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate a run's event stream into chain-level analysis."""
    a2a_types: Counter = Counter()
    a2a_routes: Counter = Counter()
    tools: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"calls": 0, "ok": 0, "failed": 0, "latency_sum": 0.0}
    )
    models: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"calls": 0, "tokens": 0, "cost_usd": 0.0}
    )
    tiers: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"calls": 0, "tokens": 0})
    agents: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"runs": 0, "steps": 0, "tokens": 0, "tools": 0}
    )
    memory = {"compactions": 0, "removed_messages": 0, "tokens_saved": 0, "long_term_added": 0}
    guards: Counter = Counter()
    plan: List[Dict[str, Any]] = []

    for event in events:
        kind = event.get("type")
        data = event.get("data") or {}
        if kind == "plan_created":
            plan = [
                {
                    "id": q.get("id", ""),
                    "question": q.get("question", ""),
                    "difficulty": q.get("difficulty", ""),
                    "model": q.get("model", ""),
                }
                for q in (data.get("subquestions") or [])
            ]
        elif kind == "a2a_sent":
            a2a_types[data.get("msg_type", "?")] += 1
            a2a_routes[f"{data.get('sender', '?')} → {data.get('receiver', '?')}"] += 1
        elif kind == "tool_call":
            name = data.get("tool", "?")
            row = tools[name]
            row["calls"] += 1
            if data.get("ok"):
                row["ok"] += 1
            else:
                row["failed"] += 1
            row["latency_sum"] += float(data.get("latency", 0))
        elif kind == "llm_call":
            model = data.get("model", "?")
            row = models[model]
            row["calls"] += 1
            row["tokens"] += int(data.get("total_tokens", 0))
            row["cost_usd"] += float(data.get("cost_usd", 0))
            tier = data.get("tier") or "(default)"
            tiers[tier]["calls"] += 1
            tiers[tier]["tokens"] += int(data.get("total_tokens", 0))
        elif kind == "agent_finished":
            name = data.get("agent", "?")
            row = agents[name]
            row["runs"] += 1
            row["steps"] += int(data.get("steps", 0))
            row["tokens"] += int(data.get("tokens", 0))
            row["tools"] += int(data.get("tool_calls", 0))
        elif kind == "memory_compacted":
            memory["compactions"] += 1
            memory["removed_messages"] += int(data.get("removed_messages", 0))
            memory["tokens_saved"] += max(
                0, int(data.get("tokens_before", 0)) - int(data.get("tokens_after", 0))
            )
            memory["long_term_added"] += int(data.get("long_term_added", 0))
        elif kind == "loop_detected":
            guards["loop_detections"] += 1
        elif kind == "max_steps_reached":
            guards["max_steps"] += 1
        elif kind == "budget_exceeded":
            guards["budget_exceeded"] += 1
        elif kind == "retry":
            guards["retries"] += 1
        elif kind == "context_truncated":
            guards["context_truncations"] += 1
        elif kind == "tool_denied":
            guards["tool_denied"] += 1
        elif kind == "tool_invalid":
            guards["tool_invalid"] += 1
        elif kind == "agent_dead":
            guards["agent_dead"] += 1

    tool_rows = sorted(
        [
            {
                "tool": name,
                "calls": row["calls"],
                "ok": row["ok"],
                "failed": row["failed"],
                "avg_latency": round(row["latency_sum"] / max(1, row["calls"]), 4),
            }
            for name, row in tools.items()
        ],
        key=lambda item: (-item["calls"], item["tool"]),
    )
    model_rows = sorted(
        [
            {
                "model": model,
                "calls": row["calls"],
                "tokens": row["tokens"],
                "cost_usd": round(row["cost_usd"], 6),
            }
            for model, row in models.items()
        ],
        key=lambda item: -item["calls"],
    )
    tier_rows = [
        {"tier": tier, "calls": row["calls"], "tokens": row["tokens"]}
        for tier, row in sorted(tiers.items())
    ]
    agent_rows = sorted(
        [
            {
                "agent": name,
                "runs": row["runs"],
                "steps": row["steps"],
                "tokens": row["tokens"],
                "tools": row["tools"],
            }
            for name, row in agents.items()
        ],
        key=lambda item: (-item["tokens"], item["agent"]),
    )
    return {
        "total_events": len(events),
        "plan": plan,
        "a2a": {
            "by_type": dict(a2a_types),
            "routes": [
                {"route": route, "count": count}
                for route, count in a2a_routes.most_common(20)
            ],
            "total": sum(a2a_types.values()),
        },
        "tools": tool_rows,
        "models": model_rows,
        "tiers": tier_rows,
        "agents": agent_rows,
        "memory": memory,
        "guards": dict(guards),
    }


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

@app.get("/api/config")
async def api_config() -> Dict[str, Any]:
    """Return masked runtime config and demo topics for the UI."""
    settings = load_settings()
    return {
        "config": _masked_config(settings),
        "topics": demo_topics(),
        "capabilities": {
            "research": True,
            "software": True,
            "offline": True,
            "real": bool(settings.llm.api_key or any(c.api_key for c in settings.llm.tiers.values())),
        },
    }


@app.get("/api/health")
async def api_health() -> Dict[str, str]:
    """Simple liveness endpoint."""
    return {"status": "ok"}


@app.post("/api/runs")
async def create_run(req: RunRequest) -> Dict[str, str]:
    """Create and start one dashboard run."""
    run_id = f"web_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    run = WebRun(run_id=run_id, kind=req.kind, mode=req.mode)
    RUNS[run_id] = run
    runner = {
        "research": _run_research,
        "software": _run_software,
        "evolution": _run_evolution,
    }[req.kind]
    run.task = asyncio.create_task(runner(run, req))
    return {"run_id": run_id, "kind": req.kind, "mode": req.mode}


@app.get("/api/runs/{run_id}")
async def get_run(run_id: str) -> Dict[str, Any]:
    """Return status, result and event count for one run."""
    run = RUNS.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return {
        "run_id": run.run_id,
        "kind": run.kind,
        "mode": run.mode,
        "status": run.status,
        "error": run.error,
        "result": run.result,
        "events": len(run.events),
        "elapsed": round(time.time() - run.started_at, 3),
    }


@app.get("/api/runs/{run_id}/analysis")
async def run_analysis(run_id: str) -> Dict[str, Any]:
    """Return chain-level analysis of a run's event stream."""
    run = RUNS.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return _analyze_events(run.events)


@app.get("/api/runs/{run_id}/events")
async def stream_events(run_id: str) -> StreamingResponse:
    """Replay existing events then stream new ones as SSE."""
    run = RUNS.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")

    async def gen():
        index = 0
        while True:
            while index < len(run.events):
                event = run.events[index]
                index += 1
                yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
            if run.status in ("completed", "failed"):
                break
            try:
                await asyncio.wait_for(run.queue.get(), timeout=15)
            except asyncio.TimeoutError:
                yield ": keepalive\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# static files
# ---------------------------------------------------------------------------

@app.get("/")
async def index() -> FileResponse:
    """Serve the dashboard shell."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/static/{filename}")
async def static_file(filename: str) -> FileResponse:
    """Serve a static asset with basic path traversal protection."""
    safe = Path(filename).name
    path = STATIC_DIR / safe
    if not path.is_file():
        raise HTTPException(status_code=404, detail="asset not found")
    return FileResponse(path)
