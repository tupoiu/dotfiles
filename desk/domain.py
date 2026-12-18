"""The things on the desk, as every layer talks about them.

Storage, the pull request source and the business logic all depend on this module,
and it depends on none of them.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal


class NeedsKind(StrEnum):
    QUESTION = "question"
    APPROVAL = "approval"
    AUTH = "auth"


@dataclass(frozen=True)
class Working:
    pass


@dataclass(frozen=True)
class NeedsInput:
    """Blocked until Peter does something."""

    kind: NeedsKind
    what_html: str  # what Peter should do: one line, already clean; may be empty


@dataclass(frozen=True)
class Waiting:
    """The agent's part is done for now; it's waiting on someone who isn't Peter."""

    on: str  # who or what; may be empty


@dataclass(frozen=True)
class Done:
    pass


@dataclass(frozen=True)
class Failed:
    pass


AgentState = Working | NeedsInput | Waiting | Done | Failed

# What an agent says of how soon Peter should look at its status update. "low": whenever he has
# time. It's about the paper, not the agent's state: an update of any state can be low priority.
Priority = Literal["normal", "low"]
# What a status update's paper can be on the desk. It's what the agent said, until Peter chooses
# one from the list on the paper: his stands whatever the agent posts afterwards. Only he can
# make a paper urgent.
PaperPriority = Literal["urgent", "normal", "low"]


@dataclass(frozen=True)
class Todo:
    html: str  # one line, already clean
    done: bool


@dataclass(frozen=True)
class Link:
    label: str
    url: str


@dataclass(frozen=True)
class Block:
    """A titled section of a paper, shown collapsed. `html` is already clean."""

    title: str
    html: str


@dataclass(frozen=True)
class Choice:
    """One of the choices an agent offers Peter in a status update: a button of its desk choice."""

    label: str  # what the button says. No other choice of the same status update has it
    # What to tell the agent after naming the choice: one line. None: the label says it all.
    send_text: str | None = None


@dataclass(frozen=True)
class Checkbox:
    """One of the checkboxes an agent puts beside its desk choice, for Peter to tick before he chooses."""

    label: str  # what it says. No other checkbox of the same status update has it
    starts_checked: bool = False  # as the agent set it. What Peter ticks is kept with his choice


@dataclass(frozen=True)
class StatusKey:
    """Names one status update. Posting again with the same key replaces it."""

    agent: str
    task: str

    @property
    def paper_id(self) -> str:
        return f"status:{self.agent}/{self.task}"


@dataclass(frozen=True)
class StatusContent:
    """What an agent posted, parsed and cleaned."""

    key: StatusKey
    state: AgentState
    headline: str  # as written, for labels
    headline_html: str  # one line, already clean
    lead_html: str
    todos: tuple[Todo, ...]
    blocks: tuple[Block, ...]
    links: tuple[Link, ...]
    choices: tuple[Choice, ...] = ()  # its desk choice; empty when it offers none
    # What Peter ticks before he presses a choice. Empty when it has none; never there without choices.
    checkboxes: tuple[Checkbox, ...] = ()
    priority: Priority = "normal"


# --- what became of text typed into an agent's pane ---------------------------------
#
# A choice Peter pressed, his kick of a status update, or his request to explain text he marked, is
# text typed into the agent's pane. Each outcome says whether it was. After one that says it was,
# or may have been, it isn't typed again: no other choice for that revision, and not a mark's line
# (`LineTyped`). A kick isn't typed again once it was delivered.


@dataclass(frozen=True)
class Delivered:
    """The line was typed into the agent's pane and entered, and herdr saw the agent start on it."""


@dataclass(frozen=True)
class AgentNotWaiting:
    """Nothing was typed: herdr reported a status for the pane's agent that desk doesn't deliver to."""

    # What herdr reported. With the default config that's "working", "blocked" or "unknown";
    # a config that doesn't deliver to "idle" or "done" can be refused with those too.
    agent_status: str


@dataclass(frozen=True)
class PaneClosed:
    """Nothing was typed: the pane no longer exists."""


@dataclass(frozen=True)
class AnotherSession:
    """Nothing was typed: herdr reports another agent session in the pane than the one that posted."""


