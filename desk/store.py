"""Storage: one SQLite file. Everything about SQLite and JSON rows stays in here."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .domain import (
    AgentState,
    Attachment,
    Block,
    Done,
    Failed,
    Link,
    NeedsInput,
    NeedsKind,
    PaperPrefs,
    PrSnapshot,
    PullRequest,
    StatusContent,
    StatusKey,
    StatusUpdate,
    Todo,
    Waiting,
    Working,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS status_revisions (
    agent TEXT NOT NULL,
    task TEXT NOT NULL,
    revision INTEGER NOT NULL,
    posted_at REAL NOT NULL,
    changed_at REAL NOT NULL,
    state_since REAL NOT NULL,
    content TEXT NOT NULL,       -- the parsed update, as JSON
    raw_markdown TEXT NOT NULL,  -- what the agent sent, kept for looking back
    tab_name TEXT,               -- the herdr tab it was posted from; NULL when not known
    PRIMARY KEY (agent, task, revision)
);
CREATE TABLE IF NOT EXISTS attachments (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    content_type TEXT NOT NULL,
    data BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS paper_prefs (
    paper_id TEXT PRIMARY KEY,
    minimised INTEGER,
    muted_until REAL,
    put_away_at REAL
);
CREATE TABLE IF NOT EXISTS pr_snapshot (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    prs TEXT NOT NULL,
    fetched_at REAL,
    error TEXT
);
"""

_LATEST = """
SELECT r.revision, r.posted_at, r.changed_at, r.state_since, r.content, r.tab_name FROM status_revisions r
JOIN (SELECT agent, task, MAX(revision) AS revision FROM status_revisions GROUP BY agent, task) latest
  ON r.agent = latest.agent AND r.task = latest.task AND r.revision = latest.revision
"""


class Store:
    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        # One connection per operation: the server calls this from several threads.
        db = sqlite3.connect(self._path)
        try:
            with db:
                yield db
        finally:
            db.close()

    # --- status updates -------------------------------------------------------

    def latest_statuses(self) -> list[StatusUpdate]:
        with self._db() as db:
            return [_status(row) for row in db.execute(_LATEST)]

    def latest_status(self, key: StatusKey) -> StatusUpdate | None:
        with self._db() as db:
            row = db.execute(_LATEST + " WHERE r.agent = ? AND r.task = ?", (key.agent, key.task)).fetchone()
        return _status(row) if row else None

    def save_status(self, update: StatusUpdate, raw_markdown: str) -> None:
        with self._db() as db:
            db.execute(
                "INSERT INTO status_revisions"
                " (agent, task, revision, posted_at, changed_at, state_since, content, raw_markdown, tab_name)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    update.key.agent,
                    update.key.task,
                    update.revision,
                    update.posted_at,
                    update.changed_at,
                    update.state_since,
                    json.dumps(_content_to_json(update.content)),
                    raw_markdown,
                    update.tab_name,
                ),
            )

    # --- attachments ----------------------------------------------------------

    def save_attachment(self, attachment: Attachment) -> None:
        with self._db() as db:
            db.execute(
                "INSERT OR REPLACE INTO attachments VALUES (?, ?, ?, ?)",
                (attachment.id, attachment.filename, attachment.content_type, attachment.data),
            )

    def attachment(self, attachment_id: str) -> Attachment | None:
        with self._db() as db:
            row = db.execute(
                "SELECT id, filename, content_type, data FROM attachments WHERE id = ?", (attachment_id,)
            ).fetchone()
        return Attachment(*row) if row else None

    # --- what Peter did to each paper -----------------------------------------

    def all_prefs(self) -> dict[str, PaperPrefs]:
        with self._db() as db:
            rows = db.execute("SELECT paper_id, minimised, muted_until, put_away_at FROM paper_prefs").fetchall()
        return {
            paper_id: PaperPrefs(
                minimised=None if minimised is None else bool(minimised),
                muted_until=muted_until,
                put_away_at=put_away_at,
            )
            for paper_id, minimised, muted_until, put_away_at in rows
        }

    def save_prefs(self, paper_id: str, prefs: PaperPrefs) -> None:
        with self._db() as db:
            db.execute(
                "INSERT OR REPLACE INTO paper_prefs VALUES (?, ?, ?, ?)",
                (paper_id, prefs.minimised, prefs.muted_until, prefs.put_away_at),
            )

    # --- pull requests --------------------------------------------------------

    def pr_snapshot(self) -> PrSnapshot:
        with self._db() as db:
            row = db.execute("SELECT prs, fetched_at, error FROM pr_snapshot WHERE id = 1").fetchone()
        if row is None:
            return PrSnapshot(prs=(), fetched_at=None)
        prs, fetched_at, error = row
        return PrSnapshot(prs=tuple(PullRequest(**pr) for pr in json.loads(prs)), fetched_at=fetched_at, error=error)

    def save_pr_snapshot(self, snapshot: PrSnapshot) -> None:
        with self._db() as db:
            db.execute(
                "INSERT OR REPLACE INTO pr_snapshot VALUES (1, ?, ?, ?)",
                (json.dumps([asdict(pr) for pr in snapshot.prs]), snapshot.fetched_at, snapshot.error),
            )


def _state_to_json(state: AgentState) -> dict[str, Any]:
    match state:
        case Working():
            return {"kind": "working"}
        case NeedsInput(kind=kind, what_html=what_html):
            return {"kind": "needs_input", "needs": kind.value, "what_html": what_html}
        case Waiting(on=on):
            return {"kind": "waiting", "on": on}
        case Done():
            return {"kind": "done"}
        case Failed():
            return {"kind": "failed"}


def _state_from_json(raw: dict[str, Any]) -> AgentState:
    match raw["kind"]:
        case "working":
            return Working()
        case "needs_input":
            return NeedsInput(kind=NeedsKind(raw["needs"]), what_html=raw["what_html"])
        case "waiting":
            return Waiting(on=raw["on"])
        case "done":
            return Done()
        case "failed":
            return Failed()
    raise ValueError(f"unknown stored state {raw['kind']!r}")


def _content_to_json(content: StatusContent) -> dict[str, Any]:
    return {
        "agent": content.key.agent,
        "task": content.key.task,
        "state": _state_to_json(content.state),
        "headline": content.headline,
        "headline_html": content.headline_html,
        "lead_html": content.lead_html,
        "todos": [asdict(todo) for todo in content.todos],
        "blocks": [asdict(block) for block in content.blocks],
        "links": [asdict(link) for link in content.links],
    }


def _status(row: tuple[int, float, float, float, str, str | None]) -> StatusUpdate:
    revision, posted_at, changed_at, state_since, content, tab_name = row
    raw = json.loads(content)
    return StatusUpdate(
        content=StatusContent(
            key=StatusKey(agent=raw["agent"], task=raw["task"]),
            state=_state_from_json(raw["state"]),
            headline=raw["headline"],
            headline_html=raw["headline_html"],
            lead_html=raw["lead_html"],
            todos=tuple(Todo(**todo) for todo in raw["todos"]),
            blocks=tuple(Block(**block) for block in raw["blocks"]),
            links=tuple(Link(**link) for link in raw["links"]),
        ),
        tab_name=tab_name,
        revision=revision,
        posted_at=posted_at,
        changed_at=changed_at,
        state_since=state_since,
    )
