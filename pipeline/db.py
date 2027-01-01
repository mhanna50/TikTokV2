"""The SQLite database. Tables for scenes, QA and costs arrive with the steps that use them."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from .files import ROOT

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY,
    data TEXT NOT NULL,            -- facts as recorded, JSON
    score REAL,
    breakdown TEXT,                -- points per part, JSON
    status TEXT NOT NULL DEFAULT 'candidate',  -- candidate, approved
    footage_mode TEXT,             -- generated or real
    approval TEXT,                 -- the Checkpoint A answers, JSON
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    product_id TEXT,               -- empty for a dry run
    dry_run INTEGER NOT NULL,
    layout TEXT NOT NULL,
    text TEXT NOT NULL,
    status TEXT NOT NULL,          -- started, finished
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_runs (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    source TEXT NOT NULL,
    shortlist TEXT NOT NULL        -- product ids, JSON
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(ROOT / "pipeline.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def save_product(conn, product: dict, score: float, breakdown: dict) -> None:
    """Add or refresh a product. An approval you already gave is kept."""
    conn.execute(
        """INSERT INTO products (id, data, score, breakdown, updated_at) VALUES (?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET data=excluded.data, score=excluded.score,
               breakdown=excluded.breakdown, updated_at=excluded.updated_at""",
        (product["id"], json.dumps(product), score, json.dumps(breakdown), now()),
    )


def get_product(conn, product_id: str):
    return conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
