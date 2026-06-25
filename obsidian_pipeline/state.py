from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

STATE_DB_PATH = Path.home() / ".local" / "state" / "obsidian-pipeline" / "state.db"

_CREATE_PROCESSED = """
CREATE TABLE IF NOT EXISTS processed (
    inbox_filename TEXT PRIMARY KEY,
    content_hash TEXT,
    processed_at TIMESTAMP,
    output_path TEXT,
    status TEXT
)
"""

_CREATE_OPENAI_SPEND = """
CREATE TABLE IF NOT EXISTS openai_spend (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT,
    timestamp TIMESTAMP,
    tokens_input INTEGER,
    tokens_output INTEGER,
    cost_usd REAL
)
"""


def _connect() -> sqlite3.Connection:
    STATE_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(STATE_DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute(_CREATE_PROCESSED)
    conn.execute(_CREATE_OPENAI_SPEND)
    conn.commit()
    return conn


def is_processed(filename: str) -> bool:
    with _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM processed WHERE inbox_filename = ?", (filename,)
        ).fetchone()
        return row is not None


def get_content_hash(filename: str) -> Optional[str]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT content_hash FROM processed WHERE inbox_filename = ?", (filename,)
        ).fetchone()
        return row["content_hash"] if row else None


def mark_processed(
    filename: str,
    content_hash: str,
    output_path: str,
    status: str,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO processed (inbox_filename, content_hash, processed_at, output_path, status)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(inbox_filename) DO UPDATE SET
                content_hash=excluded.content_hash,
                processed_at=excluded.processed_at,
                output_path=excluded.output_path,
                status=excluded.status
            """,
            (filename, content_hash, now, output_path, status),
        )
        conn.commit()


def record_openai_call(tokens_in: int, tokens_out: int, cost_usd: float) -> None:
    now = datetime.now(timezone.utc)
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO openai_spend (date, timestamp, tokens_input, tokens_output, cost_usd)
            VALUES (?, ?, ?, ?, ?)
            """,
            (now.strftime("%Y-%m-%d"), now.isoformat(), tokens_in, tokens_out, cost_usd),
        )
        conn.commit()


def get_todays_spend() -> dict:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT
                COALESCE(SUM(cost_usd), 0.0) AS spend_usd,
                COUNT(*) AS calls,
                COALESCE(SUM(tokens_input), 0) AS tokens_in,
                COALESCE(SUM(tokens_output), 0) AS tokens_out
            FROM openai_spend
            WHERE date = ?
            """,
            (today,),
        ).fetchone()
        return {
            "spend_usd": row["spend_usd"],
            "calls": row["calls"],
            "tokens_in": row["tokens_in"],
            "tokens_out": row["tokens_out"],
        }
