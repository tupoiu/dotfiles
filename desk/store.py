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
    Action,
    ActionLog,
    AgentState,
    Attachment,
    Block,
    Done,
    Failed,
    Link,
    NeedsInput,
    NeedsKind,
    Note,
    PaperPrefs,
    PrefsChange,
    PrSnapshot,
    PullRequest,
    StatusContent,
    StatusKey,
    StatusUpdate,
    Todo,
    Waiting,
    Working,
)

# The database's schema, as the scripts that built it up, oldest first. A database
# has had the first `PRAGMA user_version` of them. To change the schema, add a
# script to the end; a script that a database may have had is never edited.
_MIGRATIONS: tuple[str, ...] = (
    # 1: the tables desk had before it kept a version. `IF NOT EXISTS`, because
    # a database from then has them already and is still at version 0.
    """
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
""",
    # 2: notes. A save adds a row and never changes one.
    """
CREATE TABLE note_revisions (
    note_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    written_at REAL NOT NULL,
    text TEXT NOT NULL,          -- markdown, as Peter typed it
    PRIMARY KEY (note_id, revision)
);
""",
    # 3: when Peter last looked at the desk, and when desk first fetched each pull request,
    # so a paper that's new or changed since his look can be marked.
    """
CREATE TABLE last_look (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    looked_at REAL NOT NULL
);
ALTER TABLE pr_snapshot ADD COLUMN first_fetched_at TEXT NOT NULL DEFAULT '{}';  -- JSON: paper id -> time
""",
    # 4: the action log, for undo and redo. One row for each of Peter's actions.
    """
CREATE TABLE action_log (
    position INTEGER PRIMARY KEY,  -- the order Peter did them in, from 1
    undone INTEGER NOT NULL,       -- 1: he undid it, so it can be redone. Those are the last rows.
    kind TEXT NOT NULL,
    paper_id TEXT NOT NULL,
    paper_title TEXT NOT NULL,     -- as it was when the action was done
    done_at REAL NOT NULL,
    changes TEXT NOT NULL          -- JSON: each field of paper_prefs it touched, before and after
);
""",
)

_SELECT_STATUSES = """
SELECT r.revision, r.posted_at, r.changed_at, r.state_since, r.content, r.tab_name FROM status_revisions r
"""
_LATEST = (
    _SELECT_STATUSES
    + """
JOIN (SELECT agent, task, MAX(revision) AS revision FROM status_revisions GROUP BY agent, task) latest
  ON r.agent = latest.agent AND r.task = latest.task AND r.revision = latest.revision
"""
)

_SELECT_NOTES = """
SELECT r.note_id, r.revision, r.text, r.written_at, first.written_at AS created_at FROM note_revisions r
JOIN note_revisions first ON first.note_id = r.note_id AND first.revision = 1
"""
_LATEST_NOTES = (
    _SELECT_NOTES
    + """
JOIN (SELECT note_id, MAX(revision) AS revision FROM note_revisions GROUP BY note_id) latest
  ON r.note_id = latest.note_id AND r.revision = latest.revision
"""
)