@dataclass(frozen=True)
class DeliveryFailed:
    """Nothing was typed: herdr couldn't be asked, or it failed, before the line was typed."""

    reason: str  # for Peter, to follow "Not delivered: "; no full stop


@dataclass(frozen=True)
class NotEntered:
    """The line was typed into the pane, or may have been, and Enter wasn't pressed."""

    reason: str  # for Peter: what's known of the line, and what went wrong; no full stop


@dataclass(frozen=True)
class NotConfirmed:
    """The line was typed and Enter was pressed, but desk couldn't confirm that the agent started on it."""


@dataclass(frozen=True)
class Superseded:
    """Nothing was typed: the agent had posted a later revision than the one Peter chose on."""


DeliveryOutcome = Delivered | AgentNotWaiting | PaneClosed | AnotherSession | DeliveryFailed | NotEntered | NotConfirmed
ChoiceOutcome = DeliveryOutcome | Superseded
# The outcomes after which the line is in the agent's pane, or may be.
LineTyped = Delivered | NotEntered | NotConfirmed


@dataclass(frozen=True)
class KickAttempt:
    """Peter's latest kick of one revision of a status update, and what became of it. A kick asks
    the agent whether the status update is still how things are."""

    attempted_at: float
    outcome: DeliveryOutcome


@dataclass(frozen=True)
class ChoiceAttempt:
    """Peter's latest press of a choice that's kept with one revision of a status update, and what
    became of it. A press of an earlier revision's choice is kept with the latest revision, as `Superseded`."""

    label: str  # the choice he pressed
    attempted_at: float
    outcome: ChoiceOutcome
    # The labels of the checkboxes that were ticked when he pressed it. Empty when none were, and
    # on a `Superseded` press: what he ticked then was on an earlier revision's checkboxes.
    ticked_labels: tuple[str, ...] = ()


# What Peter says of the text he marks on a status update. "explain": he asked its agent, in its
# pane, to explain it in chat. "pay_grade": it was below his pay grade, which is kept for the retro.
MarkKind = Literal["explain", "pay_grade"]


@dataclass(frozen=True)
class Mark:
    """Part of the text of one revision of a status update, that Peter marked.

    It's in one part of the revision: its lead, or one of its blocks. It's shown on every revision
    of the update that says the same as that one, so a repost of the same content keeps it, and a
    revision that says something else shows none of it.
    """

    id: int
    key: StatusKey
    revision: int
    kind: MarkKind
    block_index: int | None  # which of the revision's blocks it's in. None: its lead
    # Where it starts and ends in the text of that part, in characters (see `marking`).
    start: int
    end: int
    quote: str  # the text it marks
    made_at: float
    comment: str = ""  # what Peter wrote about it, for the retro. "": nothing
    # What became of asking the agent to explain it, the latest time. None: it hasn't been sent,
    # or it's not an "explain" mark.
    outcome: DeliveryOutcome | None = None


@dataclass(frozen=True)
class StatusUpdate:
    """A posted status update, with what the desk knows about when and where it came from,
    and what Peter chose on it."""

    content: StatusContent
    # The herdr tab it was posted from, by the name Peter gave the tab. None: not
    # known. It's not part of `content`: a renamed tab isn't the agent saying something new.
    tab_name: str | None
    revision: int
    posted_at: float
    # When what it says last changed. A repost of the same content doesn't move this.
    changed_at: float
    # When the update entered its current kind of state (working, waiting, ...).
    state_since: float
    # The herdr pane it was posted from, where a choice, a kick, or a request to explain marked text, is
    # delivered. None: it wasn't posted from one. Like `tab_name`, it's not part of `content`.
    pane_id: str | None = None
    # herdr's id for the agent session that posted it, so that a line is only typed while that
    # session is still the one in the pane. None: not known, so nothing is delivered.
    agent_session_id: str | None = None
    # None: Peter hasn't pressed a choice on this revision.
    choice_attempt: ChoiceAttempt | None = None
    # None: Peter hasn't kicked this revision.
    kick_attempt: KickAttempt | None = None

    @property
    def key(self) -> StatusKey:
        return self.content.key


