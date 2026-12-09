"""Refine the terse auto-generated docstrings into clearer one-liners.

Run after scripts/add_docstrings.py; idempotent string replacement.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"

REPLACEMENTS = {
    '"""System prompt."""': '"""Build the role-specific system prompt for this agent."""',
    '"""Read."""': '"""Read and return the requested content."""',
    '"""Write."""': '"""Write the provided content and return a status."""',
    '"""Search."""': '"""Search the configured provider and return normalized results."""',
    '"""Chat."""': '"""Send a chat completion request and return a normalized response."""',
    '"""Emit."""': '"""Publish an event to subscribers and the optional trace sink."""',
    '"""Observe."""': '"""Aggregate one event into counters, tokens, cost and latency."""',
    '"""Finish."""': '"""Mark the run as finished."""',
    '"""Snapshot."""': '"""Return a point-in-time metrics/health snapshot."""',
    '"""Health."""': '"""Return a runtime health snapshot."""',
    '"""Run."""': '"""Run the main workflow."""',
    '"""Main."""': '"""CLI entry point."""',
    '"""Close."""': '"""Release resources."""',
    '"""Start."""': '"""Start background tasks."""',
    '"""Stop."""': '"""Stop background tasks and release resources."""',
    '"""Add."""': '"""Add an item."""',
    '"""Get."""': '"""Return an item."""',
    '"""Set."""': '"""Set an item."""',
    '"""Register."""': '"""Register an item."""',
    '"""Reset."""': '"""Reset state."""',
    '"""Clear."""': '"""Clear stored state."""',
    '"""List."""': '"""List items."""',
    '"""Load."""': '"""Load persisted data."""',
    '"""Save."""': '"""Persist data."""',
    '"""Validate."""': '"""Validate inputs and raise on violations."""',
    '"""Format."""': '"""Format a value for display."""',
    '"""Render."""': '"""Render the object for display."""',
    '"""To dict."""': '"""Return a JSON-serializable dictionary."""',
    '"""To json."""': '"""Serialize to a strict JSON string."""',
    '"""To openai."""': '"""Convert to the OpenAI function-call schema."""',
    '"""From dict."""': '"""Build an instance from a mapping."""',
    '"""From json."""': '"""Parse a strict JSON string."""',
    '"""Total tokens."""': '"""Return prompt plus completion tokens."""',
    '"""Wants tool."""': '"""Return whether the response contains tool calls."""',
    '"""Last user."""': '"""Return the last user message content."""',
    '"""Model for."""': '"""Return the model selected for a task."""',
    '"""Compose."""': '"""Compose the final report from findings and sources."""',
    '"""Save report."""': '"""Persist the report to the reports directory."""',
    '"""Read page."""': '"""Fetch a page and return its clean text."""',
    '"""Github search."""': '"""Search GitHub repositories and return normalized results."""',
    '"""Arxiv search."""': '"""Search arXiv papers and return normalized results."""',
    '"""Code exec."""': '"""Execute restricted Python in an isolated subprocess."""',
    '"""Query sqlite."""': '"""Run a read-only SQLite query with the authorizer."""',
    '"""Inspect schema."""': '"""Return the demo database schema and sample columns."""',
    '"""Write file."""': '"""Write a file inside the workspace sandbox."""',
    '"""Read file."""': '"""Read a file from the workspace sandbox."""',
    '"""List workspace."""': '"""List files in the workspace."""',
    '"""Verify citation."""': '"""Check that report citations map to known sources."""',
    '"""Extract claims."""': '"""Extract numeric/claim sentences for verification."""',
    '"""Note finding."""': '"""Record a grounded finding with its source URL."""',
    '"""Http request."""': '"""Call an allowlisted external HTTP API."""',
    '"""Browser open."""': '"""Open a page in a headless browser and return its text."""',
    '"""Browser extract."""': '"""Extract text from a page selector with Playwright."""',
    '"""Internal helper: register tools."""': '"""Register the tools this agent is allowed to use."""',
    '"""Internal helper: utf8."""': '"""Reconfigure stdout/stderr to UTF-8 on Windows."""',
    '"""Retry call."""': '"""Retry a transient network call with linear backoff."""',
    '"""Run search."""': '"""Run one labeled search check with retries and print results."""',
}


def main() -> None:
    changed = 0
    for path in sorted(SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        original = text
        for old, new in REPLACEMENTS.items():
            text = text.replace(old, new)
        if text != original:
            path.write_text(text, encoding="utf-8")
            changed += 1
    print(f"refined docstrings in {changed} files")


if __name__ == "__main__":
    main()
