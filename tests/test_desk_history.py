"""desk: how the history reads. No I/O: events in, a view out."""

from __future__ import annotations

from datetime import UTC, timedelta, timezone

from desk.domain import HistoryEvent
from desk.history import MOST_USED_PAPER_COUNT, HistoryCount, build_view

DAY = 86400.0
# Thursday 10 December 2026, 09:00 UTC.
THURSDAY = 1796893200.0
FRIDAY = THURSDAY + DAY
STATUS = ("status:able-crane/fix-auth", "Flame map legend")
PR = ("pr:acme/widgets#7", "Add retry")
NOTE = ("note:6fe8", "Today")


def event(kind: str, at: float, paper: tuple[str, str] | None = None, **detail: str | int | bool) -> HistoryEvent:
    paper_id, paper_title = paper or (None, None)
    return HistoryEvent(kind=kind, at=at, paper_id=paper_id, paper_title=paper_title, detail=detail)  # type: ignore[arg-type]


def test_an_empty_history_has_no_counts_and_no_day() -> None:
    view = build_view([], latest_count=10, timezone=UTC)
    assert (view.event_count, view.since_label) == (0, "")
    assert (view.counts, view.days, view.most_used_papers, view.latest) == ((), (), (), ())


def test_events_are_counted_by_what_was_done_and_by_the_kind_of_paper() -> None:
    events = [
        event("look", THURSDAY),
        event("expand", THURSDAY + 1, PR),
        event("expand", THURSDAY + 2, STATUS),
        event("expand", THURSDAY + 3, PR),
        event("put_away", THURSDAY + 4, NOTE),
        event("look", THURSDAY + 5),
        event("look", THURSDAY + 6),
    ]
    view = build_view(events, latest_count=0, timezone=UTC)
    assert view.event_count == 7
    # The most frequent first. A look isn't done to a paper.
    assert view.counts == (
        HistoryCount("look", "Looked at the desk", count=3, status_count=0, pr_count=0, note_count=0),
        HistoryCount("expand", "Expanded a paper", count=3, status_count=1, pr_count=2, note_count=0),
        HistoryCount("put_away", "Put a paper away", count=1, status_count=0, pr_count=0, note_count=1),
    )


def test_days_are_the_latest_first_with_their_own_counts_and_since_is_the_first_day() -> None:
    events = [
        event("write_note", THURSDAY, NOTE, revision=1),
        event("contract", THURSDAY + 60, PR),
        event("contract", FRIDAY, PR),
        event("contract", FRIDAY + 60, STATUS),
        event("look", FRIDAY + 3 * DAY),
    ]
    view = build_view(events, latest_count=0, timezone=UTC)
    assert view.since_label == "Thu 10 Dec 2026"
    # Saturday and Sunday had no event, so they aren't listed.
    assert [(day.label, day.event_count) for day in view.days] == [
        ("Mon 14 Dec 2026", 1), ("Fri 11 Dec 2026", 2), ("Thu 10 Dec 2026", 2),
    ]
    friday = view.days[1]
    assert friday.counts == (HistoryCount("contract", "Contracted a paper", 2, status_count=1, pr_count=1, note_count=0),)


def test_a_day_is_a_day_in_the_time_zone_asked_for() -> None:
    late_on_thursday_in_utc = THURSDAY + 14.5 * 3600  # 23:30 UTC
    events = [event("look", late_on_thursday_in_utc)]
    assert build_view(events, 1, UTC).latest[0].at_label == "Thu 10 Dec 23:30"
    one_hour_ahead = build_view(events, 1, timezone(timedelta(hours=1)))
    assert (one_hour_ahead.days[0].label, one_hour_ahead.latest[0].at_label) == ("Fri 11 Dec 2026", "Fri 11 Dec 00:30")


