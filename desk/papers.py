"""The rules of the desk: what's on it, where each paper sits, and how it reads.

Pure functions of the stored things and the time, so the page only has to
draw what it's given.
"""

from __future__ import annotations

import hashlib
import json
from html import escape
from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Literal, get_args

from . import marking
from .domain import (
    Action,
    ActionKind,
    ActionLog,
    AgentNotWaiting,
    AnotherSession,
    Block,
    Checkbox,
    Choice,
    ChoiceAttempt,
    KickAttempt,
    Delivered,
    DeliveryFailed,
    DeliveryOutcome,
    Done,
    Failed,
    LineTyped,
    Link,
    LocalWorktree,
    Mark,
    MarkKind,
    NeedsInput,
    NotConfirmed,
    NotEntered,
    Note,
    NoteContent,
    PaneClosed,
    PaperPrefs,
    PaperPriority,
    PrActivity,
    PrefsField,
    Priority,
    PrSnapshot,
    PullRequest,
    StatusKey,
    StatusUpdate,
    Superseded,
    Todo,
    Waiting,
    Working,
)

SectionId = Literal["my_notes", "needs_me", "agents", "low_priority"]
# Where a paper is: drawn on the desk, or listed under the heading as muted or put away.
PaperPlace = Literal["on_desk", "muted", "put_away"]
SECTIONS: tuple[tuple[SectionId, str], ...] = (
    ("my_notes", "My notes"),
    ("needs_me", "Needs me"),
    ("agents", "Agents at work"),
    ("low_priority", "Low priority"),
)

# Every duration a paper can be muted for. Each is also the id of its option
# and what the API takes; the seconds and the mute controls are built from these.
# The first of each is the default: what "Mute" does without opening the list.
MuteHours = Literal["1h", "2h", "6h", "12h"]
MuteDays = Literal["1d", "2d", "3d", "5d", "7d", "14d"]
MuteDuration = MuteHours | MuteDays


def _unit_count(duration: str) -> int:
    """How many hours or days a mute duration is: "14d" -> 14."""
    return int(duration[:-1])


MUTE_SECONDS: dict[str, float] = {
    **{duration: _unit_count(duration) * 3600.0 for duration in get_args(MuteHours)},
    **{duration: _unit_count(duration) * 86400.0 for duration in get_args(MuteDays)},
}


@dataclass(frozen=True)
class UrgencyRule:
    important_after_seconds: float  # seconds ignored, counting only Monday to Friday
    urgent_after_seconds: float


@dataclass(frozen=True)
class Rules:
    pr_review: UrgencyRule
    status_needs_input: UrgencyRule
    stale_after_seconds: float  # seconds without a post from a working agent
    diffweb_url: str | None  # None: no "Open in diffweb" links
    timezone: tzinfo | None = None  # for days and times, such as "today 14:02", and which days are weekends. None: this machine's


@dataclass(frozen=True)
class Flag:
    level: Literal["important", "urgent"]
    label: str


@dataclass(frozen=True)
class MuteOption:
    id: str  # the duration: "6h"
    label: str  # in words, for a control's name: "6 hours"
    short_label: str  # as the control and its list show it: "6h"


@dataclass(frozen=True)
class MuteGroup:
    """One mute control: "Mute" for the default duration, beside a list of the group's durations."""

    label: str  # the list's name: "Choose how many hours to mute"
    options: tuple[MuteOption, ...]
    default_option_id: str  # what "Mute" does, and what the closed list reads: "1h"


@dataclass(frozen=True)
class PriorityOption:
    """One priority in the list on a status update's paper that Peter chooses its priority from."""

    id: PaperPriority
    label: str  # in full, for a screen reader: "Low priority"
    short_label: str  # as the list shows it: "Low"
    selected: bool  # it's the paper's priority now


@dataclass(frozen=True)
class Volatile:
    """The parts of a paper that change as time passes, without a new post."""

    age: str  # for the one-line form: "2d", "40s ago"
    wait_note: str  # "Ignored 2 days"
    freshness: str  # "updated 40s ago"
    freshness_tone: Literal["live", "stale", "idle"]
    # The choice Peter pressed last on this revision, and how long ago: 'You chose "Merge now" ·
    # delivered 12s ago', or 'Tried "Merge now" 12s ago' when it wasn't delivered. "": he pressed none.
    choice_outcome_label: str = ""
    # Peter's last kick of this revision, and how long ago: "Kicked 12s ago", or "Tried to kick 12s
    # ago" when it wasn't delivered. "": he hasn't kicked it.
    kick_outcome_label: str = ""
    # The age that follows the text of each entry that has one, by the entry's id: {"ready_for": "3h"}.
    entry_age_by_id: Mapping[str, str] = field(default_factory=dict)
    # What each of the paper's marks is, and when it was made, by the mark's id:
    # {"12": "Below my pay grade · r3 · today 14:02"}.
    mark_label_by_id: Mapping[str, str] = field(default_factory=dict)


# How an entry is coloured: a pull request's number by whether it's open or a draft, and its
# author as someone else's name.
EntryTone = Literal["", "open", "draft", "theirs"]


@dataclass(frozen=True)
class Entry:
    """One thing that a row of diffweb's HUD says about a pull request, as a part of its paper's
    first two lines. The page draws the label, the text and the age in that order."""

    # Which entry it is: "repo", "number", "diffweb", "worktree", "author", "ready_for" or
    # "last_activity".
    id: str
    label: str = ""  # what the text or the age is, shown before it: "ready for". "": it needs none
    # What it says, apart from any age: "ionics", "#412", "jon committed ·". The age, for an entry
    # that has one, is `Volatile.entry_age_by_id`. "": the label and the age say it all.
    text: str = ""
    tooltip: str = ""  # more about it, or where its link goes. "": none
    url: str | None = None  # where it links to. None: it isn't a link
    # The icon it's drawn as, with `text` as the icon's name for a screen reader. "": it's drawn as text.
    icon: Literal["", "diffweb"] = ""
    tone: EntryTone = ""


@dataclass(frozen=True)
class ShownRevision:
    """Which of its revisions a paper's view shows. Like `volatile`, the page updates it in place."""

    number: int
    label: str  # "r5" on the latest revision; "r2 of 5" on an earlier one
    is_latest: bool
    previous_number: int | None  # None: this is the first revision


@dataclass(frozen=True)
class RevisionOption:
    """One of a paper's revisions, as a line of the list to choose from."""

    number: int
    label: str  # "r2"
    title: str  # plain: a status update's headline, or a note's title
    age_label: str  # how long ago it was posted or written: "3 hours ago"
    is_latest: bool


@dataclass(frozen=True)
class EditableNote:
    """What the page needs to let Peter edit a note."""

    note_id: str  # names the note to the API: PUT /api/notes/{note_id}
    text: str  # markdown, as Peter typed it


@dataclass(frozen=True)
class CheckboxView:
    """One checkbox beside a desk choice."""

    label: str  # what it says, and what names it to the API
    # Whether it's drawn ticked: as the agent asked, until Peter presses a choice; then as it was
    # when he pressed it. What he ticks before that is the page's to keep.
    is_checked: bool


@dataclass(frozen=True)
class ChoiceView:
    """One choice of a desk choice, as a button."""

    label: str  # what the button says, and what names the choice to the API
    # What pressing it types into the agent's pane, for Peter to check. On an update with
    # checkboxes it's the choice's own line, the last of the message (see `message_to_agent`).
    delivery_line: str
    # The end of `delivery_line` that the agent wrote: what it asked to have sent after its label. "": nothing.
    send_text: str
    is_chosen: bool  # Peter pressed it, and it was delivered


@dataclass(frozen=True)
class DeskChoiceView:
    """A status update's desk choice, as its paper shows it: the choices, and whether one can be pressed.

    `Volatile.choice_outcome_label` says which one Peter pressed last, and when.
    """

    # Above the buttons: "Send able-crane one of these", or with checkboxes "Tick what you mean, then
    # send able-crane one of these". "" on an earlier revision
    caption: str
    choices: tuple[ChoiceView, ...]  # empty when the revision shown doesn't offer its choices
    can_choose: bool  # False: the buttons are drawn disabled
    # Why no choice can be pressed, or what went wrong with the last one pressed: why nothing was
    # typed, or what to look for in the agent's pane when the line was typed. "": neither.
    problem: str
    # What Peter ticks before he presses a choice. Empty when the agent gave none, and on an
    # earlier revision that no choice was delivered on.
    checkboxes: tuple[CheckboxView, ...] = ()


@dataclass(frozen=True)
class KickControlView:
    """The kick button of a status update's paper: it asks the agent whether the status update is
    still how things are. `Volatile.kick_outcome_label` says when Peter kicked it last."""

    label: str  # "Kick"
    tooltip: str  # what pressing it sends, or why it can't be pressed
    can_kick: bool  # False: the button is drawn disabled
    is_delivered: bool  # a kick of this revision was delivered, so it can't be kicked again
    # What went wrong with the last kick, and what Peter can do about it. "": nothing did.
    last_kick_problem: str


