"""desk: the rules for where each paper sits and how it reads, at a fixed time."""

from __future__ import annotations

from dataclasses import replace

import pytest

from desk.domain import (
    Action,
    ActionLog,
    AgentNotWaiting,
    AgentState,
    AnotherSession,
    Choice,
    ChoiceAttempt,
    ChoiceOutcome,
    Delivered,
    DeliveryFailed,
    Done,
    Failed,
    LocalWorktree,
    NeedsInput,
    NeedsKind,
    NotConfirmed,
    NotEntered,
    Note,
    NoteContent,
    PaneClosed,
    PaperPrefs,
    PrActivity,
    PrefsChange,
    PrSnapshot,
    PullRequest,
    StatusContent,
    StatusKey,
    StatusUpdate,
    Superseded,
    Todo,
    Waiting,
    Working,
)
from desk.papers import (
    ActionView,
    ChoiceView,
    DeskChoiceView,
    DeskView,
    EditableNote,
    Entry,
    Flag,
    PaperView,
    RevisionOption,
    ShownRevision,
    Rules,
    UrgencyRule,
    build_view,
    delivery_line,
    note_at_revision,
    note_revision_options,
    prefs_for_priority,
    status_at_revision,
    status_revision_options,
)

NOW = 1_000_000.0
HOUR = 3600.0
DAY = 24 * HOUR
RULES = Rules(
    pr_review=UrgencyRule(important_after_seconds=DAY, urgent_after_seconds=2 * DAY),
    status_needs_input=UrgencyRule(important_after_seconds=DAY, urgent_after_seconds=2 * DAY),
    stale_after_seconds=120,
    diffweb_url="http://127.0.0.1:9765",
)


def status(
    state: AgentState,
    posted_ago: float = 40,
    in_state_for: float | None = None,
    task: str = "t",
    tab_name: str | None = None,
) -> StatusUpdate:
    return StatusUpdate(
        content=StatusContent(
            key=StatusKey("able-crane", task),
            state=state,
            headline="Tests in progress",
            headline_html="Tests in progress",
            lead_html="<p>Lead.</p>",
            todos=(Todo("One", True), Todo("Two", False)),
            blocks=(),
            links=(),
        ),
        tab_name=tab_name,
        revision=1,
        posted_at=NOW - posted_ago,
        changed_at=NOW - posted_ago,
        state_since=NOW - (posted_ago if in_state_for is None else in_state_for),
    )


def pr(number: int = 412, mine: bool = False, ready_ago: float = 3 * HOUR, updated_ago: float = HOUR) -> PullRequest:
    return PullRequest(
        repo="acme/widgets",
        number=number,
        title="Add retry to waveform upload",
        url=f"https://github.com/acme/widgets/pull/{number}",
        author="jon",
        body_html="<p>Body.</p>",
        mine=mine,
        draft=False,
        waiting_since=NOW - ready_ago,
        updated_at=NOW - updated_ago,
    )


def note(
    note_id: str = "n1", title: str = "Today", written_ago: float = 5 * 60, created_ago: float = HOUR
) -> tuple[Note, NoteContent]:
    text = f"# {title}\n\nShip **notes**."
    return (
        Note(id=note_id, revision=2, text=text, written_at=NOW - written_ago, created_at=NOW - created_ago),
        NoteContent(title=title, title_html=title, body_html="<p>Ship <strong>notes</strong>.</p>"),
    )


def view(statuses=(), prs=(), prefs=None, rules: Rules = RULES, now: float = NOW, notes=()) -> DeskView:
    snapshot = PrSnapshot(prs=tuple(prs), fetched_at=NOW)
    return build_view(list(statuses), list(notes), snapshot, prefs or {}, rules, now, looked_at=None, action_log=ActionLog())


def only(statuses=(), prs=(), prefs=None, rules: Rules = RULES, now: float = NOW, notes=()) -> PaperView:
    papers = [p for s in view(statuses, prs, prefs, rules, now, notes).sections for p in s.papers]
    assert len(papers) == 1
    return papers[0]


def papers_in(desk: DeskView, section_id: str) -> tuple[PaperView, ...]:
    (section,) = [s for s in desk.sections if s.id == section_id]
    return section.papers


MUTE_IDS = [["1h", "2h", "6h", "12h"], ["1d", "2d", "3d", "5d", "7d", "14d"]]


def mute_ids(paper: PaperView) -> list[list[str]]:
    return [[option.id for option in group.options] for group in paper.mute_groups]


def test_a_new_review_request_is_a_minimised_line_in_reviews() -> None:
    paper = only(prs=[pr(ready_ago=3 * HOUR)])
    assert (paper.section, paper.flag, paper.minimised) == ("reviews", None, True)
    assert paper.ownership_label == "From jon"
    assert paper.volatile.wait_note == "Waiting 3 hours for your review"
    assert [link.label for link in paper.links] == ["Open in diffweb", "GitHub PR"]
    assert paper.links[0].url == "http://127.0.0.1:9765/pr/acme/widgets/412"
    assert mute_ids(paper) == MUTE_IDS


def test_a_review_ignored_for_a_day_is_important_and_opens() -> None:
    paper = only(prs=[pr(ready_ago=DAY + HOUR)])
    assert paper.flag is not None and paper.flag.level == "important"
    assert (paper.section, paper.minimised, paper.can_minimise) == ("reviews", False, True)
    assert paper.volatile.wait_note == "Ignored 1 day"


def test_a_review_ignored_for_two_days_is_urgent_and_cannot_be_minimised() -> None:
    prefs = {"pr:acme/widgets#412": PaperPrefs(minimised=True)}
    paper = only(prs=[pr(ready_ago=2 * DAY + HOUR)], prefs=prefs)
    assert paper.flag is not None and paper.flag.level == "urgent"
    assert (paper.section, paper.tone, paper.minimised, paper.can_minimise) == ("needs_me", "urgent", False, False)


def test_the_urgency_thresholds_are_configurable() -> None:
    quick = replace(RULES, pr_review=UrgencyRule(important_after_seconds=HOUR, urgent_after_seconds=2 * HOUR))
    paper = only(prs=[pr(ready_ago=3 * HOUR)], rules=quick)
    assert paper.flag is not None and paper.flag.level == "urgent"


def test_my_own_pr_waits_on_reviewers_and_has_no_urgency() -> None:
    paper = only(prs=[pr(mine=True, ready_ago=9 * DAY)])
    assert (paper.section, paper.ownership, paper.note_html, paper.flag) == ("reviews", "mine", "Waiting on reviewers", None)
    assert paper.agent_label == ""  # only a status update names an agent
    assert paper.mute_groups == () and paper.can_put_away


# --- a pull request's entries: what a row of diffweb's HUD says about it ---------


def activity(
    kind: str = "commit", actor: str | None = "jon", ago: float = 2 * HOUR, review_state: str | None = None, by_me: bool = False
) -> PrActivity:
    return PrActivity(kind=kind, review_state=review_state, actor=actor, by_me=by_me, happened_at=NOW - ago)


