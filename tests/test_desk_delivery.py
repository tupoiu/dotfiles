"""desk: delivering a line to an agent's herdr pane, against a stand-in for the herdr program.

Nothing here runs the real herdr, so nothing is typed into a pane. The stand-in
answers at once, so no test waits, except the ones of a herdr that never answers
a command: each of those waits out a timeout of a second or less.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from desk.delivery import HerdrDelivery
from desk.domain import (
    AgentNotWaiting,
    AnotherSession,
    Delivered,
    DeliveryFailed,
    NotConfirmed,
    NotEntered,
    PaneClosed,
)

PANE_ID = "w7:pF"
# The agent session that posted the status update, as herdr names it.
SESSION_ID = "71810d70-5843-4b67-b681-c830bf33dde5"
LINE = '[desk] Peter chose "Merge now" on your status update fix-auth.'
WAITING = frozenset({"idle", "done"})

# The stand-in for herdr. It keeps each call's arguments in `calls`, and answers the Nth call of a
# command ("pane get", "agent wait") with the Nth reply `replies.json` has for it: the last one
# again once they run out, and success with nothing printed for a command that has none.
FAKE_HERDR = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path

here = Path(__file__).parent
args = sys.argv[1:]
command = " ".join(args[:2])
calls = here / "calls"
earlier = [json.loads(line) for line in calls.read_text().splitlines()] if calls.exists() else []
with calls.open("a") as log:
    log.write(json.dumps(args) + "\\n")
replies = json.loads((here / "replies.json").read_text()).get(command) or [{{}}]
reply = replies[min(sum(" ".join(call[:2]) == command for call in earlier), len(replies) - 1)]
if reply.get("hangs"):
    os.execvp("sleep", ["sleep", "30"])
sys.stdout.write(reply.get("stdout", ""))
sys.stderr.write(reply.get("stderr", ""))
sys.exit(reply.get("exit", 0))
"""

Reply = dict[str, Any]
SEND_TEXT = ["pane", "send-text", PANE_ID, LINE]
WAIT_FOR_ECHO = ["pane", "wait-output", PANE_ID, "--match", LINE[:24], "--source", "visible", "--timeout", "1000"]
ENTER = ["pane", "send-keys", PANE_ID, "enter"]
GET = ["pane", "get", PANE_ID]
WAIT_FOR_START = ["agent", "wait", PANE_ID, "--until", "working", "--until", "blocked", "--timeout", "5000"]


def pane(agent_status: str, agent: str | None = "claude", session_id: str | None = SESSION_ID) -> Reply:
    """herdr's answer to `pane get`. A pane with no agent in it has no `agent`, and one with no
    agent session has no `agent_session`."""
    session = {"agent": "claude", "kind": "id", "source": "herdr:claude", "value": session_id}
    info = {
        "pane_id": PANE_ID,
        "agent_status": agent_status,
        **({"agent": agent} if agent else {}),
        **({"agent_session": session} if session_id else {}),
    }
    return {"stdout": json.dumps({"id": "cli:pane:get", "result": {"pane": info, "type": "pane_info"}})}


def error(code: str, message: str) -> Reply:
    """How herdr reports an error: JSON on stderr, and exit status 1."""
    return {"exit": 1, "stderr": json.dumps({"error": {"code": code, "message": message}, "id": "cli:request"})}


NOT_STARTED = error("timeout", "timed out waiting for agent status")
PANE_NOT_FOUND = error("pane_not_found", f"pane {PANE_ID} not found")


class FakeHerdr:
    def __init__(self, folder: Path, replies: dict[str, list[Reply]]) -> None:
        self.path = folder / "herdr"
        self.path.write_text(FAKE_HERDR)
        self.path.chmod(0o755)
        (folder / "replies.json").write_text(json.dumps(replies))
        self._calls = folder / "calls"

    def calls(self) -> list[list[str]]:
        """The arguments of each call so far, in order."""
        return [json.loads(line) for line in self._calls.read_text().splitlines()] if self._calls.exists() else []

    def deliver(
        self, deliverable_agent_statuses: frozenset[str] = WAITING, timeout_seconds: float = 10, line: str = LINE
    ):
        delivery = HerdrDelivery(str(self.path), deliverable_agent_statuses, timeout_seconds)
        return delivery.deliver(PANE_ID, SESSION_ID, line)


@pytest.mark.parametrize("agent_status", ["idle", "done"])
def test_a_line_is_typed_and_entered_when_the_agent_is_waiting_and_delivered_once_it_starts(
    tmp_path: Path, agent_status: str
) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [pane(agent_status)]})
    assert herdr.deliver() == Delivered()
    # Enter is pressed only after the pane had its time to show the line, and once.
    assert herdr.calls() == [GET, SEND_TEXT, WAIT_FOR_ECHO, ENTER, WAIT_FOR_START]


@pytest.mark.parametrize("agent_status", ["working", "blocked", "unknown"])
def test_nothing_is_typed_when_the_agent_is_not_waiting(tmp_path: Path, agent_status: str) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [pane(agent_status)]})
    assert herdr.deliver() == AgentNotWaiting(agent_status)
    assert herdr.calls() == [GET]


