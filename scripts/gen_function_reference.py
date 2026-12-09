"""Generate docs/function_reference.md from the current AST + docstrings.

Run from the project root:

    python scripts/gen_function_reference.py
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
OUT = ROOT / "docs" / "function_reference.md"


def first_line(doc: Optional[str]) -> str:
    """Return the first non-empty line of a docstring."""
    if not doc:
        return "(no docstring)"
    for line in doc.strip().splitlines():
        line = line.strip()
        if line:
            return line
    return "(no docstring)"


def signature(node: ast.AST) -> str:
    """Render a function signature without the body."""
    args = ast.unparse(node.args)  # type: ignore[attr-defined]
    returns = ""
    if getattr(node, "returns", None) is not None:
        returns = f" -> {ast.unparse(node.returns)}"
    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    return f"{prefix}{node.name}({args}){returns}"


def walk_functions(
    body: List[ast.stmt],
    prefix: str,
    out: List[str],
    *,
    indent: str = "",
) -> None:
    """Append function entries, including nested tool closures."""
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            qualified = f"{prefix}{node.name}"
            out.append(
                f"{indent}- `{qualified}({ast.unparse(node.args)})"
                f"{' -> ' + ast.unparse(node.returns) if node.returns else ''}`"
                f" — L{node.lineno}: {first_line(ast.get_docstring(node))}"
            )
            walk_functions(node.body, f"{qualified}.", out, indent=indent + "  ")
        elif isinstance(node, ast.ClassDef):
            # Classes are handled by the caller; nested classes are rare.
            continue


def walk_class(node: ast.ClassDef, out: List[str]) -> None:
    """Append one class and its methods/nested functions."""
    out.append(f"### `class {node.name}` — L{node.lineno}")
    out.append("")
    out.append(first_line(ast.get_docstring(node)))
    out.append("")
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append(
                f"- `{node.name}.{item.name}({ast.unparse(item.args)})"
                f"{' -> ' + ast.unparse(item.returns) if item.returns else ''}`"
                f" — L{item.lineno}: {first_line(ast.get_docstring(item))}"
            )
            walk_functions(item.body, f"{node.name}.{item.name}.", out, indent="  ")
        elif isinstance(item, ast.ClassDef):
            walk_class(item, out)
    out.append("")


def main() -> None:
    lines = [
        "# 函数索引（自动生成）",
        "",
        "> 由 `python scripts/gen_function_reference.py` 从 `src/**/*.py` 的 AST + docstring 生成。",
        "> 每条包含限定名、签名、行号与 docstring 首行；嵌套工具闭包也会列出。",
        "",
    ]
    total_funcs = total_classes = 0
    for path in sorted(SRC.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        module_doc = first_line(ast.get_docstring(tree))
        lines.append(f"## `{path.relative_to(ROOT).as_posix()}`")
        lines.append("")
        lines.append(module_doc)
        lines.append("")
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                lines.append(
                    f"- `{node.name}({ast.unparse(node.args)})"
                    f"{' -> ' + ast.unparse(node.returns) if node.returns else ''}`"
                    f" — L{node.lineno}: {first_line(ast.get_docstring(node))}"
                )
                walk_functions(node.body, f"{node.name}.", lines, indent="  ")
                total_funcs += 1
            elif isinstance(node, ast.ClassDef):
                walk_class(node, lines)
                total_classes += 1
        lines.append("")
    lines.append(f"---")
    lines.append("")
    lines.append(f"*模块级函数/类入口：{total_funcs} 个函数、{total_classes} 个类；嵌套函数已展开。*")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT} ({len(lines)} lines)")


if __name__ == "__main__":
    main()
