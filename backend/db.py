"""SQLite schema and reads. Amounts are whole rupiah; dates are YYYY-MM-DD."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "tagih.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT,
    credit_limit INTEGER NOT NULL,
    payment_term_days INTEGER NOT NULL,
    phone TEXT
);
CREATE TABLE IF NOT EXISTS invoices (
    invoice_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers,
    invoice_date TEXT NOT NULL,
    due_date TEXT NOT NULL,
    amount INTEGER NOT NULL,
    disputed INTEGER NOT NULL DEFAULT 0,
    dispute_reason TEXT
);
CREATE TABLE IF NOT EXISTS payments (
    payment_id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices,
    payment_date TEXT NOT NULL,
    amount INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    note_id INTEGER PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers,
    created_on TEXT NOT NULL,
    text TEXT NOT NULL,
    promise_date TEXT
);
CREATE TABLE IF NOT EXISTS audit (
    at TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


@contextmanager
def session():
    """A connection that commits on success and always closes."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    DB_PATH.parent.mkdir(exist_ok=True)
    with session() as conn:
        conn.executescript(SCHEMA)


def rows(conn: sqlite3.Connection, sql: str, *args) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, args)]


def log(conn: sqlite3.Connection, action: str, detail: str) -> None:
    conn.execute("INSERT INTO audit VALUES (?, ?, ?)", (datetime.now().isoformat(timespec="seconds"), action, detail))