def review_request(**changes: object) -> PullRequest:
    """A review request that became ready 3 hours ago, with what the HUD's row would say about it."""
    return replace(pr(ready_ago=3 * HOUR), **{"ready_at": NOW - 3 * HOUR, "last_activity": activity(), **changes})


def entry_words(entries: tuple[Entry, ...], paper: PaperView) -> list[str]:
    """Each entry as the page draws it: its label, its text and its age."""
    ages = paper.volatile.entry_age_by_id
    return [" ".join(part for part in (entry.label, entry.text, ages.get(entry.id, "")) if part) for entry in entries]


def under_title(paper: PaperView) -> list[str]:
    return entry_words(paper.entries_under_title, paper)


def test_a_review_request_has_every_entry_of_the_huds_row_in_the_huds_order() -> None:
    worktree = LocalWorktree(id="ab12", name="widgets.retry-upload")
    paper = only(prs=[review_request(worktree=worktree, last_activity=activity("review", "amy", HOUR, "CHANGES_REQUESTED"))])
    # The HUD's "pr" column up to the title: these share the title's line.
    assert paper.entries_before_title == (
        Entry(id="repo", text="widgets", tooltip="acme/widgets"),
        Entry(id="number", text="#412", tooltip="open on GitHub", url="https://github.com/acme/widgets/pull/412", tone="open"),
        Entry(
            id="diffweb", text="#412 in diffweb", tooltip="Open this PR in diffweb",
            url="http://127.0.0.1:9765/pr/acme/widgets/412", icon="diffweb",
        ),
    )
    # The rest of the row: the worktree, the author, "ready for" and the last activity.
    assert paper.entries_under_title == (
        Entry(
            id="worktree", text="worktree", url="http://127.0.0.1:9765/w/ab12",
            tooltip="Open the diff of widgets.retry-upload, the local worktree on this branch",
        ),
        Entry(id="author", text="jon", tooltip="Author", tone="theirs"),
        Entry(id="ready_for", label="ready for"),
        Entry(id="last_activity", text="amy requested changes ·", tooltip="Last activity"),
    )
    assert paper.volatile.entry_age_by_id == {"ready_for": "3h", "last_activity": "60m"}
    assert under_title(paper) == ["worktree", "jon", "ready for 3h", "amy requested changes · 60m"]
    # The open paper names the worktree, which the entry is too short to do.
    assert [(link.label, link.url) for link in paper.links][2:] == [
        ("Worktree widgets.retry-upload", "http://127.0.0.1:9765/w/ab12")
    ]


def test_a_draft_says_draft_where_a_ready_pull_request_says_how_long_it_has_been_ready() -> None:
    paper = only(prs=[review_request(draft=True)])
    number = paper.entries_before_title[1]
    assert (number.tooltip, number.tone) == ("draft on GitHub", "draft")
    assert under_title(paper) == ["jon", "draft", "author committed · 2h"]
    assert "ready_for" not in paper.volatile.entry_age_by_id


@pytest.mark.parametrize(
    ("last_activity", "words"),
    [
        (activity("commit", "jon"), "author committed · 2h"),  # the paper names the author once
        (activity("comment", "amy"), "amy commented · 2h"),
        (activity("comment", "peter", by_me=True), "you commented · 2h"),
        (activity("commit", None), "someone committed · 2h"),
        (activity("review", "amy", review_state="APPROVED"), "amy approved · 2h"),
        (activity("review", "amy", review_state="COMMENTED"), "amy reviewed · 2h"),
        (activity("review", "amy", review_state="DISMISSED"), "amy review dismissed · 2h"),
    ],
)
def test_the_last_activity_is_in_the_huds_words(last_activity: PrActivity, words: str) -> None:
    assert under_title(only(prs=[review_request(last_activity=last_activity)]))[-1] == words


def test_a_pull_request_with_nothing_known_of_its_activity_has_the_entries_that_are_known() -> None:
    # As a pull request reads that was stored before desk kept what the HUD says.
    paper = only(prs=[pr()])
    assert [entry.id for entry in paper.entries_before_title] == ["repo", "number", "diffweb"]
    assert under_title(paper) == ["jon"]
    assert paper.volatile.entry_age_by_id == {}


def test_without_a_diffweb_address_the_entries_have_no_links_to_diffweb() -> None:
    worktree = LocalWorktree(id="ab12", name="widgets.retry-upload")
    paper = only(prs=[review_request(worktree=worktree)], rules=replace(RULES, diffweb_url=None))
    assert [entry.id for entry in paper.entries_before_title] == ["repo", "number"]
    assert paper.entries_under_title[0].id == "worktree" and paper.entries_under_title[0].url is None
    assert [link.label for link in paper.links] == ["GitHub PR"]


def test_my_own_pr_has_the_same_line_and_says_when_it_needs_my_reply() -> None:
    mine = replace(
        pr(mine=True), author="peter", ready_at=NOW - 3 * HOUR, last_activity=activity("comment", "amy"), needs_reply=True
    )
    paper = only(prs=[mine])
    assert paper.entries_under_title[0] == Entry(id="author", text="By me", tone="mine")
    # The HUD has "ready for" on review requests only.
    assert under_title(paper) == ["By me", "amy commented · 2h", "↩ needs your reply"]
    # And it marks a reply as needed on my own pull requests only.
    assert under_title(only(prs=[review_request(needs_reply=True)])) == ["jon", "ready for 3h", "author committed · 2h"]


def test_an_entrys_age_is_not_in_the_fingerprint_and_what_the_entry_says_is() -> None:
    first = only(prs=[review_request()])
    later = only(prs=[review_request()], now=NOW + HOUR)
    assert later.volatile.entry_age_by_id == {"ready_for": "4h", "last_activity": "3h"}
    assert later.fingerprint == first.fingerprint
    for changed in (
        review_request(last_activity=activity("comment", "amy")),
        review_request(draft=True),
        review_request(worktree=LocalWorktree(id="ab12", name="widgets.retry-upload")),
    ):
        assert only(prs=[changed]).fingerprint != first.fingerprint
    replied = replace(pr(mine=True), needs_reply=True)
    assert only(prs=[replied]).fingerprint != only(prs=[pr(mine=True)]).fingerprint


def test_a_status_update_and_a_note_have_no_entries() -> None:
    for paper in (only(statuses=[status(Working())]), only(notes=[note()])):
        assert (paper.entries_before_title, paper.entries_under_title) == ((), ())
        assert paper.volatile.entry_age_by_id == {}


def test_a_working_update_is_live_until_it_is_two_minutes_old() -> None:
    fresh = only(statuses=[status(Working(), posted_ago=40)])
    assert (fresh.section, fresh.volatile.freshness, fresh.volatile.freshness_tone) == ("agents", "updated 40s ago", "live")
    assert fresh.todo_summary == "TODO progress · 1 of 2 done"
    assert (fresh.source_label, fresh.agent_label) == ("- able-crane", "able-crane")
    stale = only(statuses=[status(Working(), posted_ago=6 * 60)])
    assert (stale.volatile.freshness, stale.volatile.freshness_tone) == ("no update for 6 min", "stale")


