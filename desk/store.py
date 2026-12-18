"""Storage: one SQLite file. Everything about SQLite and JSON rows stays in here."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .domain import (
    Action,
    ActionLog,
    AgentNotWaiting,
    AgentState,
    AnotherSession,
    Attachment,
    Block,
    Checkbox,
    Choice,
    ChoiceAttempt,
    KickAttempt,
    ChoiceOutcome,
    Delivered,
    DeliveryFailed,
    DeliveryOutcome,
    Done,
    Failed,
    HistoryEvent,
    Link,
    LocalWorktree,
    Mark,
    NeedsInput,
    NeedsKind,
    NotConfirmed,
    NotEntered,
    Note,
    PaneClosed,
    PaperPrefs,
    PrActivity,
    PrefsChange,
    PrSnapshot,
    PullRequest,
    RequestedReviewer,
    Review,
    StatusContent,
    StatusKey,
    StatusUpdate,
    Superseded,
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
    # 5: desk choices. The pane a status update was posted from, where a choice is delivered, and
    # what became of the choice Peter pressed last on each revision. That's a table of its own:
    # a row of status_revisions is never changed.
    """
ALTER TABLE status_revisions ADD COLUMN pane_id TEXT;  -- the herdr pane it was posted from; NULL when not from one
CREATE TABLE choice_attempts (
    agent TEXT NOT NULL,
    task TEXT NOT NULL,
    revision INTEGER NOT NULL,
    label TEXT NOT NULL,           -- the choice Peter pressed
    attempted_at REAL NOT NULL,
    outcome TEXT NOT NULL,         -- JSON: that it was delivered, or why it wasn't
    PRIMARY KEY (agent, task, revision)
);
""",
    # 6: the agent session a status update was posted by, so that a choice is only typed while that
    # session is still the one in the pane.
    """
ALTER TABLE status_revisions ADD COLUMN agent_session_id TEXT;  -- herdr's id for it; NULL when not known
""",
    # 7: what a row of diffweb's HUD says about a pull request. Each stored pull request gets the
    # new keys, as not known, until the next fetch fills them in. In `json_patch` the stored pull
    # request is the patch, so every key it has is kept as it is.
    """
UPDATE pr_snapshot SET prs = (
    SELECT json_group_array(json(pull_request))
    FROM (
        SELECT json_patch(
            '{"ready_at": null, "last_activity": null, "needs_reply": false, "worktree": null}', stored.value
        ) AS pull_request
        FROM json_each(pr_snapshot.prs) AS stored
        ORDER BY stored.key
    )
);
""",
    # 8: the priority Peter chose for a status update's paper.
    """
ALTER TABLE paper_prefs ADD COLUMN priority TEXT;  -- 'urgent', 'normal' or 'low'; NULL: he hasn't chosen one
""",
    # 9: the history: everything Peter does on the desk, kept for good. A row is added and never
    # changed. It starts with what the other tables still say he did before it was kept: the
    # actions in the action log, the last choice he pressed on each revision and each save of a
    # note. (An action that had left the action log by then, and every look, undo and redo from
    # before, is nowhere to be found.) A note's title is read here as its first line that isn't
    # blank, without its leading "#"s.
    """