@pytest.mark.parametrize("session_id", [SESSION_ID, None])
def test_nothing_is_typed_into_a_plain_shell_by_default(tmp_path: Path, session_id: str | None) -> None:
    # The agent has exited to its shell. herdr may still name its session, or not.
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("unknown", agent=None, session_id=session_id)]})
    assert herdr.deliver() == AgentNotWaiting("unknown")
    assert herdr.calls() == [GET]


@pytest.mark.parametrize("agent_status", ["idle", "done", "working", "blocked"])
def test_nothing_is_typed_when_another_session_is_in_the_pane(tmp_path: Path, agent_status: str) -> None:
    # The session that posted has ended, and Peter has started another agent in its pane.
    herdr = FakeHerdr(tmp_path, {"pane get": [pane(agent_status, session_id="another-session")]})
    assert herdr.deliver() == AnotherSession()
    assert herdr.calls() == [GET]


def test_nothing_is_typed_when_herdr_names_no_session_in_the_pane(tmp_path: Path) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("idle", session_id=None)]})
    assert herdr.deliver() == DeliveryFailed("herdr reports no agent session in the pane")
    assert herdr.calls() == [GET]


@pytest.mark.parametrize(
    "line",
    [
        "", "\nMerge now", "Merge now\n", "Merge now\r", "Merge now\r\nrm -rf ~", "Merge\x1b[2J now", "Merge\tnow",
        "Merge now\x03", "Merge \u202enow", "Merge now\n[x] one\x1b[2J",
    ],
)
def test_nothing_is_typed_unless_the_text_is_lines_of_printable_text(tmp_path: Path, line: str) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("idle")]})
    assert herdr.deliver(line=line) == DeliveryFailed("the text to type isn't lines of printable text")
    assert herdr.calls() == []  # herdr isn't even asked about the pane


def test_which_statuses_are_delivered_to_is_the_callers_choice(tmp_path: Path) -> None:
    # herdr can still name the session of an agent that it no longer sees in the pane.
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("unknown", agent=None)]})
    assert herdr.deliver(frozenset({"unknown"})) == Delivered()
    # A pane with no agent has no agent to see start: the line was typed and entered, and that's all.
    assert herdr.calls() == [GET, SEND_TEXT, WAIT_FOR_ECHO, ENTER]
    assert FakeHerdr(tmp_path, {"pane get": [pane("idle")]}).deliver(frozenset({"unknown"})) == AgentNotWaiting("idle")


def test_enter_is_pressed_even_if_the_pane_does_not_show_the_line_in_time(tmp_path: Path) -> None:
    herdr = FakeHerdr(
        tmp_path,
        {"pane get": [pane("idle")], "pane wait-output": [error("timeout", "timed out waiting for output match")]},
    )
    assert herdr.deliver() == Delivered()
    assert herdr.calls() == [GET, SEND_TEXT, WAIT_FOR_ECHO, ENTER, WAIT_FOR_START]


def test_enter_is_pressed_again_when_the_agent_did_not_start_and_is_still_waiting(tmp_path: Path) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("idle")], "agent wait": [NOT_STARTED, {}]})
    assert herdr.deliver() == Delivered()
    # The line is typed once; only Enter is repeated.
    assert herdr.calls() == [GET, SEND_TEXT, WAIT_FOR_ECHO, ENTER, WAIT_FOR_START, GET, ENTER, WAIT_FOR_START]


def test_a_line_that_the_agent_never_starts_on_is_not_confirmed(tmp_path: Path) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("idle")], "agent wait": [NOT_STARTED]})
    assert herdr.deliver() == NotConfirmed()
    assert herdr.calls() == [GET, SEND_TEXT, WAIT_FOR_ECHO, ENTER, WAIT_FOR_START, GET, ENTER, WAIT_FOR_START]


@pytest.mark.parametrize(
    "wait_failure",
    [error("server_unavailable", "no herdr server is running"), PANE_NOT_FOUND, {"exit": 2, "stderr": "unknown option"}],
)
def test_when_herdr_cannot_say_whether_the_agent_started_enter_is_not_pressed_again(
    tmp_path: Path, wait_failure: Reply
) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("idle")], "agent wait": [wait_failure]})
    assert herdr.deliver() == NotConfirmed()
    # Only herdr's own "timeout" says the agent hasn't started. Anything else says nothing of the agent.
    assert herdr.calls() == [GET, SEND_TEXT, WAIT_FOR_ECHO, ENTER, WAIT_FOR_START]


def test_when_herdr_stops_answering_after_enter_the_line_is_not_confirmed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # herdr gets the time it's asked to wait as well as its timeout, so the test asks for a short wait.
    monkeypatch.setattr("desk.delivery._START_TIMEOUT_MS", 50)
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("idle")], "agent wait": [{"hangs": True}]})
    # The calls before the wait must answer, so they get a second: on a busy machine
    # the stand-in herdr can take longer than a twentieth of one to start.
    assert herdr.deliver(timeout_seconds=1) == NotConfirmed()
    assert herdr.calls() == [GET, SEND_TEXT, WAIT_FOR_ECHO, ENTER, [*WAIT_FOR_START[:-1], "50"]]