@dataclass(frozen=True)
class MarkView:
    """Text that Peter marked on the revision a paper shows. It's drawn in the paper's HTML, as
    `<mark>` elements with this `id` in `data-mark-id`; this is what pressing it shows.

    `Volatile.mark_label_by_id` says what kind of mark it is, and when it was made.
    """

    id: int
    kind: MarkKind
    kind_label: str  # "Below my pay grade"
    comment: str  # "": none
    # What became of asking the agent to explain it: "Sent to vivid-ibis's chat", or what went
    # wrong. Before it's sent: "Not sent yet.", or why it can't be. "" on a "pay_grade" mark.
    status: str
    status_tone: Literal["", "sent", "failed"]  # "": it's not sent yet, or it's a "pay_grade" mark
    # "Try again" can be pressed: none of its line is in the agent's pane, and the agent can be sent it.
    can_retry: bool
    remove_label: str  # "Remove mark", or "Remove mark from paper" once its line may be in the pane


@dataclass(frozen=True)
class MarkControlView:
    """What the control that opens over text Peter selects on a status update needs to know."""

    # Why "Explain in chat" can't be pressed: the agent can't be sent anything. "": it can.
    explain_problem: str
    sending_label: str  # what the control says while it sends: "Sending to vivid-ibis…"


@dataclass(frozen=True)
class PaperView:
    id: str
    kind: Literal["pr", "status", "note"]
    section: SectionId
    ownership: Literal["mine", "theirs"]
    ownership_label: str
    kind_label: str
    title: str  # plain, for labels
    title_html: str  # already clean
    note_html: str  # one line, already clean
    lead_html: str
    todos: tuple[Todo, ...]
    todo_summary: str
    blocks: tuple[Block, ...]
    links: tuple[Link, ...]
    source_label: str
    # Who posted a status update, and the herdr tab it came from when that's known:
    # "vivid-ibis · desk 1", or "vivid-ibis". "" on a pull request or a note.
    agent_label: str
    # What diffweb's HUD says about a pull request, in the HUD's order: the entries drawn before the
    # title, on its line, and the ones on the line under it. Both empty on a status update or a note.
    entries_before_title: tuple[Entry, ...]
    entries_under_title: tuple[Entry, ...]
    flag: Flag | None
    tone: Literal["", "urgent", "done", "failed"]
    minimised: bool
    can_minimise: bool
    mute_groups: tuple[MuteGroup, ...]
    can_put_away: bool
    editable_note: EditableNote | None  # None: not a note, so Peter can't edit it
    # None: the revision shown offers Peter no choices, and he didn't choose one on it.
    desk_choice: DeskChoiceView | None
    revision: ShownRevision | None  # None: a pull request, which has no revisions
    # It's new on the desk, or says something new, since Peter's last look: the page gives it
    # a different outline. Never true of a note, which he wrote himself.
    changed_since_look: bool
    volatile: Volatile
    # What the paper of a low-priority status update says of its priority, in small: "Low priority".
    # "": the paper isn't low priority, or it shows an earlier revision that its agent didn't post as one.
    priority_label: str = ""
    # The priorities Peter can choose for the paper, one of them selected. Empty: its priority
    # can't be chosen, as on a pull request, a note or an earlier revision.
    priority_options: tuple[PriorityOption, ...] = ()
    # The marks on the revision shown. Each is drawn in `lead_html` or the HTML of a block.
    marks: tuple[MarkView, ...] = ()
    # None: text on the paper can't be marked, as on a pull request or a note.
    mark_control: MarkControlView | None = None
    # None: the paper can't be kicked, as a pull request, a note or an earlier revision can't.
    kick_control: KickControlView | None = None
    # Changes exactly when something other than `revision`, `changed_since_look`, `volatile` and
    # `kick_control` changes.
    fingerprint: str = ""


@dataclass(frozen=True)
class SectionView:
    id: SectionId
    title: str
    papers: tuple[PaperView, ...]


@dataclass(frozen=True)
class OffDeskPaperView:
    """A paper that's muted or put away: listed, not drawn."""

    id: str
    title: str
    label: str  # "back in 52 min", "until it changes"


@dataclass(frozen=True)
class ActionView:
    """An action from the action log, as the undo button or the redo button offers it."""

    paper_id: str  # the paper it was done to: the one that undoing or redoing it changes
    label: str  # what the button would do: "Undo: put away 'Flame map legend'"
    done_label: str  # the action, said as done, for the page to confirm it with: "Put away 'Flame map legend'"


@dataclass(frozen=True)
class ReviewerView:
    """One line of a pull request's reviewers column: its author, someone who reviewed it, or
    someone whose review is still asked for."""

    label: str  # "@mike-oi", "you", or a team as "OxIonics/science"
    mark: str  # how they reviewed: "✓", "✗", "○" or "–". "": they haven't, or it's the author
    tone: Literal["", "approved", "changes", "commented", "dismissed", "team"]
    tooltip: str  # "mike-oi approved"


@dataclass(frozen=True)
class ReviewerGroupView:
    """The reviewers that one word covers, drawn after it: "reviewed" or "waiting on"."""

    label: str
    reviewers: tuple[ReviewerView, ...]


@dataclass(frozen=True)
class CiView:
    """The state of a pull request's CI, as the HUD marks it."""

    mark: str  # "✓", "✗" or "●"
    tone: Literal["pass", "fail", "run"]
    tooltip: str  # "CI passed"


@dataclass(frozen=True)
class PrRowVolatile:
    """The parts of a row that change as time passes."""

    activity_age: str  # how long ago the last activity was: "3d". "": nothing has happened on it
    # Drawn after the next step: how long an agent has been autonomerging it, "since 5h". "": none is.
    autonomerging_since_label: str
    # How long it has waited: "ignored 53d" or "ready 2h" on a review request ("draft" on one
    # that isn't ready and isn't flagged), and how long a draft of mine has been quiet: "6d".
    # "": one of my open pull requests, or a draft of mine that's ready to merge or needs my reply.
    wait_label: str


@dataclass(frozen=True)
class PrRowView:
    """A pull request, as a row of the reviews module."""

    id: str  # the pull request's paper id, which a review request that's urgent has a paper under too
    repo: str  # without its owner, like the HUD
    number_label: str  # "#412"
    url: str  # on GitHub
    is_draft: bool
    title: str
    author_label: str  # who a review request is by: "@jon". "" on my own
    diffweb_url: str | None  # diffweb's page for it. None: desk has no diffweb to link to
    ci: CiView | None  # None: no CI, or diffweb didn't check it
    activity_label: str  # the last activity, by anyone: "claude commented". "": nothing has happened on it
    # What it waits for: "review", "merge" or "↩ reply". "" on a quiet draft. On one an agent is
    # autonomerging, "autonomerging", or "chase: autonomerging" once that has gone on for 3 days.
    next_step_label: str
    # "ask": my review. "warn" and "late": the same, ignored long enough to be important and urgent.
    # "go": I can merge it. "reply": my reply. "": someone else's review, so nothing for me.
    # "auto": an agent is autonomerging it. "chase": it has been for 3 days, so it's mine to chase.
    next_step_tone: Literal["", "ask", "warn", "late", "go", "reply", "auto", "chase"]
    decision_label: str  # "approved", "changes requested" or "✓ ready to merge". "": none of them
    decision_tone: Literal["", "approved", "changes"]
    reviewer_groups: tuple[ReviewerGroupView, ...]
    worktree_name: str  # the local worktree on its branch. "": none
    worktree_url: str | None  # diffweb's page for that worktree's diff
    # It's new in the module since Peter's last look.
    changed_since_look: bool
    # It waits for me: my review, my merge, my reply, or my chasing the agent that's autonomerging it.
    is_my_move: bool
    volatile: PrRowVolatile
    # Changes exactly when something other than `changed_since_look` and `volatile` changes.
    fingerprint: str = ""


@dataclass(frozen=True)
class PrSublistView:
    """Some of a group's rows, under a smaller heading of their own."""

    heading: str  # the repo of every row in it: "acme/widgets". "": the group's rows aren't split by repo
    rows: tuple[PrRowView, ...]


@dataclass(frozen=True)
class PrGroupView:
    """The rows under one heading of the reviews module, which are the HUD's sections."""

    id: Literal["to_review", "mine"]
    title: str
    count: int  # how many rows it has, across its sublists
    sublists: tuple[PrSublistView, ...]
    # Every row of `sublists`, in order. A page opened before there were sublists reads it: without it
    # that page stops at each poll, before it can offer its reload.
    rows: tuple[PrRowView, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "rows", tuple(row for sublist in self.sublists for row in sublist.rows))


@dataclass(frozen=True)
class ReviewsView:
    """The reviews module: every pull request that waits for my review, and every open one of mine."""

    groups: tuple[PrGroupView, ...]  # a group with no rows is left out
    checked_label: str  # "checked 40s ago". "": the pull requests were never fetched


@dataclass(frozen=True)
class DeskView:
    sections: tuple[SectionView, ...]
    reviews: ReviewsView
    muted: tuple[OffDeskPaperView, ...]
    put_away: tuple[OffDeskPaperView, ...]
    notices: tuple[str, ...]
    count_label: str
    tab_title: str  # the browser tab: "(2) Desk" when two papers need Peter
    undo: ActionView | None  # the action that undo would reverse. None: there's nothing to undo
    redo: ActionView | None  # the action that redo would do again. None: there's nothing to redo


