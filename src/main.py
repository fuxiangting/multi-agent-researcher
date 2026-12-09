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
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import load_settings
from src.core.evolution import PlaybookStore, apply_playbook
from src.runtime.checkpoint import Checkpointer
from src.runtime.harness import HarnessRuntime


def _utf8() -> None:
    """Reconfigure stdout/stderr to UTF-8 on Windows."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def build_parser() -> argparse.ArgumentParser:
    """Build parser."""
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
    parser.add_argument(
        "--check-env",
        action="store_true",
        help="show the .env path and which keys are set (never prints values)",
    )
    parser.add_argument(
        "--check-sources",
        action="store_true",
        help="check Tavily / GitHub / arXiv connectivity without calling the LLM",
    )
    parser.add_argument(
        "--check-llm",
        action="store_true",
        help="send a tiny request to each configured difficulty tier (default/easy/medium/hard)",
    )
    parser.add_argument("--list-runs", action="store_true", help="list persisted runs")
    parser.add_argument("--demo", action="store_true", help="point to run_demo.py")
    parser.add_argument("--output", default="", help="override output directory")
    parser.add_argument(
        "--config",
        default="",
        help="path to a config YAML (e.g. config.free.yaml for the free profile)",
    )
    return parser


async def run(args: argparse.Namespace) -> int:
    """Run the main workflow."""
    mode = "real" if args.real else ("offline" if args.offline else "auto")
    settings = load_settings(path=args.config or None, overrides={"mode": mode})
    if args.output:
        settings.harness.output_dir = args.output
        settings.harness.checkpoint_dir = str(Path(args.output) / "checkpoints")
        settings.harness.trace_dir = str(Path(args.output) / "traces")
        settings.harness.audit_file = str(Path(args.output) / "audit.jsonl")
        settings.ensure_dirs()

    if args.check_env:
        return check_env()
    if args.check_sources:
        return await check_sources(settings)
    if args.check_llm:
        return await check_llm(settings)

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


def check_env() -> int:
    """Show where keys should live and which ones are populated (values masked)."""
    from src.config import PROJECT_ROOT

    env_path = PROJECT_ROOT / ".env"
    keys = [
        "SILICONFLOW_API_KEY", "DEEPSEEK_API_KEY", "ZHIPU_API_KEY",
        "EMBEDDING_API_KEY", "TAVILY_API_KEY", "OPENAI_API_KEY", "GITHUB_TOKEN",
    ]
    file_keys = set()
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            if value.strip().strip('"').strip("'"):
                file_keys.add(name.strip())

    print("=" * 70)
    print("env check")
    print(f"file       : {env_path}")
    print(f"exists     : {env_path.exists()}")
    print("gitignored : yes (.env is never committed)")
    print("=" * 70)
    for key in keys:
        state = "set" if os.environ.get(key) else "missing"
        source = "yes" if key in file_keys else "no"
        print(f"{key:<20} {state:<8} in .env: {source}")
    print("=" * 70)
    print("Edit it with:  notepad .env   (or: code .env)")
    print("Do NOT paste real keys into .env.example; that file is tracked by Git.")
    return 0


async def check_sources(settings) -> int:
    """Live connectivity check for search sources; does not touch the LLM."""
    from src.tools.arxiv_search import make_arxiv_search_tool
    from src.tools.github_search import make_github_search_tool
    from src.tools.search import make_search_tool

    # Source checks are independent of the LLM mode; force the real search
    # path even if the LLM has no key yet.
    settings.mode = "real"
    print("=" * 70)
    print("source check")
    print(f"mode              : {settings.resolved_mode}")
    print(f"tavily key        : {'set' if settings.search.tavily_api_key else 'missing'}")
    print(f"github token      : {'set' if os.environ.get('GITHUB_TOKEN') else 'not set (10 req/min)'}")
    print("=" * 70)

    failures = 0
    search = make_search_tool(settings)

    async def retry_call(fn, *args, attempts: int = 3, **kwargs):
        """Retry a transient network call with linear backoff."""
        last = None
        for attempt in range(attempts):
            try:
                return await fn(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001
                last = exc
                if attempt < attempts - 1:
                    await asyncio.sleep(0.6 * (attempt + 1))
        raise last  # type: ignore[misc]

    async def run_search(label: str, query: str, domains=None):
        """Run one labeled search check with retries and print results."""
        nonlocal failures
        try:
            result = await retry_call(search, query, 3, include_domains=domains)
            results = result.get("results", [])
            print(f"\n[{label}] provider={result.get('provider')} results={len(results)}")
            for item in results[:3]:
                print(f"  - {item.get('title', '')[:80]}")
                print(f"    {item.get('url', '')}")
            if not results:
                failures += 1
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"\n[{label}] ERROR: {type(exc).__name__}: {exc}")

    if settings.search.tavily_api_key:
        await run_search("tavily general", "RAG retrieval augmented generation")
        await run_search("tavily github.com", "vllm paged attention", ["github.com"])
        await run_search("tavily arxiv.org", "retrieval augmented generation survey", ["arxiv.org"])
    else:
        print("\n[tavily] skipped: TAVILY_API_KEY not set (put it in .env)")

    try:
        github = make_github_search_tool(settings)
        result = await retry_call(github, "multi-agent framework", 3)
        print(f"\n[github api] results={len(result.get('results', []))}")
        for item in result.get("results", [])[:3]:
            print(f"  - {item.get('title')} | stars={item.get('stars')} | {item.get('url')}")
    except Exception as exc:  # noqa: BLE001
        failures += 1
        print(f"\n[github api] ERROR: {type(exc).__name__}: {exc}")

    try:
        arxiv = make_arxiv_search_tool(settings)
        result = await retry_call(arxiv, "retrieval augmented generation", 3)
        print(f"\n[arxiv api] results={len(result.get('results', []))}")
        for item in result.get("results", [])[:3]:
            print(f"  - {item.get('title', '')[:90]}")
            print(f"    {item.get('url')}")
    except Exception as exc:  # noqa: BLE001
        failures += 1
        print(f"\n[arxiv api] ERROR: {type(exc).__name__}: {exc}")

    print("\n" + "=" * 70)
    print(f"source check: {'OK' if failures == 0 else f'{failures} check(s) failed'}")
    print("=" * 70)
    return 0 if failures == 0 else 1


async def check_llm(settings) -> int:
    """Minimal per-tier LLM connectivity check (a few tokens per tier)."""
    from src.runtime.llm import RoutingLLM, build_llm

    if settings.offline:
        print("LLM check: offline mode (no usable LLM key).")
        print("Put DEEPSEEK_API_KEY (or OPENAI_API_KEY) in .env, then rerun.")
        return 2
    print("=" * 70)
    print("LLM tier check")
    print(f"mode       : {settings.resolved_mode}")
    print(f"default    : provider={settings.llm.provider} model={settings.llm.model} key={'set' if settings.llm.api_key else 'missing'}")
    for tier in ("easy", "medium", "hard"):
        cfg = settings.llm.tiers.get(tier)
        active = settings.llm.tier_active(tier)
        if cfg:
            provider = (cfg.provider or settings.llm.provider) if active else settings.llm.provider
            model = settings.llm.model_for_tier(tier, "question")
            note = "" if active else " (inactive -> fallback)"
            print(
                f"{tier:<10} : provider={provider} model={model} "
                f"tool_model={(cfg.tool_model if active else '-') or '-'} "
                f"key={'set' if active else 'missing'}{note}"
            )
        else:
            print(f"{tier:<10} : no tier override -> {settings.llm.model_for_tier(tier)}")
    print("=" * 70)

    # Fail fast: this is a connectivity probe, not a production call.
    # v4-pro is a reasoning model and can take >20s; 30s avoids false alarms.
    settings.llm.timeout = min(settings.llm.timeout, 30.0)
    settings.llm.max_retries = 0
    try:
        llm = build_llm(settings)
    except Exception as exc:  # noqa: BLE001
        print(f"[FATAL] cannot build LLM client: {type(exc).__name__}: {exc}")
        return 2

    failures = 0
    for tier in (None, "easy", "medium", "hard"):
        label = tier or "default"
        model = None if tier is None else settings.llm.model_for_tier(tier, "question")
        started = time.perf_counter()
        try:
            response = await llm.chat(
                [{"role": "user", "content": "只回复 pong"}],
                agent="check",
                purpose="check",
                model=model,
                tier=tier,
                temperature=0,
                max_tokens=64,
            )
            print(
                f"[{label:<7}] OK provider={response.provider} model={response.model} "
                f"tier={response.tier or '-'} latency={time.perf_counter()-started:.2f}s "
                f"content={response.content!r}"
            )
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(
                f"[{label:<7}] ERROR {type(exc).__name__}: {str(exc)[:240]}"
            )
    print("=" * 70)
    print(f"LLM check: {'OK' if failures == 0 else f'{failures} tier(s) failed'}")
    return 0 if failures == 0 else 1


def main() -> int:
    """CLI entry point."""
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