CREATE TABLE history (
    id INTEGER PRIMARY KEY,        -- the order they were kept in
    at REAL NOT NULL,
    kind TEXT NOT NULL,            -- an action's kind, or 'undo', 'redo', 'choose', 'write_note', 'rewrite_note', 'look'
    paper_id TEXT,                 -- NULL: a look, which isn't about one paper
    paper_title TEXT,              -- as it was then
    detail TEXT NOT NULL           -- JSON: what else is known of it, by kind
);
INSERT INTO history (at, kind, paper_id, paper_title, detail)
SELECT at, kind, paper_id, paper_title, detail FROM (
    SELECT done_at AS at, kind, paper_id, paper_title,
           CASE kind
               WHEN 'mute' THEN json_object(
                   'seconds',
                   (SELECT CAST(round(json_extract(change.value, '$.after') - done_at) AS INTEGER)
                    FROM json_each(changes) AS change
                    WHERE json_extract(change.value, '$.field') = 'muted_until')
               )
               ELSE '{}'
           END AS detail
    FROM action_log
    UNION ALL
    SELECT attempt.attempted_at, 'choose', 'status:' || attempt.agent || '/' || attempt.task,
           json_extract(r.content, '$.headline'),
           json_object(
               'label', attempt.label,
               'revision', attempt.revision,
               'delivered',
               json(CASE json_extract(attempt.outcome, '$.kind') WHEN 'delivered' THEN 'true' ELSE 'false' END)
           )
    FROM choice_attempts attempt
    JOIN status_revisions r
      ON r.agent = attempt.agent AND r.task = attempt.task AND r.revision = attempt.revision
    UNION ALL
    SELECT written_at, CASE revision WHEN 1 THEN 'write_note' ELSE 'rewrite_note' END, 'note:' || note_id,
           trim(ltrim(substr(from_title, 1, instr(from_title || char(10), char(10)) - 1), '#')),
           json_object('revision', revision)
    FROM (
        SELECT *, ltrim(replace(text, char(13), ''), char(10) || ' ') AS from_title FROM note_revisions
    )
)
ORDER BY at;
""",
    # 10: the text Peter marks on a status update. Removing a mark deletes its row; the history
    # keeps what he did with it. (History rows can now also be 'explain', 'explain_again',
    # 'pay_grade', 'comment_mark' and 'remove_mark'. This comment is outside the script, which a
    # database may have had, so it can be corrected.)
    """
CREATE TABLE marks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,
    task TEXT NOT NULL,
    revision INTEGER NOT NULL,     -- the revision of the status update it's on
    kind TEXT NOT NULL,            -- 'explain' or 'pay_grade'
    block_index INTEGER,           -- which of the revision's blocks it's in; NULL: its lead
    start INTEGER NOT NULL,        -- where it starts and ends in that part's text, in characters
    end INTEGER NOT NULL,
    quote TEXT NOT NULL,           -- the text it marks
    comment TEXT NOT NULL DEFAULT '',
    outcome TEXT,                  -- JSON: what became of asking the agent to explain it; NULL: not sent
    made_at REAL NOT NULL
);
CREATE INDEX marks_by_revision ON marks (agent, task, revision);
""",
    # 11: the checkboxes that were ticked when Peter pressed a choice.
    """
ALTER TABLE choice_attempts ADD COLUMN ticked_labels TEXT NOT NULL DEFAULT '[]';  -- JSON: the labels
""",
    # 12: the pull requests an agent is autonomerging. A row is there from when the agent says it
    # started until it says it stopped.
    """
CREATE TABLE autonomerging (
    paper_id TEXT PRIMARY KEY,     -- the pull request's: 'pr:owner/repo#123'
    started_at REAL NOT NULL
);
""",
    # 13: what became of Peter's latest kick of each revision of a status update.
    """
CREATE TABLE kick_attempts (
    agent TEXT NOT NULL,
    task TEXT NOT NULL,
    revision INTEGER NOT NULL,
    attempted_at REAL NOT NULL,
    outcome TEXT NOT NULL,         -- JSON: that it was delivered, or why it wasn't
    PRIMARY KEY (agent, task, revision)
);
""",
)

_SELECT_MARKS = """
SELECT m.id, m.agent, m.task, m.revision, m.kind, m.block_index, m.start, m.end, m.quote, m.made_at, m.comment,
       m.outcome
FROM marks m
"""
# The marks with each revision they're shown on (`shown`): every revision of their status update
# that says the same as the one they were made on.
_SELECT_MARKS_AS_SHOWN = (
    _SELECT_MARKS
    + """
JOIN status_revisions made ON made.agent = m.agent AND made.task = m.task AND made.revision = m.revision
JOIN status_revisions shown ON shown.agent = m.agent AND shown.task = m.task AND shown.content = made.content
"""
)

_SELECT_STATUSES = """
SELECT r.revision, r.posted_at, r.changed_at, r.state_since, r.content, r.tab_name, r.pane_id, r.agent_session_id,
       attempt.label, attempt.attempted_at, attempt.outcome, attempt.ticked_labels,
       kick.attempted_at, kick.outcome
FROM status_revisions r
LEFT JOIN choice_attempts attempt
  ON attempt.agent = r.agent AND attempt.task = r.task AND attempt.revision = r.revision