def test_a_status_update_names_the_herdr_tab_it_came_from_beside_its_agent() -> None:
    paper = only(statuses=[status(Working(), tab_name="desk 1")])
    assert (paper.source_label, paper.agent_label) == ("- able-crane · desk 1", "able-crane · desk 1")


def test_an_update_that_needs_input_sits_in_needs_me_and_can_be_muted() -> None:
    paper = only(statuses=[status(NeedsInput(NeedsKind.AUTH, "Run <code>gcloud auth login</code>"), posted_ago=600)])
    assert paper.section == "needs_me"
    assert paper.note_html == "Needs your login: Run <code>gcloud auth login</code>"
    assert mute_ids(paper) == MUTE_IDS
    assert paper.volatile.freshness == "asked 10 min ago"


def test_the_mute_controls_are_hours_and_days_and_mute_defaults_to_the_shortest() -> None:
    hours, days = only(prs=[pr()]).mute_groups
    assert (hours.label, days.label) == ("Choose how many hours to mute", "Choose how many days to mute")
    assert (hours.default_option_id, days.default_option_id) == ("1h", "1d")
    assert [o.short_label for o in hours.options] == ["1h", "2h", "6h", "12h"]
    assert [o.label for o in hours.options] == ["1 hour", "2 hours", "6 hours", "12 hours"]
    assert [o.short_label for o in days.options] == ["1d", "2d", "3d", "5d", "7d", "14d"]
    assert [o.label for o in days.options] == ["1 day", "2 days", "3 days", "5 days", "7 days", "14 days"]


def test_needs_input_escalates_from_when_the_state_began_not_the_last_post() -> None:
    paper = only(statuses=[status(NeedsInput(NeedsKind.QUESTION, "Which one?"), posted_ago=60, in_state_for=DAY + HOUR)])
    assert paper.flag is not None and paper.flag.level == "important"


def test_waiting_done_and_failed() -> None:
    waiting = only(statuses=[status(Waiting("Jon's review"))])
    assert (waiting.section, waiting.note_html) == ("agents", "Waiting on Jon&#x27;s review")
    done = only(statuses=[status(Done())])
    assert (done.section, done.tone, done.mute_groups) == ("agents", "done", ())
    failed = only(statuses=[status(Failed())])
    assert (failed.section, failed.tone) == ("needs_me", "failed")


def low_priority(update: StatusUpdate) -> StatusUpdate:
    """`update` as it is when its agent posts it with `priority: low`."""
    return replace(update, content=replace(update.content, priority="low"))


@pytest.mark.parametrize("state", [Working(), NeedsInput(NeedsKind.QUESTION, "Which one?"), Waiting("Jon"), Done(), Failed()])
def test_a_low_priority_update_is_a_contracted_line_in_low_priority_whatever_its_state(state: AgentState) -> None:
    desk = view(statuses=[low_priority(status(state))])
    (paper,) = papers_in(desk, "low_priority")
    assert (paper.minimised, paper.can_minimise, paper.priority_label) == (True, True, "Low priority")
    assert (paper.flag, paper.mute_groups, paper.can_put_away) == (None, (), True)
    assert desk.sections[-1].id == "low_priority"  # the bottom of the desk
    assert desk.tab_title == "Desk"


def test_a_low_priority_update_is_never_flagged_however_long_it_has_asked() -> None:
    asked_for = dict(posted_ago=5 * DAY, in_state_for=5 * DAY)
    normal = only(statuses=[status(NeedsInput(NeedsKind.QUESTION, "Which one?"), **asked_for)])
    assert (normal.section, normal.flag and normal.flag.level, normal.minimised) == ("needs_me", "urgent", False)
    low = only(statuses=[low_priority(status(NeedsInput(NeedsKind.QUESTION, "Which one?"), **asked_for))])
    assert (low.section, low.flag, low.tone, low.minimised) == ("low_priority", None, "", True)
    assert (low.volatile.wait_note, low.volatile.freshness) == ("", "asked 5 days ago")
    assert low.note_html == "Needs your answer: Which one?"  # it still says what it asks


def test_low_priority_updates_are_not_counted_among_the_papers_that_need_peter() -> None:
    desk = view(
        statuses=[
            low_priority(status(NeedsInput(NeedsKind.QUESTION, "?"), task="low-question")),
            low_priority(status(Failed(), task="low-failed")),
            status(NeedsInput(NeedsKind.QUESTION, "?"), task="question"),
        ]
    )
    assert [p.id for p in papers_in(desk, "needs_me")] == ["status:able-crane/question"]
    assert len(papers_in(desk, "low_priority")) == 2
    assert desk.tab_title == "(1) Desk"
    assert desk.count_label == "3 papers on the desk"  # they're on the desk, so that count has them


def test_peter_can_open_a_low_priority_update_and_put_it_away() -> None:
    update = low_priority(status(Done(), posted_ago=40))
    assert only(statuses=[update], prefs={"status:able-crane/t": PaperPrefs(minimised=False)}).minimised is False
    away = view(statuses=[update], prefs={"status:able-crane/t": PaperPrefs(put_away_at=NOW - 10)})
    assert (papers_in(away, "low_priority"), [p.id for p in away.put_away]) == ((), ["status:able-crane/t"])


def test_low_priority_updates_are_in_the_order_they_last_said_something_new() -> None:
    desk = view(
        statuses=[
            low_priority(status(Failed(), posted_ago=3 * HOUR, task="oldest")),
            low_priority(status(Done(), posted_ago=60, task="newest")),
            low_priority(status(NeedsInput(NeedsKind.QUESTION, "?"), posted_ago=HOUR, task="middle")),
        ]
    )
    assert [p.id.split("/")[1] for p in papers_in(desk, "low_priority")] == ["newest", "middle", "oldest"]


def test_only_a_low_priority_update_has_a_priority_label_and_it_is_part_of_the_fingerprint() -> None:
    update = status(Done())
    normal, low = only(statuses=[update]), only(statuses=[low_priority(update)])
    assert (normal.priority_label, normal.section) == ("", "agents")
    assert normal.fingerprint != low.fingerprint
    assert only(prs=[pr()]).priority_label == ""
    assert only(notes=[note()]).priority_label == ""


def test_an_earlier_revision_has_the_priority_label_if_it_was_low_priority_then() -> None:
    first = low_priority(status(Done(), posted_ago=HOUR))
    second = replace(status(Done(), posted_ago=60), revision=2)
    latest = only(statuses=[second])
    earlier = status_at_revision(latest, 2, first, NOW)
    assert (latest.priority_label, earlier.priority_label) == ("", "Low priority")
    assert (earlier.section, earlier.minimised) == ("agents", False)  # where the paper is now