def build_view(
    statuses: Sequence[StatusUpdate],
    notes: Sequence[tuple[Note, NoteContent]],
    snapshot: PrSnapshot,
    prefs: Mapping[str, PaperPrefs],
    rules: Rules,
    now: float,
    looked_at: float | None,
    action_log: ActionLog,
    marks: Sequence[Mark] = (),
) -> DeskView:
    """`looked_at` is when Peter last looked at the desk, so that what changed since is outlined. None: he never has.

    `marks` are the marks shown on the latest revision of each status update (see `Mark`).
    """
    marks_by_paper_id: dict[str, list[Mark]] = {}
    for mark in marks:
        marks_by_paper_id.setdefault(mark.key.paper_id, []).append(mark)
    ranked: list[tuple[tuple[float, ...], PaperView]] = []
    muted: list[OffDeskPaperView] = []
    put_away: list[OffDeskPaperView] = []
    for paper, changed_at, rank in [
        *(
            _status_paper(
                s, prefs.get(s.key.paper_id, PaperPrefs()), rules, now, looked_at, marks_by_paper_id.get(s.key.paper_id, ())
            )
            for s in statuses
        ),
        *(_note_paper(note, content, prefs.get(note.paper_id, PaperPrefs()), now) for note, content in notes),
        *(
            _pr_paper(
                pr,
                flag,
                rules,
                now,
                changed_since_look=_is_since_look(snapshot.first_fetched_at_by_paper_id.get(pr.paper_id), looked_at),
            )
            for pr in snapshot.prs
            if not pr.mine and (flag := _review_request_flag(pr, rules, now)) is not None and flag.level == "urgent"
        ),
    ]:
        paper_prefs = prefs.get(paper.id, PaperPrefs())
        if paper_prefs.put_away_at is not None and paper_prefs.put_away_at >= changed_at:
            # A note can't change while it's away, so only Peter brings it back.
            label = "until you take it out" if paper.kind == "note" else "until it changes"
            put_away.append(OffDeskPaperView(paper.id, paper.title, label))
            continue
        if paper_prefs.muted_until is not None and paper_prefs.muted_until > now:
            muted.append(
                OffDeskPaperView(paper.id, paper.title, f"back in {_duration_words(paper_prefs.muted_until - now)}")
            )
            continue
        ranked.append((rank, _with_fingerprint(paper)))
    ranked.sort(key=lambda item: item[0])
    papers = [paper for _, paper in ranked]
    needs_me_count = sum(paper.section == "needs_me" for paper in papers)
    return DeskView(
        sections=tuple(
            SectionView(id, title, tuple(p for p in papers if p.section == id)) for id, title in SECTIONS
        ),
        reviews=build_reviews(snapshot, rules, now, looked_at),
        muted=tuple(muted),
        put_away=tuple(put_away),
        notices=tuple(_notices(snapshot, now)),
        count_label=f"{len(papers)} paper{'' if len(papers) == 1 else 's'} on the desk"
        + (f", {len(muted)} muted" if muted else "")
        + (f", {len(put_away)} put away" if put_away else ""),
        tab_title=f"({needs_me_count}) Desk" if needs_me_count else "Desk",
        undo=_action_view(action_log.done[-1], "Undo") if action_log.done else None,
        redo=_action_view(action_log.undone[0], "Redo") if action_log.undone else None,
    )


def find_paper(view: DeskView, paper_id: str) -> PaperView | None:
    return next((p for section in view.sections for p in section.papers if p.id == paper_id), None)


def find_place(view: DeskView, paper_id: str) -> PaperPlace | None:
    """Where the paper is. None: there's no such paper."""
    if find_paper(view, paper_id):
        return "on_desk"
    if any(paper.id == paper_id for paper in view.muted):
        return "muted"
    if any(paper.id == paper_id for paper in view.put_away):
        return "put_away"
    return None


def find_title(view: DeskView, paper_id: str) -> str | None:
    """The paper's title, wherever the paper is. None: there's no such paper."""
    on_desk = (paper for section in view.sections for paper in section.papers)
    return next((paper.title for paper in (*on_desk, *view.muted, *view.put_away) if paper.id == paper_id), None)


# --- status updates -----------------------------------------------------------

_LOW_PRIORITY_LABEL = "Low priority"
# The priorities a status update's paper can have, in the order of the list on the paper: each one's
# name in full, and as the list shows it.
_PRIORITY_LABELS: dict[PaperPriority, tuple[str, str]] = {
    "urgent": ("Urgent", "Urgent"),
    "normal": ("Normal", "Normal"),
    "low": (_LOW_PRIORITY_LABEL, "Low"),
}


def paper_priority(agents_priority: Priority, prefs: PaperPrefs) -> PaperPriority:
    """The priority of a status update's paper: the one Peter chose, else the one its agent posted it with."""
    return prefs.priority or agents_priority


def prefs_for_priority(chosen: PaperPriority, agents_priority: Priority) -> dict[PrefsField, bool | float | str | None]:
    """What changes in a paper's prefs when Peter chooses `chosen` as its priority.

    Choosing what the agent says takes Peter's own priority off, so the paper follows the agent
    again. A paper made low priority becomes one line, as a low-priority paper is until he opens it.
    """
    changes: dict[PrefsField, bool | float | str | None] = {"priority": None if chosen == agents_priority else chosen}
    if chosen == "low":
        changes["minimised"] = None
    return changes



def _status_paper(
    update: StatusUpdate,
    prefs: PaperPrefs,
    rules: Rules,
    now: float,
    looked_at: float | None,
    marks: Sequence[Mark],
) -> tuple[PaperView, float, tuple[float, ...]]:
    """`marks` are the marks on `update`, the latest revision."""
    state = update.content.state
    priority = paper_priority(update.content.priority, prefs)
    is_low_priority = priority == "low"
    posted_ago = now - update.posted_at
    in_state_for = now - update.state_since
    flag = None
    wait_note = ""
    match state:
        case Working():
            stale = posted_ago > rules.stale_after_seconds
            freshness = f"no update for {_duration_words(posted_ago)}" if stale else f"updated {_duration_words(posted_ago)} ago"
            freshness_tone: Literal["live", "stale", "idle"] = "stale" if stale else "live"
            age = f"{_duration_short(posted_ago)} stale" if stale else f"{_duration_short(posted_ago)} ago"
            rank = (1, posted_ago)
        case NeedsInput():
            # A low-priority update is never flagged, however long it has asked.
            flag = None if is_low_priority else _flag(rules.status_needs_input, update.state_since, now, rules.timezone)
            wait_note = f"Ignored {_duration_words(in_state_for)}" if flag else ""
            freshness, freshness_tone, age = f"asked {_duration_words(in_state_for)} ago", "idle", _duration_short(in_state_for)
            rank = (_flag_rank(flag), -in_state_for)
        case Waiting():
            freshness, freshness_tone, age = f"waiting for {_duration_words(in_state_for)}", "idle", _duration_short(in_state_for)
            rank = (2, posted_ago)
        case Done():
            freshness, freshness_tone, age = f"finished {_duration_words(in_state_for)} ago", "idle", _duration_short(in_state_for)
            rank = (3, posted_ago)
        case Failed():
            freshness, freshness_tone, age = f"failed {_duration_words(in_state_for)} ago", "idle", _duration_short(in_state_for)
            rank = (0, -in_state_for)
    if is_low_priority:
        # "Low priority" holds every state, and none of them waits on Peter. So there's one order
        # for them all: the update that last said something new comes first.
        section: SectionId = "low_priority"
        rank = (now - update.changed_at,)
    elif priority == "urgent":
        # Peter made it urgent, so it's flagged and needs him whatever its state. `wait_note` stays
        # as it is: it says how long a request was ignored, and this says nothing of that.
        flag = Flag("urgent", "URGENT")
        section = "needs_me"
        rank = (_flag_rank(flag), -in_state_for)
    else:
        section = "needs_me" if isinstance(state, NeedsInput | Failed) else "agents"
    urgent = flag is not None and flag.level == "urgent"
    mark_control = mark_control_view(update)
    paper = _status_view(
        update,
        section=section,
        flag=flag,
        # A low-priority update is one line until Peter opens it.
        minimised=_minimised(prefs, default=is_low_priority, urgent=urgent),
        can_minimise=not urgent,
        # Muting is for a paper that would otherwise be flagged, which a low-priority one never is.
        mute_groups=_MUTE_GROUPS if isinstance(state, NeedsInput) and not is_low_priority else (),
        can_put_away=True,
        desk_choice=_desk_choice(update),
        kick_control=kick_control_view(update),
        priority_label=_LOW_PRIORITY_LABEL if is_low_priority else "",
        priority_options=tuple(
            PriorityOption(id, label, short_label, selected=id == priority)
            for id, (label, short_label) in _PRIORITY_LABELS.items()
        ),
        volatile=Volatile(
            age=age,
            wait_note=wait_note,
            freshness=freshness,
            freshness_tone=freshness_tone,
            choice_outcome_label=_choice_outcome_label(update.choice_attempt, now),
            kick_outcome_label=_kick_outcome_label(update.kick_attempt, now),
            mark_label_by_id=_mark_labels(marks, now, rules.timezone),
        ),
        revision=_shown_revision(update.revision, latest_number=update.revision),
        # A repost of the same content doesn't move `changed_at`, so it isn't a change.
        changed_since_look=_is_since_look(update.changed_at, looked_at),
        marks=marks,
        mark_control=mark_control,
    )
    return paper, update.changed_at, rank


