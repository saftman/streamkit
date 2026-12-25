"""Local session history storage for streamkit.

Stores only data explicitly recorded by callers. No telemetry is collected
automatically and no metrics are invented.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@contextmanager
def _connect(db_path: str | Path) -> Iterator[sqlite3.Connection]:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: str | Path) -> None:
    with _connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                duration_seconds REAL,
                title TEXT,
                notes TEXT,
                avg_bitrate_kbps REAL,
                min_bitrate_kbps REAL,
                max_bitrate_kbps REAL,
                disconnect_count INTEGER,
                disconnected_seconds REAL,
                recovery_seconds REAL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS incidents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                occurred_at TEXT NOT NULL,
                kind TEXT NOT NULL,
                severity TEXT,
                message TEXT,
                data_json TEXT,
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_sessions_started_at ON sessions(started_at);
            CREATE INDEX IF NOT EXISTS idx_incidents_session_id ON incidents(session_id);
            """
        )


@dataclass
class SessionRecord:
    id: int
    started_at: str
    ended_at: Optional[str]
    duration_seconds: Optional[float]
    title: Optional[str]
    notes: Optional[str]
    avg_bitrate_kbps: Optional[float]
    min_bitrate_kbps: Optional[float]
    max_bitrate_kbps: Optional[float]
    disconnect_count: Optional[int]
    disconnected_seconds: Optional[float]
    recovery_seconds: Optional[float]
    created_at: str


def create_session(
    db_path: str | Path,
    *,
    started_at: str,
    ended_at: Optional[str] = None,
    duration_seconds: Optional[float] = None,
    title: Optional[str] = None,
    notes: Optional[str] = None,
    avg_bitrate_kbps: Optional[float] = None,
    min_bitrate_kbps: Optional[float] = None,
    max_bitrate_kbps: Optional[float] = None,
    disconnect_count: Optional[int] = None,
    disconnected_seconds: Optional[float] = None,
    recovery_seconds: Optional[float] = None,
) -> int:
    """Create a session record. Only provided values are stored; others remain NULL."""
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO sessions (
                started_at, ended_at, duration_seconds, title, notes,
                avg_bitrate_kbps, min_bitrate_kbps, max_bitrate_kbps,
                disconnect_count, disconnected_seconds, recovery_seconds, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                started_at,
                ended_at,
                duration_seconds,
                title,
                notes,
                avg_bitrate_kbps,
                min_bitrate_kbps,
                max_bitrate_kbps,
                disconnect_count,
                disconnected_seconds,
                recovery_seconds,
                _utc_now_iso(),
            ),
        )
        return int(cur.lastrowid)


def end_session(
    db_path: str | Path,
    session_id: int,
    *,
    ended_at: str,
    duration_seconds: Optional[float] = None,
) -> None:
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE sessions SET ended_at = ?, duration_seconds = COALESCE(?, duration_seconds) WHERE id = ?",
            (ended_at, duration_seconds, session_id),
        )


def add_incident(
    db_path: str | Path,
    *,
    session_id: int,
    occurred_at: str,
    kind: str,
    severity: Optional[str] = None,
    message: Optional[str] = None,
    data: Optional[Mapping[str, Any]] = None,
) -> int:
    init_db(db_path)
    payload = json.dumps(dict(data), ensure_ascii=False) if data is not None else None
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO incidents (session_id, occurred_at, kind, severity, message, data_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (session_id, occurred_at, kind, severity, message, payload),
        )
        return int(cur.lastrowid)


def list_sessions(db_path: str | Path, *, limit: int = 100) -> List[Dict[str, Any]]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM sessions ORDER BY started_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def list_incidents(db_path: str | Path, session_id: int) -> List[Dict[str, Any]]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM incidents WHERE session_id = ? ORDER BY occurred_at ASC, id ASC",
            (session_id,),
        ).fetchall()
    items: List[Dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        raw = item.get("data_json")
        item["data"] = json.loads(raw) if isinstance(raw, str) and raw else None
        items.append(item)
    return items


def summarize_sessions(sessions: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Compute summary from stored values only. Missing values are ignored."""

    def nums(key: str) -> List[float]:
        out: List[float] = []
        for s in sessions:
            v = s.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out.append(float(v))
        return out

    durations = nums("duration_seconds")
    avg_bitrates = nums("avg_bitrate_kbps")
    disconnects = nums("disconnect_count")
    disconnected = nums("disconnected_seconds")

    def avg(values: List[float]) -> Optional[float]:
        return (sum(values) / len(values)) if values else None

    return {
        "session_count": len(sessions),
        "total_duration_seconds": sum(durations) if durations else None,
        "average_duration_seconds": avg(durations),
        "average_bitrate_kbps": avg(avg_bitrates),
        "total_disconnect_count": int(sum(disconnects)) if disconnects else None,
        "total_disconnected_seconds": sum(disconnected) if disconnected else None,
    }


def prune_sessions(
    db_path: str | Path,
    *,
    max_rows: Optional[int] = None,
    older_than_iso: Optional[str] = None,
) -> int:
    """Delete old sessions by age and/or keep only newest max_rows. Returns deleted count."""
    init_db(db_path)
    deleted = 0
    with _connect(db_path) as conn:
        if older_than_iso:
            cur = conn.execute("DELETE FROM sessions WHERE started_at < ?", (older_than_iso,))
            deleted += cur.rowcount if cur.rowcount != -1 else 0
        if max_rows is not None:
            if max_rows < 0:
                raise ValueError("max_rows must be >= 0")
            rows = conn.execute(
                "SELECT id FROM sessions ORDER BY started_at DESC, id DESC LIMIT -1 OFFSET ?",
                (max_rows,),
            ).fetchall()
            ids = [int(r["id"]) for r in rows]
            if ids:
                qmarks = ",".join("?" for _ in ids)
                cur = conn.execute(f"DELETE FROM sessions WHERE id IN ({qmarks})", ids)
                deleted += cur.rowcount if cur.rowcount != -1 else 0
    return deleted


def export_sessions_json(db_path: str | Path, out_path: str | Path, *, limit: int = 1000) -> Path:
    sessions = list_sessions(db_path, limit=limit)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {"sessions": sessions, "summary": summarize_sessions(sessions)}
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out


def export_sessions_csv(db_path: str | Path, out_path: str | Path, *, limit: int = 1000) -> Path:
    sessions = list_sessions(db_path, limit=limit)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "id",
        "started_at",
        "ended_at",
        "duration_seconds",
        "title",
        "notes",
        "avg_bitrate_kbps",
        "min_bitrate_kbps",
        "max_bitrate_kbps",
        "disconnect_count",
        "disconnected_seconds",
        "recovery_seconds",
        "created_at",
    ]
    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for session in sessions:
            writer.writerow({k: session.get(k) for k in fields})
    return out
