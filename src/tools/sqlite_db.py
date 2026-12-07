"""Read-only business database tool.

Demonstrates the "external business system" integration with a deterministic
safety boundary: the connection is opened read-only and a SQLite authorizer
denies every non-read action.  The LLM can only generate a SELECT; even if it
tries ``DROP TABLE`` the database rejects it before execution.
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Callable, Dict, List

from ..config import Settings
from ..core.tools import tool
from ..utils.logger import get_logger

logger = get_logger("SQLiteTool")

ALLOWED_TABLES = {"incidents", "customers", "orders"}


def _seed(path: Path) -> None:
    """Create and seed the demo SQLite business database."""
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS incidents (
                id INTEGER PRIMARY KEY, device TEXT, severity TEXT,
                cpu REAL, created_at TEXT, alarm TEXT
            );
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY, name TEXT, region TEXT, tier TEXT
            );
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY, customer_id INTEGER, amount REAL, status TEXT
            );
            """
        )
        if conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO incidents (device,severity,cpu,created_at,alarm) VALUES (?,?,?,?,?)",
                [
                    ("PE-1", "critical", 97.5, "2025-01-02 10:00", "CPU超阈值"),
                    ("PE-1", "critical", 95.1, "2025-01-02 11:00", "CPU超阈值"),
                    ("PE-2", "major", 88.0, "2025-01-03 09:30", "链路抖动"),
                    ("PE-3", "critical", 99.2, "2025-01-04 14:20", "CPU超阈值"),
                    ("PE-2", "minor", 61.0, "2025-01-05 08:10", "端口down"),
                ],
            )
            conn.executemany(
                "INSERT INTO customers (name,region,tier) VALUES (?,?,?)",
                [("A银行", "华东", "gold"), ("B制造", "华南", "silver"), ("C运营商", "华北", "gold")],
            )
            conn.executemany(
                "INSERT INTO orders (customer_id,amount,status) VALUES (?,?,?)",
                [(1, 120000, "paid"), (2, 45000, "pending"), (3, 300000, "paid")],
            )
        conn.commit()
    finally:
        conn.close()


def _authorizer(action, arg1, arg2, dbname, source):
    """SQLite authorizer that denies every non-read action."""
    allowed_actions = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
    }
    if action not in allowed_actions:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_READ and arg1 not in ALLOWED_TABLES:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _clean_sql(sql: str) -> str:
    """Reject non-SELECT statements and multiple statements."""
    stripped = re.sub(r"--.*?$|/\*.*?\*/", "", sql, flags=re.S | re.M).strip()
    if not re.match(r"^(select|with)\b", stripped, flags=re.I):
        raise ValueError("only SELECT / WITH queries are allowed")
    if ";" in stripped.rstrip(";"):
        raise ValueError("multiple statements are not allowed")
    return stripped


def _query(db_path: str, sql: str, limit: int) -> Dict[str, Any]:
    """Execute a read-only SQLite query with an authorizer."""
    sql = _clean_sql(sql)
    limit = max(1, min(100, int(limit)))
    uri = f"file:{Path(db_path).as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        conn.set_authorizer(_authorizer)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql).fetchmany(limit)
        columns = list(rows[0].keys()) if rows else [d[0] for d in cursor_description(conn, sql)]
        return {
            "ok": True,
            "sql": sql,
            "columns": columns,
            "rows": [dict(r) for r in rows],
            "row_count": len(rows),
            "read_only": True,
        }
    finally:
        conn.close()


def cursor_description(conn: sqlite3.Connection, sql: str):
    # executes again only when the result set is empty, to obtain column names
    """Cursor description."""
    cur = conn.execute(sql)
    return cur.description or []


def make_sqlite_tools(settings: Settings) -> List[Callable]:
    """Create sqlite tools."""
    db_path = str(Path(settings.harness.output_dir) / "demo.db")
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    _seed(Path(db_path))

    @tool(name="inspect_schema", description="查看演示业务库的表结构与样例行。", category="read")
    async def inspect_schema() -> Dict[str, Any]:
        """Return the demo database schema and sample columns."""
        conn = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
        try:
            tables = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name IN (?,?,?)",
                    tuple(ALLOWED_TABLES),
                )
            ]
            schema = {}
            for table in tables:
                cols = conn.execute(f"PRAGMA table_info({table})").fetchall()
                schema[table] = [{"name": c[1], "type": c[2]} for c in cols]
            return {"ok": True, "tables": schema}
        finally:
            conn.close()

    @tool(
        name="query_sqlite",
        description="对演示业务库执行只读 SELECT 查询（禁止写操作）。",
        category="db",
        dangerous=True,
        rate_limit=(20, 60),
    )
    async def query_sqlite(sql: str, limit: int = 20) -> Dict[str, Any]:
        """Run a read-only SQLite query with the authorizer."""
        try:
            return _query(db_path, sql, limit)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc), "read_only": True}

    return [inspect_schema, query_sqlite]