def test_a_muted_paper_leaves_the_desk_until_the_mute_ends() -> None:
    prefs = {"pr:acme/widgets#412": PaperPrefs(muted_until=NOW + 52 * 60)}
    muted = view(prs=[pr()], prefs=prefs)
    assert [p for s in muted.sections for p in s.papers] == []
    assert [(m.id, m.label) for m in muted.muted] == [("pr:acme/widgets#412", "back in 52 min")]
    assert muted.count_label == "0 papers on the desk, 1 muted"
    back = view(prs=[pr()], prefs=prefs, now=NOW + 53 * 60)
    assert len(papers_in(back, "reviews")) == 1 and back.muted == ()


def test_a_paper_put_away_comes_back_when_it_changes() -> None:
    prefs = {"status:able-crane/t": PaperPrefs(put_away_at=NOW - 10)}
    assert papers_in(view(statuses=[status(Done(), posted_ago=40)], prefs=prefs), "agents") == ()
    assert len(papers_in(view(statuses=[status(Done(), posted_ago=5)], prefs=prefs), "agents")) == 1


def test_the_fingerprint_ignores_passing_time_but_not_real_changes() -> None:
    update = status(Working(), posted_ago=40)
    first = only(statuses=[update])
    later = only(statuses=[update], now=NOW + 30)
    assert first.volatile != later.volatile
    assert first.fingerprint == later.fingerprint
    minimised = only(statuses=[update], prefs={"status:able-crane/t": PaperPrefs(minimised=True)})
    assert minimised.fingerprint != first.fingerprint


def test_urgent_papers_come_first_and_needs_me_is_counted_in_the_tab() -> None:
    desk = view(
        statuses=[status(NeedsInput(NeedsKind.QUESTION, "?"), posted_ago=60)],
        prs=[pr(412, ready_ago=3 * DAY), pr(418, ready_ago=DAY + HOUR), pr(420, ready_ago=HOUR)],
    )
    assert [p.kind_label for p in papers_in(desk, "needs_me")] == ["PR #412", "Status update"]
    assert [p.kind_label for p in papers_in(desk, "reviews")] == ["PR #418", "PR #420"]
    assert desk.tab_title == "(2) Desk"


def test_a_failed_fetch_is_a_notice_and_the_old_prs_stay() -> None:
    snapshot = PrSnapshot(prs=(pr(),), fetched_at=NOW - 14 * 60, error="gh timed out after 20s")
    desk = build_view([], [], snapshot, {}, RULES, NOW, looked_at=None, action_log=ActionLog())
    assert desk.notices == ("Pull requests: gh timed out after 20s. PRs were last fetched 14 min ago.",)
    assert len(papers_in(desk, "reviews")) == 1


def test_my_notes_is_the_first_section_and_the_others_are_as_they_were() -> None:
    assert [(s.id, s.title) for s in view().sections] == [
        ("my_notes", "My notes"), ("needs_me", "Needs me"), ("reviews", "Reviews"), ("agents", "Agents at work"),
        ("low_priority", "Low priority"),
    ]


def test_a_note_is_an_open_paper_by_me_in_my_notes_that_can_be_edited() -> None:
    paper = only(notes=[note()])
    assert (paper.id, paper.kind, paper.section) == ("note:n1", "note", "my_notes")
    assert (paper.kind_label, paper.ownership, paper.ownership_label) == ("Note", "mine", "By me")
    assert (paper.title, paper.title_html, paper.lead_html) == ("Today", "Today", "<p>Ship <strong>notes</strong>.</p>")
    assert paper.editable_note == EditableNote(note_id="n1", text="# Today\n\nShip **notes**.")
    assert (paper.volatile.freshness, paper.volatile.freshness_tone, paper.volatile.age) == ("written 5 min ago", "idle", "5m")
    assert (paper.source_label, paper.agent_label) == ("", "")  # nobody's name on Peter's own paper


def test_a_note_can_be_minimised_put_away_and_muted_and_is_never_urgent() -> None:
    paper = only(notes=[note(written_ago=30 * DAY)])
    assert (paper.minimised, paper.can_minimise, paper.can_put_away) == (False, True, True)
    assert [group.default_option_id for group in paper.mute_groups] == ["1h", "1d"]
    assert (paper.flag, paper.tone) == (None, "")
    assert only(notes=[note()], prefs={"note:n1": PaperPrefs(minimised=True)}).minimised is True


def test_only_a_note_can_be_edited() -> None:
    assert only(statuses=[status(Working())]).editable_note is None
    assert only(prs=[pr(mine=True)]).editable_note is None


def test_a_note_put_away_stays_away_until_it_is_taken_out() -> None:
    away = view(notes=[note(written_ago=40)], prefs={"note:n1": PaperPrefs(put_away_at=NOW - 10)}, now=NOW + 30 * DAY)
    assert papers_in(away, "my_notes") == ()
    assert [(p.id, p.title, p.label) for p in away.put_away] == [("note:n1", "Today", "until you take it out")]
    assert away.count_label == "0 papers on the desk, 1 put away"


def test_a_muted_note_comes_back_when_its_mute_ends() -> None:
    prefs = {"note:n1": PaperPrefs(muted_until=NOW + HOUR)}
    muted = view(notes=[note(written_ago=40)], prefs=prefs)
    assert papers_in(muted, "my_notes") == ()
    assert [(p.id, p.title, p.label) for p in muted.muted] == [("note:n1", "Today", "back in 60 min")]
    assert [p.id for p in papers_in(view(notes=[note(written_ago=40)], prefs=prefs, now=NOW + HOUR), "my_notes")] == ["note:n1"]


def test_notes_are_in_the_order_they_were_first_written_newest_first() -> None:
    older_but_just_edited = note("old", "Old", written_ago=10, created_ago=DAY)
    newer = note("new", "New", written_ago=HOUR, created_ago=HOUR)
    assert [p.title for p in papers_in(view(notes=[older_but_just_edited, newer]), "my_notes")] == ["New", "Old"]


def test_a_notes_fingerprint_changes_with_its_text() -> None:
    first, content = note()
    assert only(notes=[(first, content)]).fingerprint == only(notes=[(first, content)], now=NOW + 60).fingerprint
    rewritten = replace(first, text="# Today\n\nShip notes and migrations.")
    assert only(notes=[(rewritten, content)]).fingerprint != only(notes=[(first, content)]).fingerprint


def test_a_status_update_and_a_note_say_which_revision_they_show_and_a_pull_request_has_none() -> None:
    first = only(statuses=[status(Working())])
    assert first.revision == ShownRevision(number=1, label="r1", is_latest=True, previous_number=None)
    third = only(statuses=[replace(status(Working()), revision=3)])
    assert third.revision == ShownRevision(number=3, label="r3", is_latest=True, previous_number=2)
    assert only(notes=[note()]).revision == ShownRevision(number=2, label="r2", is_latest=True, previous_number=1)
    assert only(prs=[pr()]).revision is None