class Store:
    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        _migrate(path)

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

    def status_revisions(self, key: StatusKey) -> list[StatusUpdate]:
        """Every revision of a status update, oldest first."""
        with self._db() as db:
            rows = db.execute(_SELECT_STATUSES + " WHERE r.agent = ? AND r.task = ? ORDER BY r.revision", (key.agent, key.task))
            return [_status(row) for row in rows]

    def status_revision(self, key: StatusKey, revision: int) -> StatusUpdate | None:
        with self._db() as db:
            row = db.execute(
                _SELECT_STATUSES + " WHERE r.agent = ? AND r.task = ? AND r.revision = ?", (key.agent, key.task, revision)
            ).fetchone()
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

    # --- notes ----------------------------------------------------------------

    def latest_notes(self) -> list[Note]:
        with self._db() as db:
            return [_note(row) for row in db.execute(_LATEST_NOTES)]

    def latest_note(self, note_id: str) -> Note | None:
        with self._db() as db:
            row = db.execute(_LATEST_NOTES + " WHERE r.note_id = ?", (note_id,)).fetchone()
        return _note(row) if row else None

    def note_revisions(self, note_id: str) -> list[Note]:
        """Every revision of a note, oldest first."""
        with self._db() as db:
            return [_note(row) for row in db.execute(_SELECT_NOTES + " WHERE r.note_id = ? ORDER BY r.revision", (note_id,))]

    def note_revision(self, note_id: str, revision: int) -> Note | None:
        with self._db() as db:
            row = db.execute(_SELECT_NOTES + " WHERE r.note_id = ? AND r.revision = ?", (note_id, revision)).fetchone()
        return _note(row) if row else None

    def save_note(self, note: Note) -> None:
        """Add the note's revision. The ones before it stay as they are."""
        with self._db() as db:
            db.execute(
                "INSERT INTO note_revisions (note_id, revision, written_at, text) VALUES (?, ?, ?, ?)",
                (note.id, note.revision, note.written_at, note.text),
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
            _save_prefs(db, paper_id, prefs)

    # --- the action log -------------------------------------------------------

    def action_log(self) -> ActionLog:
        with self._db() as db:
            rows = db.execute(
                "SELECT undone, kind, paper_id, paper_title, done_at, changes FROM action_log ORDER BY position"
            ).fetchall()
        done: list[Action] = []
        undone: list[Action] = []
        for is_undone, kind, paper_id, paper_title, done_at, changes in rows:
            action = Action(
                kind=kind,
                paper_id=paper_id,
                paper_title=paper_title,
                done_at=done_at,
                changes=tuple(PrefsChange(**change) for change in json.loads(changes)),
            )
            (undone if is_undone else done).append(action)
        return ActionLog(done=tuple(done), undone=tuple(undone))

    def save_prefs_and_action_log(self, paper_id: str, prefs: PaperPrefs, log: ActionLog) -> None:
        """Save what an action, an undo or a redo did: the paper's prefs and the whole log as it is afterwards.

        Both are saved or neither is, so the log never disagrees with what it says was done.
        """
        with self._db() as db:
            _save_prefs(db, paper_id, prefs)
            db.execute("DELETE FROM action_log")
            db.executemany(
                "INSERT INTO action_log (position, undone, kind, paper_id, paper_title, done_at, changes)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        position,
                        position > len(log.done),  # the undone actions are the last rows
                        action.kind,
                        action.paper_id,
                        action.paper_title,
                        action.done_at,
                        json.dumps([asdict(change) for change in action.changes]),
                    )
                    for position, action in enumerate((*log.done, *log.undone), start=1)
                ],
            )

    # --- pull requests --------------------------------------------------------

    def pr_snapshot(self) -> PrSnapshot:
        with self._db() as db:
            row = db.execute("SELECT prs, fetched_at, error, first_fetched_at FROM pr_snapshot WHERE id = 1").fetchone()
        if row is None:
            return PrSnapshot(prs=(), fetched_at=None)
        prs, fetched_at, error, first_fetched_at = row
        return PrSnapshot(
            prs=tuple(PullRequest(**pr) for pr in json.loads(prs)),
            fetched_at=fetched_at,
            error=error,
            first_fetched_at_by_paper_id=json.loads(first_fetched_at),
        )

    def save_pr_snapshot(self, snapshot: PrSnapshot) -> None:
        with self._db() as db:
            db.execute(
                "INSERT OR REPLACE INTO pr_snapshot (id, prs, fetched_at, error, first_fetched_at) VALUES (1, ?, ?, ?, ?)",
                (
                    json.dumps([asdict(pr) for pr in snapshot.prs]),
                    snapshot.fetched_at,
                    snapshot.error,
                    json.dumps(snapshot.first_fetched_at_by_paper_id),
                ),
            )

    # --- Peter's last look ----------------------------------------------------

    def last_looked_at(self) -> float | None:
        """When Peter last looked at the desk. None: he never has."""
        with self._db() as db:
            row = db.execute("SELECT looked_at FROM last_look WHERE id = 1").fetchone()
        return row[0] if row else None

    def save_last_looked_at(self, looked_at: float) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO last_look VALUES (1, ?)", (looked_at,))


def _migrate(path: Path) -> None:
    """Run the migration scripts the database hasn't had, each in a transaction of its own."""
    # Autocommit, so the BEGIN and COMMIT in each script are the only ones.
    db = sqlite3.connect(path, isolation_level=None)
    try:
        (version,) = db.execute("PRAGMA user_version").fetchone()
        for new_version in range(version + 1, len(_MIGRATIONS) + 1):
            # If a statement fails, the script stops before its COMMIT, and closing
            # the connection rolls back: the schema and the version are as they were.
            db.executescript(
                f"BEGIN;\n{_MIGRATIONS[new_version - 1]}\nPRAGMA user_version = {new_version};\nCOMMIT;"
            )
    finally:
        db.close()


def _save_prefs(db: sqlite3.Connection, paper_id: str, prefs: PaperPrefs) -> None:
    db.execute(
        "INSERT OR REPLACE INTO paper_prefs VALUES (?, ?, ?, ?)",
        (paper_id, prefs.minimised, prefs.muted_until, prefs.put_away_at),
    )


def _note(row: tuple[str, int, str, float, float]) -> Note:
    note_id, revision, text, written_at, created_at = row
    return Note(id=note_id, revision=revision, text=text, written_at=written_at, created_at=created_at)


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