def status_at_revision(
    latest: PaperView,
    latest_number: int,
    update: StatusUpdate,
    now: float,
    marks: Sequence[Mark] = (),
    timezone: tzinfo | None = None,
) -> PaperView:
    """A status update's paper as it read at `update`, a revision before its latest.

    It says what that revision said and when it was posted. It says nothing of how the
    update stands now, so it's never stale or flagged, and it offers none of the
    actions that act on the paper as it is now. It doesn't offer its choices either,
    but it says which one Peter chose on it. Where the paper sits, whether it's
    contracted and whether it changed since Peter's last look are the paper's own, so
    they're `latest`'s. Its priority label is the revision's: it's there if the agent
    posted that revision as low priority, whatever priority the paper has now.

    `marks` are the marks shown on `update`. They can be made and sent as on the latest revision: an
    explanation is asked of the agent in the pane of its latest revision, so whether one can be
    is `latest`'s. Times are in `timezone` (None: this machine's).
    """
    posted_ago = now - update.posted_at
    chosen = update.choice_attempt is not None and isinstance(update.choice_attempt.outcome, Delivered)
    return _with_fingerprint(
        _status_view(
            update,
            section=latest.section,
            flag=None,
            minimised=latest.minimised,
            can_minimise=latest.can_minimise,
            mute_groups=(),
            can_put_away=False,
            desk_choice=DeskChoiceView(caption="", choices=(), checkboxes=_checkboxes_as_pressed(update), can_choose=False, problem="")
            if chosen
            else None,
            priority_label=_LOW_PRIORITY_LABEL if update.content.priority == "low" else "",
            priority_options=(),
            volatile=Volatile(
                age=_duration_short(posted_ago),
                wait_note="",
                freshness=f"posted {_duration_words(posted_ago)} ago",
                freshness_tone="idle",
                choice_outcome_label=_choice_outcome_label(update.choice_attempt, now) if chosen else "",
                mark_label_by_id=_mark_labels(marks, now, timezone),
            ),
            revision=_shown_revision(update.revision, latest_number),
            changed_since_look=latest.changed_since_look,
            marks=marks,
            mark_control=latest.mark_control,
        )
    )


def status_revision_options(updates: Sequence[StatusUpdate], now: float) -> tuple[RevisionOption, ...]:
    """`updates` is every revision of one status update."""
    return _revision_options([(update.revision, update.content.headline, update.posted_at) for update in updates], now)


def _status_view(
    update: StatusUpdate,
    *,
    section: SectionId,
    flag: Flag | None,
    minimised: bool,
    can_minimise: bool,
    mute_groups: tuple[MuteGroup, ...],
    can_put_away: bool,
    desk_choice: DeskChoiceView | None,
    priority_label: str,
    priority_options: tuple[PriorityOption, ...],
    volatile: Volatile,
    kick_control: KickControlView | None = None,
    revision: ShownRevision,
    changed_since_look: bool,
    marks: Sequence[Mark],
    mark_control: MarkControlView | None,
) -> PaperView:
    """What one revision of a status update says, on a paper that stands as the other arguments say.

    `marks` are the marks shown on `update`, and `mark_control` whether the agent can be sent text to explain.
    """
    content = update.content
    match content.state:
        case NeedsInput(kind=kind, what_html=what_html):
            note = f"Needs your {_NEEDS_WORDS[kind.value]}" + (f": {what_html}" if what_html else "")
        case Waiting(on=on):
            note = f"Waiting on {escape(on)}" if on else "Waiting on someone else"
        case Failed():
            note = "Failed"
        case _:
            note = ""
    tone: Literal["", "urgent", "done", "failed"] = ""
    if flag and flag.level == "urgent":
        tone = "urgent"
    elif isinstance(content.state, Done):
        tone = "done"
    elif isinstance(content.state, Failed):
        tone = "failed"
    todos_done = sum(todo.done for todo in content.todos)
    agent_label = update.key.agent + (f" · {update.tab_name}" if update.tab_name else "")
    return PaperView(
        id=update.key.paper_id,
        kind="status",
        section=section,
        ownership="mine",
        ownership_label="By me",
        kind_label="Status update",
        title=content.headline,
        title_html=content.headline_html,
        note_html=note,
        lead_html=marking.with_marks(content.lead_html, _spans(marks, None)),
        todos=content.todos,
        todo_summary=f"TODO progress · {todos_done} of {len(content.todos)} done" if content.todos else "",
        blocks=tuple(
            replace(block, html=marking.with_marks(block.html, _spans(marks, index)))
            for index, block in enumerate(content.blocks)
        ),
        links=content.links,
        source_label=f"- {agent_label}",
        agent_label=agent_label,
        entries_before_title=(),
        entries_under_title=(),
        flag=flag,
        tone=tone,
        minimised=minimised,
        can_minimise=can_minimise,
        mute_groups=mute_groups,
        can_put_away=can_put_away,
        editable_note=None,
        desk_choice=desk_choice,
        revision=revision,
        changed_since_look=changed_since_look,
        volatile=volatile,
        priority_label=priority_label,
        priority_options=priority_options,
        kick_control=kick_control,
        marks=tuple(_mark_view(mark, update.key.agent, mark_control) for mark in marks),
        mark_control=mark_control,
    )


# --- marks --------------------------------------------------------------------
#
# Peter selects text on a status update, and marks it: "Explain in chat" asks its agent to explain
# it, and "Below my pay grade" keeps, for the retro, that it wasn't worth his time.

_MARK_CLASSES: dict[MarkKind, str] = {"explain": "chat-mark", "pay_grade": "pay-grade-mark"}
_MARK_KIND_LABELS: dict[MarkKind, str] = {"explain": "Explain in chat", "pay_grade": "Below my pay grade"}
# How many characters of the marked text the line typed into the agent's pane quotes, at most.
MAX_PANE_LINE_QUOTE_CHARACTERS = 280


def part_html(update: StatusUpdate, block_index: int | None) -> str | None:
    """The HTML of one part of a status update, where text can be marked: its lead (`block_index`
    None) or one of its blocks. None: it has no such block."""
    if block_index is None:
        return update.content.lead_html
    blocks = update.content.blocks
    return blocks[block_index].html if 0 <= block_index < len(blocks) else None


def explain_request_line(key: StatusKey, revision: int, quote: str) -> str:
    """The line that's typed into the agent's pane when Peter asks it to explain `quote`, text he
    marked on revision `revision` of the status update `key`. One line of printable text, like
    `delivery_line`."""
    quoted = _printable_line(quote)
    if len(quoted) > MAX_PANE_LINE_QUOTE_CHARACTERS:
        quoted = quoted[: MAX_PANE_LINE_QUOTE_CHARACTERS - 3].rstrip() + "..."
    return (
        f'[desk] Peter asked you to explain part of your status update {key.task} ({_revision_label(revision)}): '
        f'"{quoted}". Explain it in chat. Don\'t post a status update for it.'
    )


def mark_control_view(update: StatusUpdate) -> MarkControlView:
    """Whether the agent of `update`, the latest revision, can be asked to explain what Peter marks."""
    agent = update.key.agent
    if update.pane_id is None:
        problem = f"{agent} posted this outside herdr, so there's no pane to send it to."
    elif update.agent_session_id is None:
        problem = (
            f"desk doesn't know which session of {agent} posted this, "
            "so it can't tell whether that session is the one in the pane now."
        )
    else:
        problem = ""
    return MarkControlView(explain_problem=problem, sending_label=f"Sending to {agent}…")


def _spans(marks: Sequence[Mark], block_index: int | None) -> list[marking.Span]:
    return [
        marking.Span(mark.id, _MARK_CLASSES[mark.kind], mark.start, mark.end)
        for mark in marks
        if mark.block_index == block_index
    ]


def _mark_view(mark: Mark, agent: str, mark_control: MarkControlView | None) -> MarkView:
    if mark.kind == "pay_grade":
        return MarkView(
            id=mark.id,
            kind=mark.kind,
            kind_label=_MARK_KIND_LABELS[mark.kind],
            comment=mark.comment,
            status="",
            status_tone="",
            can_retry=False,
            remove_label="Remove mark",
        )
    can_send = mark_control is not None and not mark_control.explain_problem
    match mark.outcome:
        case None:
            status = "Not sent yet." if can_send or mark_control is None else mark_control.explain_problem
        case Delivered():
            status = f"Sent to {agent}'s chat"
        case outcome:
            status = _delivery_problem(outcome, agent)
    return MarkView(
        id=mark.id,
        kind=mark.kind,
        kind_label=_MARK_KIND_LABELS[mark.kind],
        comment=mark.comment,
        status=status,
        status_tone="" if mark.outcome is None else "sent" if isinstance(mark.outcome, Delivered) else "failed",
        can_retry=can_send and not isinstance(mark.outcome, LineTyped),
        # Once its line may be in the agent's pane, removing the mark doesn't take that back.
        remove_label="Remove mark from paper" if isinstance(mark.outcome, LineTyped) else "Remove mark",
    )