LEFT JOIN kick_attempts kick
  ON kick.agent = r.agent AND kick.task = r.task AND kick.revision = r.revision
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
                " (agent, task, revision, posted_at, changed_at, state_since, content, raw_markdown, tab_name, pane_id,"
                " agent_session_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                    update.pane_id,
                    update.agent_session_id,
                ),
            )

    def save_kick_attempt(self, key: StatusKey, revision: int, attempt: KickAttempt) -> None:
        """Keep Peter's latest kick of one revision of a status update, in place of the one before."""
        with self._db() as db:
            db.execute(
                "INSERT OR REPLACE INTO kick_attempts (agent, task, revision, attempted_at, outcome) VALUES (?, ?, ?, ?, ?)",
                (key.agent, key.task, revision, attempt.attempted_at, json.dumps(_outcome_to_json(attempt.outcome))),
            )

    def save_choice_attempt(self, key: StatusKey, revision: int, attempt: ChoiceAttempt) -> None:
        """Keep Peter's latest press of a choice on one revision of a status update, in place of the one before."""
        with self._db() as db:
            db.execute(
                "INSERT OR REPLACE INTO choice_attempts"
                " (agent, task, revision, label, attempted_at, outcome, ticked_labels)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    key.agent,
                    key.task,
                    revision,
                    attempt.label,
                    attempt.attempted_at,
                    json.dumps(_outcome_to_json(attempt.outcome)),
                    json.dumps(attempt.ticked_labels),
                ),
            )

    # --- marks ----------------------------------------------------------------

    def add_mark(self, mark: Mark) -> int:
        """Keep a new mark. Its `id` is ignored: the answer is the id it's given."""
        with self._db() as db:
            cursor = db.execute(
                "INSERT INTO marks (agent, task, revision, kind, block_index, start, end, quote, comment, outcome,"
                " made_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    mark.key.agent,
                    mark.key.task,
                    mark.revision,
                    mark.kind,
                    mark.block_index,
                    mark.start,
                    mark.end,
                    mark.quote,
                    mark.comment,
                    None if mark.outcome is None else json.dumps(_outcome_to_json(mark.outcome)),
                    mark.made_at,
                ),
            )
            assert cursor.lastrowid is not None
            return cursor.lastrowid

    def mark(self, mark_id: int) -> Mark | None:
        with self._db() as db:
            row = db.execute(_SELECT_MARKS + " WHERE m.id = ?", (mark_id,)).fetchone()
        return _mark_from_row(row) if row else None

    def marks_shown_on(self, key: StatusKey, revision: int) -> list[Mark]:
        """The marks shown on one revision of a status update (see `Mark`), in the order they were made."""
        with self._db() as db:
            rows = db.execute(
                _SELECT_MARKS_AS_SHOWN + " WHERE shown.agent = ? AND shown.task = ? AND shown.revision = ? ORDER BY m.id",
                (key.agent, key.task, revision),
            )
            return [_mark_from_row(row) for row in rows]

    def latest_marks(self) -> list[Mark]:
        """The marks shown on the latest revision of each status update, in the order they were made."""
        with self._db() as db:
            rows = db.execute(
                _SELECT_MARKS_AS_SHOWN
                + " JOIN (SELECT agent, task, MAX(revision) AS revision FROM status_revisions GROUP BY agent, task)"
                " latest ON shown.agent = latest.agent AND shown.task = latest.task AND shown.revision = latest.revision"
                " ORDER BY m.id"
            )
            return [_mark_from_row(row) for row in rows]

    def save_mark_outcome(self, mark_id: int, outcome: DeliveryOutcome) -> None:
        with self._db() as db:
            db.execute("UPDATE marks SET outcome = ? WHERE id = ?", (json.dumps(_outcome_to_json(outcome)), mark_id))

    def save_mark_comment(self, mark_id: int, comment: str) -> None:
        with self._db() as db:
            db.execute("UPDATE marks SET comment = ? WHERE id = ?", (comment, mark_id))

    def remove_mark(self, mark_id: int) -> None:
        with self._db() as db:
            db.execute("DELETE FROM marks WHERE id = ?", (mark_id,))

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
            rows = db.execute(
                "SELECT paper_id, minimised, muted_until, put_away_at, priority FROM paper_prefs"
            ).fetchall()
        return {
            paper_id: PaperPrefs(
                minimised=None if minimised is None else bool(minimised),
                muted_until=muted_until,
                put_away_at=put_away_at,
                priority=priority,
            )
            for paper_id, minimised, muted_until, put_away_at, priority in rows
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

    # --- the history ----------------------------------------------------------

    def add_history_event(self, event: HistoryEvent) -> None:
        with self._db() as db:
            db.execute(
                "INSERT INTO history (at, kind, paper_id, paper_title, detail) VALUES (?, ?, ?, ?, ?)",
                (event.at, event.kind, event.paper_id, event.paper_title, json.dumps(event.detail)),
            )

    def history(self) -> list[HistoryEvent]:
        """Everything Peter did on the desk, oldest first."""
        with self._db() as db:
            rows = db.execute("SELECT kind, at, paper_id, paper_title, detail FROM history ORDER BY id").fetchall()
        return [
            HistoryEvent(kind=kind, at=at, paper_id=paper_id, paper_title=paper_title, detail=json.loads(detail))
            for kind, at, paper_id, paper_title, detail in rows
        ]

    # --- pull requests --------------------------------------------------------

    def pr_snapshot(self) -> PrSnapshot:
        with self._db() as db:
            row = db.execute("SELECT prs, fetched_at, error, first_fetched_at FROM pr_snapshot WHERE id = 1").fetchone()
            # Kept apart from the snapshot: `save_pr_snapshot` doesn't write it, `start_autonomerging`
            # and `stop_autonomerging` do.
            autonomerging = dict(db.execute("SELECT paper_id, started_at FROM autonomerging ORDER BY started_at, paper_id"))
        if row is None:
            return PrSnapshot(prs=(), fetched_at=None, autonomerging_since_by_paper_id=autonomerging)
        prs, fetched_at, error, first_fetched_at = row
        return PrSnapshot(
            prs=tuple(_pull_request(pr) for pr in json.loads(prs)),
            fetched_at=fetched_at,
            error=error,
            first_fetched_at_by_paper_id=json.loads(first_fetched_at),
            autonomerging_since_by_paper_id=autonomerging,
        )

    def start_autonomerging(self, paper_ids: Sequence[str], now: float) -> None:
        """Each of these pull requests is being autonomerged from `now`. One that already is keeps its
        start, however its repo's capitals are written: GitHub doesn't tell them apart."""
        with self._db() as db:
            db.executemany(
                "INSERT INTO autonomerging (paper_id, started_at) SELECT ?, ?"
                " WHERE NOT EXISTS (SELECT 1 FROM autonomerging WHERE paper_id = ? COLLATE NOCASE)",
                [(paper_id, now, paper_id) for paper_id in paper_ids],
            )

    def stop_autonomerging(self, paper_ids: Sequence[str]) -> None:
        with self._db() as db:
            db.executemany(
                "DELETE FROM autonomerging WHERE paper_id = ? COLLATE NOCASE", [(paper_id,) for paper_id in paper_ids]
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
        "INSERT OR REPLACE INTO paper_prefs (paper_id, minimised, muted_until, put_away_at, priority)"
        " VALUES (?, ?, ?, ?, ?)",
        (paper_id, prefs.minimised, prefs.muted_until, prefs.put_away_at, prefs.priority),
    )


def _pull_request(raw: dict[str, Any]) -> PullRequest:
    """A pull request from its JSON in `pr_snapshot`, which is `asdict` of it.

    One stored before desk read diffweb's reviews and CI has none of those fields: it gets the defaults.
    """
    last_activity, worktree = raw["last_activity"], raw["worktree"]
    return PullRequest(
        **{
            **raw,
            "last_activity": PrActivity(**last_activity) if last_activity else None,
            "worktree": LocalWorktree(**worktree) if worktree else None,
            "reviews": tuple(Review(**review) for review in raw.get("reviews", ())),
            "requested_reviewers": tuple(
                RequestedReviewer(**reviewer) for reviewer in raw.get("requested_reviewers", ())
            ),
        }
    )


def _mark_from_row(row: tuple[Any, ...]) -> Mark:
    """A mark from a row of `_SELECT_MARKS`."""
    mark_id, agent, task, revision, kind, block_index, start, end, quote, made_at, comment, outcome = row
    stored_outcome = None if outcome is None else _outcome_from_json(json.loads(outcome))
    # Only a delivery is kept with a mark, never the `Superseded` of a choice.
    assert not isinstance(stored_outcome, Superseded)
    return Mark(
        id=mark_id,
        key=StatusKey(agent=agent, task=task),
        revision=revision,
        kind=kind,
        block_index=block_index,
        start=start,
        end=end,
        quote=quote,
        made_at=made_at,
        comment=comment,
        outcome=stored_outcome,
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


def _outcome_to_json(outcome: ChoiceOutcome) -> dict[str, Any]:
    match outcome:
        case Delivered():
            return {"kind": "delivered"}
        case AgentNotWaiting(agent_status=agent_status):
            return {"kind": "agent_not_waiting", "agent_status": agent_status}
        case PaneClosed():
            return {"kind": "pane_closed"}
        case AnotherSession():
            return {"kind": "another_session"}
        case DeliveryFailed(reason=reason):
            return {"kind": "delivery_failed", "reason": reason}
        case NotEntered(reason=reason):
            return {"kind": "not_entered", "reason": reason}
        case NotConfirmed():
            return {"kind": "not_confirmed"}
        case Superseded():
            return {"kind": "superseded"}


def _delivery_outcome_from_json(raw: dict[str, Any]) -> DeliveryOutcome:
    outcome = _outcome_from_json(raw)
    assert not isinstance(outcome, Superseded)  # only a choice is superseded
    return outcome


def _outcome_from_json(raw: dict[str, Any]) -> ChoiceOutcome:
    match raw["kind"]:
        case "delivered":
            return Delivered()
        case "agent_not_waiting":
            return AgentNotWaiting(agent_status=raw["agent_status"])
        case "pane_closed":
            return PaneClosed()
        case "another_session":
            return AnotherSession()
        case "delivery_failed":
            return DeliveryFailed(reason=raw["reason"])
        case "not_entered":
            return NotEntered(reason=raw["reason"])
        case "not_confirmed":
            return NotConfirmed()
        case "superseded":
            return Superseded()
    raise ValueError(f"unknown stored outcome {raw['kind']!r}")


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
        "choices": [asdict(choice) for choice in content.choices],
        "priority": content.priority,
        # Left out when there are none, so that an update without them is stored as it was before
        # desk had checkboxes: posting it again is then still a post of the same content.
        **(
            {"checkboxes": [{"label": box.label, "checked": box.starts_checked} for box in content.checkboxes]}
            if content.checkboxes
            else {}
        ),
    }


def _status(row: tuple[Any, ...]) -> StatusUpdate:
    """A status update from a row of `_SELECT_STATUSES`."""
    (
        revision, posted_at, changed_at, state_since, content, tab_name, pane_id, agent_session_id,
        label, attempted_at, outcome, ticked_labels,
        kicked_at, kick_outcome,
    ) = row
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
            # A status update from before desk choices has none.
            choices=tuple(Choice(**choice) for choice in raw.get("choices", [])),
            # And one from before checkboxes has none.
            checkboxes=tuple(Checkbox(box["label"], starts_checked=box["checked"]) for box in raw.get("checkboxes", [])),
            # A status update from before priorities has none, and reads as normal.
            priority=raw.get("priority", "normal"),
        ),
        tab_name=tab_name,
        revision=revision,
        posted_at=posted_at,
        changed_at=changed_at,
        state_since=state_since,
        pane_id=pane_id,
        agent_session_id=agent_session_id,
        # The join gives no label when Peter hasn't pressed a choice on this revision.
        choice_attempt=None
        if label is None
        else ChoiceAttempt(
            label=label,
            attempted_at=attempted_at,
            outcome=_outcome_from_json(json.loads(outcome)),
            ticked_labels=tuple(json.loads(ticked_labels)),
        ),
        kick_attempt=None if kicked_at is None else KickAttempt(kicked_at, _delivery_outcome_from_json(json.loads(kick_outcome))),
    )
