"""How the history reads: what Peter did on the desk, counted and listed.

The history is every `HistoryEvent` the store has. This turns them into a view
that a client only prints: the counts by what he did, by day and by paper, and
the latest events as sentences.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, tzinfo
from typing import Literal, cast, get_args

from . import papers
from .domain import ActionKind, HistoryEvent, HistoryKind

PaperKind = Literal["status", "pr", "note"]
_ACTION_KINDS: frozenset[str] = frozenset(get_args(ActionKind))
# What each kind of event is called where they're counted, in the order that breaks a tie.
_KIND_LABELS: dict[HistoryKind, str] = {
    "look": "Looked at the desk",
    "expand": "Expanded a paper",
    "contract": "Contracted a paper",
    "put_away": "Put a paper away",
    "take_out": "Took a paper out",
    "mute": "Muted a paper",
    "unmute": "Unmuted a paper",
    "choose": "Pressed a desk choice",
    "kick": "Kicked an agent",
    "explain": "Asked an agent to explain",
    "pay_grade": "Marked text below my pay grade",
    "write_note": "Wrote a note",
    "rewrite_note": "Edited a note",
    "make_urgent": "Made a paper urgent",
    "make_normal": "Made a paper normal priority",
    "make_low_priority": "Made a paper low priority",
    "undo": "Undid an action",
    "redo": "Redid an action",
    "explain_again": "Asked again for an explanation",
    "comment_mark": "Commented on marked text",
    "remove_mark": "Removed a mark",
}
_PAPER_KIND_LABELS: dict[PaperKind, str] = {"status": "Status update", "pr": "Pull request", "note": "Note"}
MOST_USED_PAPER_COUNT = 10
# How many characters of a mark's text its sentence in the history quotes, at most.
_HISTORY_QUOTE_CHARACTERS = 60


@dataclass(frozen=True)
class HistoryCount:
    """How many times Peter did one kind of thing, and to which kinds of paper."""

    kind: HistoryKind
    label: str  # "Put a paper away"
    count: int
    # A look isn't done to a paper, so its three are 0.
    status_count: int
    pr_count: int
    note_count: int


@dataclass(frozen=True)
class HistoryDay:
    label: str  # "Fri 11 Dec 2026"
    event_count: int
    counts: tuple[HistoryCount, ...]  # the most frequent first


@dataclass(frozen=True)
class HistoryPaper:
    """A paper, with how many of the events were done to it."""

    paper_id: str
    kind_label: str  # "Pull request"
    title: str  # as it was at the latest of them
    event_count: int


@dataclass(frozen=True)
class HistoryLine:
    """One event, as a line to read."""

    at_label: str  # "Fri 11 Dec 17:35"
    text: str  # "Put away 'Flame map legend'"
    paper_id: str | None


@dataclass(frozen=True)
class HistoryView:
    event_count: int
    since_label: str  # the day of the first event: "Thu 10 Dec 2026". "" when there's none.
    counts: tuple[HistoryCount, ...]  # the most frequent first
    days: tuple[HistoryDay, ...]  # the latest first; a day with no event isn't there
    most_used_papers: tuple[HistoryPaper, ...]  # the most events first, up to MOST_USED_PAPER_COUNT
    latest: tuple[HistoryLine, ...]  # the latest first


def build_view(events: Sequence[HistoryEvent], latest_count: int, timezone: tzinfo | None) -> HistoryView:
    """`events` is the whole history, oldest first. `latest_count` is how many of the latest to list.

    Days and times are in `timezone`. None: this machine's.
    """
    days: dict[str, list[HistoryEvent]] = {}
    for event in events:
        days.setdefault(_day_label(_local(event.at, timezone)), []).append(event)
    return HistoryView(
        event_count=len(events),
        since_label=next(iter(days), ""),
        counts=_counts(events),
        days=tuple(
            HistoryDay(label=label, event_count=len(in_day), counts=_counts(in_day))
            for label, in_day in reversed(days.items())
        ),
        most_used_papers=_most_used_papers(events),
        latest=tuple(
            HistoryLine(at_label=_time_label(_local(event.at, timezone)), text=_sentence(event), paper_id=event.paper_id)
            for event in reversed(events[max(len(events) - latest_count, 0) :])
        ),
    )


def _counts(events: Iterable[HistoryEvent]) -> tuple[HistoryCount, ...]:
    by_kind: Counter[HistoryKind] = Counter()
    by_kind_and_paper_kind: Counter[tuple[HistoryKind, PaperKind]] = Counter()
    for event in events:
        by_kind[event.kind] += 1
        paper_kind = _paper_kind(event.paper_id)
        if paper_kind:
            by_kind_and_paper_kind[event.kind, paper_kind] += 1
    order = list(_KIND_LABELS)
    return tuple(
        HistoryCount(
            kind=kind,
            label=_KIND_LABELS[kind],
            count=count,
            status_count=by_kind_and_paper_kind[kind, "status"],
            pr_count=by_kind_and_paper_kind[kind, "pr"],
            note_count=by_kind_and_paper_kind[kind, "note"],
        )
        for kind, count in sorted(by_kind.items(), key=lambda item: (-item[1], order.index(item[0])))
    )


def _most_used_papers(events: Iterable[HistoryEvent]) -> tuple[HistoryPaper, ...]:
    event_count: Counter[str] = Counter()
    title: dict[str, str] = {}
    for event in events:
        if event.paper_id is not None:
            event_count[event.paper_id] += 1
            title[event.paper_id] = event.paper_title or ""  # the latest one stays
    return tuple(
        HistoryPaper(
            paper_id=paper_id,
            kind_label=_PAPER_KIND_LABELS[_paper_kind(paper_id) or "status"],
            title=title[paper_id],
            event_count=count,
        )
        # `most_common` keeps the order they were first seen in where two have as many.
        for paper_id, count in event_count.most_common(MOST_USED_PAPER_COUNT)
    )


def _paper_kind(paper_id: str | None) -> PaperKind | None:
    """A paper id starts with its kind: "status:able-crane/fix-auth", "pr:acme/widgets#7", "note:6fe8"."""
    kind = (paper_id or "").partition(":")[0]
    return cast(PaperKind, kind) if kind in _PAPER_KIND_LABELS else None


def _sentence(event: HistoryEvent) -> str:
    title = event.paper_title or ""
    paper = f"'{title}'"
    detail = event.detail
    if event.kind in _ACTION_KINDS:
        seconds = detail.get("seconds")
        muted_for_seconds = seconds if isinstance(seconds, int) else None
        return papers.action_phrases(cast(ActionKind, event.kind), title, muted_for_seconds)[1]
    match event.kind:
        case "undo" | "redo":
            to_do = papers.action_phrases(cast(ActionKind, detail["action"]), title, None)[0]
            return f"{'Undid' if event.kind == 'undo' else 'Redid'}: {to_do}"
        case "choose":
            outcome = "" if detail.get("delivered") else " (not delivered)"
            return f'Chose "{detail["label"]}" on {paper}{outcome}'
        case "kick":
            outcome = "" if detail.get("delivered") else " (not delivered)"
            return f"Kicked the agent of {paper}{outcome}"
        case "write_note":
            return f"Wrote the note {paper}"
        case "rewrite_note":
            return f"Edited the note {paper} (r{detail['revision']})"
        case "look":
            return "Looked at the desk"
        case "explain" | "explain_again":
            again = " again" if event.kind == "explain_again" else ""
            outcome = "" if detail.get("delivered") else " (not delivered)"
            return f"Asked{again} for an explanation of {_quote(detail)} on {paper} (r{detail['revision']}){outcome}"
        case "pay_grade":
            return f"Marked {_quote(detail)} on {paper} (r{detail['revision']}) as below my pay grade"
        case "comment_mark":
            comment = detail.get("comment")
            if not comment:
                return f"Cleared the comment on {_quote(detail)} on {paper}"
            return f'Commented on {_quote(detail)} on {paper}: "{comment}"'
        case "remove_mark":
            return f"Removed the mark on {_quote(detail)} from {paper} (r{detail['revision']})"
    raise ValueError(f"unknown kind of history event {event.kind!r}")


def _quote(detail: Mapping[str, str | int | bool]) -> str:
    """The text a mark marks, in quotes, cut short if it's long."""
    quote = " ".join(str(detail["quote"]).split())
    if len(quote) > _HISTORY_QUOTE_CHARACTERS:
        quote = quote[: _HISTORY_QUOTE_CHARACTERS - 1].rstrip() + "…"
    return f"“{quote}”"


def _local(at: float, timezone: tzinfo | None) -> datetime:
    return datetime.fromtimestamp(at, timezone)


def _day_label(time: datetime) -> str:
    return f"{time:%a} {time.day} {time:%b %Y}"


def _time_label(time: datetime) -> str:
    return f"{time:%a} {time.day} {time:%b %H:%M}"
