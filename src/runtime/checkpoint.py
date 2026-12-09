"""Persistent run state: SQLite + human-readable JSON snapshots."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional


class Checkpointer:
    """SQLite + JSON persistence for runs and checkpoints."""
    def __init__(self, path: str):
        """Initialize Checkpointer."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS runs ("
            "run_id TEXT PRIMARY KEY, kind TEXT, status TEXT, created_at REAL, updated_at REAL, "
            "state_json TEXT, result_json TEXT)"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS checkpoints ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, node TEXT, next_node TEXT, "
            "status TEXT, state_json TEXT, created_at REAL)"
        )
        self._db.commit()

    # ------------------------------------------------------------------ runs
    def save_run(
        self,
        run_id: str,
        *,
        kind: str = "",
        status: str = "running",
        state: Optional[Dict[str, Any]] = None,
        result: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Persist run."""
        now = time.time()
        state_json = json.dumps(state or {}, ensure_ascii=False, default=str)
        result_json = json.dumps(result or {}, ensure_ascii=False, default=str)
        row = self._db.execute("SELECT run_id FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row:
            self._db.execute(
                "UPDATE runs SET status=?, updated_at=?, state_json=?, result_json=? WHERE run_id=?",
                (status, now, state_json, result_json, run_id),
            )
        else:
            self._db.execute(
                "INSERT INTO runs VALUES (?,?,?,?,?,?,?)",
                (run_id, kind, status, now, now, state_json, result_json),
            )
        self._db.commit()
        self._snapshot(run_id, {"status": status, "state": state, "result": result})

    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        """Return run."""
        row = self._db.execute(
            "SELECT run_id, kind, status, created_at, updated_at, state_json, result_json "
            "FROM runs WHERE run_id=?",
            (run_id,),
        ).fetchone()
        if not row:
            return None
        return {
            "run_id": row[0],
            "kind": row[1],
            "status": row[2],
            "created_at": row[3],
            "updated_at": row[4],
            "state": json.loads(row[5] or "{}"),
            "result": json.loads(row[6] or "{}"),
        }

    def list_runs(self, limit: int = 20) -> List[Dict[str, Any]]:
        """List runs."""
        rows = self._db.execute(
            "SELECT run_id, kind, status, updated_at FROM runs ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            {"run_id": r[0], "kind": r[1], "status": r[2], "updated_at": r[3]} for r in rows
        ]

    # ------------------------------------------------------------- checkpoints
    def save_checkpoint(
        self,
        run_id: str,
        *,
        node: str,
        next_node: Optional[str],
        status: str,
        state: Dict[str, Any],
    ) -> int:
        """Persist a node checkpoint for crash recovery."""
        now = time.time()
        cur = self._db.execute(
            "INSERT INTO checkpoints (run_id,node,next_node,status,state_json,created_at) "
            "VALUES (?,?,?,?,?,?)",
            (run_id, node, next_node or "", status,
             json.dumps(state, ensure_ascii=False, default=str), now),
        )
        self._db.commit()
        self._snapshot(
            run_id,
            {"node": node, "next_node": next_node, "status": status, "state": state},
            suffix=f".{node}",
        )
        return int(cur.lastrowid)

    def latest(self, run_id: str) -> Optional[Dict[str, Any]]:
        """Latest."""
        row = self._db.execute(
            "SELECT node,next_node,status,state_json,created_at FROM checkpoints "
            "WHERE run_id=? ORDER BY id DESC LIMIT 1",
            (run_id,),
        ).fetchone()
        if not row:
            return None
        return {
            "node": row[0],
            "next_node": row[1] or None,
            "status": row[2],
            "state": json.loads(row[3] or "{}"),
            "created_at": row[4],
        }

    def history(self, run_id: str) -> List[Dict[str, Any]]:
        """History."""
        rows = self._db.execute(
            "SELECT node,next_node,status,created_at FROM checkpoints WHERE run_id=? ORDER BY id",
            (run_id,),
        ).fetchall()
        return [
            {"node": r[0], "next_node": r[1] or None, "status": r[2], "created_at": r[3]}
            for r in rows
        ]

    def _snapshot(self, run_id: str, payload: Dict[str, Any], suffix: str = "") -> None:
        """Internal helper: snapshot."""
        try:
            path = self.path.parent / f"{run_id}{suffix}.json"
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2, default=str)
        except Exception:
            pass