@dataclass(frozen=True)
class Note:
    """A paper Peter wrote himself, at its latest revision.

    A note is never overwritten: saving it again adds a revision.
    """

    id: str
    revision: int
    text: str  # markdown, as Peter typed it
    written_at: float  # when this revision was saved
    created_at: float  # when the first revision was saved

    @property
    def paper_id(self) -> str:
        return note_paper_id(self.id)


def note_paper_id(note_id: str) -> str:
    return f"note:{note_id}"


@dataclass(frozen=True)
class NoteContent:
    """What a note's text says, parsed and cleaned."""

    title: str  # the first line as written, for labels
    title_html: str  # one line, already clean
    body_html: str  # the rest, already clean; may be empty


@dataclass(frozen=True)
class PrActivity:
    """The last thing that happened on a pull request: a commit, a comment or a review."""

    kind: Literal["commit", "comment", "review"]
    # GitHub's state of the review: "APPROVED", "CHANGES_REQUESTED", "COMMENTED" or "DISMISSED".
    # None: it isn't a review.
    review_state: str | None
    actor: str | None  # the login of whoever did it. None: GitHub doesn't say
    by_me: bool  # I did it
    happened_at: float


@dataclass(frozen=True)
class LocalWorktree:
    """A git worktree on this machine that's on a pull request's branch, as diffweb knows it."""

    id: str  # diffweb's id for it, which names its page there
    name: str  # diffweb's name for it


@dataclass(frozen=True)
class Review:
    """Someone's latest review of a pull request, as diffweb's HUD has it."""

    name: str  # their login
    # GitHub's state of the review: "APPROVED", "CHANGES_REQUESTED", "COMMENTED" or "DISMISSED".
    # An approval that was followed by a comment is still "APPROVED".
    state: str
    bot: bool
    by_me: bool = False  # it's my review


@dataclass(frozen=True)
class RequestedReviewer:
    """Someone whose review of a pull request is still asked for."""

    kind: Literal["user", "team"]
    name: str  # a login, or a team as org/slug
    is_me: bool = False  # it's me who's asked, not a team I'm in


@dataclass(frozen=True)
class PullRequest:
    repo: str  # owner/name
    number: int
    title: str
    url: str
    author: str
    body_html: str  # already clean
    mine: bool  # I wrote it; otherwise my review is requested
    draft: bool
    # When the wait began: for a review request, when my review was last asked
    # for (or when the PR became ready, if that's later). "Ignored for" is
    # counted from here. For my own PR, when it became ready.
    waiting_since: float
    updated_at: float
    # When it became ready for review: when it was opened, if it was never a draft.
    # None: not known, as for a pull request that was stored before desk kept this.
    ready_at: float | None = None
    # None: nothing has happened on it that GitHub puts a time to, or it's not known.
    last_activity: PrActivity | None = None
    # Someone else spoke last on it, and it wasn't an approval. Bots don't count (diffweb's rule).
    needs_reply: bool = False
    # None: no worktree on this machine is on its branch.
    worktree: LocalWorktree | None = None
    # GitHub's review decision: "APPROVED", "CHANGES_REQUESTED" or "REVIEW_REQUIRED". None: the
    # repo doesn't require reviews, or it's not known.
    decision: str | None = None
    reviews: tuple[Review, ...] = ()  # everyone who has reviewed it but the author, bots too
    # Everyone still asked to review it, as GitHub has it: someone asked again is here again.
    requested_reviewers: tuple[RequestedReviewer, ...] = ()
    # The rollup of the head commit's checks: "SUCCESS", "FAILURE", "ERROR", "PENDING" or "EXPECTED".
    # None: no CI, or not checked. diffweb checks only my open pull requests that aren't drafts.
    ci: str | None = None
    ready_to_merge: bool = False  # diffweb's rule: approved, nobody still asked, CI passed, merges cleanly

    @property
    def paper_id(self) -> str:
        return f"pr:{self.repo}#{self.number}"


