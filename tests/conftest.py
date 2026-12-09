from __future__ import annotations

import pytest

from src.config import load_settings


@pytest.fixture()
def settings(tmp_path):
    """Settings."""
    s = load_settings(overrides={"mode": "offline"})
    root = tmp_path / "output"
    s.harness.output_dir = str(root)
    s.harness.checkpoint_dir = str(root / "checkpoints")
    s.harness.trace_dir = str(root / "traces")
    s.harness.audit_file = str(root / "audit.jsonl")
    s.ensure_dirs()
    return s
