"""Deliver a line of text to an agent, by typing it into the agent's herdr pane.

herdr is another system. Every command it's given has a timeout, and whatever
goes wrong is an outcome to report, never an exception.

What's typed arrives as if Peter typed it, so nothing is typed unless herdr
reports the pane's agent in one of the statuses the delivery was told to
accept (see `ChoiceDelivery` in config.py for what herdr's statuses mean).
"""

from __future__ import annotations

import json
import subprocess
from typing import Any

from .domain import AgentNotWaiting, Delivered, DeliveryFailed, DeliveryOutcome, NotConfirmed, PaneClosed

# How long the pane's program gets to show the typed line before Enter is pressed.
_ECHO_TIMEOUT_MS = 1000
# How much of the line's start is looked for in the pane: short, so that a narrow pane doesn't wrap it.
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


class HerdrDelivery:
    def __init__(self, herdr_path: str, deliverable_agent_statuses: frozenset[str], timeout_seconds: float) -> None:
        """`timeout_seconds` is how long each herdr command gets to answer, on top of any wait it's asked to do."""
        self._herdr_path = herdr_path
        self._deliverable_agent_statuses = deliverable_agent_statuses
        self._timeout_seconds = timeout_seconds

    def deliver(self, pane_id: str, line: str) -> DeliveryOutcome:
        """Type `line` into the pane and enter it, if herdr says the pane's agent is waiting for input.

        `line` is one line of printable text. `Delivered` means the agent was seen to start on it;
        in a pane with no agent there's nothing to see, and it means the line was typed and entered.
        """
        try:
            pane_info = self._pane_info(pane_id)
        except _HerdrError as exc:
            return _not_typed(exc)
        if pane_info["agent_status"] not in self._deliverable_agent_statuses:
            return AgentNotWaiting(agent_status=pane_info["agent_status"])
        try:
            self._run("pane", "send-text", pane_id, line)
        except _HerdrTimeout as exc:
            return DeliveryFailed(f"{exc}, so the line may be in the pane, not entered")
        except _HerdrError as exc:
            return _not_typed(exc)
        self._wait_for_echo(pane_id, line)
        try:
            self._press_enter(pane_id)
        except _HerdrError as exc:
            return DeliveryFailed(f"the line was typed into the pane, but Enter wasn't pressed ({exc})")
        if "agent" not in pane_info or self._agent_started(pane_id):
            return Delivered()
        # The agent's program can take an Enter that comes too soon after the text as part of the
        # text. If herdr still says the agent is waiting, the line is still in its input: enter it again.
        try:
            if self._pane_info(pane_id)["agent_status"] in self._deliverable_agent_statuses:
                self._press_enter(pane_id)
                if self._agent_started(pane_id):
                    return Delivered()
        except _HerdrError:
            pass
        return NotConfirmed()

    def _pane_info(self, pane_id: str) -> dict[str, Any]:
        """What herdr says of the pane. It has an `agent_status`, and an `agent` when an agent is in it."""
        try:
            pane_info = json.loads(self._run("pane", "get", pane_id))["result"]["pane"]
            if not isinstance(pane_info["agent_status"], str):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            raise _HerdrError("", "herdr answered with something desk can't read") from None
        return pane_info

    def _wait_for_echo(self, pane_id: str, line: str) -> None:
        """Wait until the pane shows the start of the typed line, so that its program has taken the line in.

        If it doesn't show in time the wait is over all the same: `_agent_started` is what
        tells whether the line was entered.
        """
        try:
            self._run(
                "pane", "wait-output", pane_id, "--match", line[:_ECHO_PROBE_CHARS], "--source", "visible",
                wait_ms=_ECHO_TIMEOUT_MS,
            )
        except _HerdrError:
            pass

    def _press_enter(self, pane_id: str) -> None:
        self._run("pane", "send-keys", pane_id, "enter")

    def _agent_started(self, pane_id: str) -> bool:
        """Whether herdr saw the pane's agent start a turn, or ask something, in the time it's given."""
        try:
            self._run("agent", "wait", pane_id, "--until", "working", "--until", "blocked", wait_ms=_START_TIMEOUT_MS)
        except _HerdrError:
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
