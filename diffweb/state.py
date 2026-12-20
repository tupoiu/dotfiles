"""SQLite-backed review state and per-worktree preferences."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviewed (
    worktree TEXT NOT NULL,
    path     TEXT NOT NULL,
    blob_sha TEXT NOT NULL,
    seen_at  REAL NOT NULL,
    PRIMARY KEY (worktree, path)
);
CREATE TABLE IF NOT EXISTS settings (
    worktree TEXT PRIMARY KEY,
    base_ref TEXT
);
CREATE TABLE IF NOT EXISTS pr_cache (
    worktree   TEXT PRIMARY KEY,
    branch     TEXT NOT NULL,
    payload    TEXT,          -- JSON for the PR, or NULL meaning "looked, found none"
    checked_at REAL NOT NULL  -- unix time, so the age survives a restart
);
CREATE TABLE IF NOT EXISTS cache (
    key        TEXT PRIMARY KEY,
    payload    TEXT NOT NULL, -- JSON
    checked_at REAL NOT NULL  -- unix time
);
CREATE TABLE IF NOT EXISTS pr_views (
    pr         TEXT PRIMARY KEY,  -- prs.PrRef.id
    payload    TEXT NOT NULL,     -- JSON: what gh said about the PR
    checked_at REAL NOT NULL,     -- when gh was last asked
    opened_at  REAL NOT NULL,     -- when the PR page last showed it; 0 before it has
    seen_head  TEXT,              -- the head commit the page last showed
    prev_head  TEXT               -- the head at the end of the look before this one
);
CREATE TABLE IF NOT EXISTS hud_mutes (
    pr_id TEXT PRIMARY KEY,   -- GitHub's node id
    until REAL NOT NULL       -- unix time
);
"""


class State:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        # check_same_thread=False: FastAPI serves sync handlers from a pool.
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # One connection shared by request-pool threads and background PR
        # refreshes. sqlite3 connections are not safe for concurrent use even
        # with check_same_thread=False - interleaved calls raise
        # "bad parameter or other API misuse" - so every access takes the lock,
        # reads included. The queries are tiny, so contention is not a concern.
        self._lock = threading.Lock()
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def base_ref(self, worktree: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT base_ref FROM settings WHERE worktree = ?", (worktree,)
            ).fetchone()
        return row["base_ref"] if row else None

    def all_base_refs(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT worktree, base_ref FROM settings").fetchall()
        return {r["worktree"]: r["base_ref"] for r in rows if r["base_ref"]}

    def set_base_ref(self, worktree: str, base_ref: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings (worktree, base_ref) VALUES (?, ?) "
                "ON CONFLICT(worktree) DO UPDATE SET base_ref = excluded.base_ref",
                (worktree, base_ref),
            )
            self._conn.commit()

    def pr_record(self, worktree: str, branch: str) -> tuple[dict | None, float] | None:
        """The stored PR lookup for this worktree, or None if we have not looked.

        A record for a different branch is no record at all - the worktree has
        been switched since.
        """
        with self._lock:
            row = self._conn.execute(
                "SELECT branch, payload, checked_at FROM pr_cache WHERE worktree = ?", (worktree,)
            ).fetchone()
        if row is None or row["branch"] != branch:
            return None
        return (json.loads(row["payload"]) if row["payload"] else None, row["checked_at"])

    def save_pr(self, worktree: str, branch: str, payload: dict | None, checked_at: float) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO pr_cache (worktree, branch, payload, checked_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(worktree) DO UPDATE SET branch = excluded.branch, "
                "payload = excluded.payload, checked_at = excluded.checked_at",
                (worktree, branch, json.dumps(payload) if payload is not None else None, checked_at),
            )
            self._conn.commit()

    def cached(self, key: str) -> tuple[object, float] | None:
        """A stored JSON payload and when it was fetched, or None."""
        with self._lock:
            row = self._conn.execute(
                "SELECT payload, checked_at FROM cache WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return None
        return json.loads(row["payload"]), row["checked_at"]

    def save_cached(self, key: str, payload: object, checked_at: float) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO cache (key, payload, checked_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET payload = excluded.payload, "
                "checked_at = excluded.checked_at",
                (key, json.dumps(payload), checked_at),
            )
            self._conn.commit()

    def hud_mutes(self, now: float | None = None) -> dict[str, float]:
        """PR node id -> when its HUD mute ends. Expired mutes are deleted."""
        now = time.time() if now is None else now
        with self._lock:
            self._conn.execute("DELETE FROM hud_mutes WHERE until <= ?", (now,))
            self._conn.commit()
            rows = self._conn.execute("SELECT pr_id, until FROM hud_mutes").fetchall()
        return {r["pr_id"]: r["until"] for r in rows}

    def mute_hud_pr(self, pr_id: str, until: float) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO hud_mutes (pr_id, until) VALUES (?, ?) "
                "ON CONFLICT(pr_id) DO UPDATE SET until = excluded.until",
                (pr_id, until),
            )
            self._conn.commit()

    def unmute_hud_pr(self, pr_id: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM hud_mutes WHERE pr_id = ?", (pr_id,))
            self._conn.commit()

    def pr_view(self, pr: str) -> dict | None:
        """What is stored about a PR the PR page has opened, or None."""
        with self._lock:
            row = self._conn.execute("SELECT * FROM pr_views WHERE pr = ?", (pr,)).fetchone()
        return self._pr_view(row) if row else None

    @staticmethod
    def _pr_view(row: sqlite3.Row) -> dict:
        return {**dict(row), "payload": json.loads(row["payload"])}

    def pr_views(self, limit: int) -> list[dict]:
        """The PRs the page has shown, the latest first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM pr_views WHERE opened_at > 0 ORDER BY opened_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._pr_view(r) for r in rows]

    def save_pr_view(self, pr: str, payload: dict, checked_at: float) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO pr_views (pr, payload, checked_at, opened_at) VALUES (?, ?, ?, 0) "
                "ON CONFLICT(pr) DO UPDATE SET payload = excluded.payload, checked_at = excluded.checked_at",
                (pr, json.dumps(payload), checked_at),
            )
            self._conn.commit()

    def set_pr_seen(self, pr: str, seen_head: str, prev_head: str | None, opened_at: float) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE pr_views SET seen_head = ?, prev_head = ?, opened_at = ? WHERE pr = ?",
                (seen_head, prev_head, opened_at, pr),
            )
            self._conn.commit()

    def reviewed(self, worktree: str) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT path, blob_sha FROM reviewed WHERE worktree = ?", (worktree,)
            ).fetchall()
        return {r["path"]: r["blob_sha"] for r in rows}

    def mark_reviewed(self, worktree: str, path: str, blob_sha: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO reviewed (worktree, path, blob_sha, seen_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(worktree, path) DO UPDATE SET blob_sha = excluded.blob_sha, seen_at = excluded.seen_at",
                (worktree, path, blob_sha, time.time()),
            )
            self._conn.commit()

    def unmark_reviewed(self, worktree: str, path: str) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM reviewed WHERE worktree = ? AND path = ?", (worktree, path)
            )
            self._conn.commit()

    def review_status(self, worktree: str, current: dict[str, str]) -> dict[str, str]:
        """Per-file: 'reviewed' (sha matches), 'changed' (moved on), or 'new'."""
        seen = self.reviewed(worktree)
        out = {}
        for path, sha in current.items():
            if path not in seen:
                out[path] = "new"
            elif seen[path] == sha:
                out[path] = "reviewed"
            else:
                out[path] = "changed"
        return out
