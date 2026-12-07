"""Programmatic example: run the offline research pipeline.

For the full demo suite use ``python run_demo.py``.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import load_settings
from src.runtime.harness import HarnessRuntime


async def main() -> None:
    settings = load_settings(overrides={"mode": "offline"})
    runtime = HarnessRuntime(settings)
    result, report = await runtime.research_and_evaluate("RAG 技术最新进展", workers=3)
    print(result.report)
    print("\n" + report.format_markdown())
    print(f"\nsources: {result.sources}")
    print(f"metrics: {result.metrics}")


if __name__ == "__main__":
    asyncio.run(main())