def _mark_labels(marks: Sequence[Mark], now: float, timezone: tzinfo | None) -> dict[str, str]:
    return {
        str(mark.id): f"{_MARK_KIND_LABELS[mark.kind]} · {_revision_label(mark.revision)} · "
        f"{_day_and_time(mark.made_at, now, timezone)}"
        for mark in marks
    }


def _day_and_time(at: float, now: float, timezone: tzinfo | None) -> str:
    """When something happened, in words: "today 14:02", "yesterday 09:15", "Fri 11 Dec 17:35"."""
    time = datetime.fromtimestamp(at, timezone)
    today = datetime.fromtimestamp(now, timezone).date()
    if time.date() == today:
        return f"today {time:%H:%M}"
    if time.date() == today - timedelta(days=1):
        return f"yesterday {time:%H:%M}"
    return f"{time:%a} {time.day} {time:%b %H:%M}"


# --- desk choices -------------------------------------------------------------


def delivery_line(key: StatusKey, choice: Choice) -> str:
    """The line that's typed into the agent's pane when Peter presses `choice` on the status update
    `key`, when the update has no checkboxes.

    It says where it's from, so the agent knows it isn't Peter at the keyboard. It's one line of
    printable text whatever the agent wrote: typed into a terminal, a control character could be a
    key press.
    """
    line = f'[desk] Peter chose "{_printable_line(choice.label)}" on your status update {key.task}.'
    send_text = _typed_send_text(choice)
    return f"{line} {send_text}" if send_text else line


def message_to_agent(
    key: StatusKey, choice: Choice, checkboxes: Sequence[Checkbox], ticked_labels: Collection[str]
) -> str:
    """What's typed into the agent's pane when Peter presses `choice` on the status update `key`.

    Without checkboxes it's `delivery_line`. With them it's several lines: where it's from, each
    checkbox with whether it was ticked, an empty line, and the choice's own line.

        [desk] Peter responded to your status update merge-prs.
        [ ] Codeowners change (PR #10301, ionics)
        [x] Deploy kasli reset service (PR #455, it-automation)

        Peter chose "Try and merge these". Merge the ticked ones if their comments ask for nothing.
    """
    if not checkboxes:
        return delivery_line(key, choice)
    return "\n".join(
        [
            f"[desk] Peter responded to your status update {key.task}.",
            *(
                f"[{'x' if checkbox.label in ticked_labels else ' '}] {_printable_line(checkbox.label)}"
                for checkbox in checkboxes
            ),
            "",
            _chosen_line(choice),
        ]
    )


def _chosen_line(choice: Choice) -> str:
    """The last line of a message with checkboxes: which choice Peter pressed, and what it sends."""
    line = f'Peter chose "{_printable_line(choice.label)}".'
    send_text = _typed_send_text(choice)
    return f"{line} {send_text}" if send_text else line


def _typed_send_text(choice: Choice) -> str:
    """What the agent asked to have sent after the choice's label, as it's typed. "": nothing."""
    return _printable_line(choice.send_text or "")


def _printable_line(text: str) -> str:
    """`text` on one line, with each run of spaces, line ends and characters that don't print as one space."""
    return " ".join("".join(char if char.isprintable() else " " for char in text).split())


def _desk_choice(update: StatusUpdate) -> DeskChoiceView | None:
    """The desk choice of a status update's latest revision, with what became of the choice Peter pressed last."""
    attempt = update.choice_attempt
    choices = update.content.choices
    checkboxes = update.content.checkboxes
    if not choices and attempt is None:
        return None
    agent = update.key.agent
    delivered_choice_label = attempt.label if attempt is not None and isinstance(attempt.outcome, Delivered) else None
    if update.pane_id is None:
        problem = f"{agent} posted this outside herdr, so there's no pane to deliver a choice to."
    elif update.agent_session_id is None:
        problem = (
            f"desk doesn't know which session of {agent} posted this, "
            "so it can't tell whether that session is the one in the pane now."
        )
    elif attempt is not None and delivered_choice_label is None:
        problem = _problem_label(attempt, agent, offers_choices=bool(choices))
    else:
        problem = ""
    return DeskChoiceView(
        caption=f"Tick what you mean, then send {agent} one of these" if checkboxes else f"Send {agent} one of these",
        choices=tuple(
            ChoiceView(
                label=choice.label,
                delivery_line=_chosen_line(choice) if checkboxes else delivery_line(update.key, choice),
                send_text=_typed_send_text(choice),
                is_chosen=choice.label == delivered_choice_label,
            )
            for choice in choices
        ),
        checkboxes=tuple(
            CheckboxView(
                label=checkbox.label,
                # A press that's superseded was of an earlier revision's checkboxes, not these.
                is_checked=checkbox.starts_checked
                if attempt is None or isinstance(attempt.outcome, Superseded)
                else checkbox.label in attempt.ticked_labels,
            )
            for checkbox in checkboxes
        ),
        # One choice for each revision: a paper isn't a conversation. And once a choice's line is in
        # the pane, or may be, another press would type the whole line there again.
        can_choose=update.pane_id is not None
        and update.agent_session_id is not None
        and not (attempt is not None and isinstance(attempt.outcome, LineTyped)),
        problem=problem,
    )


def _checkboxes_as_pressed(update: StatusUpdate) -> tuple[CheckboxView, ...]:
    """The checkboxes of a revision on which a choice was delivered, as they were when Peter pressed it."""
    ticked_labels = update.choice_attempt.ticked_labels if update.choice_attempt else ()
    return tuple(CheckboxView(checkbox.label, checkbox.label in ticked_labels) for checkbox in update.content.checkboxes)


def _problem_label(attempt: ChoiceAttempt, agent: str, offers_choices: bool) -> str:
    """What went wrong with the choice Peter pressed last, and what he can do about it."""
    if isinstance(attempt.outcome, Superseded):
        problem = f'Not delivered: {agent} posted again after it offered "{attempt.label}".'
        return f"{problem} These are its choices now." if offers_choices else problem
    return _delivery_problem(attempt.outcome, agent)


def _delivery_problem(outcome: DeliveryOutcome, agent: str) -> str:
    """What went wrong with typing a line into the agent's pane, and what Peter can do about it."""
    match outcome:
        case AgentNotWaiting(agent_status="working"):
            return f"Not delivered: {agent} is busy. Try again when it's waiting."
        case AgentNotWaiting(agent_status="blocked"):
            return f"Not delivered: {agent} is asking something in its pane. Answer it there, then try again."
        case AgentNotWaiting(agent_status="idle" | "done" as agent_status):
            return (
                f"Not delivered: herdr reports {agent} as {agent_status}, "
                "and this desk's config doesn't deliver to an agent in that status."
            )
        case AgentNotWaiting():
            return f"Not delivered: herdr can't see {agent} waiting for input in its pane. It may have exited."
        case PaneClosed():
            return f"Not delivered: {agent}'s pane is closed."
        case AnotherSession():
            return f"Not delivered: another session is in {agent}'s pane now."
        case DeliveryFailed(reason=reason):
            return f"Not delivered: {reason}."
        case NotEntered(reason=reason):
            return f"Not entered: {reason}. Look at {agent}'s pane."
        case NotConfirmed():
            return f"Typed into {agent}'s pane, but desk couldn't confirm {agent} started on it. Look at its pane."
    raise AssertionError(f"a delivered line has no problem to report: {outcome}")


def kick_line(key: StatusKey) -> str:
    """The line that's typed into the agent's pane when Peter kicks the status update `key`. One
    line of printable text, like `delivery_line`."""
    return (
        f"[desk] Peter kicked your status update {key.task}: he thinks it may be out of date. "
        "Check how things are now, do what you can do without him, and post the status update again as it is now."
    )


def kick_control_view(update: StatusUpdate) -> KickControlView:
    """The kick button of `update`, the latest revision of a status update."""
    agent = update.key.agent
    attempt = update.kick_attempt
    last_kick_problem = ""
    is_delivered = attempt is not None and isinstance(attempt.outcome, Delivered)
    if update.pane_id is None:
        tooltip = f"{agent} posted this outside herdr, so there's no pane to kick it in."
    elif update.agent_session_id is None:
        tooltip = f"desk doesn't know which session of {agent} posted this, so it can't kick it."
    elif attempt is not None and isinstance(attempt.outcome, Delivered):
        tooltip = f"You kicked {agent} about this already. It can be kicked again once it posts again."
    else:
        tooltip = f"Ask {agent} whether this is still how things are, and to post it again"
        if attempt is not None:
            # After a kick that was typed and may not have been entered, this says what to look
            # for in the pane. He can still kick again: a kick is for an agent that doesn't answer.
            last_kick_problem = _delivery_problem(attempt.outcome, agent)
    return KickControlView(
        label="Kick",
        tooltip=tooltip,
        can_kick=update.pane_id is not None and update.agent_session_id is not None and not is_delivered,
        is_delivered=is_delivered,
        last_kick_problem=last_kick_problem,
    )


def _kick_outcome_label(attempt: KickAttempt | None, now: float) -> str:
    """When Peter last kicked a revision. "": he hasn't."""
    if attempt is None:
        return ""
    ago = f"{_duration_words(now - attempt.attempted_at)} ago"
    return f"Kicked {ago}" if isinstance(attempt.outcome, Delivered) else f"Tried to kick {ago}"


