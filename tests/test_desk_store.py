"""desk: the storage layer's migrations, against databases in a temporary folder."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from desk import store as store_module
from desk.domain import (
    Action,
    ActionLog,
    AgentNotWaiting,
    AnotherSession,
    Choice,
    ChoiceAttempt,
    ChoiceOutcome,
    Delivered,
    DeliveryFailed,
    HistoryEvent,
    LocalWorktree,
    Mark,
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
    Working,
)
from desk.store import Store

# The schema desk had before it kept a version: what `CREATE TABLE IF NOT EXISTS` had made by 9 December 2026.
SCHEMA_BEFORE_MIGRATIONS = """
CREATE TABLE status_revisions (
    agent TEXT NOT NULL,
    task TEXT NOT NULL,
    revision INTEGER NOT NULL,
    posted_at REAL NOT NULL,
    changed_at REAL NOT NULL,
    state_since REAL NOT NULL,
    content TEXT NOT NULL,
    raw_markdown TEXT NOT NULL,
    tab_name TEXT,
    PRIMARY KEY (agent, task, revision)
);
CREATE TABLE attachments (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    content_type TEXT NOT NULL,
    data BLOB NOT NULL
);
CREATE TABLE paper_prefs (
    paper_id TEXT PRIMARY KEY,
    minimised INTEGER,
    muted_until REAL,
    put_away_at REAL
);
CREATE TABLE pr_snapshot (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    prs TEXT NOT NULL,
    fetched_at REAL,
    error TEXT
);
"""
STATUS_CONTENT = {
    "agent": "able-crane", "task": "fix-auth", "state": {"kind": "working"},
    "headline": "Tests in progress", "headline_html": "Tests in progress", "lead_html": "<p>Lead.</p>",
    "todos": [], "blocks": [], "links": [],
}


PR_ROW = {
    "repo": "acme/widgets", "number": 412, "title": "Add retry", "url": "https://github.com/acme/widgets/pull/412",
    "author": "jon", "body_html": "", "mine": False, "draft": False, "waiting_since": 120.0, "updated_at": 130.0,
}


def user_version(path: Path) -> int:
    with closing(sqlite3.connect(path)) as db:
        return db.execute("PRAGMA user_version").fetchone()[0]


def table_names(path: Path) -> set[str]:
    with closing(sqlite3.connect(path)) as db:
        return {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_a_database_from_before_migrations_is_migrated_and_keeps_its_rows(tmp_path: Path) -> None:
    path = tmp_path / "desk.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(SCHEMA_BEFORE_MIGRATIONS)
        db.execute(
            "INSERT INTO status_revisions VALUES ('able-crane', 'fix-auth', 3, 100.0, 90.0, 80.0, ?, '# raw', 'desk 1')",
            (json.dumps(STATUS_CONTENT),),
        )
        db.execute("INSERT INTO paper_prefs VALUES ('status:able-crane/fix-auth', 1, NULL, NULL)")
        db.execute("INSERT INTO pr_snapshot VALUES (1, ?, 150.0, NULL)", (json.dumps([PR_ROW]),))
    assert user_version(path) == 0

    store = Store(path)

    assert user_version(path) == len(store_module._MIGRATIONS)
    (update,) = store.latest_statuses()
    assert (update.key.paper_id, update.revision, update.tab_name) == ("status:able-crane/fix-auth", 3, "desk 1")
    assert (update.content.state, update.content.headline, update.posted_at) == (Working(), "Tests in progress", 100.0)
    assert store.all_prefs() == {"status:able-crane/fix-auth": PaperPrefs(minimised=True)}
    # What migration 2 added works on it.
    note = Note(id="n1", revision=1, text="# Today", written_at=200.0, created_at=200.0)
    store.save_note(note)
    assert store.latest_notes() == [note]
    # Migration 3: the pull requests it had are kept, with no time of first fetch, and Peter has never looked.
    assert store.pr_snapshot() == PrSnapshot(prs=(PullRequest(**PR_ROW),), fetched_at=150.0)
    assert store.last_looked_at() is None
    # Migration 4: an empty action log, so there's nothing to undo.
    assert store.action_log() == ActionLog()
    # Migration 5: the status update it had offers no choices, has no pane and nothing was chosen on it.
    assert (update.content.choices, update.pane_id, update.choice_attempt) == ((), None, None)
    # Migration 6: nor is the agent session that posted it known.
    assert update.agent_session_id is None
    # Migration 7: nor is what diffweb's HUD says about the pull request it had.
    (pull_request,) = store.pr_snapshot().prs
    assert (pull_request.ready_at, pull_request.last_activity, pull_request.needs_reply, pull_request.worktree) == (
        None, None, False, None,
    )

    migrated = path.read_bytes()
    Store(path)
    assert path.read_bytes() == migrated  # opening it again writes nothing


def test_a_new_database_ends_at_the_latest_version(tmp_path: Path) -> None:
    path = tmp_path / "state" / "desk.db"
    store = Store(path)
    assert user_version(path) == len(store_module._MIGRATIONS) >= 4
    assert table_names(path) == {
        "status_revisions", "attachments", "paper_prefs", "pr_snapshot", "note_revisions", "last_look", "action_log",
        "choice_attempts", "history", "marks", "autonomerging", "kick_attempts",
        "sqlite_sequence",  # SQLite's own, for the marks' AUTOINCREMENT: a removed mark's id isn't given again
    }
    assert store.latest_statuses() == [] and store.latest_notes() == []
    assert store.last_looked_at() is None
    assert store.action_log() == ActionLog()
    assert store.history() == []


def test_a_version_6_database_opens_and_keeps_its_pull_requests(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "desk.db"
    with monkeypatch.context() as before_migration_7:
        before_migration_7.setattr(store_module, "_MIGRATIONS", store_module._MIGRATIONS[:6])
        Store(path)
    assert user_version(path) == 6
    # As version 6 stored them: without what diffweb's HUD says about each.
    rows = [PR_ROW, {**PR_ROW, "number": 9, "title": 'Say "hello", {world}', "mine": True, "body_html": "<p>It's null.</p>"}]
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "INSERT INTO pr_snapshot (id, prs, fetched_at, error, first_fetched_at) VALUES (1, ?, 150.0, 'gh timed out', ?)",
            (json.dumps(rows), json.dumps({"pr:acme/widgets#9": 140.0})),
        )

    store = Store(path)

    assert user_version(path) == len(store_module._MIGRATIONS)
    snapshot = store.pr_snapshot()
    # The same pull requests in the same order, with what the HUD says not known yet.
    assert snapshot.prs == tuple(PullRequest(**row) for row in rows)
    assert [(pr.ready_at, pr.last_activity, pr.needs_reply, pr.worktree) for pr in snapshot.prs] == [(None, None, False, None)] * 2
    assert (snapshot.fetched_at, snapshot.error) == (150.0, "gh timed out")
    assert snapshot.first_fetched_at_by_paper_id == {"pr:acme/widgets#9": 140.0}
    # And the next fetch's pull requests are stored and read back with it.
    fetched = replace(
        snapshot.prs[0],
        ready_at=120.0,
        last_activity=PrActivity(kind="review", review_state="APPROVED", actor="amy", by_me=False, happened_at=145.0),
        needs_reply=True,
        worktree=LocalWorktree(id="ab12", name="widgets.retry"),
        decision="CHANGES_REQUESTED",
        reviews=(Review("amy", "APPROVED", bot=False), Review("peter", "COMMENTED", bot=False, by_me=True)),
        requested_reviewers=(RequestedReviewer("team", "acme/science"), RequestedReviewer("user", "peter", is_me=True)),
        ci="SUCCESS",
        ready_to_merge=True,
    )
    store.save_pr_snapshot(replace(snapshot, prs=(fetched, snapshot.prs[1])))
    assert store.pr_snapshot().prs == (fetched, snapshot.prs[1])


def test_reviews_stored_before_desk_kept_which_are_mine_are_read_as_not_mine(tmp_path: Path) -> None:
    path = tmp_path / "desk.db"
    store = Store(path)
    reviewed = replace(
        PullRequest(**PR_ROW),
        reviews=(Review("peter", "APPROVED", bot=False, by_me=True),),
        requested_reviewers=(RequestedReviewer("user", "peter", is_me=True),),
    )
    store.save_pr_snapshot(PrSnapshot(prs=(reviewed,), fetched_at=150.0))
    # As desk stored them before it kept `by_me` and `is_me`.
    with closing(sqlite3.connect(path)) as db, db:
        (stored,) = json.loads(db.execute("SELECT prs FROM pr_snapshot WHERE id = 1").fetchone()[0])
        assert (stored["reviews"][0].pop("by_me"), stored["requested_reviewers"][0].pop("is_me")) == (True, True)
        db.execute("UPDATE pr_snapshot SET prs = ? WHERE id = 1", (json.dumps([stored]),))

    (read_back,) = Store(path).pr_snapshot().prs
    assert read_back.reviews == (Review("peter", "APPROVED", bot=False, by_me=False),)
    assert read_back.requested_reviewers == (RequestedReviewer("user", "peter", is_me=False),)


def test_a_version_6_database_with_no_pull_requests_opens(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "desk.db"
    with monkeypatch.context() as before_migration_7:
        before_migration_7.setattr(store_module, "_MIGRATIONS", store_module._MIGRATIONS[:6])
        Store(path).save_pr_snapshot(PrSnapshot(prs=(), fetched_at=150.0))
    assert Store(path).pr_snapshot() == PrSnapshot(prs=(), fetched_at=150.0)


def test_a_migration_that_fails_changes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "desk.db"
    Store(path)
    before = user_version(path)
    broken = "CREATE TABLE half_made (id INTEGER); CREATE TABLE note_revisions (id INTEGER);"  # the second exists
    monkeypatch.setattr(store_module, "_MIGRATIONS", (*store_module._MIGRATIONS, broken))
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        Store(path)
    assert user_version(path) == before
    assert "half_made" not in table_names(path)


def test_saving_a_note_again_adds_a_revision_and_the_first_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "desk.db"
    store = Store(path)
    store.save_note(Note(id="n1", revision=1, text="# Today", written_at=100.0, created_at=100.0))
    store.save_note(Note(id="n1", revision=2, text="# Today\n\nMore.", written_at=160.0, created_at=100.0))
    store.save_note(Note(id="n2", revision=1, text="Other", written_at=130.0, created_at=130.0))

    assert store.latest_note("n1") == Note(id="n1", revision=2, text="# Today\n\nMore.", written_at=160.0, created_at=100.0)
    assert store.latest_note("nope") is None
    assert sorted(note.id for note in store.latest_notes()) == ["n1", "n2"]
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT revision, text, written_at FROM note_revisions WHERE note_id = 'n1' ORDER BY revision")
        assert rows.fetchall() == [(1, "# Today", 100.0), (2, "# Today\n\nMore.", 160.0)]
    with pytest.raises(sqlite3.IntegrityError):  # a revision is never written over
        store.save_note(Note(id="n1", revision=2, text="Overwrite", written_at=170.0, created_at=100.0))


def test_every_revision_of_a_status_update_and_of_a_note_can_be_read_back(tmp_path: Path) -> None:
    store = Store(tmp_path / "desk.db")
    key = StatusKey("able-crane", "fix-auth")

    def update(revision: int, headline: str, task: str = "fix-auth") -> StatusUpdate:
        content = StatusContent(
            key=StatusKey("able-crane", task), state=Working(), headline=headline, headline_html=headline,
            lead_html="", todos=(), blocks=(), links=(),
        )
        at = 100.0 * revision
        return StatusUpdate(content=content, tab_name=None, revision=revision, posted_at=at, changed_at=at, state_since=at)

    for saved in (update(1, "Started"), update(2, "Half way"), update(3, "Finished"), update(1, "Another task", task="other")):
        store.save_status(saved, "# raw")

    assert store.status_revisions(key) == [update(1, "Started"), update(2, "Half way"), update(3, "Finished")]
    assert store.status_revision(key, 2) == update(2, "Half way")
    assert store.status_revision(key, 4) is None
    assert store.status_revisions(StatusKey("able-crane", "nope")) == []

    first = Note(id="n1", revision=1, text="# Today", written_at=100.0, created_at=100.0)
    second = Note(id="n1", revision=2, text="# Today\n\nMore.", written_at=160.0, created_at=100.0)
    store.save_note(first)
    store.save_note(second)
    store.save_note(Note(id="n2", revision=1, text="Other", written_at=130.0, created_at=130.0))

    assert store.note_revisions("n1") == [first, second]
    assert store.note_revision("n1", 1) == first
    assert store.note_revision("n1", 3) is None
    assert store.note_revisions("nope") == []


def test_the_time_of_the_last_look_is_one_value_that_the_next_look_replaces(tmp_path: Path) -> None:
    path = tmp_path / "desk.db"
    store = Store(path)
    store.save_last_looked_at(100.0)
    store.save_last_looked_at(160.0)
    assert Store(path).last_looked_at() == 160.0  # a store opened later reads it back
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM last_look").fetchone() == (1,)


def test_the_pull_requests_are_read_back_with_when_each_was_first_fetched(tmp_path: Path) -> None:
    store = Store(tmp_path / "desk.db")
    snapshot = PrSnapshot(
        prs=(PullRequest(**PR_ROW),), fetched_at=150.0, error="gh timed out",
        first_fetched_at_by_paper_id={"pr:acme/widgets#412": 140.0},
    )
    store.save_pr_snapshot(snapshot)
    assert store.pr_snapshot() == snapshot


def action(kind: str, paper_id: str, done_at: float, *changes: PrefsChange) -> Action:
    return Action(kind=kind, paper_id=paper_id, paper_title=f"Title of {paper_id}", done_at=done_at, changes=changes)


def test_the_action_log_is_read_back_as_it_was_saved_with_the_prefs_it_left(tmp_path: Path) -> None:
    path = tmp_path / "desk.db"
    store = Store(path)
    log = ActionLog(
        done=(
            action("contract", "note:n1", 100.0, PrefsChange("minimised", before=None, after=True)),
            action("mute", "pr:acme/widgets#412", 110.0, PrefsChange("muted_until", before=None, after=3710.0)),
            action("expand", "note:n1", 120.0, PrefsChange("minimised", before=True, after=False)),
        ),
        undone=(
            action("put_away", "note:n1", 130.0, PrefsChange("put_away_at", before=90.5, after=130.0)),
            # No action touches two fields yet. One that does is kept whole.
            action(
                "take_out", "note:n2", 140.0,
                PrefsChange("put_away_at", before=135.0, after=None), PrefsChange("minimised", before=False, after=None),
            ),
        ),
    )
    store.save_prefs_and_action_log("note:n1", PaperPrefs(minimised=False), log)

    assert Store(path).action_log() == log  # a store opened later reads it back, in the same order
    assert store.all_prefs() == {"note:n1": PaperPrefs(minimised=False)}

    # Saving again replaces the whole log, and only that paper's prefs.
    shorter = ActionLog(done=log.done[:1], undone=log.done[1:2])
    store.save_prefs_and_action_log("pr:acme/widgets#412", PaperPrefs(muted_until=3710.0), shorter)
    assert store.action_log() == shorter
    assert store.all_prefs() == {"note:n1": PaperPrefs(minimised=False), "pr:acme/widgets#412": PaperPrefs(muted_until=3710.0)}
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT position, undone, kind, paper_id, paper_title, done_at, changes FROM action_log")
        assert rows.fetchall() == [
            (1, 0, "contract", "note:n1", "Title of note:n1", 100.0, '[{"field": "minimised", "before": null, "after": true}]'),
            (
                2, 1, "mute", "pr:acme/widgets#412", "Title of pr:acme/widgets#412", 110.0,
                '[{"field": "muted_until", "before": null, "after": 3710.0}]',
            ),
        ]


def test_prefs_and_the_action_log_are_saved_together_or_not_at_all(tmp_path: Path) -> None:
    store = Store(tmp_path / "desk.db")
    log = ActionLog(done=(action("contract", "note:n1", 100.0, PrefsChange("minimised", before=None, after=True)),))
    store.save_prefs_and_action_log("note:n1", PaperPrefs(minimised=True), log)

    not_json = object()  # the log can't be written with this in it
    broken = ActionLog(done=(action("expand", "note:n1", 110.0, PrefsChange("minimised", before=True, after=not_json)),))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        store.save_prefs_and_action_log("note:n1", PaperPrefs(minimised=False), broken)

    assert store.all_prefs() == {"note:n1": PaperPrefs(minimised=True)}
    assert store.action_log() == log


def status_update(
    revision: int,
    pane_id: str | None = "w7:pF",
    choices: tuple[Choice, ...] = (),
    agent_session_id: str | None = "session-1",
) -> StatusUpdate:
    content = StatusContent(
        key=StatusKey("able-crane", "fix-auth"), state=Working(), headline="Merge?", headline_html="Merge?",
        lead_html="", todos=(), blocks=(), links=(), choices=choices,
    )
    at = 100.0 * revision
    return StatusUpdate(
        content=content, tab_name="desk 1", revision=revision, posted_at=at, changed_at=at, state_since=at, pane_id=pane_id,
        agent_session_id=agent_session_id,
    )


def test_a_status_update_is_read_back_with_its_choices_and_the_pane_and_session_it_came_from(tmp_path: Path) -> None:
    store = Store(tmp_path / "desk.db")
    choices = (Choice("Merge now"), Choice("Something else", send_text="Stop and wait."))
    store.save_status(status_update(1, pane_id="w7:pF", choices=choices, agent_session_id="session-1"), "# raw")
    store.save_status(status_update(2, pane_id=None, agent_session_id=None), "# raw")

    first, second = store.status_revisions(StatusKey("able-crane", "fix-auth"))
    assert (first.content.choices, first.pane_id, first.agent_session_id, first.choice_attempt) == (
        choices, "w7:pF", "session-1", None,
    )
    assert (second.content.choices, second.pane_id, second.agent_session_id, second.choice_attempt) == ((), None, None, None)
    assert store.latest_statuses() == [second]


def test_a_status_update_is_read_back_with_its_priority(tmp_path: Path) -> None:
    store = Store(tmp_path / "desk.db")
    normal = status_update(1)
    low = replace(status_update(2), content=replace(normal.content, priority="low"))
    store.save_status(normal, "# raw")
    store.save_status(low, "# raw")
    assert [update.content.priority for update in store.status_revisions(normal.key)] == ["normal", "low"]
    assert store.latest_statuses() == [low]


def test_a_status_update_stored_before_priorities_reads_as_normal(tmp_path: Path) -> None:
    path = tmp_path / "desk.db"
    Store(path)
    assert "priority" not in STATUS_CONTENT
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "INSERT INTO status_revisions (agent, task, revision, posted_at, changed_at, state_since, content, raw_markdown)"
            " VALUES ('able-crane', 'fix-auth', 1, 100.0, 100.0, 100.0, ?, '# raw')",
            (json.dumps(STATUS_CONTENT),),
        )
    (update,) = Store(path).latest_statuses()
    assert update.content.priority == "normal"


@pytest.mark.parametrize(
    "outcome",
    [
        Delivered(),
        AgentNotWaiting(agent_status="working"),
        PaneClosed(),
        AnotherSession(),
        DeliveryFailed(reason="herdr didn't answer within 2 seconds"),
        NotEntered(reason="the text was typed into the pane, but Enter wasn't pressed (herdr said: no)"),
        NotConfirmed(),
        Superseded(),
    ],
)
def test_what_became_of_a_choice_is_read_back_with_its_revision(tmp_path: Path, outcome: ChoiceOutcome) -> None:
    path = tmp_path / "desk.db"
    store = Store(path)
    key = StatusKey("able-crane", "fix-auth")
    for revision in (1, 2, 3):
        store.save_status(status_update(revision), "# raw")
    attempt = ChoiceAttempt(label="Merge now", attempted_at=250.0, outcome=outcome)
    store.save_choice_attempt(key, 2, attempt)

    # A store opened later reads it back, on that revision and no other.
    assert [update.choice_attempt for update in Store(path).status_revisions(key)] == [None, attempt, None]
    assert store.status_revision(key, 2) == replace(status_update(2), choice_attempt=attempt)
    latest = store.latest_status(key)
    assert latest is not None and latest.choice_attempt is None


def test_the_latest_press_of_a_choice_replaces_the_one_before_on_that_revision(tmp_path: Path) -> None:
    path = tmp_path / "desk.db"
    store = Store(path)
    key = StatusKey("able-crane", "fix-auth")
    store.save_status(status_update(1), "# raw")
    store.save_choice_attempt(key, 1, ChoiceAttempt("Merge now", 110.0, AgentNotWaiting("working")))
    delivered = ChoiceAttempt("Wait for Jon", 120.0, Delivered())
    store.save_choice_attempt(key, 1, delivered)

    latest = store.latest_status(key)
    assert latest is not None and latest.choice_attempt == delivered
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM choice_attempts").fetchone() == (1,)
        # The revision's own row is as it was posted: a choice doesn't change it.
        assert db.execute("SELECT revision, posted_at, pane_id FROM status_revisions").fetchall() == [(1, 100.0, "w7:pF")]


# --- the priority Peter chose ---------------------------------------------------


def test_the_priority_peter_chose_is_read_back_with_a_papers_other_prefs(tmp_path: Path) -> None:
    path = tmp_path / "desk.db"
    store = Store(path)
    store.save_prefs("status:able-crane/t", PaperPrefs(minimised=True, priority="urgent"))
    store.save_prefs("status:able-crane/other", PaperPrefs(put_away_at=90.5))
    assert Store(path).all_prefs() == {
        "status:able-crane/t": PaperPrefs(minimised=True, priority="urgent"),
        "status:able-crane/other": PaperPrefs(put_away_at=90.5),
    }


def test_a_version_7_database_keeps_its_prefs_and_none_has_a_priority(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "desk.db"
    with monkeypatch.context() as before_migration_8:
        before_migration_8.setattr(store_module, "_MIGRATIONS", store_module._MIGRATIONS[:7])
        Store(path)
    assert user_version(path) == 7
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO paper_prefs VALUES ('note:n1', 1, 3710.0, 90.5)")

    assert Store(path).all_prefs() == {"note:n1": PaperPrefs(minimised=True, muted_until=3710.0, put_away_at=90.5)}
    assert user_version(path) == len(store_module._MIGRATIONS)


# --- the history ----------------------------------------------------------------


def test_the_history_is_read_back_in_the_order_it_was_kept(tmp_path: Path) -> None:
    path = tmp_path / "desk.db"
    store = Store(path)
    events = [
        HistoryEvent(kind="look", at=100.0),
        HistoryEvent(kind="mute", at=110.0, paper_id="pr:acme/widgets#7", paper_title="Add retry", detail={"seconds": 3600}),
        # Kept later with an earlier time: the order is the one they were kept in.
        HistoryEvent(
            kind="choose", at=105.0, paper_id="status:able-crane/fix-auth", paper_title="Merge?",
            detail={"label": "Merge now", "revision": 2, "delivered": False},
        ),
    ]
    for event in events:
        store.add_history_event(event)
    assert Store(path).history() == events


def test_a_version_8_database_starts_its_history_with_what_its_other_tables_say_peter_did(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "desk.db"
    key = StatusKey("able-crane", "fix-auth")
    with monkeypatch.context() as before_migration_9:
        before_migration_9.setattr(store_module, "_MIGRATIONS", store_module._MIGRATIONS[:8])
        store = Store(path)
        store.save_prefs_and_action_log(
            "note:n1",
            PaperPrefs(),
            ActionLog(
                done=(
                    action("mute", "pr:acme/widgets#7", 300.0, PrefsChange("muted_until", None, 300.0 + 6 * 3600 + 1e-7)),
                    action("contract", "note:n1", 500.0, PrefsChange("minimised", None, True)),
                ),
                # He undid this one. It was still done, at 700.
                undone=(action("put_away", "note:n1", 700.0, PrefsChange("put_away_at", None, 700.0)),),
            ),
        )
        store.save_status(status_update(1), "# raw")
        store.save_status(status_update(2), "# raw")
        # Written as version 8 kept them: its table has no column for what was ticked.
        with closing(sqlite3.connect(path)) as db, db:
            db.executemany(
                "INSERT INTO choice_attempts (agent, task, revision, label, attempted_at, outcome) VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (key.agent, key.task, 1, "Wait for Jon", 150.0, '{"kind": "agent_not_waiting", "agent_status": "working"}'),
                    (key.agent, key.task, 2, "Merge now", 250.0, '{"kind": "delivered"}'),
                ],
            )
        store.save_note(Note(id="n1", revision=1, text="\n# Today\n\nBuy milk.", written_at=400.0, created_at=400.0))
        store.save_note(Note(id="n1", revision=2, text="Tomorrow\r\nBuy milk.", written_at=600.0, created_at=400.0))
    assert user_version(path) == 8

    assert Store(path).history() == [
        HistoryEvent("choose", 150.0, "status:able-crane/fix-auth", "Merge?", {"label": "Wait for Jon", "revision": 1, "delivered": False}),
        HistoryEvent("choose", 250.0, "status:able-crane/fix-auth", "Merge?", {"label": "Merge now", "revision": 2, "delivered": True}),
        HistoryEvent("mute", 300.0, "pr:acme/widgets#7", "Title of pr:acme/widgets#7", {"seconds": 6 * 3600}),
        HistoryEvent("write_note", 400.0, "note:n1", "Today", {"revision": 1}),
        HistoryEvent("contract", 500.0, "note:n1", "Title of note:n1", {}),
        HistoryEvent("rewrite_note", 600.0, "note:n1", "Tomorrow", {"revision": 2}),
        HistoryEvent("put_away", 700.0, "note:n1", "Title of note:n1", {}),
    ]
    # Opening it again adds nothing, and what's kept from then on follows.
    Store(path).add_history_event(HistoryEvent(kind="look", at=800.0))
    assert [event.kind for event in Store(path).history()][-2:] == ["put_away", "look"]
    assert len(Store(path).history()) == 8


# --- marks ----------------------------------------------------------------------


def test_marks_are_read_back_with_the_revision_they_were_made_on(tmp_path: Path) -> None:
    path = tmp_path / "desk.db"
    store = Store(path)
    key = StatusKey("able-crane", "fix-auth")
    store.save_status(status_update(1), "# raw")
    second = status_update(2)
    store.save_status(replace(second, content=replace(second.content, headline="Merged")), "# raw")
    on_first = Mark(0, key, 1, "pay_grade", None, 0, 4, "Lead", 120.0, comment="Not for me")
    on_latest = Mark(0, key, 2, "explain", 0, 3, 9, "bucket", 130.0, outcome=AgentNotWaiting("working"))
    first_id = store.add_mark(on_first)
    latest_id = store.add_mark(on_latest)

    reopened = Store(path)
    assert reopened.marks_shown_on(key, 1) == [replace(on_first, id=first_id)]
    assert reopened.latest_marks() == [replace(on_latest, id=latest_id)]
    assert reopened.mark(latest_id) == replace(on_latest, id=latest_id)

    reopened.save_mark_outcome(latest_id, Delivered())
    reopened.save_mark_comment(latest_id, "Why buckets?")
    assert reopened.mark(latest_id) == replace(on_latest, id=latest_id, outcome=Delivered(), comment="Why buckets?")


def test_a_removed_marks_id_isnt_given_again(tmp_path: Path) -> None:
    store = Store(tmp_path / "desk.db")
    key = StatusKey("able-crane", "fix-auth")
    store.save_status(status_update(1), "# raw")
    mark = Mark(0, key, 1, "pay_grade", None, 0, 4, "Lead", 120.0)
    removed = store.add_mark(mark)
    store.remove_mark(removed)

    assert store.mark(removed) is None and store.latest_marks() == []
    assert store.add_mark(mark) > removed  # the history names marks by id


def test_a_mark_is_shown_on_each_revision_that_says_the_same(tmp_path: Path) -> None:
    store = Store(tmp_path / "desk.db")
    key = StatusKey("able-crane", "fix-auth")
    first = status_update(1)
    store.save_status(first, "# raw")
    mark_id = store.add_mark(Mark(0, key, 1, "pay_grade", None, 0, 4, "Lead", 120.0))
    store.save_status(status_update(2), "# raw")  # says the same
    store.save_status(replace(status_update(3), content=replace(first.content, headline="Merged")), "# raw")
    store.save_status(status_update(4), "# raw")  # says what revision 1 said again

    shown_on = {revision: [mark.id for mark in store.marks_shown_on(key, revision)] for revision in (1, 2, 3, 4)}
    assert shown_on == {1: [mark_id], 2: [mark_id], 3: [], 4: [mark_id]}
    assert [mark.revision for mark in store.latest_marks()] == [1]  # it's still the mark made on revision 1


def test_what_was_ticked_is_kept_with_the_choice(tmp_path: Path) -> None:
    store = Store(tmp_path / "desk.db")
    update = status_update(1)
    store.save_status(update, "# raw")
    assert store.latest_statuses()[0].content.checkboxes == ()
    store.save_choice_attempt(update.key, 1, ChoiceAttempt("Merge now", 110.0, Delivered(), ticked_labels=("One", "Three")))
    attempt = store.latest_statuses()[0].choice_attempt
    assert attempt is not None and attempt.ticked_labels == ("One", "Three")
