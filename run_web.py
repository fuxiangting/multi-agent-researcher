"""Start the interactive web dashboard.

    python run_web.py
    # open http://127.0.0.1:8000

Default mode is offline (deterministic mock LLM + fixtures), so no API key is
needed.  The UI can switch to real providers configured in config.yaml / .env.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def main() -> None:
    """Parse host/port and start uvicorn."""
    parser = argparse.ArgumentParser(description="Multi-Agent Research Harness web dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    import uvicorn

    print("=" * 64)
    print(" Multi-Agent Research Harness - Web Dashboard")
    print(f" http://{args.host}:{args.port}")
    print(" Offline demo is the default; switch mode in the UI.")
    print("=" * 64)
    uvicorn.run("web.server:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