@pytest.mark.parametrize(
    "then",
    [pane("unknown"), pane("unknown", agent=None), pane("idle", session_id="another-session"), PANE_NOT_FOUND],
)
def test_enter_is_not_pressed_again_unless_the_agent_is_still_waiting(tmp_path: Path, then: Reply) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("idle"), then], "agent wait": [NOT_STARTED]})
    assert herdr.deliver() == NotConfirmed()
    assert herdr.calls() == [GET, SEND_TEXT, WAIT_FOR_ECHO, ENTER, WAIT_FOR_START, GET]


def test_a_pane_that_no_longer_exists_is_closed(tmp_path: Path) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [PANE_NOT_FOUND]})
    assert herdr.deliver() == PaneClosed()
    assert herdr.calls() == [GET]


def test_a_pane_that_closes_before_the_line_is_typed_is_closed(tmp_path: Path) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("idle")], "pane send-text": [PANE_NOT_FOUND]})
    assert herdr.deliver() == PaneClosed()
    assert herdr.calls() == [GET, SEND_TEXT]


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (error("server_unavailable", "no herdr server is running"), "herdr said: no herdr server is running"),
        ({"exit": 2, "stderr": "unknown option"}, "herdr failed with exit status 2"),
        ({"stdout": "not json"}, "herdr answered with something desk can't read"),
        ({"stdout": '{"result": {"pane": {"pane_id": "w7:pF"}}}'}, "herdr answered with something desk can't read"),
        ({"stdout": '{"result": {"pane": {"agent_status": null}}}'}, "herdr answered with something desk can't read"),
        (
            {"stdout": '{"result": {"pane": {"agent_status": "idle", "agent_session": {"value": 7}}}}'},
            "herdr answered with something desk can't read",
        ),
        (
            {"stdout": '{"result": {"pane": {"agent_status": "idle", "agent_session": "a session"}}}'},
            "herdr answered with something desk can't read",
        ),
    ],
)
def test_a_herdr_that_fails_or_answers_oddly_is_a_failed_delivery_with_nothing_typed(
    tmp_path: Path, reply: Reply, reason: str
) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [reply]})
    assert herdr.deliver() == DeliveryFailed(reason)
    assert herdr.calls() == [GET]


def test_a_herdr_that_is_not_there_is_a_failed_delivery(tmp_path: Path) -> None:
    delivery = HerdrDelivery(str(tmp_path / "no-such-program"), WAITING, timeout_seconds=10)
    assert delivery.deliver(PANE_ID, SESSION_ID, LINE) == DeliveryFailed("desk can't run herdr (No such file or directory)")


def test_a_herdr_that_does_not_answer_in_time_is_a_failed_delivery(tmp_path: Path) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [{"hangs": True}]})
    # A second, not less: on a busy machine the stand-in herdr can take longer than a twentieth of one to start.
    assert herdr.deliver(timeout_seconds=1) == DeliveryFailed("herdr didn't answer within 1 seconds")
    assert herdr.calls() == [GET]


def test_when_herdr_stops_answering_while_typing_the_line_may_be_in_the_pane_not_entered(tmp_path: Path) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("idle")], "pane send-text": [{"hangs": True}]})
    outcome = herdr.deliver(timeout_seconds=1)  # long enough for the `pane get` before the typing to answer
    assert outcome == NotEntered(
        "herdr didn't answer within 1 seconds while it typed the line, so part or all of it may be in the pane"
    )
    assert herdr.calls() == [GET, SEND_TEXT]  # Enter isn't pressed on a line that may be half typed


def test_when_enter_cannot_be_pressed_the_line_is_typed_and_not_entered(tmp_path: Path) -> None:
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("idle")], "pane send-keys": [PANE_NOT_FOUND]})
    assert herdr.deliver() == NotEntered(
        f"the line was typed into the pane, but Enter wasn't pressed (herdr said: pane {PANE_ID} not found)"
    )
    assert herdr.calls() == [GET, SEND_TEXT, WAIT_FOR_ECHO, ENTER]


def test_text_of_several_lines_is_typed_in_one_go_and_entered_once(tmp_path: Path) -> None:
    # herdr types a line feed as Ctrl+J, which an agent's input takes as a new line of the message.
    message = '[desk] Peter responded to your status update fix-auth.\n[ ] One\n[x] Two\n\nPeter chose "Merge now".'
    herdr = FakeHerdr(tmp_path, {"pane get": [pane("idle")]})
    assert herdr.deliver(line=message) == Delivered()
    assert herdr.calls() == [
        GET,
        ["pane", "send-text", PANE_ID, message],
        # Its first line is what's looked for in the pane.
        ["pane", "wait-output", PANE_ID, "--match", "[desk] Peter responded t", "--source", "visible", "--timeout", "1000"],
        ENTER,
        WAIT_FOR_START,
    ]