def _choice_outcome_label(attempt: ChoiceAttempt | None, now: float) -> str:
    """Which choice Peter pressed last on a revision, and how long ago. "": he pressed none."""
    if attempt is None:
        return ""
    ago = f"{_duration_words(now - attempt.attempted_at)} ago"
    if isinstance(attempt.outcome, Delivered):
        return f'You chose "{attempt.label}" · delivered {ago}'
    return f'Tried "{attempt.label}" {ago}'


# --- pull requests ------------------------------------------------------------
#
# Every pull request is a row of the reviews module (see "the reviews module" below). A review
# request that's been ignored long enough to be urgent is also a paper in "Needs me", so that it
# can't sit unseen in the module: that paper can be muted, and it's the paper that's flagged.


def _review_request_flag(pr: PullRequest, rules: Rules, now: float) -> Flag | None:
    """How long a review request has been ignored, as a flag. None: not long enough to flag."""
    return _flag(rules.pr_review, pr.waiting_since, now, rules.timezone)


def _pr_paper(
    pr: PullRequest, flag: Flag, rules: Rules, now: float, changed_since_look: bool
) -> tuple[PaperView, float, tuple[float, ...]]:
    """The paper of a review request that's flagged urgent."""
    diffweb_url = rules.diffweb_url.rstrip("/") if rules.diffweb_url else None
    links = [Link("GitHub PR", pr.url)]
    if diffweb_url:
        links.insert(0, Link("Open in diffweb", _diffweb_pr_url(diffweb_url, pr)))
        if pr.worktree:
            links.append(Link(f"Worktree {pr.worktree.name}", _diffweb_worktree_url(diffweb_url, pr.worktree)))
    ignored_for = now - pr.waiting_since
    entries_under_title, entry_age_by_id = _entries_under_title(pr, diffweb_url, now)
    paper = PaperView(
        id=pr.paper_id,
        kind="pr",
        section="needs_me",
        ownership="theirs",
        ownership_label=f"From {pr.author}",
        kind_label=f"PR #{pr.number}",
        title=pr.title,
        title_html=escape(pr.title),
        note_html="",
        lead_html="",
        todos=(),
        todo_summary="",
        blocks=(Block("PR description", pr.body_html),) if pr.body_html else (),
        links=tuple(links),
        source_label=pr.repo,
        agent_label="",
        entries_before_title=_entries_before_title(pr, diffweb_url),
        entries_under_title=entries_under_title,
        flag=flag,
        tone="urgent",
        minimised=False,
        can_minimise=False,
        mute_groups=_MUTE_GROUPS,
        can_put_away=False,
        editable_note=None,
        desk_choice=None,
        revision=None,
        changed_since_look=changed_since_look,
        volatile=Volatile(
            age=_duration_short(ignored_for),
            wait_note=f"Ignored {_duration_words(ignored_for)}",
            freshness="",
            freshness_tone="idle",
            entry_age_by_id=entry_age_by_id,
        ),
    )
    return paper, pr.updated_at, (_flag_rank(flag), -ignored_for)


# The entries of a pull request's paper are what a row of diffweb's HUD says about the pull
# request, in the HUD's order and in its words: the repo, the number (which links to GitHub and is
# coloured by whether it's a draft), the link to diffweb's page for it, the title, the local
# worktree, the author, how long it has been ready, and the last activity.


def _diffweb_pr_url(diffweb_url: str, pr: PullRequest) -> str:
    return f"{diffweb_url}/pr/{pr.repo}/{pr.number}"


def _diffweb_worktree_url(diffweb_url: str, worktree: LocalWorktree) -> str:
    """diffweb's page for the diff of a local worktree."""
    return f"{diffweb_url}/w/{worktree.id}"


def _entries_before_title(pr: PullRequest, diffweb_url: str | None) -> tuple[Entry, ...]:
    """The entries of the HUD's "pr" column that come before the title: they share the title's line."""
    status = "draft" if pr.draft else "open"
    entries = [
        # Like the HUD, the repo without its owner. The tooltip has both.
        Entry(id="repo", text=pr.repo.split("/")[-1], tooltip=pr.repo),
        Entry(id="number", text=f"#{pr.number}", tooltip=f"{status} on GitHub", url=pr.url, tone=status),
    ]
    if diffweb_url:
        entries.append(
            Entry(
                id="diffweb",
                text=f"#{pr.number} in diffweb",
                tooltip="Open this PR in diffweb",
                url=_diffweb_pr_url(diffweb_url, pr),
                icon="diffweb",
            )
        )
    return tuple(entries)


def _entries_under_title(
    pr: PullRequest, diffweb_url: str | None, now: float
) -> tuple[tuple[Entry, ...], dict[str, str]]:
    """The rest of the HUD's row, for the line under the title, and the age of each entry that has one."""
    entries: list[Entry] = []
    age_by_id: dict[str, str] = {}
    if pr.worktree:
        # The word, not the worktree's name, which can be as long as the line. The tooltip has the
        # name, and so has the link to the worktree on the paper.
        entries.append(
            Entry(
                id="worktree",
                text="worktree",
                tooltip=f"Open the diff of {pr.worktree.name}, the local worktree on this branch",
                url=_diffweb_worktree_url(diffweb_url, pr.worktree) if diffweb_url else None,
            )
        )
    entries.append(Entry(id="author", text=pr.author, tooltip="Author", tone="theirs"))
    if pr.draft:
        # What the HUD's "ready for" column says of a draft.
        entries.append(Entry(id="ready_for", text="draft"))
    elif pr.ready_at is not None:
        entries.append(Entry(id="ready_for", label="ready for"))
        age_by_id["ready_for"] = _duration_short(now - pr.ready_at)
    if pr.last_activity:
        # The dot is the HUD's, between what happened and how long ago.
        entries.append(Entry(id="last_activity", text=f"{_activity_label(pr.last_activity, pr)} ·", tooltip="Last activity"))
        age_by_id["last_activity"] = _duration_short(now - pr.last_activity.happened_at)
    return tuple(entries), age_by_id


# What a review did, by GitHub's state of it, in the HUD's words.
_REVIEW_VERBS = {
    "APPROVED": "approved",
    "CHANGES_REQUESTED": "requested changes",
    "COMMENTED": "reviewed",
    "DISMISSED": "review dismissed",
}


def _activity_label(activity: PrActivity, pr: PullRequest) -> str:
    """Who did the last thing on a pull request, and what: "jon committed", "you approved".

    The HUD's words, but for "author": on a paper or a row that already names the author, the login
    isn't said a second time.
    """
    if activity.actor is None:
        who = "someone"
    elif activity.by_me:
        who = "you"
    elif activity.actor == pr.author:
        who = "author"
    else:
        who = activity.actor
    match activity.kind:
        case "commit":
            verb = "committed"
        case "comment":
            verb = "commented"
        case "review":
            verb = _REVIEW_VERBS.get(activity.review_state or "", "reviewed")
    return f"{who} {verb}"


# --- the reviews module -------------------------------------------------------
#
# The pull requests in the HUD's sections: the ones that wait for my review, and my own open ones
# by repo. Each row says what diffweb's HUD says of the pull request, and whether it's my move.

# How a review is marked, by GitHub's state of it: the HUD's marks and its tooltip verbs.
_REVIEW_MARKS: dict[str, tuple[str, Literal["approved", "changes", "commented", "dismissed"], str]] = {
    "APPROVED": ("✓", "approved", "approved"),
    "CHANGES_REQUESTED": ("✗", "changes", "requested changes"),
    "COMMENTED": ("○", "commented", "commented"),
    "DISMISSED": ("–", "dismissed", "had their review dismissed"),
}
# How CI is marked, by GitHub's rollup of the head commit's checks, as the HUD marks it.
_CI_VIEWS = {
    "SUCCESS": CiView("✓", "pass", "CI passed"),
    "FAILURE": CiView("✗", "fail", "CI failed"),
    "ERROR": CiView("✗", "fail", "CI errored"),
    "PENDING": CiView("●", "run", "CI is running"),
    "EXPECTED": CiView("●", "run", "CI is waiting for a check to report"),
}


# How long an agent can be autonomerging a pull request before it's Peter's to chase: counted from
# when the agent first said so, whatever has happened on the pull request since.
AUTONOMERGE_CHASE_AFTER_SECONDS = 3 * 86400.0


@dataclass(frozen=True)
class AutonomergingView:
    """A pull request that an agent is autonomerging, as `desk autonomerge list` prints it."""

    pr_ref: str  # as GitHub writes it: "owner/repo#123"
    started_at: float
    since_label: str  # "since 5h"
    is_to_chase: bool  # it has gone on for 3 days, counted from `started_at` whatever has happened since
    # Whether it's one of Peter's own pull requests in the reviews module, so that its row says so.
    # False: it merged or closed, it isn't his, or it's written wrongly.
    has_row: bool


def autonomerging_list(snapshot: PrSnapshot, now: float) -> list[AutonomergingView]:
    """Every pull request that's being autonomerged, the longest first."""
    my_paper_ids = {pr.paper_id.lower() for pr in snapshot.prs if pr.mine}
    return [
        AutonomergingView(
            pr_ref=paper_id.removeprefix("pr:"),
            started_at=started_at,
            since_label=f"since {_duration_short(now - started_at)}",
            is_to_chase=_is_to_chase(started_at, now),
            has_row=paper_id.lower() in my_paper_ids,
        )
        for paper_id, started_at in sorted(snapshot.autonomerging_since_by_paper_id.items(), key=lambda item: item[1])
    ]


