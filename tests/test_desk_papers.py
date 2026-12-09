"""desk: the rules for where each paper sits and how it reads, at a fixed time."""

from __future__ import annotations

from dataclasses import replace

from desk.domain import (
    AgentState,
    Done,
    Failed,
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
from desk.papers import PaperView, Rules, UrgencyRule, build_view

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


def view(statuses=(), prs=(), prefs=None, rules: Rules = RULES, now: float = NOW):
    return build_view(list(statuses), PrSnapshot(prs=tuple(prs), fetched_at=NOW), prefs or {}, rules, now)


def only(statuses=(), prs=(), prefs=None, rules: Rules = RULES, now: float = NOW) -> PaperView:
    papers = [p for s in view(statuses, prs, prefs, rules, now).sections for p in s.papers]
    assert len(papers) == 1
    return papers[0]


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


def test_a_muted_paper_leaves_the_desk_until_the_mute_ends() -> None:
    prefs = {"pr:acme/widgets#412": PaperPrefs(muted_until=NOW + 52 * 60)}
    muted = view(prs=[pr()], prefs=prefs)
    assert [p for s in muted.sections for p in s.papers] == []
    assert [(m.id, m.label) for m in muted.muted] == [("pr:acme/widgets#412", "back in 52 min")]
    assert muted.count_label == "0 papers on the desk, 1 muted"
    back = view(prs=[pr()], prefs=prefs, now=NOW + 53 * 60)
    assert len(back.sections[1].papers) == 1 and back.muted == ()


def test_a_paper_put_away_comes_back_when_it_changes() -> None:
    prefs = {"status:able-crane/t": PaperPrefs(put_away_at=NOW - 10)}
    assert view(statuses=[status(Done(), posted_ago=40)], prefs=prefs).sections[2].papers == ()
    assert len(view(statuses=[status(Done(), posted_ago=5)], prefs=prefs).sections[2].papers) == 1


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
    assert [p.kind_label for p in desk.sections[0].papers] == ["PR #412", "Status update"]
    assert [p.kind_label for p in desk.sections[1].papers] == ["PR #418", "PR #420"]
    assert desk.tab_title == "(2) Desk"


def test_a_failed_fetch_is_a_notice_and_the_old_prs_stay() -> None:
    snapshot = PrSnapshot(prs=(pr(),), fetched_at=NOW - 14 * 60, error="gh timed out after 20s")
    desk = build_view([], snapshot, {}, RULES, NOW)
    assert desk.notices == ("GitHub: gh timed out after 20s. PRs were last fetched 14 min ago.",)
    assert len(desk.sections[1].papers) == 1
