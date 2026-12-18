"""The desk's business logic: what happens when an agent posts or Peter acts.

It reads and writes through the store, asks the PR source for pull requests,
and leaves how papers read to `papers`.
"""

from __future__ import annotations

import hashlib
import mimetypes
import secrets
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Protocol

from . import history, marking, notedoc, papers, statusdoc
from .cleanhtml import ATTACHMENT_PREFIX
from .domain import (
    Action,
    ActionKind,
    ActionLog,
    AgentState,
    Attachment,
    ChoiceAttempt,
    KickAttempt,
    ChoiceOutcome,
    Delivered,
    DeliveryOutcome,
    HistoryEvent,
    HistoryKind,
    LineTyped,
    Mark,
    MarkKind,
    NeedsInput,
    Note,
    PaperPrefs,
    PaperPriority,
    PrefsChange,
    PrefsField,
    PrSnapshot,
    PullRequest,
    StatusKey,
    StatusUpdate,
    Superseded,
    note_paper_id,
)
from .history import HistoryView
from .papers import DeskView, PaperPlace, PaperView, RevisionOption, Rules
from .prsource import PrSourceError
from .store import Store

MAX_ATTACHMENT_BYTES = 5_000_000
# The action log keeps this many of Peter's actions, the most recent ones. Older ones can't be undone.
# (The history keeps them all: see `HistoryEvent`.)
MAX_LOGGED_ACTION_COUNT = 200
_PICTURE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml"}


class UnknownPaper(LookupError):
    """No paper has that id: none on the desk, muted or put away."""


class UnknownRevision(LookupError):
    """The paper is there, but it has no revision with that number."""


class NotAllowed(ValueError):
    """The paper is there, but the rules don't allow that action on it."""


class UnknownMark(LookupError):
    """No mark has that id: there never was one, or Peter removed it."""


@dataclass(frozen=True)
class UploadedFile:
    filename: str
    data: bytes


class PrSource(Protocol):
    def fetch(self, force: bool = False) -> list[PullRequest]:
        """The pull requests that wait for my review, and my own. Raises PrSourceError.

        `force`: ask GitHub now, whatever the source has stored."""
        ...


class Delivery(Protocol):
    def deliver(self, pane_id: str, agent_session_id: str, text: str) -> DeliveryOutcome:
        """Deliver text (one line, or several with a line feed between them) to the agent session `agent_session_id` in a herdr pane, if that
        session is still the one in the pane and its agent is waiting for input.

        It never raises: whatever stops the delivery is the outcome.
        """
        ...