def test_posting_the_same_content_again_changes_the_revision_but_not_the_fingerprint() -> None:
    update = status(Working())
    reposted = only(statuses=[replace(update, revision=2)])
    assert reposted.revision != only(statuses=[update]).revision
    assert reposted.fingerprint == only(statuses=[update]).fingerprint


def test_an_earlier_revision_of_a_status_update_says_what_it_said_then_and_offers_no_actions() -> None:
    latest = only(statuses=[replace(status(Done(), posted_ago=40), revision=3)])
    # It asked 3 days ago, which would be urgent if it were what the update says now.
    asked = replace(status(NeedsInput(NeedsKind.QUESTION, "Merge now?"), posted_ago=3 * DAY, tab_name="desk 1"), revision=1)
    paper = status_at_revision(latest, 3, asked, NOW)

    assert (paper.id, paper.title, paper.lead_html) == (latest.id, "Tests in progress", "<p>Lead.</p>")
    assert (paper.note_html, paper.agent_label) == ("Needs your answer: Merge now?", "able-crane · desk 1")
    assert paper.revision == ShownRevision(number=1, label="r1 of 3", is_latest=False, previous_number=None)
    assert (paper.volatile.freshness, paper.volatile.freshness_tone) == ("posted 3 days ago", "idle")
    assert (paper.volatile.age, paper.volatile.wait_note) == ("3d", "")
    assert (paper.flag, paper.tone) == (None, "")
    assert (paper.mute_groups, paper.can_put_away, paper.editable_note) == ((), False, None)
    assert (paper.section, paper.minimised, paper.can_minimise) == (latest.section, latest.minimised, latest.can_minimise)
    assert paper.fingerprint and paper.fingerprint != latest.fingerprint


def test_an_earlier_revision_keeps_the_tint_of_its_state_and_is_never_stale() -> None:
    latest = only(statuses=[replace(status(Working()), revision=4)])
    failed = status_at_revision(latest, 4, replace(status(Failed(), posted_ago=HOUR), revision=3), NOW)
    assert (failed.tone, failed.note_html, failed.revision.label) == ("failed", "Failed", "r3 of 4")
    working = status_at_revision(latest, 4, replace(status(Working(), posted_ago=HOUR), revision=2), NOW)
    assert (working.volatile.freshness, working.volatile.freshness_tone) == ("posted 60 min ago", "idle")
    assert working.revision.previous_number == 1


def test_an_earlier_revision_is_contracted_when_its_paper_is() -> None:
    contracted = only(
        statuses=[replace(status(Working()), revision=2)], prefs={"status:able-crane/t": PaperPrefs(minimised=True)}
    )
    assert status_at_revision(contracted, 2, status(Working()), NOW).minimised is True


def test_an_earlier_revision_of_a_note_cannot_be_edited_or_put_away() -> None:
    latest = only(notes=[note()], prefs={"note:n1": PaperPrefs(minimised=True)})
    first = Note(id="n1", revision=1, text="# Yesterday\n\nRest.", written_at=NOW - DAY, created_at=NOW - DAY)
    content = NoteContent(title="Yesterday", title_html="Yesterday", body_html="<p>Rest.</p>")
    paper = note_at_revision(latest, 2, first, content, NOW)

    assert (paper.id, paper.kind, paper.title, paper.lead_html) == ("note:n1", "note", "Yesterday", "<p>Rest.</p>")
    assert paper.revision == ShownRevision(number=1, label="r1 of 2", is_latest=False, previous_number=None)
    assert paper.volatile.freshness == "written 1 day ago"
    assert (paper.editable_note, paper.can_put_away, paper.mute_groups) == (None, False, ())
    assert (paper.minimised, paper.can_minimise) == (True, True)
    assert paper.fingerprint and paper.fingerprint != latest.fingerprint


def test_the_revisions_of_a_paper_are_listed_newest_first_with_their_titles_and_ages() -> None:
    first = replace(status(Working(), posted_ago=3 * HOUR), revision=1)
    second = replace(status(Done(), posted_ago=40), revision=2)
    second = replace(second, content=replace(second.content, headline="All green"))
    assert status_revision_options([first, second], NOW) == (
        RevisionOption(number=2, label="r2", title="All green", age_label="40s ago", is_latest=True),
        RevisionOption(number=1, label="r1", title="Tests in progress", age_label="3 hours ago", is_latest=False),
    )

    saved, content = note(written_ago=5 * 60)
    assert note_revision_options([(saved, content)], NOW) == (
        RevisionOption(number=2, label="r2", title="Today", age_label="5 min ago", is_latest=True),
    )
    assert status_revision_options([], NOW) == ()


# --- what changed since Peter's last look -------------------------------------


def changed_since_look(desk: DeskView) -> dict[str, bool]:
    return {paper.id: paper.changed_since_look for section in desk.sections for paper in section.papers}


def test_a_paper_is_marked_when_it_changed_or_arrived_after_the_last_look() -> None:
    looked_at = NOW - 10 * 60
    changed_before = status(Working(), posted_ago=15 * 60, task="before")
    changed_after = status(Working(), posted_ago=5 * 60, task="after")
    # Its agent posted the same content again 40 seconds ago: that says nothing new.
    reposted = replace(status(Working(), posted_ago=40, task="reposted"), changed_at=NOW - 15 * 60)
    snapshot = PrSnapshot(
        prs=(pr(412), pr(418), pr(420)),
        fetched_at=NOW,
        # 420 was on the desk before desk kept these times.
        first_fetched_at_by_paper_id={"pr:acme/widgets#412": NOW - 15 * 60, "pr:acme/widgets#418": NOW - 5 * 60},
    )
    written_after = note(written_ago=60, created_ago=60)

    desk = build_view([changed_before, changed_after, reposted], [written_after], snapshot, {}, RULES, NOW, looked_at, ActionLog())

    assert changed_since_look(desk) == {
        "status:able-crane/before": False,
        "status:able-crane/after": True,
        "status:able-crane/reposted": False,
        "pr:acme/widgets#412": False,
        "pr:acme/widgets#418": True,
        "pr:acme/widgets#420": False,
        "note:n1": False,  # Peter wrote it himself
    }


def test_nothing_is_marked_on_a_desk_peter_has_never_looked_at() -> None:
    snapshot = PrSnapshot(prs=(pr(),), fetched_at=NOW, first_fetched_at_by_paper_id={"pr:acme/widgets#412": NOW - 60})
    desk = build_view([status(Working())], [], snapshot, {}, RULES, NOW, looked_at=None, action_log=ActionLog())
    assert set(changed_since_look(desk).values()) == {False}


def test_the_mark_is_not_part_of_the_fingerprint() -> None:
    update = status(Working(), posted_ago=5 * 60)
    snapshot = PrSnapshot(prs=(), fetched_at=NOW)
    marked = build_view([update], [], snapshot, {}, RULES, NOW, looked_at=NOW - 10 * 60, action_log=ActionLog()).sections[3].papers[0]
    unmarked = build_view([update], [], snapshot, {}, RULES, NOW, looked_at=NOW - 60, action_log=ActionLog()).sections[3].papers[0]
    assert (marked.changed_since_look, unmarked.changed_since_look) == (True, False)
    assert marked.fingerprint == unmarked.fingerprint


