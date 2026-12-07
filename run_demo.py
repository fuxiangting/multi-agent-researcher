#!/usr/bin/env python
"""One-command demo for the Self-Evolving Multi-Agent Research Harness.

Examples:
    python run_demo.py                 # all offline scenarios
    python run_demo.py --scenario research
    python run_demo.py --scenario a2a --scenario memory
    python run_demo.py --real          # use OpenAI/Tavily (needs keys)

The default is offline so every harness mechanism can be demonstrated without
credentials.  Real implementations are selected automatically in --real mode.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path
from typing import Awaitable, Callable, Dict, List

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.config import load_settings
from src.demo import scenarios
from src.demo.scenarios import ScenarioResult


SCENARIOS: Dict[str, Callable[..., Awaitable[ScenarioResult]]] = {
    "research": scenarios.run_research_demo,
    "routing": scenarios.run_routing_demo,
    "a2a": scenarios.run_a2a_demo,
    "memory": scenarios.run_memory_demo,
    "loop": scenarios.run_loop_demo,
    "software": scenarios.run_software_demo,
    "langgraph": scenarios.run_langgraph_demo,
    "recovery": scenarios.run_recovery_demo,
    "baseline": scenarios.run_baseline_demo,
    "evolution": scenarios.run_evolution_demo,
}

ORDER = [
    "research", "routing", "a2a", "memory", "loop", "recovery",
    "software", "langgraph", "baseline", "evolution",
]


def _utf8_stdout() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Self-Evolving Multi-Agent Research Harness demo")
    parser.add_argument(
        "--scenario",
        "-s",
        action="append",
        choices=ORDER + ["all"],
        help="Scenario(s) to run; default: all",
    )
    parser.add_argument("--real", action="store_true", help="Use real OpenAI/Tavily APIs (needs keys)")
    parser.add_argument("--topic", default="RAG 技术最新进展", help="Topic for the research scenario")
    parser.add_argument("--output", default="", help="Output directory (default: output/demo_<timestamp>)")
    parser.add_argument("--verbose", action="store_true", help="Show INFO logs")
    parser.add_argument("--list", action="store_true", help="List scenarios and exit")
    return parser.parse_args()


async def main() -> int:
    _utf8_stdout()
    args = parse_args()
    if args.list:
        print("Scenarios:")
        for name in ORDER:
            print(f"  - {name}")
        return 0

    mode = "real" if args.real else "offline"
    settings = load_settings(overrides={"mode": mode})
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.output) if args.output else ROOT / "output" / f"demo_{stamp}"
    settings.harness.output_dir = str(out)
    settings.harness.checkpoint_dir = str(out / "checkpoints")
    settings.harness.trace_dir = str(out / "traces")
    settings.harness.audit_file = str(out / "audit.jsonl")
    settings.ensure_dirs()

    if mode == "real" and not settings.llm.api_key:
        print("[FATAL] --real requires OPENAI_API_KEY (or llm.api_key in config.yaml).")
        print("        Offline demo is the default: python run_demo.py")
        return 2

    selected = args.scenario or ["all"]
    if "all" in selected:
        selected = ORDER

    print("=" * 78)
    print(" Self-Evolving Multi-Agent Research Harness")
    print(f" mode     : {settings.resolved_mode}")
    print(f" output   : {out}")
    print(f" scenarios: {', '.join(selected)}")
    print("=" * 78)

    results: List[ScenarioResult] = []
    for name in selected:
        fn = SCENARIOS[name]
        print(f"\n▶ running {name} ...")
        started = time.perf_counter()
        try:
            if name == "research":
                result = await fn(settings, topic=args.topic)
            else:
                result = await fn(settings)
        except Exception as exc:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            result = ScenarioResult(f"scenario:{name}", False, [f"unhandled error: {exc}"])
        elapsed = time.perf_counter() - started
        results.append(result)
        print("\n" + result.render())
        print(f"  ({elapsed:.2f}s)")

    passed = sum(1 for r in results if r.passed)
    print("\n" + "=" * 78)
    print(f" SUMMARY: {passed}/{len(results)} scenarios passed")
    for r in results:
        print(f"  [{'PASS' if r.passed else 'FAIL'}] {r.title}")
    print(f" artifacts: {out}")
    print("=" * 78)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("\ninterrupted")
        raise SystemExit(130)
