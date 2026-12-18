"""Deliver text to an agent, by typing it into the agent's herdr pane.

herdr is another system. Every command it's given has a timeout, and whatever
goes wrong is an outcome to report, never an exception.

What's typed arrives as if Peter typed it, so nothing is typed unless herdr
reports that the pane still holds the agent session it's for, and
reports the pane's agent in one of the statuses the delivery was told to
accept (see `ChoiceDelivery` in config.py for what herdr's statuses mean).
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass

from .domain import (
    AgentNotWaiting,
    AnotherSession,
    Delivered,
    DeliveryFailed,
    DeliveryOutcome,
    NotConfirmed,
    NotEntered,
    PaneClosed,
)

# How long the pane's program gets to show the typed text before Enter is pressed.
_ECHO_TIMEOUT_MS = 1000
# How much of the first line's start is looked for in the pane: short, so that a narrow pane doesn't wrap it.
_ECHO_PROBE_CHARS = 24
# How long the agent gets to start on the line after Enter is pressed. herdr's own `agent prompt --wait`
# gives an agent the same time.
_START_TIMEOUT_MS = 5000


class _HerdrError(Exception):
    """A herdr command failed. `code` is herdr's own error code, or "" when herdr gave none."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class _HerdrTimeout(_HerdrError):
    """herdr didn't answer in time, so whether it did what it was asked isn't known."""


@dataclass(frozen=True)
class _Pane:
    """What herdr says of a pane."""

    agent_status: str
    has_agent: bool  # herdr sees an agent in it
    agent_session_id: str | None  # herdr's id for the agent session in it. None: herdr knows of none