def _is_to_chase(autonomerging_since: float | None, now: float) -> bool:
    return autonomerging_since is not None and now - autonomerging_since >= AUTONOMERGE_CHASE_AFTER_SECONDS


def build_reviews(snapshot: PrSnapshot, rules: Rules, now: float, looked_at: float | None) -> ReviewsView:
    diffweb_url = rules.diffweb_url.rstrip("/") if rules.diffweb_url else None
    # GitHub doesn't tell "OxIonics/ionics" from "oxionics/ionics", so an agent can write either.
    since_by_lowercase_paper_id = {
        paper_id.lower(): since for paper_id, since in snapshot.autonomerging_since_by_paper_id.items()
    }

    def autonomerging_since(pr: PullRequest) -> float | None:
        """When an agent said it started autonomerging `pr`. Only my own: an agent merges what's mine."""
        return since_by_lowercase_paper_id.get(pr.paper_id.lower()) if pr.mine else None

    def is_with_agent(pr: PullRequest) -> bool:
        """An agent is autonomerging it, and not for so long that Peter should chase it."""
        since = autonomerging_since(pr)
        return since is not None and not _is_to_chase(since, now)

    mine = [pr for pr in snapshot.prs if pr.mine]
    # One that an agent is autonomerging is the agent's to merge or answer, until it's to chase.
    # A draft that needs my reply is mine to move too.
    mine_my_move = [
        pr
        for pr in mine
        if _is_to_chase(autonomerging_since(pr), now)
        or (not is_with_agent(pr) and (pr.ready_to_merge or pr.needs_reply))
    ]

    def rows_of(prs: Sequence[PullRequest]) -> tuple[PrRowView, ...]:
        return tuple(
            _pr_row(
                pr,
                rules,
                diffweb_url,
                now,
                changed_since_look=_is_since_look(snapshot.first_fetched_at_by_paper_id.get(pr.paper_id), looked_at),
                is_my_move=not pr.mine or pr in mine_my_move,
                autonomerging_since=autonomerging_since(pr),
            )
            for pr in prs
        )

    # The longest ignored first: the urgent ones, then the important ones, then the rest.
    to_review = sorted((pr for pr in snapshot.prs if not pr.mine), key=lambda pr: pr.waiting_since)
    # As the HUD lists them: by repo, and in each the one that changed last first.
    mine_by_repo: dict[str, list[PullRequest]] = {}
    for pr in sorted(mine, key=lambda pr: (pr.repo.lower(), -pr.updated_at)):
        mine_by_repo.setdefault(pr.repo, []).append(pr)
    groups = (
        PrGroupView("to_review", "Waiting for my review", len(to_review), (PrSublistView("", rows_of(to_review)),)),
        PrGroupView(
            "mine",
            "My open PRs",
            len(mine),
            tuple(PrSublistView(repo, rows_of(prs)) for repo, prs in mine_by_repo.items()),
        ),
    )
    return ReviewsView(
        groups=tuple(group for group in groups if group.count),
        checked_label=f"checked {_duration_short(now - snapshot.fetched_at)} ago" if snapshot.fetched_at is not None else "",
    )


def _pr_row(
    pr: PullRequest,
    rules: Rules,
    diffweb_url: str | None,
    now: float,
    changed_since_look: bool,
    is_my_move: bool,
    autonomerging_since: float | None = None,
) -> PrRowView:
    """`autonomerging_since`: when an agent said it started autonomerging it, which is only said of
    my own. None: none is."""
    next_step_label: str
    next_step_tone: Literal["", "ask", "warn", "late", "go", "reply", "auto", "chase"]
    wait_label = ""
    if autonomerging_since is not None and _is_to_chase(autonomerging_since, now):
        next_step_label, next_step_tone = "chase: autonomerging", "chase"
    elif autonomerging_since is not None:
        next_step_label, next_step_tone = "autonomerging", "auto"
    elif not pr.mine:
        flag = _review_request_flag(pr, rules, now)
        next_step_label = "review"
        next_step_tone = {"urgent": "late", "important": "warn"}.get(flag.level, "ask") if flag else "ask"
        if flag:
            wait_label = f"ignored {_duration_short(now - pr.waiting_since)}"
        elif pr.draft:
            wait_label = "draft"  # what the HUD's "ready for" column says of a draft
        elif pr.ready_at is not None:
            wait_label = f"ready {_duration_short(now - pr.ready_at)}"
    elif pr.ready_to_merge:
        next_step_label, next_step_tone = "merge", "go"
    elif pr.needs_reply:
        next_step_label, next_step_tone = "↩ reply", "reply"
    elif pr.draft:
        next_step_label, next_step_tone = "", ""
    else:
        next_step_label, next_step_tone = "review", ""
    if pr.mine and pr.draft and not pr.ready_to_merge and not pr.needs_reply:
        wait_label = _duration_short(now - pr.updated_at)  # how long a draft of mine has been quiet
    decision_label, decision_tone = "", ""
    if pr.ready_to_merge:
        decision_label, decision_tone = "✓ ready to merge", "approved"
    elif pr.decision == "APPROVED":
        decision_label, decision_tone = "approved", "approved"
    elif pr.decision == "CHANGES_REQUESTED":
        decision_label, decision_tone = "changes requested", "changes"
    row = PrRowView(
        id=pr.paper_id,
        repo=pr.repo.split("/")[-1],
        number_label=f"#{pr.number}",
        url=pr.url,
        is_draft=pr.draft,
        title=pr.title,
        author_label="" if pr.mine else f"@{pr.author}",
        diffweb_url=_diffweb_pr_url(diffweb_url, pr) if diffweb_url else None,
        ci=_CI_VIEWS.get(pr.ci or ""),
        activity_label=_activity_label(pr.last_activity, pr) if pr.last_activity else "",
        next_step_label=next_step_label,
        next_step_tone=next_step_tone,
        decision_label=decision_label,
        decision_tone=decision_tone,  # type: ignore[arg-type]
        reviewer_groups=_reviewer_groups(pr),
        worktree_name=pr.worktree.name if pr.worktree else "",
        worktree_url=_diffweb_worktree_url(diffweb_url, pr.worktree) if diffweb_url and pr.worktree else None,
        changed_since_look=changed_since_look,
        is_my_move=is_my_move,
        volatile=PrRowVolatile(
            activity_age=_duration_short(now - pr.last_activity.happened_at) if pr.last_activity else "",
            autonomerging_since_label=f"since {_duration_short(now - autonomerging_since)}" if autonomerging_since is not None else "",
            wait_label=wait_label,
        ),
    )
    stable = asdict(row)
    del stable["changed_since_look"], stable["volatile"], stable["fingerprint"]
    return replace(row, fingerprint=hashlib.sha1(json.dumps(stable, sort_keys=True).encode()).hexdigest()[:16])


def _reviewer_groups(pr: PullRequest) -> tuple[ReviewerGroupView, ...]:
    """The reviewers column of a row: who reviewed and how, and who it's still waiting on. A
    group with nobody in it is left out."""
    groups: list[ReviewerGroupView] = []
    reviewed: list[ReviewerView] = []
    for review in pr.reviews:
        mark, tone, verb = _REVIEW_MARKS.get(review.state, ("?", "", review.state.lower()))
        who = "you" if review.by_me else f"@{review.name}"
        reviewed.append(ReviewerView(who, mark, tone, f"{'You' if review.by_me else review.name} {verb}"))  # type: ignore[arg-type]
    if reviewed:
        groups.append(ReviewerGroupView("reviewed", tuple(reviewed)))
    waiting_on = tuple(
        ReviewerView(reviewer.name, "", "team", "team review requested")
        if reviewer.kind == "team"
        else ReviewerView("you" if reviewer.is_me else f"@{reviewer.name}", "", "", "review requested")
        for reviewer in pr.requested_reviewers
    )
    if waiting_on:
        groups.append(ReviewerGroupView("waiting on", waiting_on))
    return tuple(groups)


# --- notes --------------------------------------------------------------------


def _note_paper(
    note: Note, content: NoteContent, prefs: PaperPrefs, now: float
) -> tuple[PaperView, float, tuple[float, ...]]:
    written_ago = now - note.written_at
    paper = PaperView(
        id=note.paper_id,
        kind="note",
        section="my_notes",
        ownership="mine",
        ownership_label="By me",
        kind_label="Note",
        title=content.title,
        title_html=content.title_html,
        note_html="",
        lead_html=content.body_html,
        todos=(),
        todo_summary="",
        blocks=(),
        links=(),
        source_label="",
        agent_label="",
        entries_before_title=(),
        entries_under_title=(),
        flag=None,
        tone="",
        minimised=_minimised(prefs, default=False, urgent=False),
        can_minimise=True,
        mute_groups=_MUTE_GROUPS,
        can_put_away=True,
        editable_note=EditableNote(note_id=note.id, text=note.text),
        desk_choice=None,
        revision=_shown_revision(note.revision, latest_number=note.revision),
        changed_since_look=False,
        volatile=Volatile(
            age=_duration_short(written_ago),
            wait_note="",
            freshness=f"written {_duration_words(written_ago)} ago",
            freshness_tone="idle",
        ),
    )
    # The newest note first. A note keeps its position when it's edited, so it
    # doesn't move under Peter as he saves it.
    return paper, note.written_at, (-note.created_at,)