def test_an_earlier_revision_is_marked_when_its_paper_is() -> None:
    update = status(Working(), posted_ago=5 * 60)
    snapshot = PrSnapshot(prs=(), fetched_at=NOW)
    latest = build_view([update], [], snapshot, {}, RULES, NOW, looked_at=NOW - 10 * 60, action_log=ActionLog()).sections[3].papers[0]
    earlier = status_at_revision(latest, 2, replace(update, posted_at=NOW - HOUR), NOW)
    assert earlier.changed_since_look is True


# --- the action log -----------------------------------------------------------


def view_with(action_log: ActionLog, statuses=()) -> DeskView:
    return build_view(list(statuses), [], PrSnapshot(prs=(), fetched_at=NOW), {}, RULES, NOW, looked_at=None, action_log=action_log)


def mute_action(muted_for: float, title: str = "Flame map legend", done_ago: float = HOUR) -> Action:
    done_at = NOW - done_ago
    change = PrefsChange("muted_until", before=None, after=done_at + muted_for)
    return Action(kind="mute", paper_id="status:able-crane/t", paper_title=title, done_at=done_at, changes=(change,))


def put_away_action(title: str, paper_id: str = "note:n1") -> Action:
    change = PrefsChange("put_away_at", before=None, after=NOW - HOUR)
    return Action(kind="put_away", paper_id=paper_id, paper_title=title, done_at=NOW - HOUR, changes=(change,))


def test_with_an_empty_action_log_there_is_nothing_to_undo_or_redo() -> None:
    desk = view_with(ActionLog())
    assert (desk.undo, desk.redo) == (None, None)


def test_undo_offers_the_last_action_done_and_redo_the_first_one_undone() -> None:
    log = ActionLog(
        done=(put_away_action("First"), put_away_action("Second", paper_id="note:n2")),
        undone=(put_away_action("Third", paper_id="note:n3"), put_away_action("Fourth")),
    )
    desk = view_with(log)
    assert desk.undo == ActionView(paper_id="note:n2", label="Undo: put away 'Second'", done_label="Put away 'Second'")
    assert desk.redo == ActionView(paper_id="note:n3", label="Redo: put away 'Third'", done_label="Put away 'Third'")


def test_a_mute_says_how_long_it_was_for() -> None:
    def undo_label(muted_for: float) -> str:
        undo = view_with(ActionLog(done=(mute_action(muted_for),))).undo
        assert undo is not None
        return undo.label

    assert undo_label(HOUR) == "Undo: mute 'Flame map legend' for 1 hour"
    assert undo_label(12 * HOUR) == "Undo: mute 'Flame map legend' for 12 hours"
    assert undo_label(14 * DAY) == "Undo: mute 'Flame map legend' for 14 days"
    # A time that's a duration after another isn't exact: the label is for the nearest second.
    assert undo_label(DAY + 2e-7) == "Undo: mute 'Flame map legend' for 1 day"
    # A duration that desk doesn't offer, as an older desk's log might have, still reads.
    assert undo_label(3 * HOUR) == "Undo: mute 'Flame map legend' for 3 hours"
    done = view_with(ActionLog(done=(mute_action(2 * DAY),))).undo
    assert done is not None and done.done_label == "Muted 'Flame map legend' for 2 days"


def test_an_action_reads_as_it_was_done_whatever_the_paper_is_now() -> None:
    # The status update has another headline now, and the mute ran out long ago.
    update = replace(status(Working()), content=replace(status(Working()).content, headline="Something else"))
    desk = view_with(ActionLog(done=(mute_action(HOUR, title="Tests in progress", done_ago=3 * DAY),)), statuses=[update])
    assert desk.sections[3].papers[0].title == "Something else"
    assert desk.undo == ActionView(
        paper_id="status:able-crane/t",
        label="Undo: mute 'Tests in progress' for 1 hour",
        done_label="Muted 'Tests in progress' for 1 hour",
    )


# --- desk choices ---------------------------------------------------------------

CHOICES = (Choice("Merge now"), Choice("Something else", send_text="Stop and wait; Peter will come to your pane."))
MERGE_NOW_LINE = '[desk] Peter chose "Merge now" on your status update t.'
SOMETHING_ELSE_LINE = (
    '[desk] Peter chose "Something else" on your status update t. Stop and wait; Peter will come to your pane.'
)


def offering(
    choices: tuple[Choice, ...] = CHOICES,
    pane_id: str | None = "w7:pF",
    attempt: ChoiceAttempt | None = None,
    revision: int = 1,
    agent_session_id: str | None = "session-1",
) -> StatusUpdate:
    """A status update that needs an answer and offers `choices`, with Peter's last press of one, if any."""
    update = status(NeedsInput(NeedsKind.QUESTION, "Merge now?"))
    return replace(
        update,
        content=replace(update.content, choices=choices),
        pane_id=pane_id,
        agent_session_id=agent_session_id,
        choice_attempt=attempt,
        revision=revision,
    )


def pressed(outcome: ChoiceOutcome, label: str = "Merge now", ago: float = 12) -> ChoiceAttempt:
    return ChoiceAttempt(label=label, attempted_at=NOW - ago, outcome=outcome)


def test_a_paper_that_offers_no_choices_has_no_desk_choice() -> None:
    assert only(statuses=[status(Working())]).desk_choice is None
    assert only(statuses=[status(Working())]).volatile.choice_outcome_label == ""
    assert only(prs=[pr()]).desk_choice is None
    assert only(notes=[note()]).desk_choice is None


def test_a_status_update_offers_its_choices_with_the_line_each_one_types() -> None:
    paper = only(statuses=[offering()])
    assert paper.desk_choice == DeskChoiceView(
        caption="Send able-crane one of these",
        choices=(
            ChoiceView(label="Merge now", delivery_line=MERGE_NOW_LINE, send_text="", is_chosen=False),
            ChoiceView(
                label="Something else",
                delivery_line=SOMETHING_ELSE_LINE,
                # What the agent asked to have sent with the choice, for the paper to show under the buttons.
                send_text="Stop and wait; Peter will come to your pane.",
                is_chosen=False,
            ),
        ),
        can_choose=True,
        problem="",
    )
    assert paper.volatile.choice_outcome_label == ""
    # Choices go with any state, and don't move the paper.
    working = status(Working())
    working = replace(
        working, content=replace(working.content, choices=CHOICES), pane_id="w7:pF", agent_session_id="session-1"
    )
    assert only(statuses=[working]).desk_choice == paper.desk_choice
    assert only(statuses=[working]).section == "agents"


def test_choices_posted_outside_herdr_cannot_be_pressed_and_the_paper_says_why() -> None:
    desk_choice = only(statuses=[offering(pane_id=None)]).desk_choice
    assert desk_choice is not None
    assert [choice.label for choice in desk_choice.choices] == ["Merge now", "Something else"]
    assert desk_choice.can_choose is False
    assert desk_choice.problem == "able-crane posted this outside herdr, so there's no pane to deliver a choice to."


