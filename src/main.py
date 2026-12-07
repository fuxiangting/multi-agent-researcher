"""CLI entry point.

Examples:
    python -m src.main "RAG 技术最新进展" --architecture mq --workers 3 --evaluate
    python -m src.main "RAG 技术最新进展" --offline
    python -m src.main --software "实现告警分析函数" --offline
    python -m src.main --software "..." --resume <run_id> --offline
    python -m src.main --list-runs
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import load_settings
from src.core.evolution import PlaybookStore, apply_playbook
from src.runtime.checkpoint import Checkpointer
from src.runtime.harness import HarnessRuntime


def _utf8() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Self-Evolving Multi-Agent Research Harness",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("topic", nargs="?", help="research topic")
    parser.add_argument("--offline", action="store_true", help="force deterministic offline mode")
    parser.add_argument("--real", action="store_true", help="force real OpenAI/Tavily mode")
    parser.add_argument(
        "--architecture", "-a", choices=["single", "direct", "mq"], default="mq",
        help="orchestration: single baseline / direct calls / message queue (default mq)",
    )
    parser.add_argument("--workers", "-w", type=int, default=3, help="number of searcher workers")
    parser.add_argument("--plan-angles", type=int, default=3, help="number of planned sub-questions")
    parser.add_argument("--software", metavar="REQUIREMENT", help="run the architect->coder->reviewer->tuner chain")
    parser.add_argument("--langgraph", action="store_true", help="orchestrate the software chain with LangGraph")
    parser.add_argument("--resume", metavar="RUN_ID", help="resume a software run from its last checkpoint")
    parser.add_argument("--run-id", default="", help="explicit run id (useful for --resume)")
    parser.add_argument("--evaluate", action="store_true", default=True, help="evaluate the report (default)")
    parser.add_argument("--no-evaluate", dest="evaluate", action="store_false")
    parser.add_argument("--playbook", help="path to a playbook JSON (self-evolution policy)")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--list-runs", action="store_true", help="list persisted runs")
    parser.add_argument("--demo", action="store_true", help="point to run_demo.py")
    parser.add_argument("--output", default="", help="override output directory")
    return parser


async def run(args: argparse.Namespace) -> int:
    mode = "real" if args.real else ("offline" if args.offline else "auto")
    settings = load_settings(overrides={"mode": mode})
    if args.output:
        settings.harness.output_dir = args.output
        settings.harness.checkpoint_dir = str(Path(args.output) / "checkpoints")
        settings.harness.trace_dir = str(Path(args.output) / "traces")
        settings.harness.audit_file = str(Path(args.output) / "audit.jsonl")
        settings.ensure_dirs()

    if settings.resolved_mode == "real" and not settings.llm.api_key:
        print("[FATAL] real mode needs OPENAI_API_KEY; use --offline for the deterministic demo.")
        return 2

    if args.playbook:
        playbook = PlaybookStore(args.playbook).load()
        if playbook is None:
            print(f"[FATAL] playbook not found: {args.playbook}")
            return 2
        settings = apply_playbook(settings, playbook)
        args.workers = playbook.workers
        args.plan_angles = playbook.plan_angles

    checkpointer = Checkpointer(str(Path(settings.harness.checkpoint_dir) / "harness.db"))
    if args.list_runs:
        for row in checkpointer.list_runs():
            print(json.dumps(row, ensure_ascii=False))
        return 0

    run_id = args.run_id or None
    runtime = HarnessRuntime(settings, run_id=run_id, resume=bool(args.resume))

    if args.software:
        if args.resume:
            run_id = args.resume
            runtime = HarnessRuntime(settings, run_id=run_id, resume=True)
        if args.langgraph:
            result = await runtime.software_langgraph(args.software)
        else:
            result = await runtime.software(args.software, resume=bool(args.resume))
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        else:
            print("=" * 70)
            print(f"run_id: {result['run_id']}")
            print(f"verdict: {result['verdict']}")
            print(f"iterations: {result['iterations']}")
            print(f"artifacts: {result['artifacts']}")
            print(f"history: {[h['node'] for h in result['history']]}")
            print("=" * 70)
        return 0 if result.get("verdict", {}).get("pass") else 1

    if not args.topic:
        build_parser().print_help()
        return 1

    result = await runtime.research(
        args.topic,
        architecture=args.architecture,
        workers=max(1, args.workers),
        plan_angles=max(1, args.plan_angles),
    )
    report = await runtime.evaluate(result) if args.evaluate else None
    if args.json:
        payload = result.to_dict()
        if report:
            payload["evaluation"] = report.to_dict()
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        print(result.report)
        if report:
            print("\n" + report.format_markdown())
        print(f"\nrun_id: {result.run_id}")
    return 0 if (report is None or report.success) else 1


def main() -> int:
    _utf8()
    args = build_parser().parse_args()
    if args.demo:
        print("Run: python run_demo.py [--scenario all|research|a2a|memory|loop|software|recovery|baseline|evolution]")
        return 0
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        print("\ninterrupted")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