def note_at_revision(latest: PaperView, latest_number: int, note: Note, content: NoteContent, now: float) -> PaperView:
    """A note's paper as it read at `note`, a revision before its latest.

    It says when that revision was written, and it can't be edited, muted or put away:
    those act on the note as it is now. Whether it's contracted is `latest`'s.
    """
    paper, _, _ = _note_paper(note, content, PaperPrefs(), now)
    return _with_fingerprint(
        replace(
            paper,
            minimised=latest.minimised,
            mute_groups=(),
            can_put_away=False,
            editable_note=None,
            revision=_shown_revision(note.revision, latest_number),
        )
    )


def note_revision_options(notes: Sequence[tuple[Note, NoteContent]], now: float) -> tuple[RevisionOption, ...]:
    """`notes` is every revision of one note."""
    return _revision_options([(note.revision, content.title, note.written_at) for note, content in notes], now)


# --- shared rules -------------------------------------------------------------

_NEEDS_WORDS = {"question": "answer", "approval": "approval", "auth": "login"}


def _mute_group(unit: str, durations: Sequence[str]) -> MuteGroup:
    return MuteGroup(
        label=f"Choose how many {unit}s to mute",
        options=tuple(
            MuteOption(
                id=duration,
                label=f"{_unit_count(duration)} {unit}{'' if _unit_count(duration) == 1 else 's'}",
                short_label=duration,
            )
            for duration in durations
        ),
        default_option_id=durations[0],
    )


_MUTE_GROUPS = (_mute_group("hour", get_args(MuteHours)), _mute_group("day", get_args(MuteDays)))


# How each kind of action reads: as something to do ("Undo: put away ...") and as something done.
# `{paper}` is where the paper's title goes.
_ACTION_WORDS: dict[ActionKind, tuple[str, str]] = {
    "mute": ("mute {paper}", "Muted {paper}"),
    "unmute": ("unmute {paper}", "Unmuted {paper}"),
    "contract": ("contract {paper}", "Contracted {paper}"),
    "expand": ("expand {paper}", "Expanded {paper}"),
    "put_away": ("put away {paper}", "Put away {paper}"),
    "take_out": ("take out {paper}", "Took out {paper}"),
    "make_urgent": ("make {paper} urgent", "Made {paper} urgent"),
    "make_normal": ("make {paper} normal priority", "Made {paper} normal priority"),
    "make_low_priority": ("make {paper} low priority", "Made {paper} low priority"),
}
# The kind of action that choosing each priority is.
PRIORITY_ACTION_KINDS: dict[PaperPriority, ActionKind] = {
    "urgent": "make_urgent",
    "normal": "make_normal",
    "low": "make_low_priority",
}
_MUTE_LABEL_BY_SECONDS = {MUTE_SECONDS[option.id]: option.label for group in _MUTE_GROUPS for option in group.options}


def _action_view(action: Action, button_label: str) -> ActionView:
    """`action` as the "Undo" or the "Redo" button offers it. It reads as it was done, whatever the paper is now."""
    to_do, done = action_phrases(action.kind, action.paper_title, muted_seconds(action))
    return ActionView(paper_id=action.paper_id, label=f"{button_label}: {to_do}", done_label=done)


def action_phrases(kind: ActionKind, paper_title: str, muted_for_seconds: int | None) -> tuple[str, str]:
    """How an action reads as something to do ("put away 'Today'") and as something done ("Put away 'Today'").

    `muted_for_seconds` is how long a mute muted its paper for. None: it isn't a mute, or that isn't known.
    """
    to_do, done = _ACTION_WORDS[kind]
    paper = f"'{paper_title}'"
    if muted_for_seconds is not None:
        paper += f" for {_MUTE_LABEL_BY_SECONDS.get(muted_for_seconds, _duration_words(muted_for_seconds))}"
    return to_do.format(paper=paper), done.format(paper=paper)


def muted_seconds(action: Action) -> int | None:
    """How long a mute action muted its paper for. None: the action isn't a mute."""
    if action.kind != "mute":
        return None
    muted_until = next(change.after for change in action.changes if change.field == "muted_until")
    assert muted_until is not None  # a mute sets the time it ends
    # Rounded, because the end time was made by adding the duration to a time: the sum isn't exact.
    return round(muted_until - action.done_at)


def _flag(rule: UrgencyRule, since: float, now: float, timezone: tzinfo | None) -> Flag | None:
    """The flag for a paper that has waited on Peter since `since`. Only time on workdays counts."""
    ignored_for = workday_seconds(since, now, timezone)
    if ignored_for >= rule.urgent_after_seconds:
        return Flag("urgent", "URGENT")
    if ignored_for >= rule.important_after_seconds:
        return Flag("important", "IMPORTANT")
    return None


def workday_seconds(start: float, end: float, timezone: tzinfo | None) -> float:
    """How many of the seconds from `start` to `end` fall on a Monday to Friday in `timezone`
    (None: this machine's). Public holidays count as workdays."""
    total = 0.0
    day = datetime.fromtimestamp(start, timezone).date()
    while (day_start := _midnight(day, timezone)) < end:
        day_end = _midnight(day + timedelta(days=1), timezone)
        if day.weekday() < 5:
            total += max(0.0, min(end, day_end) - max(start, day_start))
        day += timedelta(days=1)
    return total


def _midnight(day: date, timezone: tzinfo | None) -> float:
    # Without a timezone the datetime is naive, and `timestamp` reads it in this machine's.
    return datetime.combine(day, time(), tzinfo=timezone).timestamp()


def _flag_rank(flag: Flag | None) -> float:
    """Urgent first, then important, then the rest."""
    return {"urgent": -2.0, "important": -1.0}.get(flag.level if flag else "", 4.0)


def _minimised(prefs: PaperPrefs, default: bool, urgent: bool) -> bool:
    # An urgent paper can't be minimised, whatever was chosen before it turned urgent.
    if urgent:
        return False
    return default if prefs.minimised is None else prefs.minimised


def _is_since_look(happened_at: float | None, looked_at: float | None) -> bool:
    """Whether something happened since Peter last looked at the desk.

    It didn't if desk doesn't know when it happened, or if he has never looked:
    a desk he's opening for the first time has nothing that's new to him.
    """
    return happened_at is not None and looked_at is not None and happened_at > looked_at


def _revision_label(number: int) -> str:
    return f"r{number}"


def _shown_revision(number: int, latest_number: int) -> ShownRevision:
    is_latest = number == latest_number
    return ShownRevision(
        number=number,
        label=_revision_label(number) if is_latest else f"{_revision_label(number)} of {latest_number}",
        is_latest=is_latest,
        # Revisions are numbered from 1 with none left out.
        previous_number=number - 1 if number > 1 else None,
    )


def _revision_options(revisions: Sequence[tuple[int, str, float]], now: float) -> tuple[RevisionOption, ...]:
    """A paper's revisions, newest first. Each of `revisions` is its number, its title and when it was made."""
    latest_number = max((number for number, _, _ in revisions), default=0)
    return tuple(
        RevisionOption(
            number=number,
            label=_revision_label(number),
            title=title,
            age_label=f"{_duration_words(now - made_at)} ago",
            is_latest=number == latest_number,
        )
        for number, title, made_at in sorted(revisions, reverse=True)
    )


def _with_fingerprint(paper: PaperView) -> PaperView:
    stable = asdict(paper)
    del stable["revision"], stable["changed_since_look"], stable["volatile"], stable["fingerprint"]
    # Nor the kick button: a kick, or a post of the same content that can be kicked again, changes
    # nothing the paper says, so the page updates the button where it is.
    del stable["kick_control"]
    digest = hashlib.sha1(json.dumps(stable, sort_keys=True).encode()).hexdigest()[:16]
    return replace(paper, fingerprint=digest)


def _notices(snapshot: PrSnapshot, now: float) -> list[str]:
    if snapshot.error:
        last = f"PRs were last fetched {_duration_words(now - snapshot.fetched_at)} ago" if snapshot.fetched_at else "No PRs fetched yet"
        return [f"Pull requests: {snapshot.error}. {last}."]
    if snapshot.fetched_at is None:
        return ["Pull requests haven't been fetched yet."]
    return []


def _duration_words(seconds: float) -> str:
    """40 -> "40s", 400 -> "6 min", 3 hours -> "3 hours", 50 hours -> "2 days"."""
    seconds = max(seconds, 0)
    if seconds < 120:
        return f"{int(seconds)}s"
    if seconds < 2 * 3600:
        return f"{int(seconds // 60)} min"
    if seconds < 24 * 3600:
        return f"{int(seconds // 3600)} hours"
    days = int(seconds // 86400)
    return f"{days} day{'' if days == 1 else 's'}"


def _duration_short(seconds: float) -> str:
    seconds = max(seconds, 0)
    if seconds < 120:
        return f"{int(seconds)}s"
    if seconds < 2 * 3600:
        return f"{int(seconds // 60)}m"
    if seconds < 24 * 3600:
        return f"{int(seconds // 3600)}h"
    return f"{int(seconds // 86400)}d"
