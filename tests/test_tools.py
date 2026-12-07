from __future__ import annotations

import pytest

from src.core.tools import (
    PermissionDenied,
    RateLimitExceeded,
    RateLimiter,
    ToolRegistry,
    ValidationError,
    build_schema,
    tool,
    validate_arguments,
)
from src.tools.code_exec import CodeValidationError, _run_code, validate_code
from src.tools.file_io import Workspace
from src.tools.sqlite_db import _query, make_sqlite_tools


def test_schema_resolves_future_annotations():
    """Test schema resolves future annotations."""
    @tool(name="demo")
    async def demo(query: str, limit: int = 3, ratio: float = 0.5, flag: bool = False) -> str:
        """Demo."""
        return "ok"

    schema = build_schema(demo)
    assert schema["properties"]["limit"]["type"] == "integer"
    assert schema["properties"]["ratio"]["type"] == "number"
    assert schema["properties"]["flag"]["type"] == "boolean"
    assert schema["required"] == ["query"]


def test_validate_arguments():
    """Test validate arguments."""
    schema = {
        "type": "object",
        "properties": {
            "q": {"type": "string"},
            "n": {"type": "integer"},
            "mode": {"type": "string", "enum": ["a", "b"]},
        },
        "required": ["q"],
        "additionalProperties": False,
    }
    assert validate_arguments(schema, {"q": "x", "n": 1})["n"] == 1
    with pytest.raises(ValidationError):
        validate_arguments(schema, {"n": 1})
    with pytest.raises(ValidationError):
        validate_arguments(schema, {"q": "x", "n": "not-int"})
    with pytest.raises(ValidationError):
        validate_arguments(schema, {"q": "x", "unknown": 1})
    with pytest.raises(ValidationError):
        validate_arguments(schema, {"q": "x", "mode": "c"})


def test_permissions_and_dangerous_tools(tmp_path):
    """Test permissions and dangerous tools."""
    @tool(name="safe")
    async def safe() -> str:
        """Safe."""
        return "ok"

    @tool(name="danger", dangerous=True)
    async def danger() -> str:
        """Danger."""
        return "boom"

    registry = ToolRegistry(
        {"a": ["safe"], "b": ["safe", "danger"]},
        audit_path=str(tmp_path / "audit.jsonl"),
    )
    registry.register_decorated(safe)
    registry.register_decorated(danger)
    assert registry.allowed("a", "safe")
    assert not registry.allowed("a", "danger")
    assert registry.allowed("b", "danger")
    assert not registry.allowed("c", "safe")


def test_searcher_worker_inherits_permissions():
    """Test searcher worker inherits permissions."""
    registry = ToolRegistry({"searcher": ["search"]})

    @tool(name="search")
    async def search(query: str) -> str:
        """Search."""
        return "ok"

    registry.register_decorated(search)
    assert registry.allowed("searcher_3", "search")


async def test_rate_limiter():
    """Test rate limiter."""
    limiter = RateLimiter(1, 60)
    await limiter.acquire("a")
    with pytest.raises(RateLimitExceeded):
        await limiter.acquire("a")


def test_code_exec_blocks_unsafe_imports():
    """Test code exec blocks unsafe imports."""
    with pytest.raises(CodeValidationError):
        validate_code("import os\nos.system('echo hi')")
    with pytest.raises(CodeValidationError):
        validate_code("eval('1+1')")
    validate_code("print(1+1)")


def test_code_exec_runs_in_subprocess(tmp_path):
    """Test code exec runs in subprocess."""
    result = _run_code("print(1 + 1)", timeout=5, max_chars=200, cwd=str(tmp_path))
    assert result["success"] is True
    assert "2" in result["stdout"]


def test_sqlite_is_read_only(tmp_path, settings):
    """Test sqlite is read only."""
    make_sqlite_tools(settings)
    db = str(tmp_path / "output" / "demo.db")
    ok = _query(db, "SELECT device, cpu FROM incidents WHERE cpu > 90", 10)
    assert ok["ok"] and ok["row_count"] >= 1
    with pytest.raises(ValueError):
        _query(db, "DROP TABLE incidents", 10)
    with pytest.raises(ValueError):
        _query(db, "DELETE FROM incidents", 10)


def test_workspace_rejects_traversal_and_unsafe_python(tmp_path):
    """Test workspace rejects traversal and unsafe python."""
    workspace = Workspace(str(tmp_path / "ws"))
    with pytest.raises(PermissionError):
        workspace.write("../escape.txt", "x")
    with pytest.raises(CodeValidationError):
        workspace.write("bad.py", "import os\n")
    assert workspace.write("ok.py", "print('ok')\n").endswith("ok.py")
