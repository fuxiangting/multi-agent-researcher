"""Python code execution with deterministic validation + process isolation.

This is *not* a security boundary for hostile users; it is a harness guard for
LLM-generated code.  Two layers:

1. AST whitelist: no imports outside a small allowlist, no dunder attribute
   access, no ``eval``/``exec``/``open``/``__import__``/``getattr`` etc.
2. A child Python process (``-I``) with a restricted ``__builtins__``, a wall
   clock timeout, output truncation and a temporary working directory.
"""

from __future__ import annotations

import ast
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..core.tools import tool
from ..utils.logger import get_logger

logger = get_logger("CodeExec")

ALLOWED_MODULES = {
    "math", "statistics", "json", "re", "collections", "itertools",
    "random", "datetime", "decimal", "fractions", "string", "textwrap",
}
FORBIDDEN_NAMES = {
    "eval", "exec", "compile", "open", "input", "breakpoint", "exit", "quit",
    "__import__", "reload", "getattr", "setattr", "delattr", "globals", "locals",
    "vars", "memoryview", "help", "__builtins__", "__loader__", "__spec__", "__package__",
}
MAX_CODE_CHARS = 12000

_RUNNER = r"""
import io, json, os, sys, traceback
sys.path.insert(0, os.getcwd())
import math, statistics, json as _json, re, collections, itertools, random
import datetime, decimal, fractions, string, textwrap

buf = io.StringIO()
def safe_print(*args, **kwargs):
    kwargs.pop("file", None)
    kwargs.pop("flush", None)
    buf.write(" ".join(str(a) for a in args) + kwargs.get("sep", " ") + kwargs.get("end", "\n"))

_real_import = __import__
_allowed_modules = {
    "math", "statistics", "json", "re", "collections", "itertools", "random",
    "datetime", "decimal", "fractions", "string", "textwrap",
}
_local_modules = {os.path.splitext(f)[0] for f in os.listdir(".") if f.endswith(".py")}
_import_allowed = _allowed_modules | _local_modules

def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = name.split(".")[0]
    if level != 0 or root not in _import_allowed:
        raise ImportError("import not allowed: " + name)
    return _real_import(name, globals, locals, fromlist, level)

safe_builtins = {
    "abs": abs, "all": all, "any": any, "bin": bin, "bool": bool, "chr": chr,
    "dict": dict, "divmod": divmod, "enumerate": enumerate, "filter": filter,
    "float": float, "format": format, "frozenset": frozenset, "hash": hash,
    "hex": hex, "int": int, "isinstance": isinstance, "issubclass": issubclass,
    "iter": iter, "len": len, "list": list, "map": map, "max": max, "min": min,
    "next": next, "oct": oct, "ord": ord, "pow": pow, "range": range,
    "repr": repr, "reversed": reversed, "round": round, "set": set,
    "slice": slice, "sorted": sorted, "str": str, "sum": sum, "tuple": tuple,
    "zip": zip, "print": safe_print, "Exception": Exception, "ValueError": ValueError,
    "TypeError": TypeError, "KeyError": KeyError, "IndexError": IndexError,
    "ZeroDivisionError": ZeroDivisionError, "__import__": safe_import,
}
ns = {
    "__builtins__": safe_builtins, "__name__": "__agent__",
    "math": math, "statistics": statistics, "json": _json, "re": re,
    "collections": collections, "itertools": itertools, "random": random,
    "datetime": datetime, "decimal": decimal, "fractions": fractions,
    "string": string, "textwrap": textwrap,
}
code = sys.stdin.read()
error = None
try:
    exec(compile(code, "<agent>", "exec"), ns, ns)
except Exception:
    error = traceback.format_exc(limit=4)
sys.stdout.write(json.dumps({"stdout": buf.getvalue(), "error": error}, ensure_ascii=False))
"""


class CodeValidationError(ValueError):
    """Raised when generated Python fails the AST whitelist."""
    pass


def validate_code(code: str, local_modules: Optional[set] = None) -> None:
    """Validate inputs and raise on violations."""
    local_modules = local_modules or set()
    if len(code) > MAX_CODE_CHARS:
        raise CodeValidationError(f"code too long ({len(code)} > {MAX_CODE_CHARS} chars)")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise CodeValidationError(f"syntax error: {exc}") from exc
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            modules: List[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name.split(".")[0] for alias in node.names]
            else:
                modules = [(node.module or "").split(".")[0]]
            for module in modules:
                if module not in ALLOWED_MODULES and module not in local_modules:
                    raise CodeValidationError(f"import not allowed: {module}")
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            raise CodeValidationError(f"name not allowed: {node.id}")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise CodeValidationError(f"dunder attribute not allowed: {node.attr}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_NAMES:
            raise CodeValidationError(f"call not allowed: {node.func.id}")


def _run_code(code: str, timeout: float, max_chars: int, cwd: str) -> Dict[str, Any]:
    """Internal helper: run code."""
    Path(cwd).mkdir(parents=True, exist_ok=True)
    local_modules = {p.stem for p in Path(cwd).glob("*.py")}
    try:
        validate_code(code, local_modules)
    except CodeValidationError as exc:
        return {"success": False, "stdout": "", "stderr": str(exc), "blocked": True}
    with tempfile.TemporaryDirectory(prefix="agent-code-") as tmp:
        runner = Path(tmp) / "runner.py"
        runner.write_text(_RUNNER, encoding="utf-8")
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONNOUSERSITE"] = "1"
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(runner)],
                input=code,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                cwd=cwd,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return {"success": False, "stdout": "", "stderr": f"timeout after {timeout}s", "blocked": False}
        if proc.returncode != 0:
            return {
                "success": False,
                "stdout": proc.stdout[:max_chars],
                "stderr": proc.stderr[:max_chars],
                "returncode": proc.returncode,
            }
        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError:
            return {"success": False, "stdout": proc.stdout[:max_chars], "stderr": "invalid runner output"}
        if data.get("error"):
            return {"success": False, "stdout": data.get("stdout", "")[:max_chars], "stderr": data["error"][:max_chars]}
        return {"success": True, "stdout": data.get("stdout", "")[:max_chars], "stderr": ""}


def make_code_exec_tool(timeout: float = 6.0, cwd: str = ".") -> Callable:
    """Create code exec tool."""
    @tool(
        name="code_exec",
        description="在隔离子进程中执行受限 Python 代码并返回 stdout（cwd 为 workspace，可 import 已写入的模块）。",
        category="execute",
        dangerous=True,
        rate_limit=(10, 60),
    )
    async def code_exec(code: str) -> Dict[str, Any]:
        """Execute restricted Python in an isolated subprocess."""
        return await asyncio.to_thread(_run_code, code, timeout, 8000, cwd)

    return code_exec