class Desk:
    def __init__(
        self, store: Store, pr_source: PrSource, delivery: Delivery, rules: Rules, clock: Callable[[], float]
    ) -> None:
        self._store = store
        self._pr_source = pr_source
        self._delivery = delivery
        self._rules = rules
        self._clock = clock
        # Two posts for one key, or two saves of one note, must not pick the same revision number.
        # And a post or a fetch of pull requests must fall wholly before or after a look, so that
        # what the look didn't show is marked at the next one. Each thing Peter does to a paper
        # reads its prefs and the action log and then writes both, so those take turns too.
        self._writing = threading.Lock()
        # One delivery to a pane at a time (a choice, a kick, or a mark sent to be explained), so two
        # presses can't both type for one revision or one mark. It's a lock of its own because a
        # delivery waits on herdr, and an agent's post mustn't wait on that.
        self._choosing = threading.Lock()

    def view(self) -> DeskView:
        """The desk as it is now. It outlines what changed since Peter's last look."""
        return self._view(self._clock(), self._store.last_looked_at())

    def look(self) -> DeskView:
        """Peter looks at the desk: the page loaded, or he asked it for the latest state.

        The answer is the desk to show him. It outlines what changed since his look before
        this one, and the next view outlines what changes from now.
        """
        with self._writing:
            now = self._clock()
            view = self._view(now, self._store.last_looked_at())
            self._store.save_last_looked_at(now)
            self._store.add_history_event(HistoryEvent(kind="look", at=now))
        return view

    def history(self, latest_count: int) -> HistoryView:
        """What Peter has done on the desk since the history was first kept, with the latest
        `latest_count` events listed. Days and times are this machine's."""
        return history.build_view(self._store.history(), latest_count, timezone=None)

    def _view(self, now: float, looked_at: float | None) -> DeskView:
        return papers.build_view(
            self._store.latest_statuses(),
            [(note, notedoc.parse(note.text)) for note in self._store.latest_notes()],
            self._store.pr_snapshot(),
            self._store.all_prefs(),
            self._rules,
            now,
            looked_at,
            self._store.action_log(),
            self._store.latest_marks(),
        )

    # --- agents ---------------------------------------------------------------

    def post_status(
        self,
        markdown: str,
        fragments: Mapping[str, str],
        attachments: Mapping[str, UploadedFile],
        expected: StatusKey,
        tab_name: str | None,
        pane_id: str | None,
        agent_session_id: str | None,
    ) -> StatusUpdate:
        """Replace the status update that the document's agent and task name.

        `expected` is the key the sender addressed; the document must agree with it.
        `tab_name` is the herdr tab the post came from, if the sender knew it,
        `pane_id` the herdr pane, if it came from one, and `agent_session_id`
        herdr's id for the agent session in that pane, if the sender knew it.
        """
        pictures = {placeholder: _picture(file) for placeholder, file in attachments.items()}
        urls = {placeholder: ATTACHMENT_PREFIX + picture.id for placeholder, picture in pictures.items()}
        content = statusdoc.parse(markdown, fragments, urls)
        if content.key != expected:
            raise statusdoc.StatusDocError(
                f"the document is for {content.key.agent}/{content.key.task}, "
                f"but it was posted to {expected.agent}/{expected.task}"
            )
        for picture in pictures.values():
            self._store.save_attachment(picture)
        with self._writing:
            now = self._clock()
            previous = self._store.latest_status(content.key)
            # A change of priority starts the wait again: how long a low-priority update asked for
            # isn't time Peter ignored it for, so it doesn't count once the update is normal.
            continues = (
                previous is not None
                and previous.content.priority == content.priority
                and _same_wait(previous.content.state, content.state)
            )
            # The paper's priority is Peter's if he chose one, whatever the agent says.
            prefs = self._prefs(content.key.paper_id)
            stays_low_priority = (
                previous is not None
                and papers.paper_priority(previous.content.priority, prefs) == "low"
                and papers.paper_priority(content.priority, prefs) == "low"
            )
            update = StatusUpdate(
                content=content,
                tab_name=tab_name,
                revision=previous.revision + 1 if previous else 1,
                posted_at=now,
                changed_at=previous.changed_at if previous and previous.content == content else now,
                state_since=previous.state_since if previous and continues else now,
                pane_id=pane_id,
                agent_session_id=agent_session_id,
            )
            self._store.save_status(update, markdown)
            # An update that stays low priority keeps what Peter did to it: nothing it says has to
            # show, so its paper stays contracted or open, as he left it.
            if previous and not continues and not stays_low_priority:
                # Muting and minimising were for the old request. A failure or a new question must show.
                # It's the agent's doing, not Peter's, so it isn't in the action log. And what Peter
                # did to the paper before comes out of the log, so that no undo or redo can put back
                # a mute or a contraction that was for the old request. The priority he chose stays.
                paper_id = content.key.paper_id
                log = self._store.action_log()
                self._store.save_prefs_and_action_log(
                    paper_id,
                    replace(prefs, muted_until=None, minimised=None),
                    ActionLog(
                        done=tuple(action for action in log.done if action.paper_id != paper_id),
                        undone=tuple(action for action in log.undone if action.paper_id != paper_id),
                    ),
                )
        return update

    def attachment(self, attachment_id: str) -> Attachment | None:
        return self._store.attachment(attachment_id)

    # --- notes ----------------------------------------------------------------

    def write_note(self, text: str) -> None:
        """Put a new note on the desk. Raises NoteError if the text can't be a note."""
        notedoc.check(text)
        now = self._clock()
        note = Note(id=secrets.token_hex(8), revision=1, text=text, written_at=now, created_at=now)
        self._store.save_note(note)
        self._remember_note("write_note", note)

    def rewrite_note(self, note_id: str, text: str) -> None:
        """Save a note that's on the desk again, as its next revision. The earlier ones are kept."""
        with self._writing:
            previous = self._store.latest_note(note_id)
            if previous is None:
                raise UnknownPaper(note_paper_id(note_id))
            self._paper_on_desk(self.view(), previous.paper_id)
            notedoc.check(text)
            if text == previous.text:
                return  # nothing was written, so there's no revision to add
            note = replace(previous, revision=previous.revision + 1, text=text, written_at=self._clock())
            self._store.save_note(note)
            self._remember_note("rewrite_note", note)

    def _remember_note(self, kind: HistoryKind, note: Note) -> None:
        """Keep in the history that Peter saved `note`, which is the revision he saved."""
        self._store.add_history_event(
            HistoryEvent(
                kind=kind,
                at=note.written_at,
                paper_id=note.paper_id,
                paper_title=notedoc.parse(note.text).title,
                detail={"revision": note.revision},
            )
        )

    # --- revisions ------------------------------------------------------------
    #
    # Reading only. Which revision the page shows is the page's own business.

    def revision_options(self, paper_id: str) -> tuple[RevisionOption, ...]:
        """The revisions of a paper on the desk, newest first. A pull request has none."""
        self._paper_on_desk(self.view(), paper_id)
        now = self._clock()
        match self._status_or_note(paper_id):
            case StatusUpdate() as update:
                return papers.status_revision_options(self._store.status_revisions(update.key), now)
            case Note() as note:
                revisions = self._store.note_revisions(note.id)
                return papers.note_revision_options([(n, notedoc.parse(n.text)) for n in revisions], now)
        return ()

    def paper_at_revision(self, paper_id: str, revision: int) -> PaperView:
        """A paper on the desk as it read at one of its revisions.

        At its latest revision that's the paper as the desk has it. Raises
        UnknownRevision if it has no such revision, as a pull request never does.
        """
        no_such_revision = UnknownRevision(f"{paper_id} has no revision {revision}")
        latest = self._paper_on_desk(self.view(), paper_id)
        if latest.revision is None:
            raise no_such_revision
        latest_number = latest.revision.number
        if revision == latest_number:
            return latest
        now = self._clock()
        match self._status_or_note(paper_id):
            case StatusUpdate() as update:
                stored_update = self._store.status_revision(update.key, revision)
                if stored_update:
                    marks = self._store.marks_shown_on(update.key, revision)
                    return papers.status_at_revision(
                        latest, latest_number, stored_update, now, marks, self._rules.timezone
                    )
            case Note() as note:
                stored_note = self._store.note_revision(note.id, revision)
                if stored_note:
                    content = notedoc.parse(stored_note.text)
                    return papers.note_at_revision(latest, latest_number, stored_note, content, now)
        raise no_such_revision

    def _status_or_note(self, paper_id: str) -> StatusUpdate | Note | None:
        """The status update or the note that a paper shows, as stored. None: neither, so a pull request."""
        for update in self._store.latest_statuses():
            if update.key.paper_id == paper_id:
                return update
        for note in self._store.latest_notes():
            if note.paper_id == paper_id:
                return note
        return None

    # --- pull requests --------------------------------------------------------

    def refresh_prs(self, force: bool = False) -> None:
        """Fetch the pull requests. On failure the last ones stay, with the error noted.

        `force`: Peter asked, so GitHub is asked now."""
        try:
            prs = self._pr_source.fetch(force=force)
        except PrSourceError as exc:
            self.note_pr_failure(str(exc))
            return
        with self._writing:
            now = self._clock()
            previous = self._store.pr_snapshot()
            previous_paper_ids = {pr.paper_id for pr in previous.prs}
            first_fetched_at_by_paper_id = {
                pr.paper_id: previous.first_fetched_at_by_paper_id.get(pr.paper_id, now)
                for pr in prs
                # One that desk had before it kept these times stays without one: it isn't new now.
                if pr.paper_id in previous.first_fetched_at_by_paper_id or pr.paper_id not in previous_paper_ids
            }
            self._store.save_pr_snapshot(
                PrSnapshot(prs=tuple(prs), fetched_at=now, first_fetched_at_by_paper_id=first_fetched_at_by_paper_id)
            )

    def note_pr_failure(self, error: str) -> None:
        self._store.save_pr_snapshot(replace(self._store.pr_snapshot(), error=error))

    # --- autonomerging ----------------------------------------------------------
    #
    # An agent that's getting pull requests merged without Peter says which ones, so that the
    # reviews module can say so on their rows, and say to chase one that's taking days.

    def start_autonomerging(self, paper_ids: Sequence[str]) -> None:
        """An agent says it's autonomerging these pull requests. Saying it again of one changes
        nothing: it keeps the time it was first said, so an agent can say it on every check."""
        self._store.start_autonomerging(paper_ids, self._clock())

    def stop_autonomerging(self, paper_ids: Sequence[str]) -> None:
        """An agent says it's no longer autonomerging these: they merged, or they need Peter. One
        that wasn't being autonomerged is left as it was."""
        self._store.stop_autonomerging(paper_ids)

    def autonomerging_prs(self) -> list[papers.AutonomergingView]:
        """Every pull request that's being autonomerged, the longest first."""
        return papers.autonomerging_list(self._store.pr_snapshot(), self._clock())

    # --- what Peter does to a paper -------------------------------------------
    #
    # The page can be a few seconds behind, and a double click asks twice. So
    # asking for what a paper already is (muting a muted paper, taking out one
    # that's on the desk) changes nothing and isn't an error.
    #
    # Each of these that does change something is an action, and goes in the
    # action log. One that changes nothing doesn't: there'd be nothing to undo.

    def mute(self, paper_id: str, option: str) -> None:
        with self._writing:
            view = self.view()
            if self._place(view, paper_id) == "muted":
                return  # the mute it already has stays as it is
            paper = self._paper_on_desk(view, paper_id)
            if option not in {o.id for group in paper.mute_groups for o in group.options}:
                raise NotAllowed(f"{paper_id} can't be muted for {option!r}")
            now = self._clock()
            self._do("mute", view, paper_id, now, {"muted_until": now + papers.MUTE_SECONDS[option]})

    def unmute(self, paper_id: str) -> None:
        with self._writing:
            view = self.view()
            if self._place(view, paper_id) == "muted":
                self._do("unmute", view, paper_id, self._clock(), {"muted_until": None})

    def set_minimised(self, paper_id: str, minimised: bool) -> None:
        with self._writing:
            view = self.view()
            paper = self._paper_on_desk(view, paper_id)
            if paper.minimised == minimised:
                return
            if minimised and not paper.can_minimise:
                raise NotAllowed(f"{paper_id} is urgent, so it can't be minimised")
            self._do("contract" if minimised else "expand", view, paper_id, self._clock(), {"minimised": minimised})

    def set_priority(self, paper_id: str, priority: PaperPriority) -> None:
        """Peter chooses a status update's priority from the list on its paper."""
        with self._writing:
            view = self.view()
            paper = self._paper_on_desk(view, paper_id)
            update = self._status_or_note(paper_id)
            if not paper.priority_options or not isinstance(update, StatusUpdate):
                raise NotAllowed(f"{paper_id} isn't a status update, so its priority can't be chosen")
            if any(option.selected and option.id == priority for option in paper.priority_options):
                return
            self._do(
                papers.PRIORITY_ACTION_KINDS[priority],
                view,
                paper_id,
                self._clock(),
                papers.prefs_for_priority(priority, update.content.priority),
            )

    def put_away(self, paper_id: str) -> None:
        with self._writing:
            view = self.view()
            if self._place(view, paper_id) == "put_away":
                return
            if not self._paper_on_desk(view, paper_id).can_put_away:
                raise NotAllowed(f"{paper_id} can't be put away; mute it instead")
            now = self._clock()
            self._do("put_away", view, paper_id, now, {"put_away_at": now})

    def take_out(self, paper_id: str) -> None:
        """Put a paper that was put away back on the desk."""
        with self._writing:
            view = self.view()
            if self._place(view, paper_id) == "put_away":
                self._do("take_out", view, paper_id, self._clock(), {"put_away_at": None})

    def choose(self, paper_id: str, revision: int, label: str, ticked_labels: Sequence[str] | None = None) -> None:
        """Peter presses the choice `label` on a status update, where he saw it at `revision`, with
        the checkboxes `ticked_labels` ticked (None: as the agent set them).

        The choice is delivered to the agent's pane, and what became of that is kept with the
        revision for the paper to show. A choice that isn't delivered isn't an error, and while
        nothing has been typed he can try again. What's typed can't be taken back, so a choice
        isn't an action and isn't in the action log. And once a choice's line is in the pane, or
        may be, no other is typed for that revision: pressing again changes nothing.
        """
        with self._choosing:
            self._paper_on_desk(self.view(), paper_id)
            update = self._status_or_note(paper_id)
            if not isinstance(update, StatusUpdate):
                raise NotAllowed(f"{paper_id} isn't a status update, so it offers no choices")
            if revision > update.revision:
                raise UnknownRevision(f"{paper_id} has no revision {revision}")
            if update.choice_attempt and isinstance(update.choice_attempt.outcome, LineTyped):
                return
            outcome: ChoiceOutcome
            sent_ticked_labels: tuple[str, ...] = ()
            if revision < update.revision:
                # The page showed him an earlier revision's choices, and its checkboxes: the agent
                # has posted since. What he ticked isn't kept, because it wasn't on these.
                outcome = Superseded()
            else:
                choice = next((choice for choice in update.content.choices if choice.label == label), None)
                if choice is None:
                    raise NotAllowed(f"{paper_id} doesn't offer the choice {label!r}")
                if update.pane_id is None:
                    raise NotAllowed(f"{paper_id} wasn't posted from a herdr pane, so a choice can't be delivered")
                if update.agent_session_id is None:
                    raise NotAllowed(f"{paper_id} was posted without its agent's session, so a choice can't be delivered")
                checkboxes = update.content.checkboxes
                if ticked_labels is None:
                    ticked_labels = [checkbox.label for checkbox in checkboxes if checkbox.starts_checked]
                offered_labels = {checkbox.label for checkbox in checkboxes}
                if unknown := [label for label in ticked_labels if label not in offered_labels]:
                    raise NotAllowed(f"{paper_id} has no checkbox {unknown[0]!r}")
                # In the agent's order, each once.
                sent_ticked_labels = tuple(checkbox.label for checkbox in checkboxes if checkbox.label in ticked_labels)
                outcome = self._delivery.deliver(
                    update.pane_id,
                    update.agent_session_id,
                    papers.message_to_agent(update.key, choice, checkboxes, sent_ticked_labels),
                )
            attempt = ChoiceAttempt(
                label=label, attempted_at=self._clock(), outcome=outcome, ticked_labels=sent_ticked_labels
            )
            self._store.save_choice_attempt(update.key, update.revision, attempt)
            # Every press that got this far is in the history, though only the latest is kept with the revision.
            self._store.add_history_event(
                HistoryEvent(
                    kind="choose",
                    at=attempt.attempted_at,
                    paper_id=paper_id,
                    paper_title=update.content.headline,
                    detail={
                        "label": label,
                        "revision": update.revision,
                        "delivered": isinstance(outcome, Delivered),
                        # Not on a superseded press: nothing was sent, so it would read as nothing ticked.
                        **(
                            {"ticked": list(sent_ticked_labels)}
                            if update.content.checkboxes and not isinstance(outcome, Superseded)
                            else {}
                        ),
                    },
                )
            )

    def kick(self, paper_id: str, revision: int) -> None:
        """Peter kicks a status update, where he saw it at `revision`: its agent is asked, in its
        pane, whether the status update is still how things are, and to post it again.

        Like a choice, it's typed into the pane of the latest revision, what became of it is kept
        with that revision, and it isn't an action. Once a kick of a revision is delivered it
        isn't typed again: kicking again changes nothing. Nor is anything typed when the agent has
        posted since the revision he saw: that post is what the kick would have asked for.
        """
        with self._choosing:
            self._paper_on_desk(self.view(), paper_id)
            update = self._status_or_note(paper_id)
            if not isinstance(update, StatusUpdate):
                raise NotAllowed(f"{paper_id} isn't a status update, so it can't be kicked")
            if revision > update.revision:
                raise UnknownRevision(f"{paper_id} has no revision {revision}")
            if revision < update.revision:
                return
            if update.kick_attempt and isinstance(update.kick_attempt.outcome, Delivered):
                return
            if update.pane_id is None or update.agent_session_id is None:
                raise NotAllowed(papers.kick_control_view(update).tooltip)
            outcome = self._delivery.deliver(update.pane_id, update.agent_session_id, papers.kick_line(update.key))
            attempt = KickAttempt(attempted_at=self._clock(), outcome=outcome)
            self._store.save_kick_attempt(update.key, update.revision, attempt)
            self._store.add_history_event(
                HistoryEvent(
                    kind="kick",
                    at=attempt.attempted_at,
                    paper_id=paper_id,
                    paper_title=update.content.headline,
                    detail={"revision": update.revision, "delivered": isinstance(outcome, Delivered)},
                )
            )

    # --- marks ----------------------------------------------------------------
    #
    # What's typed can't be taken back, and a mark that's removed is still in the history, so
    # marks aren't actions: they're not in the action log, and undo doesn't touch them.

    def mark_text(self, paper_id: str, revision: int, kind: MarkKind, block_index: int | None, start: int, quote: str) -> int:
        """Peter marks text he selected on a status update, on the revision `revision` that he
        saw. It's in its lead (`block_index` None) or one of its blocks, and it's `quote`, which
        starts at `start` in that part's text. The answer is the new mark's id.

        A "pay_grade" mark is kept in the history at once. An "explain" mark isn't sent yet:
        that's `ask_to_explain`, so the page can draw the mark while the agent is sent it.
        """
        with self._writing:
            paper = self._paper_on_desk(self.view(), paper_id)
            update = self._status_or_note(paper_id)
            if not isinstance(update, StatusUpdate) or paper.mark_control is None:
                raise NotAllowed(f"{paper_id} isn't a status update, so its text can't be marked")
            if kind == "explain" and paper.mark_control.explain_problem:
                raise NotAllowed(paper.mark_control.explain_problem)
            shown = self._store.status_revision(update.key, revision)
            if shown is None:
                raise UnknownRevision(f"{paper_id} has no revision {revision}")
            html = papers.part_html(shown, block_index)
            if html is None:
                raise NotAllowed(f"revision {revision} of {paper_id} has no block {block_index}")
            placed = marking.place(marking.text_of(html), start, quote)
            if placed is None:
                raise NotAllowed(f"revision {revision} of {paper_id} doesn't say {quote!r} there")
            mark_start, mark_end = placed
            if any(
                other.block_index == block_index and other.start < mark_end and mark_start < other.end
                for other in self._store.marks_shown_on(update.key, revision)
            ):
                raise NotAllowed("Part of that is already marked. Remove that mark first.")
            mark = Mark(
                id=0,
                key=update.key,
                revision=revision,
                kind=kind,
                block_index=block_index,
                start=mark_start,
                end=mark_end,
                quote=marking.text_of(html)[mark_start:mark_end],
                made_at=self._clock(),
            )
            mark_id = self._store.add_mark(mark)
            if kind == "pay_grade":
                self._record_mark_event("pay_grade", replace(mark, id=mark_id), update.content.headline, {})
            return mark_id

    def ask_to_explain(self, mark_id: int) -> None:
        """Ask the agent to explain the text of an "explain" mark, in its pane, or ask again.

        Like a choice, it's typed into the pane of the agent's latest revision, and what became of
        that is kept with the mark. Once its line is in the pane, or may be, it isn't typed again:
        sending it again changes nothing.
        """
        with self._choosing:
            mark = self._stored_mark(mark_id)
            if mark.kind != "explain":
                raise NotAllowed("Only text marked for an explanation is sent to the agent")
            if isinstance(mark.outcome, LineTyped):
                return
            self._paper_on_desk(self.view(), mark.key.paper_id)
            latest = self._store.latest_status(mark.key)
            assert latest is not None  # a mark is on a status update
            if latest.pane_id is None or latest.agent_session_id is None:
                raise NotAllowed(papers.mark_control_view(latest).explain_problem)
            outcome = self._delivery.deliver(
                latest.pane_id, latest.agent_session_id, papers.explain_request_line(mark.key, mark.revision, mark.quote)
            )
            self._store.save_mark_outcome(mark.id, outcome)
            self._record_mark_event(
                "explain" if mark.outcome is None else "explain_again",
                mark,
                latest.content.headline,
                {"delivered": isinstance(outcome, Delivered)},
            )

    def comment_on_mark(self, mark_id: int, comment: str) -> None:
        """Peter writes what he thinks of text he marked, for the retro, in place of what he wrote before."""
        comment = " ".join(comment.split())
        with self._writing:
            mark = self._stored_mark(mark_id)
            if comment == mark.comment:
                return
            self._store.save_mark_comment(mark.id, comment)
            self._record_mark_event("comment_mark", mark, self._latest_headline(mark.key), {"comment": comment})

    def remove_mark(self, mark_id: int) -> None:
        """Take a mark off its paper. Whatever was typed into the agent's pane for it stays there."""
        with self._writing:
            mark = self._stored_mark(mark_id)
            self._store.remove_mark(mark.id)
            self._record_mark_event("remove_mark", mark, self._latest_headline(mark.key), {"kind": mark.kind})

    def _stored_mark(self, mark_id: int) -> Mark:
        mark = self._store.mark(mark_id)
        if mark is None:
            raise UnknownMark(f"desk has no mark {mark_id}")
        return mark

    def _latest_headline(self, key: StatusKey) -> str:
        latest = self._store.latest_status(key)
        assert latest is not None  # a mark is on a status update
        return latest.content.headline

    def _record_mark_event(
        self, kind: HistoryKind, mark: Mark, paper_title: str, detail: Mapping[str, str | int | bool]
    ) -> None:
        self._store.add_history_event(
            HistoryEvent(
                kind=kind,
                at=self._clock(),
                paper_id=mark.key.paper_id,
                paper_title=paper_title,
                detail={"mark_id": mark.id, "quote": mark.quote, "revision": mark.revision, **detail},
            )
        )

    def undo(self) -> None:
        """Reverse Peter's most recent action that isn't undone. With nothing to undo, nothing changes.

        Only the prefs that the action changed go back to what they were before it. The paper may
        have changed since, or left the desk for good: its prefs are put back all the same, and
        how the paper then reads is decided as it always is.
        """
        with self._writing:
            log = self._store.action_log()
            if not log.done:
                return
            action = log.done[-1]
            prefs = replace(self._prefs(action.paper_id), **{change.field: change.before for change in action.changes})
            self._store.save_prefs_and_action_log(
                action.paper_id, prefs, ActionLog(done=log.done[:-1], undone=(action, *log.undone))
            )
            self._remember_undo_or_redo("undo", action)

    def redo(self) -> None:
        """Do again the action that Peter undid most recently. With nothing to redo, nothing changes.

        The prefs that the action changed go back to what it left them as: a mute ends when it
        would have ended, not a whole duration from now.
        """
        with self._writing:
            log = self._store.action_log()
            if not log.undone:
                return
            action = log.undone[0]
            prefs = replace(self._prefs(action.paper_id), **{change.field: change.after for change in action.changes})
            self._store.save_prefs_and_action_log(
                action.paper_id, prefs, ActionLog(done=(*log.done, action), undone=log.undone[1:])
            )
            self._remember_undo_or_redo("redo", action)

    def _remember_undo_or_redo(self, kind: HistoryKind, action: Action) -> None:
        self._store.add_history_event(
            HistoryEvent(
                kind=kind,
                at=self._clock(),
                paper_id=action.paper_id,
                paper_title=action.paper_title,
                detail={"action": action.kind},
            )
        )

    def _do(
        self,
        kind: ActionKind,
        view: DeskView,
        paper_id: str,
        now: float,
        changes: Mapping[PrefsField, bool | float | str | None],
    ) -> None:
        """Do an action of Peter's to a paper that `view` has: change its prefs, and log the action
        with what those prefs were.

        What he had undone can't be redone after it, and the log keeps only its most recent actions.
        The history keeps the action for good.
        """
        paper_title = papers.find_title(view, paper_id)
        assert paper_title is not None  # the caller found the paper in `view`
        prefs = self._prefs(paper_id)
        action = Action(
            kind=kind,
            paper_id=paper_id,
            paper_title=paper_title,
            done_at=now,
            changes=tuple(PrefsChange(field, getattr(prefs, field), after) for field, after in changes.items()),
        )
        done = (*self._store.action_log().done, action)[-MAX_LOGGED_ACTION_COUNT:]
        self._store.save_prefs_and_action_log(paper_id, replace(prefs, **changes), ActionLog(done=done, undone=()))
        muted_seconds = papers.muted_seconds(action)
        self._store.add_history_event(
            HistoryEvent(
                kind=kind,
                at=now,
                paper_id=paper_id,
                paper_title=paper_title,
                detail={} if muted_seconds is None else {"seconds": muted_seconds},
            )
        )

    def _prefs(self, paper_id: str) -> PaperPrefs:
        return self._store.all_prefs().get(paper_id, PaperPrefs())

    def _place(self, view: DeskView, paper_id: str) -> PaperPlace:
        place = papers.find_place(view, paper_id)
        if place is None:
            raise UnknownPaper(paper_id)
        return place

    def _paper_on_desk(self, view: DeskView, paper_id: str) -> PaperView:
        """The paper, for an action that's only done to a paper on the desk."""
        place = self._place(view, paper_id)
        paper = papers.find_paper(view, paper_id)
        if paper is None:
            raise NotAllowed(f"{paper_id} {_WAY_BACK[place]}")
        return paper


_WAY_BACK = {"muted": "is muted; unmute it first", "put_away": "is put away; take it out first"}


def _same_wait(before: AgentState, after: AgentState) -> bool:
    """Whether `after` continues the wait that `before` began, so its clock keeps running."""
    if isinstance(before, NeedsInput) or isinstance(after, NeedsInput):
        return before == after  # a different question is a new wait
    return type(before) is type(after)


def _picture(file: UploadedFile) -> Attachment:
    content_type = mimetypes.guess_type(file.filename)[0] or ""
    if content_type not in _PICTURE_TYPES:
        raise statusdoc.StatusDocError(f"attach: {file.filename} isn't a picture (png, jpeg, gif, webp or svg)")
    if len(file.data) > MAX_ATTACHMENT_BYTES:
        raise statusdoc.StatusDocError(f"attach: {file.filename} is over {MAX_ATTACHMENT_BYTES // 1_000_000} MB")
    return Attachment(
        # The type is part of the id, so the same bytes under another name can't change it.
        id=hashlib.sha256(content_type.encode() + b"\0" + file.data).hexdigest()[:24],
        filename=file.filename,
        content_type=content_type,
        data=file.data,
    )
