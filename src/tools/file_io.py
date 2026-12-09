"""Workspace file tools with path traversal protection."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List

from ..config import Settings
from ..core.tools import tool
from ..utils.logger import get_logger

logger = get_logger("FileIO")

ALLOWED_SUFFIXES = {".md", ".txt", ".json", ".py", ".csv", ".log", ".yaml", ".yml", ".html"}


class Workspace:
    """Sandboxed workspace path resolver."""
    def __init__(self, base: str):
        """Initialize Workspace."""
        self.base = Path(base).resolve()
        self.base.mkdir(parents=True, exist_ok=True)

    def resolve(self, relative: str) -> Path:
        """Resolve a relative path and reject workspace escapes."""
        path = (self.base / relative).resolve()
        if self.base not in path.parents and path != self.base:
            raise PermissionError(f"path escapes workspace: {relative}")
        return path

    def read(self, relative: str, max_chars: int = 20000) -> str:
        """Read and return the requested content."""
        path = self.resolve(relative)
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(relative)
        return path.read_text(encoding="utf-8", errors="replace")[:max_chars]

    def write(self, relative: str, content: str) -> str:
        """Write a file after extension, size and Python safety checks."""
        path = self.resolve(relative)
        if path.suffix.lower() not in ALLOWED_SUFFIXES:
            raise ValueError(f"extension not allowed: {path.suffix}")
        if len(content) > 2_000_000:
            raise ValueError("file too large")
        if path.suffix.lower() == ".py":
            # Written Python is later imported by code_exec; validate it now so
            # the sandbox cannot be bypassed by a poisoned module.
            from .code_exec import validate_code

            local_modules = {p.stem for p in path.parent.glob("*.py")}
            validate_code(content, local_modules)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return str(path)


def make_file_tools(settings: Settings) -> List[Callable]:
    """Create file tools."""
    workspace = Workspace(str(Path(settings.harness.output_dir) / "workspace"))

    @tool(name="write_file", description="在 workspace 内写入文本文件。", category="write", dangerous=True)
    async def write_file(path: str, content: str) -> Dict[str, Any]:
        """Write a file inside the workspace sandbox."""
        try:
            written = workspace.write(path, content)
            return {"ok": True, "path": written, "chars": len(content)}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}

    @tool(name="read_file", description="读取 workspace 内的文本文件。", category="read")
    async def read_file(path: str, max_chars: int = 20000) -> Dict[str, Any]:
        """Read a file from the workspace sandbox."""
        try:
            return {"ok": True, "path": path, "content": workspace.read(path, max_chars)}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}

    @tool(name="list_workspace", description="列出 workspace 中的文件。", category="read")
    async def list_workspace() -> Dict[str, Any]:
        """List files in the workspace."""
        return {"files": sorted(str(p.relative_to(workspace.base)) for p in workspace.base.rglob("*") if p.is_file())}

    return [write_file, read_file, list_workspace]