class HerdrDelivery:
    def __init__(self, herdr_path: str, deliverable_agent_statuses: frozenset[str], timeout_seconds: float) -> None:
        """`timeout_seconds` is how long each herdr command gets to answer, on top of any wait it's asked to do."""
        self._herdr_path = herdr_path
        self._deliverable_agent_statuses = deliverable_agent_statuses
        self._timeout_seconds = timeout_seconds

    def deliver(self, pane_id: str, agent_session_id: str, text: str) -> DeliveryOutcome:
        """Type `text` into the pane and enter it, if herdr says that the pane holds the agent session
        `agent_session_id` and that its agent is waiting for input.

        `text` is one line, or several with a line feed between them. herdr types a line feed as
        Ctrl+J, which an agent's input box takes as a new line of the same message; Enter is a
        carriage return, and only that sends the message.

        `Delivered` means the agent was seen to start on it; in a pane where herdr sees no
        agent there's nothing to see, and it means the text was typed and entered.
        """
        # The caller makes the text (papers.message_to_agent, papers.kick_line or papers.explain_request_line). It's
        # checked again here, where it's typed: a carriage return would enter the text early, and
        # a control character could be a key press. The first line is the one looked for in the pane.
        lines = text.split("\n")
        if not lines[0] or not lines[-1] or not all(line.isprintable() for line in lines):
            return DeliveryFailed("the text to type isn't lines of printable text")
        try:
            pane = self._pane(pane_id)
        except _HerdrError as exc:
            return _not_typed(exc)
        refusal = self._refusal(pane, agent_session_id)
        if refusal:
            return refusal
        try:
            self._run("pane", "send-text", pane_id, text)  # all of it in one go
        except _HerdrTimeout as exc:
            return NotEntered(f"{exc} while it typed the text, so part or all of it may be in the pane")
        except _HerdrError as exc:
            return _not_typed(exc)
        self._wait_for_echo(pane_id, lines[0])
        try:
            self._press_enter(pane_id)
        except _HerdrError as exc:
            return NotEntered(f"the text was typed into the pane, but Enter wasn't pressed ({exc})")
        try:
            if not pane.has_agent or self._agent_started(pane_id):
                return Delivered()
            # The agent's program can take an Enter that comes too soon after the text as part of the
            # text. If herdr still says the agent is waiting, the text is still in its input: enter it again.
            if self._refusal(self._pane(pane_id), agent_session_id) is None:
                self._press_enter(pane_id)
                if self._agent_started(pane_id):
                    return Delivered()
        except _HerdrError:
            pass  # herdr couldn't say whether the agent started
        return NotConfirmed()

    def _refusal(self, pane: _Pane, agent_session_id: str) -> DeliveryOutcome | None:
        """Why nothing may be typed into `pane`. None: the line may be typed."""
        if pane.agent_session_id is not None and pane.agent_session_id != agent_session_id:
            return AnotherSession()
        if pane.agent_status not in self._deliverable_agent_statuses:
            return AgentNotWaiting(agent_status=pane.agent_status)
        if pane.agent_session_id is None:
            return DeliveryFailed("herdr reports no agent session in the pane")
        return None

    def _pane(self, pane_id: str) -> _Pane:
        try:
            raw = json.loads(self._run("pane", "get", pane_id))["result"]["pane"]
            session = raw.get("agent_session")
            pane = _Pane(
                agent_status=raw["agent_status"],
                has_agent=raw.get("agent") is not None,
                agent_session_id=None if session is None else session["value"],
            )
            if not isinstance(pane.agent_status, str) or not isinstance(pane.agent_session_id, str | None):
                raise TypeError
        except (ValueError, KeyError, TypeError, AttributeError):
            raise _HerdrError("", "herdr answered with something desk can't read") from None
        return pane

    def _wait_for_echo(self, pane_id: str, first_line: str) -> None:
        """Wait until the pane shows the start of the typed text's first line, so that its program has taken the text in.

        If it doesn't show in time the wait is over all the same: `_agent_started` is what
        tells whether the text was entered.
        """
        try:
            self._run(
                "pane", "wait-output", pane_id, "--match", first_line[:_ECHO_PROBE_CHARS], "--source", "visible",
                wait_ms=_ECHO_TIMEOUT_MS,
            )
        except _HerdrError:
            pass

    def _press_enter(self, pane_id: str) -> None:
        self._run("pane", "send-keys", pane_id, "enter")

    def _agent_started(self, pane_id: str) -> bool:
        """Whether herdr saw the pane's agent start a turn, or ask something, in the time it's given.

        Raises _HerdrError if herdr couldn't say.
        """
        try:
            self._run("agent", "wait", pane_id, "--until", "working", "--until", "blocked", wait_ms=_START_TIMEOUT_MS)
        except _HerdrError as exc:
            if exc.code != "timeout":  # herdr's own code for "it waited that long, and the agent didn't"
                raise
            return False
        return True

    def _run(self, *args: str, wait_ms: int = 0) -> str:
        """Run one herdr command; the answer is what it printed. `wait_ms`: how long it's asked to wait for something."""
        command = [self._herdr_path, *args, *(["--timeout", str(wait_ms)] if wait_ms else [])]
        try:
            done = subprocess.run(
                command, capture_output=True, text=True, timeout=self._timeout_seconds + wait_ms / 1000
            )
        except subprocess.TimeoutExpired:
            raise _HerdrTimeout("", f"herdr didn't answer within {self._timeout_seconds:g} seconds") from None
        except OSError as exc:
            raise _HerdrError("", f"desk can't run herdr ({exc.strerror or exc})") from None
        if done.returncode == 0:
            return done.stdout
        try:
            # herdr reports an error as JSON on stderr: {"error": {"code": ..., "message": ...}}
            error = json.loads(done.stderr)["error"]
            raise _HerdrError(str(error["code"]), f"herdr said: {error['message']}")
        except (ValueError, KeyError, TypeError):
            raise _HerdrError("", f"herdr failed with exit status {done.returncode}") from None


def _not_typed(error: _HerdrError) -> DeliveryOutcome:
    """The outcome when herdr failed before anything was typed."""
    return PaneClosed() if error.code == "pane_not_found" else DeliveryFailed(str(error))