def test_choices_posted_without_the_agents_session_cannot_be_pressed_and_the_paper_says_why() -> None:
    # A status update from before desk kept the session, or one whose `desk post` couldn't ask herdr for it.
    desk_choice = only(statuses=[offering(agent_session_id=None)]).desk_choice
    assert desk_choice is not None
    assert [choice.label for choice in desk_choice.choices] == ["Merge now", "Something else"]
    assert desk_choice.can_choose is False
    assert desk_choice.problem == (
        "desk doesn't know which session of able-crane posted this, "
        "so it can't tell whether that session is the one in the pane now."
    )


def test_the_text_a_choice_sends_is_shown_as_it_is_typed() -> None:
    choices = (Choice("Go on", send_text="Do it\tnow \x1b[2J please\n"),)
    desk_choice = only(statuses=[offering(choices=choices)]).desk_choice
    assert desk_choice is not None
    assert desk_choice.choices[0].send_text == "Do it now [2J please"
    assert desk_choice.choices[0].delivery_line.endswith(". Do it now [2J please")


def test_a_delivered_choice_is_marked_and_no_other_can_be_pressed() -> None:
    paper = only(statuses=[offering(attempt=pressed(Delivered()))])
    assert paper.desk_choice is not None
    assert [(choice.label, choice.is_chosen) for choice in paper.desk_choice.choices] == [
        ("Merge now", True), ("Something else", False),
    ]
    assert (paper.desk_choice.can_choose, paper.desk_choice.problem) == (False, "")
    assert paper.volatile.choice_outcome_label == 'You chose "Merge now" · delivered 12s ago'
    later = only(statuses=[offering(attempt=pressed(Delivered()))], now=NOW + 3 * HOUR)
    assert later.volatile.choice_outcome_label == 'You chose "Merge now" · delivered 3 hours ago'
    # Passing time isn't a change to the paper. Choosing is.
    assert later.fingerprint == paper.fingerprint
    assert paper.fingerprint != only(statuses=[offering()]).fingerprint


@pytest.mark.parametrize(
    ("outcome", "problem"),
    [
        (AgentNotWaiting("working"), "Not delivered: able-crane is busy. Try again when it's waiting."),
        (
            AgentNotWaiting("blocked"),
            "Not delivered: able-crane is asking something in its pane. Answer it there, then try again.",
        ),
        (
            AgentNotWaiting("unknown"),
            "Not delivered: herdr can't see able-crane waiting for input in its pane. It may have exited.",
        ),
        (
            # Only with a config that doesn't deliver to an agent herdr reports as idle.
            AgentNotWaiting("idle"),
            "Not delivered: herdr reports able-crane as idle, and this desk's config doesn't deliver to an agent in that status.",
        ),
        (PaneClosed(), "Not delivered: able-crane's pane is closed."),
        (AnotherSession(), "Not delivered: another session is in able-crane's pane now."),
        (DeliveryFailed("herdr didn't answer within 2 seconds"), "Not delivered: herdr didn't answer within 2 seconds."),
        (
            Superseded(),
            'Not delivered: able-crane posted again after it offered "Merge now". These are its choices now.',
        ),
    ],
)
def test_a_choice_that_was_not_delivered_says_why_and_can_be_pressed_again(outcome: ChoiceOutcome, problem: str) -> None:
    paper = only(statuses=[offering(attempt=pressed(outcome))])
    assert paper.desk_choice is not None
    assert paper.desk_choice.problem == problem
    assert paper.desk_choice.can_choose is True
    assert not any(choice.is_chosen for choice in paper.desk_choice.choices)
    assert paper.volatile.choice_outcome_label == 'Tried "Merge now" 12s ago'


@pytest.mark.parametrize(
    ("outcome", "problem"),
    [
        (
            NotConfirmed(),
            "Typed into able-crane's pane, but desk couldn't confirm able-crane started on it. Look at its pane.",
        ),
        (
            NotEntered("the line was typed into the pane, but Enter wasn't pressed (herdr said: no)"),
            "Not entered: the line was typed into the pane, but Enter wasn't pressed (herdr said: no). "
            "Look at able-crane's pane.",
        ),
    ],
)
def test_once_the_line_is_typed_no_choice_can_be_pressed_on_that_revision_again(outcome: ChoiceOutcome, problem: str) -> None:
    paper = only(statuses=[offering(attempt=pressed(outcome))])
    assert paper.desk_choice is not None
    assert paper.desk_choice.problem == problem
    # A second press would type the whole line into the pane again.
    assert paper.desk_choice.can_choose is False
    assert not any(choice.is_chosen for choice in paper.desk_choice.choices)
    assert paper.volatile.choice_outcome_label == 'Tried "Merge now" 12s ago'


def test_a_choice_from_before_the_agent_posted_again_is_reported_on_a_revision_that_offers_none() -> None:
    paper = only(statuses=[offering(choices=(), attempt=pressed(Superseded()), revision=2)])
    assert paper.desk_choice == DeskChoiceView(
        caption="Send able-crane one of these",
        choices=(),
        can_choose=True,
        problem='Not delivered: able-crane posted again after it offered "Merge now".',
    )


def test_an_earlier_revision_does_not_offer_its_choices_but_says_which_one_was_chosen() -> None:
    latest = only(statuses=[replace(status(Done()), revision=3)])
    chosen_on = status_at_revision(latest, 3, offering(attempt=pressed(Delivered(), ago=2 * HOUR), revision=2), NOW)
    assert chosen_on.desk_choice == DeskChoiceView(caption="", choices=(), can_choose=False, problem="")
    assert chosen_on.volatile.choice_outcome_label == 'You chose "Merge now" · delivered 2 hours ago'

    for not_chosen_on in (offering(revision=1), offering(attempt=pressed(PaneClosed()), revision=1)):
        paper = status_at_revision(latest, 3, not_chosen_on, NOW)
        assert (paper.desk_choice, paper.volatile.choice_outcome_label) == (None, "")


def test_the_line_that_is_typed_says_where_it_is_from_and_ends_with_the_text_to_send() -> None:
    key = StatusKey("able-crane", "fix-flaky-auth-test")
    assert delivery_line(key, Choice("Merge now")) == (
        '[desk] Peter chose "Merge now" on your status update fix-flaky-auth-test.'
    )
    assert delivery_line(key, Choice("Something else", send_text="Stop and wait.")) == (
        '[desk] Peter chose "Something else" on your status update fix-flaky-auth-test. Stop and wait.'
    )