def test_the_papers_with_the_most_done_to_them_come_first_under_their_latest_title() -> None:
    events = [
        event("expand", THURSDAY, PR),
        event("put_away", THURSDAY + 1, NOTE),
        event("contract", THURSDAY + 2, PR),
        event("look", THURSDAY + 3),
        event("rewrite_note", THURSDAY + 4, (NOTE[0], "Tomorrow"), revision=2),
        event("mute", THURSDAY + 5, PR, seconds=3600),
        event("expand", THURSDAY + 6, STATUS),
    ]
    view = build_view(events, latest_count=0, timezone=UTC)
    assert [(paper.event_count, paper.kind_label, paper.title, paper.paper_id) for paper in view.most_used_papers] == [
        (3, "Pull request", "Add retry", PR[0]),
        (2, "Note", "Tomorrow", NOTE[0]),
        (1, "Status update", "Flame map legend", STATUS[0]),
    ]


def test_only_so_many_papers_are_listed() -> None:
    events = [event("expand", THURSDAY + n, (f"pr:acme/widgets#{n}", f"PR {n}")) for n in range(MOST_USED_PAPER_COUNT + 3)]
    assert len(build_view(events, latest_count=0, timezone=UTC).most_used_papers) == MOST_USED_PAPER_COUNT


def test_the_latest_events_are_listed_newest_first_as_sentences() -> None:
    events = [
        event("look", THURSDAY),
        event("mute", THURSDAY + 60, PR, seconds=6 * 3600),
        event("mute", THURSDAY + 120, PR),  # how long for isn't known
        event("unmute", THURSDAY + 180, PR),
        event("contract", THURSDAY + 240, STATUS),
        event("expand", THURSDAY + 300, STATUS),
        event("put_away", THURSDAY + 360, STATUS),
        event("take_out", THURSDAY + 420, STATUS),
        event("make_urgent", THURSDAY + 480, STATUS),
        event("make_normal", THURSDAY + 540, STATUS),
        event("make_low_priority", THURSDAY + 600, STATUS),
        event("undo", THURSDAY + 660, STATUS, action="make_low_priority"),
        event("redo", THURSDAY + 720, STATUS, action="make_low_priority"),
        event("choose", THURSDAY + 780, STATUS, label="Merge now", revision=3, delivered=True),
        event("choose", THURSDAY + 840, STATUS, label="Wait for Jon", revision=4, delivered=False),
        event("write_note", THURSDAY + 900, NOTE, revision=1),
        event("rewrite_note", THURSDAY + 960, NOTE, revision=2),
    ]
    view = build_view(events, latest_count=len(events), timezone=UTC)
    assert [line.text for line in reversed(view.latest)] == [
        "Looked at the desk",
        "Muted 'Add retry' for 6 hours",
        "Muted 'Add retry'",
        "Unmuted 'Add retry'",
        "Contracted 'Flame map legend'",
        "Expanded 'Flame map legend'",
        "Put away 'Flame map legend'",
        "Took out 'Flame map legend'",
        "Made 'Flame map legend' urgent",
        "Made 'Flame map legend' normal priority",
        "Made 'Flame map legend' low priority",
        "Undid: make 'Flame map legend' low priority",
        "Redid: make 'Flame map legend' low priority",
        "Chose \"Merge now\" on 'Flame map legend'",
        "Chose \"Wait for Jon\" on 'Flame map legend' (not delivered)",
        "Wrote the note 'Today'",
        "Edited the note 'Today' (r2)",
    ]
    assert (view.latest[0].at_label, view.latest[0].paper_id) == ("Thu 10 Dec 09:16", NOTE[0])
    assert (view.latest[-1].at_label, view.latest[-1].paper_id) == ("Thu 10 Dec 09:00", None)

    # Only as many as were asked for, and they're the latest.
    two = build_view(events, latest_count=2, timezone=UTC)
    assert [line.text for line in two.latest] == ["Edited the note 'Today' (r2)", "Wrote the note 'Today'"]
    assert two.event_count == len(events)  # the counts are still of the whole history