@dataclass(frozen=True)
class PrSnapshot:
    """The pull requests as last fetched, and whether the last fetch worked. With which pull
    requests an agent says it's autonomerging."""

    prs: tuple[PullRequest, ...]
    fetched_at: float | None  # None: never fetched successfully
    error: str | None = None  # the last fetch's failure, if it failed
    # When desk first fetched each of `prs`, so it can tell which are new since Peter last
    # looked. A pull request that desk had before it kept this has no entry.
    first_fetched_at_by_paper_id: Mapping[str, float] = field(default_factory=dict)
    # When an agent said it started autonomerging a pull request: getting it merged without
    # Peter. It's kept until the agent says it stopped, so it can name one that isn't in `prs`.
    autonomerging_since_by_paper_id: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class PaperPrefs:
    """What Peter has done to one paper."""

    # None: no choice made, so the paper's default applies.
    minimised: bool | None = None
    muted_until: float | None = None
    # A paper put away stays off the desk until it changes after this time.
    put_away_at: float | None = None
    # The priority Peter chose for a status update. None: he hasn't chosen one that differs from
    # what its agent said, so it's what the agent says.
    priority: PaperPriority | None = None


PrefsField = Literal["minimised", "muted_until", "put_away_at", "priority"]
ActionKind = Literal[
    "mute", "unmute", "contract", "expand", "put_away", "take_out", "make_urgent", "make_normal", "make_low_priority"
]


@dataclass(frozen=True)
class PrefsChange:
    """One field of a paper's `PaperPrefs`, as an action found it and as it left it."""

    field: PrefsField
    before: bool | float | str | None
    after: bool | float | str | None


@dataclass(frozen=True)
class Action:
    """Something Peter did to one paper, with what it changed, so that it can be undone and redone.

    Only the fields the action touched are kept: undoing it puts those back and
    leaves the paper's other prefs as they are.
    """

    kind: ActionKind
    paper_id: str
    paper_title: str  # as it was when the action was done, for labels
    done_at: float
    changes: tuple[PrefsChange, ...]


@dataclass(frozen=True)
class ActionLog:
    """The action log: Peter's actions, each list in the order he did them.

    Undo reverses the last of `done` and moves it to the front of `undone`; redo
    does the first of `undone` again and moves it back. A new action goes on the
    end of `done` and empties `undone`.
    """

    done: tuple[Action, ...] = ()
    undone: tuple[Action, ...] = ()


HistoryKind = Literal[
    ActionKind,
    "undo",
    "redo",
    "choose",
    "kick",
    "write_note",
    "rewrite_note",
    "look",
    "explain",
    "explain_again",
    "pay_grade",
    "comment_mark",
    "remove_mark",
]


@dataclass(frozen=True)
class HistoryEvent:
    """One thing Peter did on the desk. The history keeps every one of them, for good, so that he
    can see what he uses the desk for.

    It's apart from the action log, which keeps only what can still be undone: an action leaves
    that log when it's the 201st, when its agent asks for something else, or when it was undone
    and another action followed. None of that takes anything out of the history.

    `detail` is what else is known of the event, by kind:

    - `mute`: `seconds`, how long the paper was muted for.
    - `undo` and `redo`: `action`, the kind of the action that was undone or redone.
    - `choose`: the `label` he pressed, the `revision` it's kept with, whether it was `delivered`,
      and on an update with checkboxes the labels he `ticked` (left out when the press was superseded).
    - `kick`: the `revision` that was kicked, and whether the kick was `delivered`.
    - `write_note` and `rewrite_note`: the `revision` that was saved.

    The events about text he marked on a status update have the `mark_id`, the `quote` (the text
    it marks) and the `revision` it's on, and:

    - `explain` and `explain_again` (he asked the agent to explain it, for the first time, or
      again after the line wasn't typed): whether it was `delivered`.
    - `pay_grade` (he marked it as below his pay grade): nothing more.
    - `comment_mark`: the `comment` he saved; "" when he cleared it.
    - `remove_mark`: the mark's `kind`.
    """

    kind: HistoryKind
    at: float
    paper_id: str | None = None  # None: a look, which isn't about one paper
    paper_title: str | None = None  # as it was then
    detail: Mapping[str, str | int | bool] = field(default_factory=dict)


@dataclass(frozen=True)
class Attachment:
    id: str
    filename: str
    content_type: str
    data: bytes