@pytest.mark.parametrize(
    "unsafe",
    [
        "Merge\nrm -rf ~",  # a newline would enter the line early
        "Merge\r\nnow",
        "Merge\x1b[2Jnow",  # an escape sequence
        "Merge\x03now\x04",  # Ctrl+C, Ctrl+D
        "Merge\tnow\x7f\x08",  # Tab completes in a shell; Delete and Backspace rub out
        "Merge\u2028now\u2029",  # Unicode's line and paragraph separators
        "Merge\u202enow\u200b",  # a right-to-left override and a zero-width space
    ],
)
def test_the_line_is_one_line_of_printable_text_whatever_the_agent_wrote(unsafe: str) -> None:
    key = StatusKey("able-crane", "fix-auth")
    for line in (delivery_line(key, Choice(unsafe)), delivery_line(key, Choice("Other", send_text=unsafe))):
        assert line.isprintable()
        assert line.startswith("[desk] Peter chose ")
        assert "  " not in line  # what was taken out leaves one space, not a gap
    assert delivery_line(key, Choice("Merge\x1b[2J\n now")) == (
        '[desk] Peter chose "Merge [2J now" on your status update fix-auth.'
    )


# --- the priority Peter chooses ---------------------------------------------------

STATUS_ID = "status:able-crane/t"


def with_priority(priority: str | None, **prefs) -> dict[str, PaperPrefs]:
    """The prefs of the one status update, with the priority Peter chose for it."""
    return {STATUS_ID: PaperPrefs(priority=priority, **prefs)}


@pytest.mark.parametrize("state", [Working(), Waiting(on="CI"), Done(), Failed(), NeedsInput(NeedsKind.QUESTION, "?")])
def test_an_update_peter_made_urgent_is_flagged_and_needs_him_whatever_its_state(state: AgentState) -> None:
    paper = only(statuses=[status(state)], prefs=with_priority("urgent", minimised=True))
    assert (paper.section, paper.flag, paper.tone) == ("needs_me", Flag("urgent", "URGENT"), "urgent")
    assert (paper.minimised, paper.can_minimise) == (False, False)  # like any urgent paper
    assert paper.volatile.wait_note == ""  # nothing was ignored
    assert paper.priority_label == ""


def test_an_update_peter_made_urgent_comes_before_one_that_only_needs_an_answer() -> None:
    desk = view(
        statuses=[
            status(NeedsInput(NeedsKind.QUESTION, "?"), task="asks"),
            status(Working(), task="t"),
            status(Failed(), task="failed"),
        ],
        prefs=with_priority("urgent"),
    )
    assert [p.id.split("/")[1] for p in papers_in(desk, "needs_me")] == ["t", "failed", "asks"]
    assert desk.tab_title == "(3) Desk"


def test_an_update_peter_made_low_priority_reads_like_one_its_agent_posted_as_low_priority() -> None:
    asked_long_ago = status(NeedsInput(NeedsKind.QUESTION, "Which one?"), posted_ago=5 * DAY)
    paper = only(statuses=[asked_long_ago], prefs=with_priority("low"))
    assert (paper.section, paper.flag, paper.tone, paper.minimised) == ("low_priority", None, "", True)
    assert (paper.priority_label, paper.mute_groups) == ("Low priority", ())


def test_peters_priority_stands_over_what_the_agent_says() -> None:
    posted_low = low_priority(status(Done()))
    assert only(statuses=[posted_low]).section == "low_priority"
    normal = only(statuses=[posted_low], prefs=with_priority("normal"))
    assert (normal.section, normal.priority_label, normal.minimised) == ("agents", "", False)
    assert only(statuses=[posted_low], prefs=with_priority("urgent")).section == "needs_me"


@pytest.mark.parametrize(
    ("posted_low", "peters", "selected"),
    [(False, None, "normal"), (True, None, "low"), (False, "urgent", "urgent"), (True, "normal", "normal"), (False, "low", "low")],
)
def test_a_status_update_lists_the_three_priorities_with_its_own_selected(
    posted_low: bool, peters: str | None, selected: str
) -> None:
    update = low_priority(status(Working())) if posted_low else status(Working())
    paper = only(statuses=[update], prefs=with_priority(peters))
    assert [(option.id, option.label, option.short_label) for option in paper.priority_options] == [
        ("urgent", "Urgent", "Urgent"), ("normal", "Normal", "Normal"), ("low", "Low priority", "Low"),
    ]
    assert [option.id for option in paper.priority_options if option.selected] == [selected]


def test_only_the_latest_revision_of_a_status_update_lists_priorities() -> None:
    assert only(prs=[pr()]).priority_options == ()
    assert only(notes=[note()]).priority_options == ()
    first = status(Done(), posted_ago=HOUR)
    latest = only(statuses=[replace(status(Working()), revision=2)], prefs=with_priority("low"))
    earlier = status_at_revision(latest, 2, first, NOW)
    assert latest.priority_options and earlier.priority_options == ()
    # The paper stays where its priority puts it. The label is the revision's own, and it wasn't posted as low priority.
    assert (earlier.section, earlier.minimised, earlier.priority_label) == ("low_priority", True, "")


def test_the_priority_is_part_of_the_fingerprint() -> None:
    update = status(Working())
    fingerprints = {only(statuses=[update], prefs=with_priority(p)).fingerprint for p in (None, "urgent", "low")}
    assert len(fingerprints) == 3


@pytest.mark.parametrize(
    ("chosen", "agents", "changes"),
    [
        ("urgent", "normal", {"priority": "urgent"}),
        ("normal", "low", {"priority": "normal"}),
        ("low", "normal", {"priority": "low", "minimised": None}),
        # Choosing what the agent says takes Peter's own priority off.
        ("normal", "normal", {"priority": None}),
        ("low", "low", {"priority": None, "minimised": None}),
    ],
)
def test_what_choosing_a_priority_changes_in_the_papers_prefs(chosen: str, agents: str, changes: dict) -> None:
    assert prefs_for_priority(chosen, agents) == changes


# --- marks ---------------------------------------------------------------------


def test_the_line_that_asks_for_an_explanation_is_one_line_and_cuts_a_long_quote_short() -> None:
    from desk.papers import MAX_PANE_LINE_QUOTE_CHARACTERS, explain_request_line

    key = StatusKey("vivid-ibis", "flame-legend")
    assert explain_request_line(key, 3, "the same\nduration\tbuckets") == (
        "[desk] Peter asked you to explain part of your status update flame-legend (r3): "
        '"the same duration buckets". Explain it in chat. Don\'t post a status update for it.'
    )
    long_line = explain_request_line(key, 1, "word " * 200)
    quoted = long_line.split('"')[1]
    assert len(quoted) <= MAX_PANE_LINE_QUOTE_CHARACTERS and quoted.endswith("...")


def test_a_mark_says_when_it_was_made_in_the_desks_time_zone() -> None:
    from datetime import datetime, timezone

    from desk.papers import _day_and_time

    now = datetime(2026, 12, 14, 9, 30, tzinfo=timezone.utc).timestamp()
    assert _day_and_time(now - 3600, now, timezone.utc) == "today 08:30"
    assert _day_and_time(now - 12 * 3600, now, timezone.utc) == "yesterday 21:30"
    assert _day_and_time(now - 3 * 86400, now, timezone.utc) == "Fri 11 Dec 09:30"
