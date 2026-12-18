"""desk: the HTTP API and `desk post`, against a temporary database.

A fake PR source, a fake delivery and a fake clock stand in for diffweb, herdr
and time, so nothing here touches the network, types into a pane or waits.
"""

from __future__ import annotations

import base64
import json
import re
import sqlite3
import subprocess
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import ANY

import pytest
from fastapi.testclient import TestClient

from desk import cli, service
from desk.app import create_app
from desk.domain import (
    ActionLog,
    AgentNotWaiting,
    AnotherSession,
    Delivered,
    DeliveryFailed,
    DeliveryOutcome,
    NotConfirmed,
    NotEntered,
    PaneClosed,
    PrActivity,
    PrefsChange,
    PullRequest,
)
from desk.papers import Rules, UrgencyRule
from desk.prsource import PrSourceError
from desk.service import Desk
from desk.store import Store

HOUR = 3600.0
DAY = 24 * HOUR
# When the clock starts: a Monday at noon. Only time on workdays makes a paper urgent: a test that
# waits for a flag moves the clock on at most 4 days and 1 hour, so it doesn't reach a weekend, and
# a paper made before the start has the weekend before it in its count.
START = datetime(2026, 12, 7, 12, tzinfo=UTC).timestamp()
# A 1x1 PNG.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> float:
        return self.now


class FakePrSource:
    def __init__(self) -> None:
        self.prs: list[PullRequest] = []
        self.forced: list[bool] = []  # of each fetch: whether it had to ask GitHub now
        self.error: str | None = None

    def fetch(self, force: bool = False) -> list[PullRequest]:
        self.forced.append(force)
        if self.error:
            raise PrSourceError(self.error)
        return self.prs


class FakeDelivery:
    """Stands in for herdr: it keeps what it was asked to deliver, and answers with `outcome`."""

    def __init__(self) -> None:
        self.outcome: DeliveryOutcome = Delivered()
        self.asked: list[tuple[str, str]] = []  # the pane id and the line of each delivery asked for
        self.agent_session_ids: list[str] = []  # the agent session each of those was for

    def deliver(self, pane_id: str, agent_session_id: str, line: str) -> DeliveryOutcome:
        self.asked.append((pane_id, line))
        self.agent_session_ids.append(agent_session_id)
        return self.outcome


class Fixture:
    def __init__(self, tmp_path: Path) -> None:
        self.clock = Clock()
        self.source = FakePrSource()
        self.delivery = FakeDelivery()
        self.db_path = tmp_path / "state" / "desk.db"
        rule = UrgencyRule(important_after_seconds=DAY, urgent_after_seconds=2 * DAY)
        self.desk = Desk(
            store=Store(self.db_path),
            pr_source=self.source,
            delivery=self.delivery,
            rules=Rules(pr_review=rule, status_needs_input=rule, stale_after_seconds=120, diffweb_url=None, timezone=UTC),
            clock=self.clock,
        )
        self.client = TestClient(create_app(self.desk, pr_refresh_seconds=None, allowed_hosts=["testserver"]))

    def put(self, markdown: str, agent: str = "able-crane", task: str = "fix-auth", **extra: Any):
        return self.client.put(f"/api/status/{agent}/{task}", json={"markdown": markdown, **extra})

    def papers(self) -> dict[str, dict[str, Any]]:
        view = self.client.get("/api/desk").json()
        return {p["id"]: p for s in view["sections"] for p in s["papers"]}

    def review_rows(self) -> dict[str, dict[str, Any]]:
        """The rows of the reviews module, by the pull request's paper id."""
        view = self.client.get("/api/desk").json()
        return {row["id"]: row for group in view["reviews"]["groups"] for sublist in group["sublists"] for row in sublist["rows"]}

    def write_note(self, text: str) -> str:
        """Write a note through the API. The answer is its paper id."""
        before = set(self.papers())
        assert self.client.post("/api/notes", json={"text": text}).status_code == 200
        (paper_id,) = set(self.papers()) - before
        return paper_id

    def rewrite_note(self, paper_id: str, text: str):
        return self.client.put(f"/api/notes/{paper_id.removeprefix('note:')}", json={"text": text})

    def pr(self, number: int, ready_ago: float, mine: bool = False) -> PullRequest:
        """A review request, or one of my own pull requests. A review request is a row of the reviews
        module, and a paper too once it's been ignored for 2 days, which makes it urgent."""
        return PullRequest(
            repo="acme/widgets", number=number, title=f"PR {number}", url=f"https://github.com/acme/widgets/pull/{number}",
            author="jon", body_html="", mine=mine, draft=False,
            waiting_since=self.clock.now - ready_ago, updated_at=self.clock.now - ready_ago,
        )


@pytest.fixture
def fx(tmp_path: Path) -> Fixture:
    return Fixture(tmp_path)


def doc(state: str = "state: working", body: str = "# Tests in progress\n\nLead.\n\n- [x] One\n- [ ] Two\n") -> str:
    return f"---\nagent: able-crane\ntask: fix-auth\n{state}\n---\n{body}"


def test_the_page_loads_with_a_content_security_policy(fx: Fixture) -> None:
    page = fx.client.get("/")
    assert page.status_code == 200
    assert "default-src 'none'" in page.headers["content-security-policy"]
    assert 'id="surface"' in page.text


def test_the_desk_names_the_page_build_that_the_page_was_made_with(fx: Fixture) -> None:
    page_build = fx.client.get("/api/desk").headers["x-desk-page-build"]
    assert page_build
    assert f'data-page-build="{page_build}"' in fx.client.get("/").text


def test_a_browser_is_told_not_to_keep_the_page(fx: Fixture) -> None:
    # A restored tab once showed yesterday's page with today's script: a button whose icon wasn't in that page.
    assert fx.client.get("/").headers["cache-control"] == "no-store"


def test_the_page_has_desks_icon_for_the_browser_tab(fx: Fixture) -> None:
    (href,) = re.findall(r'<link rel="icon" type="image/svg\+xml" href="([^"]+)">', fx.client.get("/").text)
    assert href.startswith("/static/favicon.svg?v=")
    icon = fx.client.get(href)
    assert (icon.status_code, icon.headers["content-type"]) == (200, "image/svg+xml")


def test_posting_puts_a_paper_on_the_desk_and_posting_again_replaces_it(fx: Fixture) -> None:
    first = fx.put(doc())
    assert first.status_code == 200
    assert first.json() == {
        "agent": "able-crane", "task": "fix-auth", "revision": 1,
        "url": "http://testserver/#status:able-crane/fix-auth",
    }
    fx.clock.now += 30
    second = fx.put(doc(body="# Tests pass\n\nAll green.\n"))
    assert second.json()["revision"] == 2
    papers = fx.papers()
    assert list(papers) == ["status:able-crane/fix-auth"]
    assert papers["status:able-crane/fix-auth"]["title"] == "Tests pass"
    assert papers["status:able-crane/fix-auth"]["volatile"]["freshness"] == "updated 0s ago"


def test_how_long_an_agent_has_needed_input_survives_a_repost(fx: Fixture) -> None:
    needs = "state: needs_input\nneeds: {kind: auth, what: Run gcloud auth login}"
    fx.put(doc(needs))
    fx.clock.now += DAY + HOUR
    fx.put(doc(needs, body="# Still need auth\n"))
    paper = fx.papers()["status:able-crane/fix-auth"]
    assert paper["flag"] == {"level": "important", "label": "IMPORTANT"}
    fx.put(doc())  # back to working: the clock for needing input starts again next time
    assert fx.papers()["status:able-crane/fix-auth"]["flag"] is None


def test_a_bad_document_is_rejected_with_what_to_fix(fx: Fixture) -> None:
    reply = fx.put(doc("state: thinking"))
    assert reply.status_code == 422
    assert "state" in reply.json()["error"]
    wrong_address = fx.put(doc(), agent="calm-heron")
    assert wrong_address.status_code == 422
    assert "posted to calm-heron/fix-auth" in wrong_address.json()["error"]
    assert fx.papers() == {}


def test_a_picture_is_stored_and_served_locked_down(fx: Fixture) -> None:
    markdown = doc("state: working\nattach: {shot: shot.png}", "# With a picture\n\n## Screenshot\n{{shot}}\n")
    attachment = {"shot": {"filename": "shot.png", "data_base64": base64.b64encode(PNG).decode()}}
    assert fx.put(markdown, attachments=attachment).status_code == 200
    html = fx.papers()["status:able-crane/fix-auth"]["blocks"][0]["html"]
    src = html.split('src="')[1].split('"')[0]
    served = fx.client.get(src)
    assert served.content == PNG
    assert served.headers["content-type"] == "image/png"
    assert "sandbox" in served.headers["content-security-policy"]

    not_a_picture = {"shot": {"filename": "shot.html", "data_base64": base64.b64encode(b"<script>").decode()}}
    assert fx.put(markdown, attachments=not_a_picture).status_code == 422


def test_mute_and_unmute(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    pr_id = "pr:acme/widgets#418"
    muted = fx.client.post("/api/papers/mute", json={"paper_id": pr_id, "duration": "1h"}).json()
    assert [m["id"] for m in muted["muted"]] == [pr_id]
    assert fx.papers() == {}
    fx.client.post("/api/papers/unmute", json={"paper_id": pr_id})
    assert list(fx.papers()) == [pr_id]
    fx.client.post("/api/papers/mute", json={"paper_id": pr_id, "duration": "1h"})
    fx.clock.now += HOUR + 1
    assert list(fx.papers()) == [pr_id]


@pytest.mark.parametrize(
    ("duration", "seconds", "label"),
    [
        ("1h", HOUR, "back in 60 min"),
        ("2h", 2 * HOUR, "back in 2 hours"),
        ("6h", 6 * HOUR, "back in 6 hours"),
        ("12h", 12 * HOUR, "back in 12 hours"),
        ("1d", DAY, "back in 1 day"),
        ("2d", 2 * DAY, "back in 2 days"),
        ("3d", 3 * DAY, "back in 3 days"),
        ("5d", 5 * DAY, "back in 5 days"),
        ("7d", 7 * DAY, "back in 7 days"),
        ("14d", 14 * DAY, "back in 14 days"),
    ],
)
def test_a_mute_lasts_for_the_duration_chosen(fx: Fixture, duration: str, seconds: float, label: str) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    pr_id = "pr:acme/widgets#418"
    muted = fx.client.post("/api/papers/mute", json={"paper_id": pr_id, "duration": duration})
    assert muted.json()["muted"] == [{"id": pr_id, "title": "PR 418", "label": label}]
    fx.clock.now += seconds - 1
    assert fx.papers() == {}
    fx.clock.now += 1
    assert list(fx.papers()) == [pr_id]


def test_a_duration_that_is_not_offered_is_refused(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    pr_id = "pr:acme/widgets#418"
    offered = [o["id"] for group in fx.papers()[pr_id]["mute_groups"] for o in group["options"]]
    assert "3h" not in offered
    assert fx.client.post("/api/papers/mute", json={"paper_id": pr_id, "duration": "3h"}).status_code == 422
    assert list(fx.papers()) == [pr_id]


def test_minimise_expand_and_the_urgent_rule(fx: Fixture) -> None:
    status_id = "status:able-crane/fix-auth"
    fx.put(doc())
    fx.source.prs = [fx.pr(412, ready_ago=5 * DAY)]  # 3 workdays: urgent
    fx.desk.refresh_prs()
    assert fx.papers()[status_id]["minimised"] is False
    fx.client.post("/api/papers/minimise", json={"paper_id": status_id, "minimised": True})
    assert fx.papers()[status_id]["minimised"] is True
    fx.client.post("/api/papers/minimise", json={"paper_id": status_id, "minimised": False})
    assert fx.papers()[status_id]["minimised"] is False
    refused = fx.client.post("/api/papers/minimise", json={"paper_id": "pr:acme/widgets#412", "minimised": True})
    assert refused.status_code == 409
    assert "urgent" in refused.json()["error"]
    assert fx.client.post("/api/papers/minimise", json={"paper_id": "nope", "minimised": True}).status_code == 404
    weird = fx.client.post("/api/papers/mute", json={"paper_id": "pr:acme/widgets#412", "duration": "1y"})
    assert weird.status_code == 422


def test_a_pull_request_that_is_only_a_row_is_not_a_paper_to_act_on(fx: Fixture) -> None:
    # A review request that isn't urgent, and one of my own that's waited long enough to be.
    fx.source.prs = [fx.pr(418, ready_ago=DAY + HOUR), fx.pr(430, ready_ago=9 * DAY, mine=True)]
    fx.desk.refresh_prs()
    assert fx.papers() == {}
    assert list(fx.review_rows()) == ["pr:acme/widgets#418", "pr:acme/widgets#430"]
    for paper_id in ("pr:acme/widgets#418", "pr:acme/widgets#430"):
        for action, extra in [
            ("mute", {"duration": "1h"}), ("unmute", {}), ("minimise", {"minimised": True}), ("put-away", {}), ("take-out", {}),
        ]:
            reply = fx.client.post(f"/api/papers/{action}", json={"paper_id": paper_id, **extra})
            assert (reply.status_code, reply.json()) == (404, {"error": f"desk has no paper {paper_id}"}), action
    assert fx.client.get("/api/desk").json()["undo"] is None


def test_a_review_request_becomes_a_paper_when_it_has_been_ignored_long_enough_and_muting_it_leaves_its_row(
    fx: Fixture,
) -> None:
    pr_id = "pr:acme/widgets#418"
    fx.source.prs = [fx.pr(418, ready_ago=3 * DAY + HOUR)]  # since Friday at 11:00: 25 hours of workdays
    fx.desk.refresh_prs()
    assert fx.papers() == {}
    assert fx.review_rows()[pr_id]["next_step_tone"] == "warn"

    fx.clock.now += DAY
    paper = fx.papers()[pr_id]
    assert (paper["section"], paper["flag"]) == ("needs_me", {"level": "urgent", "label": "URGENT"})
    row = fx.review_rows()[pr_id]
    assert (row["next_step_tone"], row["volatile"]["wait_label"]) == ("late", "ignored 4d")  # 49 hours of them are on workdays

    muted = fx.client.post("/api/papers/mute", json={"paper_id": pr_id, "duration": "1h"}).json()
    assert [paper["id"] for paper in muted["muted"]] == [pr_id]
    assert fx.papers() == {}
    assert fx.review_rows()[pr_id] == row


def test_the_refresh_button_asks_github_now_and_answers_with_the_desk(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=3 * HOUR)]
    fx.desk.refresh_prs()  # as the background refresh does
    fx.source.prs = [fx.pr(418, ready_ago=3 * HOUR), fx.pr(430, ready_ago=HOUR, mine=True)]
    answer = fx.client.post("/api/reviews/refresh")
    assert answer.status_code == 200
    assert fx.source.forced == [False, True]
    rows = [row["number_label"] for group in answer.json()["reviews"]["groups"] for sublist in group["sublists"] for row in sublist["rows"]]
    assert rows == ["#418", "#430"]

    # When GitHub can't be asked, the rows stay and the desk says why.
    fx.source.error = "diffweb didn't answer"
    failed = fx.client.post("/api/reviews/refresh")
    assert failed.status_code == 200
    assert fx.review_rows().keys() == {"pr:acme/widgets#418", "pr:acme/widgets#430"}
    assert "diffweb didn't answer" in json.dumps(failed.json())


def test_put_away_until_the_agent_says_something_new(fx: Fixture) -> None:
    fx.put(doc("state: done"))
    fx.clock.now += 5
    fx.client.post("/api/papers/put-away", json={"paper_id": "status:able-crane/fix-auth"})
    assert fx.papers() == {}
    fx.clock.now += 5
    fx.put(doc("state: done"))  # the same content again: it stays away
    assert fx.papers() == {}
    fx.put(doc())
    assert list(fx.papers()) == ["status:able-crane/fix-auth"]


def test_a_paper_put_away_is_listed_and_can_be_taken_out(fx: Fixture) -> None:
    paper_id = "status:able-crane/fix-auth"
    fx.put(doc("state: done"))
    away = fx.client.post("/api/papers/put-away", json={"paper_id": paper_id}).json()
    assert away["put_away"] == [{"id": paper_id, "title": "Tests in progress", "label": "until it changes"}]
    assert away["count_label"] == "0 papers on the desk, 1 put away"
    back = fx.client.post("/api/papers/take-out", json={"paper_id": paper_id}).json()
    assert back["put_away"] == [] and list(fx.papers()) == [paper_id]


def test_taking_out_a_paper_twice_is_not_an_error(fx: Fixture) -> None:
    paper_id = "status:able-crane/fix-auth"
    fx.put(doc("state: done"))
    fx.client.post("/api/papers/put-away", json={"paper_id": paper_id})
    assert fx.client.post("/api/papers/take-out", json={"paper_id": paper_id}).status_code == 200
    again = fx.client.post("/api/papers/take-out", json={"paper_id": paper_id})
    assert again.status_code == 200
    assert again.json()["put_away"] == [] and list(fx.papers()) == [paper_id]


def test_muting_a_muted_paper_leaves_its_mute_as_it_is(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    pr_id = "pr:acme/widgets#418"
    fx.client.post("/api/papers/mute", json={"paper_id": pr_id, "duration": "1h"})
    fx.clock.now += 30 * 60
    again = fx.client.post("/api/papers/mute", json={"paper_id": pr_id, "duration": "1d"})
    assert again.status_code == 200
    assert again.json()["muted"] == [{"id": pr_id, "title": "PR 418", "label": "back in 30 min"}]


def test_asking_for_what_a_paper_already_is_changes_nothing(fx: Fixture) -> None:
    def act(action: str, paper_id: str, **extra: Any) -> tuple[int, dict[str, Any]]:
        reply = fx.client.post(f"/api/papers/{action}", json={"paper_id": paper_id, **extra})
        return reply.status_code, reply.json()

    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    pr_id, status_id = "pr:acme/widgets#418", "status:able-crane/fix-auth"
    fx.put(doc("state: done"))
    on_desk = fx.client.get("/api/desk").json()

    # On the desk: there's no mute to end and nothing to take out.
    assert act("unmute", pr_id) == (200, on_desk)
    assert act("take-out", status_id) == (200, on_desk)
    assert act("minimise", status_id, minimised=False) == (200, on_desk)

    put_away = act("put-away", status_id)[1]
    assert [p["id"] for p in put_away["put_away"]] == [status_id]
    assert act("put-away", status_id) == (200, put_away)
    assert act("unmute", status_id) == (200, put_away)

    muted = act("mute", pr_id, duration="1h")[1]
    assert [m["id"] for m in muted["muted"]] == [pr_id]
    assert act("take-out", pr_id) == (200, muted)


def test_an_action_on_a_paper_that_does_not_exist_is_still_refused(fx: Fixture) -> None:
    for action, extra in [
        ("mute", {"duration": "1h"}), ("unmute", {}), ("minimise", {"minimised": True}), ("put-away", {}), ("take-out", {}),
    ]:
        reply = fx.client.post(f"/api/papers/{action}", json={"paper_id": "status:nobody/nothing", **extra})
        assert (reply.status_code, reply.json()) == (404, {"error": "desk has no paper status:nobody/nothing"}), action


def test_the_rules_for_each_action_still_hold(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    pr_id, status_id = "pr:acme/widgets#418", "status:able-crane/fix-auth"
    fx.put(doc("state: done"))
    review = fx.client.post("/api/papers/put-away", json={"paper_id": pr_id})
    assert (review.status_code, review.json()["error"]) == (409, f"{pr_id} can't be put away; mute it instead")
    done = fx.client.post("/api/papers/mute", json={"paper_id": status_id, "duration": "1h"})
    assert (done.status_code, done.json()["error"]) == (409, f"{status_id} can't be muted for '1h'")

    # Off the desk in one way, a paper can't be taken off it in the other.
    fx.client.post("/api/papers/put-away", json={"paper_id": status_id})
    away = fx.client.post("/api/papers/minimise", json={"paper_id": status_id, "minimised": True})
    assert (away.status_code, away.json()["error"]) == (409, f"{status_id} is put away; take it out first")
    fx.client.post("/api/papers/mute", json={"paper_id": pr_id, "duration": "1h"})
    muted = fx.client.post("/api/papers/put-away", json={"paper_id": pr_id})
    assert (muted.status_code, muted.json()["error"]) == (409, f"{pr_id} is muted; unmute it first")


def test_a_minimised_paper_opens_again_when_the_agent_needs_something(fx: Fixture) -> None:
    paper_id = "status:able-crane/fix-auth"
    fx.put(doc())
    fx.client.post("/api/papers/minimise", json={"paper_id": paper_id, "minimised": True})
    fx.put(doc(body="# Still working\n"))
    assert fx.papers()[paper_id]["minimised"] is True  # more of the same: left as Peter put it
    fx.put(doc('state: needs_input\nneeds: {kind: approval, what: "OK to merge?"}'))
    assert fx.papers()[paper_id]["minimised"] is False


def test_when_fetching_prs_fails_the_last_prs_stay_with_a_notice(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=HOUR)]
    fx.desk.refresh_prs()
    fx.clock.now += 14 * 60
    fx.source.error = "diffweb couldn't refresh /api/hud: gh timed out after 20s"
    fx.desk.refresh_prs()
    view = fx.client.get("/api/desk").json()
    assert view["notices"] == [
        "Pull requests: diffweb couldn't refresh /api/hud: gh timed out after 20s. PRs were last fetched 14 min ago."
    ]
    assert list(fx.review_rows()) == ["pr:acme/widgets#418"]
    assert view["reviews"]["checked_label"] == "checked 14m ago"
    fx.source.error = None
    fx.desk.refresh_prs()
    assert fx.client.get("/api/desk").json()["notices"] == []


def send_to(fx: Fixture) -> cli.Send:
    def send(url: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        reply = fx.client.put(url, json=body)
        return reply.status_code, reply.json()

    return send


def no_tab_name() -> None:
    return None


def no_agent_session() -> None:
    return None


def test_desk_post_sends_the_document_and_the_files_it_names(fx: Fixture, tmp_path: Path) -> None:
    (tmp_path / "timings.html").write_text("<table><tr><td>4 min</td></tr></table>")
    (tmp_path / "shot.png").write_bytes(PNG)
    status = tmp_path / "status.md"
    status.write_text(
        doc(
            "state: working\nhtml: {timings: timings.html}\nattach: {shot: shot.png}",
            "# Nightly is slower\n\n## Run times\n{{timings}}\n\n## Screenshot\n{{shot}}\n",
        )
    )
    line = cli.post(status, "http://testserver", send_to(fx), no_tab_name, None, no_agent_session)
    assert line == "Posted able-crane/fix-auth (revision 1): http://testserver/#status:able-crane/fix-auth"
    blocks = fx.papers()["status:able-crane/fix-auth"]["blocks"]
    assert "<td>4 min</td>" in blocks[0]["html"]
    assert 'src="/attachments/' in blocks[1]["html"]


def test_desk_post_reports_problems_to_the_agent(fx: Fixture, tmp_path: Path) -> None:
    status = tmp_path / "status.md"
    with pytest.raises(cli.PostError, match="can't read"):
        cli.post(status, "http://testserver", send_to(fx), no_tab_name, None, no_agent_session)
    status.write_text(doc("state: working\nhtml: {timings: missing.html}"))
    with pytest.raises(cli.PostError, match="missing.html"):
        cli.post(status, "http://testserver", send_to(fx), no_tab_name, None, no_agent_session)
    status.write_text(doc("state: working", "# Headline\n\n{{chart}}\n"))
    with pytest.raises(cli.PostError, match="isn't a key"):
        cli.post(status, "http://testserver", send_to(fx), no_tab_name, None, no_agent_session)


def labels(fx: Fixture) -> tuple[str, str]:
    paper = fx.papers()["status:able-crane/fix-auth"]
    return paper["source_label"], paper["agent_label"]


def test_desk_post_sends_the_herdr_tab_and_the_paper_names_it(fx: Fixture, tmp_path: Path) -> None:
    status = tmp_path / "status.md"
    status.write_text(doc())
    cli.post(status, "http://testserver", send_to(fx), lambda: "desk 1", None, no_agent_session)
    assert labels(fx) == ("- able-crane · desk 1", "able-crane · desk 1")


def herdr_timed_out() -> str:
    raise subprocess.TimeoutExpired(["herdr", "pane", "current"], cli.HERDR_TIMEOUT_SECONDS)


def herdr_said_something_else() -> str:
    raise KeyError("result")


@pytest.mark.parametrize("find_tab_name", [no_tab_name, herdr_timed_out, herdr_said_something_else])
def test_desk_post_goes_through_without_a_tab_name(fx: Fixture, tmp_path: Path, find_tab_name: cli.FindTabName) -> None:
    sent: list[dict[str, Any]] = []

    def send(url: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        sent.append(body)
        return send_to(fx)(url, body)

    status = tmp_path / "status.md"
    status.write_text(doc())
    line = cli.post(status, "http://testserver", send, find_tab_name, None, no_agent_session)
    assert line.startswith("Posted able-crane/fix-auth (revision 1)")
    assert "tab_name" not in sent[0]
    assert labels(fx) == ("- able-crane", "able-crane")


def fake_herdr(tmp_path: Path, script: str) -> str:
    """A stand-in for the herdr program: a shell script that answers like it."""
    path = tmp_path / "herdr"
    path.write_text(f"#!/bin/sh\n{script}\n")
    path.chmod(0o755)
    return str(path)


def test_the_tab_name_is_read_from_herdr(tmp_path: Path) -> None:
    herdr_path = fake_herdr(
        tmp_path,
        """case "$*" in
  "pane current") echo '{"id":"cli:pane:current","result":{"pane":{"pane_id":"w7:pF","tab_id":"w7:t6"}}}' ;;
  "tab get w7:t6") echo '{"id":"cli:tab:get","result":{"tab":{"label":"desk 1","tab_id":"w7:t6"}}}' ;;
  *) exit 2 ;;
esac""",
    )
    assert cli.herdr_tab_name(herdr_path) == "desk 1"


@pytest.mark.parametrize(
    "script",
    ["exit 1", "echo 'herdr: no server'", """echo '{"result":{"pane":{}}}'""", """echo '{"result":{"pane":{"tab_id":"t"},"tab":{"label":7}}}'"""],
)
def test_herdr_failing_or_answering_oddly_is_an_error_for_the_caller_to_shrug_off(tmp_path: Path, script: str) -> None:
    with pytest.raises((subprocess.CalledProcessError, ValueError, KeyError, TypeError)):
        cli.herdr_tab_name(fake_herdr(tmp_path, script))
    with pytest.raises(OSError):
        cli.herdr_tab_name(str(tmp_path / "no-such-program"))


def test_a_post_without_a_tab_name_drops_the_one_before(fx: Fixture) -> None:
    fx.put(doc(), tab_name="desk 1")
    assert labels(fx) == ("- able-crane · desk 1", "able-crane · desk 1")
    fx.put(doc())
    assert labels(fx) == ("- able-crane", "able-crane")


def test_a_renamed_tab_shows_but_does_not_bring_back_a_paper_put_away(fx: Fixture) -> None:
    paper_id = "status:able-crane/fix-auth"
    fx.put(doc("state: done"), tab_name="desk 1")
    fx.clock.now += 5
    fx.client.post("/api/papers/put-away", json={"paper_id": paper_id})
    fx.clock.now += 5
    fx.put(doc("state: done"), tab_name="desk 2")  # the agent said nothing new
    assert fx.papers() == {}
    fx.client.post("/api/papers/take-out", json={"paper_id": paper_id})
    assert labels(fx) == ("- able-crane · desk 2", "able-crane · desk 2")


def test_a_tab_name_is_cut_to_one_short_line_and_never_fails_the_post(fx: Fixture) -> None:
    reply = fx.put(doc(), tab_name="  desk\n1\x1b[31m <b>bold</b> " + "x" * 200)
    assert reply.status_code == 200
    agent_label = fx.papers()["status:able-crane/fix-auth"]["agent_label"]
    assert agent_label.startswith("able-crane · desk 1 [31m <b>bold</b> xxx")
    assert len(agent_label) == len("able-crane · ") + 64
    assert fx.put(doc(), tab_name=" \n ").status_code == 200
    assert labels(fx) == ("- able-crane", "able-crane")


def test_a_mute_ends_when_the_agent_asks_for_something_else(fx: Fixture) -> None:
    paper_id = "status:able-crane/fix-auth"
    fx.put(doc('state: needs_input\nneeds: {kind: auth, what: "Log in"}'))
    fx.client.post("/api/papers/mute", json={"paper_id": paper_id, "duration": "1d"})
    fx.clock.now += 60
    fx.put(doc('state: needs_input\nneeds: {kind: auth, what: "Log in"}', body="# Still waiting\n"))
    assert fx.papers() == {}  # the same request, reworded: still muted
    fx.put(doc("state: failed"))
    assert fx.papers()[paper_id]["tone"] == "failed"


def test_a_new_question_starts_its_own_clock(fx: Fixture) -> None:
    fx.put(doc('state: needs_input\nneeds: {kind: question, what: "A or B?"}'))
    fx.clock.now += 2 * DAY + HOUR
    assert fx.papers()["status:able-crane/fix-auth"]["flag"]["level"] == "urgent"
    fx.put(doc('state: needs_input\nneeds: {kind: approval, what: "OK to merge?"}'))
    assert fx.papers()["status:able-crane/fix-auth"]["flag"] is None


def test_a_request_for_another_host_name_is_refused(fx: Fixture) -> None:
    assert fx.client.get("/api/desk", headers={"Host": "evil.example"}).status_code == 400


# What a browser sends with a request that a page on another site makes.
FROM_ANOTHER_SITE = [
    {"Origin": "https://evil.example"},
    {"Origin": "http://testserver:8788"},  # another port is another origin
    {"Origin": "null"},  # a sandboxed page, or a redirect across origins
    {"Sec-Fetch-Site": "cross-site"},
    {"Sec-Fetch-Site": "same-site"},  # another port of this machine is the same site, and still another page
    {"Origin": "http://testserver", "Sec-Fetch-Site": "cross-site"},
]


@pytest.mark.parametrize("headers", FROM_ANOTHER_SITE)
def test_a_request_from_another_site_cannot_change_the_desk(fx: Fixture, headers: dict[str, str]) -> None:
    paper_id = fx.write_note("# Today")
    act(fx, "minimise", paper_id, minimised=True)
    act(fx, "put-away", paper_id)
    undo(fx)
    look(fx)
    fx.clock.now += 60
    fx.put(doc())
    before = fx.client.get("/api/desk").json()
    assert (before["undo"]["label"], before["redo"]["label"]) == ("Undo: contract 'Today'", "Redo: put away 'Today'")

    # The three that take no body, which another site's page could send as a plain form does, and two that take JSON.
    for method, path, body in [
        ("POST", "/api/undo", None),
        ("POST", "/api/redo", None),
        ("POST", "/api/look", None),
        ("POST", "/api/papers/put-away", {"paper_id": paper_id}),
        ("PUT", "/api/status/able-crane/fix-auth", {"markdown": doc("state: failed")}),
        ("PUT", f"/api/notes/{paper_id.removeprefix('note:')}", {"text": "# Tomorrow"}),
    ]:
        refused = fx.client.request(method, path, json=body, headers=headers)
        assert (refused.status_code, refused.json()) == (
            403, {"error": "desk only takes changes from its own page, and this request came from another site"},
        ), path
    # Nothing was undone, redone, put away, posted or saved, and the look wasn't taken.
    assert fx.client.get("/api/desk").json() == before
    assert marked_in(before) == {paper_id: False, "status:able-crane/fix-auth": True}
    # Reading is still answered: another site's page can't read the answer.
    assert fx.client.get("/api/desk", headers=headers).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {},  # `desk post` and curl send neither header
        {"Origin": "http://testserver"},
        {"Origin": "http://testserver", "Sec-Fetch-Site": "same-origin"},
        {"Sec-Fetch-Site": "none"},  # typed into the address bar, or sent by a browser extension
    ],
)
def test_a_request_from_desks_own_page_or_from_no_page_can_change_the_desk(fx: Fixture, headers: dict[str, str]) -> None:
    assert fx.client.put(
        "/api/status/able-crane/fix-auth", json={"markdown": doc(NEEDS_AN_ANSWER)}, headers=headers
    ).status_code == 200
    paper_id = "status:able-crane/fix-auth"
    assert fx.client.post("/api/papers/put-away", json={"paper_id": paper_id}, headers=headers).status_code == 200
    assert standing(fx.client.post("/api/undo", headers=headers).json(), paper_id)[0] == "on the desk"
    assert standing(fx.client.post("/api/redo", headers=headers).json(), paper_id)[0] == "put_away"
    assert fx.client.post("/api/look", headers=headers).status_code == 200


def test_desk_post_only_sends_files_from_the_documents_folder(fx: Fixture, tmp_path: Path) -> None:
    (tmp_path / "secret.html").write_text("<p>secret</p>")
    folder = tmp_path / "work"
    folder.mkdir()
    status = folder / "status.md"
    status.write_text(doc("state: working\nhtml: {leak: ../secret.html}", "# Headline\n\n{{leak}}\n"))
    with pytest.raises(cli.PostError, match="outside the status document's folder"):
        cli.post(status, "http://testserver", send_to(fx), no_tab_name, None, no_agent_session)


NOTE = "# Today\n\nShip **notes**.\n"


def test_writing_a_note_puts_it_on_the_desk_in_my_notes(fx: Fixture) -> None:
    reply = fx.client.post("/api/notes", json={"text": NOTE})
    assert reply.status_code == 200
    my_notes = reply.json()["sections"][0]
    assert (my_notes["id"], my_notes["title"]) == ("my_notes", "My notes")
    (paper,) = my_notes["papers"]
    assert paper["id"] == f"note:{paper['editable_note']['note_id']}"
    assert (paper["kind"], paper["kind_label"], paper["ownership_label"]) == ("note", "Note", "By me")
    assert (paper["title"], paper["lead_html"]) == ("Today", "<p>Ship <strong>notes</strong>.</p>")
    assert paper["editable_note"]["text"] == NOTE  # as typed, for the textarea
    assert paper["volatile"]["freshness"] == "written 0s ago"
    assert reply.json() == fx.client.get("/api/desk").json()
    assert reply.json()["count_label"] == "1 paper on the desk"


def test_each_note_gets_its_own_id_and_the_newest_is_first(fx: Fixture) -> None:
    first = fx.write_note("First")
    fx.clock.now += 60
    second = fx.write_note("Second")
    assert first != second
    assert list(fx.papers()) == [second, first]


def test_a_note_with_one_line_has_only_a_title(fx: Fixture) -> None:
    paper_id = fx.write_note("## Ask Jon about `retry`")
    paper = fx.papers()[paper_id]
    assert (paper["title"], paper["title_html"], paper["lead_html"]) == (
        "Ask Jon about `retry`", "Ask Jon about <code>retry</code>", "",
    )


def test_saving_a_note_again_adds_a_revision_and_keeps_the_earlier_ones(fx: Fixture) -> None:
    paper_id = fx.write_note(NOTE)
    fx.clock.now += 5 * 60
    edited = fx.rewrite_note(paper_id, "# Tomorrow\n\nRest.")
    assert edited.status_code == 200
    (paper,) = edited.json()["sections"][0]["papers"]
    assert (paper["id"], paper["title"], paper["lead_html"]) == (paper_id, "Tomorrow", "<p>Rest.</p>")
    assert paper["editable_note"]["text"] == "# Tomorrow\n\nRest."
    assert paper["volatile"]["freshness"] == "written 0s ago"

    fx.clock.now += 5 * 60
    assert fx.rewrite_note(paper_id, "# Tomorrow\n\nRest.").status_code == 200  # the same text: nothing to add
    assert fx.papers()[paper_id]["volatile"]["freshness"] == "written 5 min ago"

    with closing(sqlite3.connect(fx.db_path)) as db:
        revisions = db.execute("SELECT note_id, revision, text, written_at FROM note_revisions ORDER BY revision").fetchall()
    note_id = paper_id.removeprefix("note:")
    assert revisions == [(note_id, 1, NOTE, START), (note_id, 2, "# Tomorrow\n\nRest.", START + 300)]


@pytest.mark.parametrize(
    ("text", "problem"),
    [("", "can't be empty"), (" \n\n", "can't be empty"), ("#", "can't be empty"), ("x" * 20_001, "up to 20 kB")],
)
def test_an_empty_or_oversized_note_is_refused_and_nothing_is_saved(fx: Fixture, text: str, problem: str) -> None:
    new = fx.client.post("/api/notes", json={"text": text})
    assert new.status_code == 422 and problem in new.json()["error"]
    assert fx.papers() == {}

    paper_id = fx.write_note(NOTE)
    edited = fx.rewrite_note(paper_id, text)
    assert edited.status_code == 422 and problem in edited.json()["error"]
    assert fx.papers()[paper_id]["editable_note"]["text"] == NOTE


def test_a_note_of_exactly_20_kb_is_saved(fx: Fixture) -> None:
    assert fx.client.post("/api/notes", json={"text": "x" * 20_000}).status_code == 200


def test_saving_a_note_that_does_not_exist_is_a_404(fx: Fixture) -> None:
    fx.write_note(NOTE)
    reply = fx.client.put("/api/notes/nope", json={"text": "Hello"})
    assert (reply.status_code, reply.json()) == (404, {"error": "desk has no paper note:nope"})


def test_a_note_can_be_minimised_and_muted(fx: Fixture) -> None:
    paper_id = fx.write_note(NOTE)
    assert fx.papers()[paper_id]["minimised"] is False
    fx.client.post("/api/papers/minimise", json={"paper_id": paper_id, "minimised": True})
    assert fx.papers()[paper_id]["minimised"] is True
    fx.rewrite_note(paper_id, "# Tomorrow")  # saving it doesn't open it again
    assert fx.papers()[paper_id]["minimised"] is True
    fx.client.post("/api/papers/minimise", json={"paper_id": paper_id, "minimised": False})
    assert fx.papers()[paper_id]["minimised"] is False

    muted = fx.client.post("/api/papers/mute", json={"paper_id": paper_id, "duration": "1h"})
    assert muted.status_code == 200
    assert [p["id"] for p in muted.json()["muted"]] == [paper_id]
    assert fx.papers() == {}
    fx.client.post("/api/papers/unmute", json={"paper_id": paper_id})
    assert list(fx.papers()) == [paper_id]


def test_a_note_put_away_stays_away_until_it_is_taken_out(fx: Fixture) -> None:
    paper_id = fx.write_note(NOTE)
    fx.clock.now += 60
    away = fx.client.post("/api/papers/put-away", json={"paper_id": paper_id}).json()
    assert away["put_away"] == [{"id": paper_id, "title": "Today", "label": "until you take it out"}]
    assert fx.papers() == {}

    # It can't change while it's away, so nothing brings it back but taking it out.
    edited = fx.rewrite_note(paper_id, "# Tomorrow")
    assert (edited.status_code, edited.json()["error"]) == (409, f"{paper_id} is put away; take it out first")
    fx.clock.now += 30 * DAY
    assert fx.papers() == {}

    back = fx.client.post("/api/papers/take-out", json={"paper_id": paper_id}).json()
    assert back["put_away"] == []
    assert fx.papers()[paper_id]["title"] == "Today"
    assert fx.rewrite_note(paper_id, "# Tomorrow").status_code == 200


def test_notes_leave_the_rest_of_the_desk_as_it_was(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    fx.put(doc())
    view = fx.client.get("/api/desk").json()
    assert [(s["id"], [p["id"] for p in s["papers"]]) for s in view["sections"]] == [
        ("my_notes", []),
        ("needs_me", ["pr:acme/widgets#418"]),
        ("agents", ["status:able-crane/fix-auth"]),
        ("low_priority", []),
    ]
    assert all(p["editable_note"] is None for s in view["sections"] for p in s["papers"])


# --- revisions ----------------------------------------------------------------

STATUS_PAPER_ID = "status:able-crane/fix-auth"


def revisions_of(fx: Fixture, paper_id: str):
    return fx.client.get("/api/papers/revisions", params={"paper_id": paper_id})


def at_revision(fx: Fixture, paper_id: str, revision: int):
    return fx.client.get("/api/papers/revision", params={"paper_id": paper_id, "revision": revision})


def post_three_revisions(fx: Fixture) -> None:
    """r1 is working, r2 asks a question an hour later, and r3 is done two hours after that."""
    fx.put(doc(body="# Reading the code\n\nNothing yet.\n"), tab_name="desk 1")
    fx.clock.now += HOUR
    fx.put(doc('state: needs_input\nneeds: {kind: question, what: "Merge now?"}', "# A question\n\nSee below.\n"))
    fx.clock.now += 2 * HOUR
    fx.put(doc("state: done", "# All green\n\nDone.\n"))


def test_each_paper_on_the_desk_says_which_revision_it_shows(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    fx.put(doc())
    first = {"number": 1, "label": "r1", "is_latest": True, "previous_number": None}
    assert fx.papers()[STATUS_PAPER_ID]["revision"] == first
    before = fx.papers()[STATUS_PAPER_ID]["fingerprint"]
    fx.put(doc())  # the same content again is still a revision
    assert fx.papers()[STATUS_PAPER_ID]["revision"] == {"number": 2, "label": "r2", "is_latest": True, "previous_number": 1}
    assert fx.papers()[STATUS_PAPER_ID]["fingerprint"] == before

    note_paper_id = fx.write_note(NOTE)
    assert fx.papers()[note_paper_id]["revision"] == first
    fx.rewrite_note(note_paper_id, "# Tomorrow")
    assert fx.papers()[note_paper_id]["revision"]["label"] == "r2"
    assert fx.papers()["pr:acme/widgets#418"]["revision"] is None


def test_the_revisions_of_a_status_update_are_listed_newest_first(fx: Fixture) -> None:
    post_three_revisions(fx)
    fx.clock.now += 40
    reply = revisions_of(fx, STATUS_PAPER_ID)
    assert reply.status_code == 200
    assert reply.json() == {
        "revisions": [
            {"number": 3, "label": "r3", "title": "All green", "age_label": "40s ago", "is_latest": True},
            {"number": 2, "label": "r2", "title": "A question", "age_label": "2 hours ago", "is_latest": False},
            {"number": 1, "label": "r1", "title": "Reading the code", "age_label": "3 hours ago", "is_latest": False},
        ]
    }


def test_the_revisions_of_a_note_are_listed_with_the_title_each_had(fx: Fixture) -> None:
    paper_id = fx.write_note(NOTE)
    fx.clock.now += 5 * 60
    fx.rewrite_note(paper_id, "# Tomorrow\n\nRest.")
    assert revisions_of(fx, paper_id).json() == {
        "revisions": [
            {"number": 2, "label": "r2", "title": "Tomorrow", "age_label": "0s ago", "is_latest": True},
            {"number": 1, "label": "r1", "title": "Today", "age_label": "5 min ago", "is_latest": False},
        ]
    }


def test_a_status_update_at_its_latest_revision_is_the_paper_on_the_desk(fx: Fixture) -> None:
    post_three_revisions(fx)
    reply = at_revision(fx, STATUS_PAPER_ID, 3)
    assert reply.status_code == 200
    assert reply.json() == fx.papers()[STATUS_PAPER_ID]
    assert reply.json()["revision"] == {"number": 3, "label": "r3", "is_latest": True, "previous_number": 2}
    assert reply.json()["can_put_away"] is True


def test_a_status_update_at_an_earlier_revision_says_what_it_said_then_with_no_actions(fx: Fixture) -> None:
    post_three_revisions(fx)
    fx.clock.now += 3 * DAY  # the question would be urgent by now, if it were still what the update says
    latest = fx.papers()[STATUS_PAPER_ID]

    asked = at_revision(fx, STATUS_PAPER_ID, 2).json()
    assert (asked["id"], asked["title"], asked["lead_html"]) == (STATUS_PAPER_ID, "A question", "<p>See below.</p>")
    assert asked["note_html"] == "Needs your answer: Merge now?"
    assert asked["revision"] == {"number": 2, "label": "r2 of 3", "is_latest": False, "previous_number": 1}
    assert asked["volatile"] == {
        "age": "3d", "wait_note": "", "freshness": "posted 3 days ago", "freshness_tone": "idle",
        "choice_outcome_label": "", "kick_outcome_label": "", "entry_age_by_id": {}, "mark_label_by_id": {},
    }
    assert (asked["flag"], asked["tone"]) == (None, "")
    assert (asked["mute_groups"], asked["can_put_away"], asked["editable_note"]) == ([], False, None)
    # Where the paper sits and whether it's contracted are as they are now.
    assert (asked["section"], asked["minimised"], asked["can_minimise"]) == ("agents", False, True)
    assert asked["fingerprint"] not in ("", latest["fingerprint"])

    first = at_revision(fx, STATUS_PAPER_ID, 1).json()
    assert (first["title"], first["agent_label"]) == ("Reading the code", "able-crane \u00b7 desk 1")
    assert first["revision"] == {"number": 1, "label": "r1 of 3", "is_latest": False, "previous_number": None}
    assert fx.papers()[STATUS_PAPER_ID] == latest  # looking back changed nothing


def test_an_earlier_revision_is_contracted_when_its_paper_is(fx: Fixture) -> None:
    post_three_revisions(fx)
    fx.client.post("/api/papers/minimise", json={"paper_id": STATUS_PAPER_ID, "minimised": True})
    assert at_revision(fx, STATUS_PAPER_ID, 1).json()["minimised"] is True


def test_a_note_at_its_latest_and_at_an_earlier_revision(fx: Fixture) -> None:
    paper_id = fx.write_note(NOTE)
    fx.clock.now += 5 * 60
    fx.rewrite_note(paper_id, "# Tomorrow\n\nRest.")

    assert at_revision(fx, paper_id, 2).json() == fx.papers()[paper_id]
    first = at_revision(fx, paper_id, 1).json()
    assert (first["id"], first["title"], first["lead_html"]) == (paper_id, "Today", "<p>Ship <strong>notes</strong>.</p>")
    assert first["revision"] == {"number": 1, "label": "r1 of 2", "is_latest": False, "previous_number": None}
    assert first["volatile"]["freshness"] == "written 5 min ago"
    assert (first["editable_note"], first["can_put_away"], first["mute_groups"]) == (None, False, [])
    assert first["can_minimise"] is True


def test_a_picture_from_an_earlier_revision_still_loads(fx: Fixture) -> None:
    with_picture = doc("state: working\nattach: {shot: shot.png}", "# With a picture\n\n## Screenshot\n{{shot}}\n")
    attachment = {"shot": {"filename": "shot.png", "data_base64": base64.b64encode(PNG).decode()}}
    assert fx.put(with_picture, attachments=attachment).status_code == 200
    assert fx.put(doc(body="# Without it\n")).status_code == 200
    assert fx.papers()[STATUS_PAPER_ID]["blocks"] == []

    html = at_revision(fx, STATUS_PAPER_ID, 1).json()["blocks"][0]["html"]
    served = fx.client.get(html.split('src="')[1].split('"')[0])
    assert (served.status_code, served.content) == (200, PNG)


@pytest.mark.parametrize("revision", [0, 4, -1])
def test_a_revision_that_a_paper_does_not_have_is_a_404(fx: Fixture, revision: int) -> None:
    post_three_revisions(fx)
    reply = at_revision(fx, STATUS_PAPER_ID, revision)
    assert (reply.status_code, reply.json()) == (404, {"error": f"{STATUS_PAPER_ID} has no revision {revision}"})


def test_a_revision_must_be_a_whole_number(fx: Fixture) -> None:
    post_three_revisions(fx)
    reply = fx.client.get("/api/papers/revision", params={"paper_id": STATUS_PAPER_ID, "revision": "latest"})
    assert reply.status_code == 422


def test_the_revisions_of_a_paper_that_does_not_exist_are_a_404(fx: Fixture) -> None:
    post_three_revisions(fx)
    for paper_id in ("status:able-crane/nope", "note:nope", "pr:acme/widgets#1", "nonsense"):
        expected = (404, {"error": f"desk has no paper {paper_id}"})
        assert (revisions_of(fx, paper_id).status_code, revisions_of(fx, paper_id).json()) == expected
        assert (at_revision(fx, paper_id, 1).status_code, at_revision(fx, paper_id, 1).json()) == expected


def test_a_pull_request_that_is_only_a_row_has_no_revisions_to_ask_for(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=3 * HOUR)]
    fx.desk.refresh_prs()
    paper_id = "pr:acme/widgets#418"
    expected = (404, {"error": f"desk has no paper {paper_id}"})
    assert (revisions_of(fx, paper_id).status_code, revisions_of(fx, paper_id).json()) == expected
    assert (at_revision(fx, paper_id, 1).status_code, at_revision(fx, paper_id, 1).json()) == expected


def test_a_pull_request_has_no_revisions(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    paper_id = "pr:acme/widgets#418"
    assert (revisions_of(fx, paper_id).status_code, revisions_of(fx, paper_id).json()) == (200, {"revisions": []})
    reply = at_revision(fx, paper_id, 1)
    assert (reply.status_code, reply.json()) == (404, {"error": f"{paper_id} has no revision 1"})


def test_a_paper_that_is_off_the_desk_does_not_show_its_revisions(fx: Fixture) -> None:
    post_three_revisions(fx)
    fx.client.post("/api/papers/put-away", json={"paper_id": STATUS_PAPER_ID})
    expected = (409, {"error": f"{STATUS_PAPER_ID} is put away; take it out first"})
    assert (revisions_of(fx, STATUS_PAPER_ID).status_code, revisions_of(fx, STATUS_PAPER_ID).json()) == expected
    reply = at_revision(fx, STATUS_PAPER_ID, 1)
    assert (reply.status_code, reply.json()) == expected


# --- what changed since Peter's last look -------------------------------------


def look(fx: Fixture) -> dict[str, bool]:
    """Look at the desk, as the page does when it loads or is asked for the latest state. The answer is which papers are marked."""
    reply = fx.client.post("/api/look")
    assert reply.status_code == 200
    return marked_in(reply.json())


def marked_in(view: dict[str, Any]) -> dict[str, bool]:
    return {p["id"]: p["changed_since_look"] for s in view["sections"] for p in s["papers"]}


def test_a_look_marks_what_changed_since_the_look_before_it(fx: Fixture) -> None:
    first, second = "status:able-crane/first", "status:able-crane/second"
    fx.put(doc().replace("fix-auth", "first"), task="first")
    fx.clock.now += 60
    assert look(fx) == {first: False}  # Peter had never looked, so nothing is new to him
    fx.clock.now += 60
    fx.put(doc().replace("fix-auth", "second"), task="second")
    fx.clock.now += 60
    # Only what was posted after the first look is marked, and it stays marked until the next look.
    assert look(fx) == {first: False, second: True}
    fx.clock.now += 60
    assert look(fx) == {first: False, second: False}


def test_reading_the_desk_is_not_a_look(fx: Fixture) -> None:
    look(fx)
    fx.clock.now += 60
    fx.put(doc())
    fx.clock.now += 60
    # The page reads the desk every 5 seconds. That marks what a look would, and it isn't one.
    assert marked_in(fx.client.get("/api/desk").json()) == {STATUS_PAPER_ID: True}
    read = fx.client.get("/api/desk").json()
    assert marked_in(read) == {STATUS_PAPER_ID: True}
    assert fx.client.post("/api/look").json() == read  # a look answers with the same desk
    assert marked_in(fx.client.get("/api/desk").json()) == {STATUS_PAPER_ID: False}


def test_posting_the_same_content_again_is_not_a_change(fx: Fixture) -> None:
    fx.put(doc())
    fx.clock.now += 60
    look(fx)
    fx.clock.now += 60
    fx.put(doc())
    assert look(fx) == {STATUS_PAPER_ID: False}
    fx.clock.now += 60
    fx.put(doc(body="# Something else\n"))
    assert look(fx) == {STATUS_PAPER_ID: True}


def test_a_pull_request_is_marked_when_desk_first_fetched_it_after_the_last_look(fx: Fixture) -> None:
    old, new = "pr:acme/widgets#412", "pr:acme/widgets#418"
    # The review was asked for 3 days ago, but desk only has the pull request once it has fetched it.
    fx.source.prs = [fx.pr(412, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    fx.clock.now += 60
    look(fx)
    fx.clock.now += 60
    fx.source.prs = [fx.pr(412, ready_ago=5 * DAY), fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    fx.clock.now += 60
    fx.desk.refresh_prs()  # fetching it again doesn't make it new again
    assert look(fx) == {old: False, new: True}
    assert look(fx) == {old: False, new: False}


def test_a_row_is_marked_when_desk_first_fetched_its_pull_request_after_the_last_look(fx: Fixture) -> None:
    def look_at_rows() -> dict[str, bool]:
        """Look at the desk. The answer is which rows of the reviews module are marked."""
        view = fx.client.post("/api/look").json()
        return {row["id"]: row["changed_since_look"] for group in view["reviews"]["groups"] for sublist in group["sublists"] for row in sublist["rows"]}

    old, new, mine = "pr:acme/widgets#412", "pr:acme/widgets#418", "pr:acme/widgets#430"
    fx.source.prs = [fx.pr(412, ready_ago=HOUR)]
    fx.desk.refresh_prs()
    fx.clock.now += 60
    assert look_at_rows() == {old: False}
    fx.clock.now += 60
    fx.source.prs = [fx.pr(412, ready_ago=HOUR), fx.pr(418, ready_ago=HOUR), fx.pr(430, ready_ago=HOUR, mine=True)]
    fx.desk.refresh_prs()
    # None of them is a paper, and the rows of the two that are new are marked until the next look.
    assert fx.papers() == {}
    assert look_at_rows() == {old: False, new: True, mine: True}
    assert look_at_rows() == {old: False, new: False, mine: False}


def test_a_review_request_is_answered_with_its_entries_from_what_is_stored(fx: Fixture) -> None:
    activity = PrActivity(kind="comment", review_state=None, actor="amy", by_me=False, happened_at=fx.clock.now - 2 * HOUR)
    # Ignored for 3 workdays, so it's urgent: only then is a review request a paper.
    fx.source.prs = [replace(fx.pr(412, ready_ago=5 * DAY), ready_at=fx.clock.now - 5 * DAY, last_activity=activity)]
    fx.desk.refresh_prs()
    paper = fx.papers()["pr:acme/widgets#412"]
    assert paper["entries_before_title"] == [
        {"id": "repo", "label": "", "text": "widgets", "tooltip": "acme/widgets", "url": None, "icon": "", "tone": ""},
        {
            "id": "number", "label": "", "text": "#412", "tooltip": "open on GitHub",
            "url": "https://github.com/acme/widgets/pull/412", "icon": "", "tone": "open",
        },
    ]
    assert [(entry["id"], entry["label"], entry["text"]) for entry in paper["entries_under_title"]] == [
        ("author", "", "jon"), ("ready_for", "ready for", ""), ("last_activity", "", "amy commented ·"),
    ]
    assert paper["volatile"]["entry_age_by_id"] == {"ready_for": "5d", "last_activity": "2h"}
    # Its row says the same of it.
    row = fx.review_rows()["pr:acme/widgets#412"]
    assert row["activity_label"] == "amy commented"
    assert row["volatile"] == {"activity_age": "2h", "autonomerging_since_label": "", "wait_label": "ignored 5d"}
    assert (row["author_label"], row["reviewer_groups"]) == ("@jon", [])
    # The pull requests are stored with what the entries are built from, so a desk that's started
    # again has them before its first fetch.
    assert Store(fx.db_path).pr_snapshot().prs == tuple(fx.source.prs)


def test_a_pull_request_from_before_desk_kept_when_it_first_fetched_each_is_not_new(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(412, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    with closing(sqlite3.connect(fx.db_path)) as db, db:
        db.execute("UPDATE pr_snapshot SET first_fetched_at = '{}'")  # as migration 3 leaves a snapshot
    look(fx)
    fx.clock.now += 60
    fx.desk.refresh_prs()
    assert look(fx) == {"pr:acme/widgets#412": False}


def test_a_note_is_never_marked(fx: Fixture) -> None:
    look(fx)
    fx.clock.now += 60
    note_paper_id = fx.write_note(NOTE)
    fx.rewrite_note(note_paper_id, "# Tomorrow")
    assert look(fx) == {note_paper_id: False}


def test_an_earlier_revision_is_marked_as_its_paper_is(fx: Fixture) -> None:
    look(fx)
    fx.clock.now += 60
    post_three_revisions(fx)
    assert at_revision(fx, STATUS_PAPER_ID, 1).json()["changed_since_look"] is True
    look(fx)
    look(fx)
    assert at_revision(fx, STATUS_PAPER_ID, 1).json()["changed_since_look"] is False


# --- the action log: undo and redo ----------------------------------------------

NEEDS_AN_ANSWER = 'state: needs_input\nneeds: {kind: question, what: "Merge now?"}'
LEGEND = "# Flame map legend\n"
# Each of Peter's actions on one status update that needs an answer, in an order in which each
# changes something: the action and what it's sent with, then how it reads as a thing to undo
# or redo, and as a thing that's done.
ACTIONS = [
    ("mute", {"duration": "1d"}, "mute 'Flame map legend' for 1 day", "Muted 'Flame map legend' for 1 day"),
    ("unmute", {}, "unmute 'Flame map legend'", "Unmuted 'Flame map legend'"),
    ("minimise", {"minimised": True}, "contract 'Flame map legend'", "Contracted 'Flame map legend'"),
    ("minimise", {"minimised": False}, "expand 'Flame map legend'", "Expanded 'Flame map legend'"),
    ("put-away", {}, "put away 'Flame map legend'", "Put away 'Flame map legend'"),
    ("take-out", {}, "take out 'Flame map legend'", "Took out 'Flame map legend'"),
]


def act(fx: Fixture, action: str, paper_id: str, **extra: Any) -> dict[str, Any]:
    """Do one of Peter's actions to a paper. The answer is the desk afterwards."""
    reply = fx.client.post(f"/api/papers/{action}", json={"paper_id": paper_id, **extra})
    assert reply.status_code == 200, reply.text
    return reply.json()


def undo(fx: Fixture) -> dict[str, Any]:
    reply = fx.client.post("/api/undo")
    assert reply.status_code == 200, reply.text
    return reply.json()


def redo(fx: Fixture) -> dict[str, Any]:
    reply = fx.client.post("/api/redo")
    assert reply.status_code == 200, reply.text
    return reply.json()


def undo_and_redo_labels(view: dict[str, Any]) -> tuple[str | None, str | None]:
    """What the view says undo and redo would do. None: nothing."""
    return (view["undo"] and view["undo"]["label"], view["redo"] and view["redo"]["label"])


def standing(view: dict[str, Any], paper_id: str) -> tuple[str, Any]:
    """How a paper stands in a view: where it is, and whether it's minimised (on the desk) or how its slip reads (off it)."""
    for section in view["sections"]:
        for paper in section["papers"]:
            if paper["id"] == paper_id:
                return ("on the desk", paper["minimised"])
    for place in ("muted", "put_away"):
        for paper in view[place]:
            if paper["id"] == paper_id:
                return (place, paper["label"])
    raise AssertionError(f"the desk has no {paper_id}")


def logged(fx: Fixture) -> ActionLog:
    """The action log as it's stored."""
    return Store(fx.db_path).action_log()


def test_each_action_is_logged_and_the_view_says_what_undo_would_do(fx: Fixture) -> None:
    fx.put(doc(NEEDS_AN_ANSWER, body=LEGEND))
    view = fx.client.get("/api/desk").json()
    assert (view["undo"], view["redo"]) == (None, None)  # nothing has been done yet

    for action, extra, to_do, done_label in ACTIONS:
        fx.clock.now += 60
        view = act(fx, action, STATUS_PAPER_ID, **extra)
        assert view["undo"] == {"paper_id": STATUS_PAPER_ID, "label": f"Undo: {to_do}", "done_label": done_label}
        assert view["redo"] is None
        assert fx.client.get("/api/desk").json() == view  # the page's next poll says the same

    # The log has what was done, to which paper, when, and what it changed in the paper's prefs.
    start = fx.clock.now - 6 * 60
    mute, unmute, contract, expand, put_away, take_out = logged(fx).done
    assert logged(fx).undone == ()
    assert [action.kind for action in logged(fx).done] == ["mute", "unmute", "contract", "expand", "put_away", "take_out"]
    assert {(action.paper_id, action.paper_title) for action in logged(fx).done} == {(STATUS_PAPER_ID, "Flame map legend")}
    assert [action.done_at for action in logged(fx).done] == [start + 60 * n for n in range(1, 7)]
    assert mute.changes == (PrefsChange("muted_until", before=None, after=mute.done_at + DAY),)
    assert unmute.changes == (PrefsChange("muted_until", before=mute.done_at + DAY, after=None),)
    assert contract.changes == (PrefsChange("minimised", before=None, after=True),)
    assert expand.changes == (PrefsChange("minimised", before=True, after=False),)
    assert put_away.changes == (PrefsChange("put_away_at", before=None, after=put_away.done_at),)
    assert take_out.changes == (PrefsChange("put_away_at", before=put_away.done_at, after=None),)


def test_each_action_can_be_undone_and_redone(fx: Fixture) -> None:
    fx.put(doc(NEEDS_AN_ANSWER, body=LEGEND))
    for action, extra, to_do, _ in ACTIONS:
        before = standing(fx.client.get("/api/desk").json(), STATUS_PAPER_ID)
        after = standing(act(fx, action, STATUS_PAPER_ID, **extra), STATUS_PAPER_ID)
        assert after != before, action

        undone = undo(fx)
        assert standing(undone, STATUS_PAPER_ID) == before, action
        assert undone["redo"]["label"] == f"Redo: {to_do}"
        assert undone["redo"]["paper_id"] == STATUS_PAPER_ID

        redone = redo(fx)
        assert standing(redone, STATUS_PAPER_ID) == after, action
        assert undo_and_redo_labels(redone) == (f"Undo: {to_do}", None)
    assert len(logged(fx).done) == len(ACTIONS)  # undoing and redoing add nothing to the log


def test_undo_goes_back_through_the_actions_and_redo_comes_forward_again(fx: Fixture) -> None:
    today, tomorrow = fx.write_note("# Today"), fx.write_note("# Tomorrow")
    act(fx, "minimise", today, minimised=True)
    act(fx, "put-away", tomorrow)
    view = act(fx, "put-away", today)
    assert undo_and_redo_labels(view) == ("Undo: put away 'Today'", None)

    view = undo(fx)
    assert undo_and_redo_labels(view) == ("Undo: put away 'Tomorrow'", "Redo: put away 'Today'")
    assert standing(view, today) == ("on the desk", True)  # back as it was put away: contracted
    view = undo(fx)
    assert undo_and_redo_labels(view) == ("Undo: contract 'Today'", "Redo: put away 'Tomorrow'")
    view = undo(fx)
    assert undo_and_redo_labels(view) == (None, "Redo: contract 'Today'")
    assert (standing(view, today), standing(view, tomorrow)) == (("on the desk", False), ("on the desk", False))

    view = redo(fx)
    assert undo_and_redo_labels(view) == ("Undo: contract 'Today'", "Redo: put away 'Tomorrow'")
    view = redo(fx)
    view = redo(fx)
    assert undo_and_redo_labels(view) == ("Undo: put away 'Today'", None)
    assert (standing(view, today)[0], standing(view, tomorrow)[0]) == ("put_away", "put_away")


def test_a_new_action_discards_what_could_have_been_redone(fx: Fixture) -> None:
    today, tomorrow = fx.write_note("# Today"), fx.write_note("# Tomorrow")
    act(fx, "put-away", today)
    act(fx, "put-away", tomorrow)
    undo(fx)
    assert undo_and_redo_labels(undo(fx)) == (None, "Redo: put away 'Today'")
    assert len(logged(fx).undone) == 2

    view = act(fx, "minimise", today, minimised=True)
    assert undo_and_redo_labels(view) == ("Undo: contract 'Today'", None)
    assert [action.kind for action in logged(fx).done] == ["contract"]
    assert logged(fx).undone == ()
    assert redo(fx) == view  # there's nothing to redo now


def test_undo_restores_only_what_the_action_changed(fx: Fixture) -> None:
    fx.put(doc(NEEDS_AN_ANSWER, body=LEGEND))
    act(fx, "minimise", STATUS_PAPER_ID, minimised=True)
    muted = act(fx, "mute", STATUS_PAPER_ID, duration="1d")
    assert standing(muted, STATUS_PAPER_ID)[0] == "muted"
    # Undoing the mute brings the paper back still contracted.
    view = undo(fx)
    assert standing(view, STATUS_PAPER_ID) == ("on the desk", True)
    assert undo_and_redo_labels(view) == ("Undo: contract 'Flame map legend'", "Redo: mute 'Flame map legend' for 1 day")


def test_a_new_question_takes_the_papers_actions_out_of_the_log_so_redo_cannot_mute_it(fx: Fixture) -> None:
    other = fx.write_note("# Today")
    act(fx, "minimise", other, minimised=True)
    fx.put(doc('state: needs_input\nneeds: {kind: question, what: "A?"}', body=LEGEND))
    act(fx, "minimise", STATUS_PAPER_ID, minimised=True)
    act(fx, "mute", STATUS_PAPER_ID, duration="1d")
    act(fx, "put-away", other)
    undo(fx)
    assert [action.kind for action in logged(fx).done] == ["contract", "contract", "mute"]
    assert [action.kind for action in logged(fx).undone] == ["put_away"]

    fx.clock.now += 60
    fx.put(doc('state: needs_input\nneeds: {kind: question, what: "B?"}', body=LEGEND))

    # "B?" is on the desk, open. What Peter did to the paper while it asked "A?" is out of the log,
    # done and undone, and what he did to the other paper is still there.
    asked = fx.client.get("/api/desk").json()
    assert standing(asked, STATUS_PAPER_ID) == ("on the desk", False)
    assert undo_and_redo_labels(asked) == ("Undo: contract 'Today'", "Redo: put away 'Today'")
    assert [action.paper_id for action in (*logged(fx).done, *logged(fx).undone)] == [other, other]
    for view in (undo(fx), redo(fx), redo(fx)):
        assert standing(view, STATUS_PAPER_ID) == ("on the desk", False)
    assert asked["sections"][1]["papers"][0]["note_html"] == "Needs your answer: B?"


def test_an_undone_mute_of_an_earlier_question_cannot_be_redone_onto_a_new_one(fx: Fixture) -> None:
    fx.put(doc('state: needs_input\nneeds: {kind: question, what: "A?"}', body=LEGEND))
    act(fx, "mute", STATUS_PAPER_ID, duration="1d")
    undo(fx)
    fx.put(doc('state: needs_input\nneeds: {kind: question, what: "B?"}', body=LEGEND))
    view = redo(fx)
    assert standing(view, STATUS_PAPER_ID)[0] == "on the desk"
    assert undo_and_redo_labels(view) == (None, None)


def test_a_repost_of_the_same_request_leaves_the_papers_actions_in_the_log(fx: Fixture) -> None:
    fx.put(doc(NEEDS_AN_ANSWER, body=LEGEND))
    muted = act(fx, "mute", STATUS_PAPER_ID, duration="1d")
    fx.put(doc(NEEDS_AN_ANSWER, body="# Flame map legend, reworded\n"))  # the same question
    view = fx.client.get("/api/desk").json()
    assert standing(view, STATUS_PAPER_ID)[0] == "muted"
    assert view["undo"] == muted["undo"]
    assert standing(undo(fx), STATUS_PAPER_ID)[0] == "on the desk"


def test_an_action_that_changes_nothing_is_not_logged(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    pr_id = "pr:acme/widgets#418"
    fx.put(doc("state: done", body=LEGEND))

    # Each paper already is what's asked for.
    for action, paper_id, extra in [
        ("unmute", pr_id, {}),
        ("take-out", STATUS_PAPER_ID, {}),
        ("minimise", STATUS_PAPER_ID, {"minimised": False}),
        ("minimise", pr_id, {"minimised": False}),  # an urgent paper is always open
    ]:
        assert act(fx, action, paper_id, **extra)["undo"] is None, action
    assert logged(fx) == ActionLog()

    muted = act(fx, "mute", pr_id, duration="1h")
    put_away = act(fx, "put-away", STATUS_PAPER_ID)
    assert undo_and_redo_labels(put_away) == ("Undo: put away 'Flame map legend'", None)
    # Asking again, as a double click does, isn't a second action.
    assert act(fx, "put-away", STATUS_PAPER_ID) == put_away
    assert act(fx, "mute", pr_id, duration="1d") == put_away
    assert [action.kind for action in logged(fx).done] == ["mute", "put_away"]
    assert muted["undo"]["label"] == "Undo: mute 'PR 418' for 1 hour"

    # An action that's refused isn't one either.
    assert fx.client.post("/api/papers/put-away", json={"paper_id": "status:nobody/nothing"}).status_code == 404
    assert fx.client.post("/api/papers/minimise", json={"paper_id": pr_id, "minimised": True}).status_code == 409
    assert len(logged(fx).done) == 2


def test_what_is_not_peters_action_on_a_paper_is_not_logged(fx: Fixture) -> None:
    fx.put(doc(NEEDS_AN_ANSWER, body=LEGEND))
    note_paper_id = fx.write_note(NOTE)
    fx.rewrite_note(note_paper_id, "# Tomorrow")
    look(fx)
    assert revisions_of(fx, STATUS_PAPER_ID).status_code == 200
    assert at_revision(fx, note_paper_id, 1).status_code == 200
    assert logged(fx) == ActionLog()

    act(fx, "minimise", note_paper_id, minimised=True)
    act(fx, "minimise", STATUS_PAPER_ID, minimised=True)
    act(fx, "mute", STATUS_PAPER_ID, duration="1d")
    # The agent asks something else, which ends the mute and opens the paper. That isn't an action
    # of Peter's: nothing is added to the log, and what he did to that paper before is taken out of it.
    fx.put(doc('state: needs_input\nneeds: {kind: question, what: "Or wait for Jon?"}', body="# Another question\n"))
    view = fx.client.get("/api/desk").json()
    assert standing(view, STATUS_PAPER_ID) == ("on the desk", False)
    assert undo_and_redo_labels(view) == ("Undo: contract 'Tomorrow'", None)
    assert [action.paper_id for action in logged(fx).done] == [note_paper_id]


def test_with_nothing_to_undo_or_redo_both_change_nothing_and_answer_with_the_desk(fx: Fixture) -> None:
    paper_id = fx.write_note(NOTE)
    view = fx.client.get("/api/desk").json()
    assert undo(fx) == view
    assert redo(fx) == view

    put_away = act(fx, "put-away", paper_id)
    assert redo(fx) == put_away  # nothing was undone
    undone = undo(fx)
    assert undo(fx) == undone  # a second press, with nothing left to undo
    assert standing(undone, paper_id)[0] == "on the desk"
    redone = redo(fx)
    assert redo(fx) == redone
    assert standing(redone, paper_id)[0] == "put_away"


def test_undoing_a_mute_that_has_run_out_changes_nothing_and_does_not_mute_again(fx: Fixture) -> None:
    fx.put(doc(NEEDS_AN_ANSWER, body=LEGEND))
    act(fx, "mute", STATUS_PAPER_ID, duration="1h")
    fx.clock.now += HOUR + 1
    back = fx.client.get("/api/desk").json()
    assert standing(back, STATUS_PAPER_ID)[0] == "on the desk"
    assert back["undo"]["label"] == "Undo: mute 'Flame map legend' for 1 hour"  # it still says what was done

    undone = undo(fx)
    assert undo_and_redo_labels(undone) == (None, "Redo: mute 'Flame map legend' for 1 hour")
    assert {**undone, "undo": None, "redo": None} == {**back, "undo": None, "redo": None}  # nothing else changed
    # Redoing it puts back the mute that has run out, so the paper stays on the desk.
    redone = redo(fx)
    assert (standing(redone, STATUS_PAPER_ID)[0], redone["muted"]) == ("on the desk", [])


def test_undoing_put_away_on_a_status_update_that_has_come_back_by_itself_leaves_it_there(fx: Fixture) -> None:
    fx.put(doc("state: done", body=LEGEND))
    fx.clock.now += 60
    act(fx, "put-away", STATUS_PAPER_ID)
    fx.clock.now += 60
    fx.put(doc("state: done", body="# Flame map legend, second go\n"))  # it says something new: it's back on the desk
    back = fx.client.get("/api/desk").json()
    assert standing(back, STATUS_PAPER_ID)[0] == "on the desk"
    assert back["undo"]["label"] == "Undo: put away 'Flame map legend'"  # the title it had when it was put away

    undone = undo(fx)
    assert standing(undone, STATUS_PAPER_ID)[0] == "on the desk"
    assert undone["put_away"] == []
    assert undo_and_redo_labels(undone) == (None, "Redo: put away 'Flame map legend'")
    # Redoing puts it away as of when Peter did, and it has changed since then: it stays on the desk.
    redone = redo(fx)
    assert (standing(redone, STATUS_PAPER_ID)[0], redone["put_away"]) == ("on the desk", [])
    assert fx.papers()[STATUS_PAPER_ID]["title"] == "Flame map legend, second go"


def test_undoing_an_action_on_a_pull_request_that_has_left_the_desk_is_not_an_error(fx: Fixture) -> None:
    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    pr_id = "pr:acme/widgets#418"
    act(fx, "mute", pr_id, duration="1d")
    fx.source.prs = []  # merged: it's in no fetch from now on
    fx.desk.refresh_prs()
    gone = fx.client.get("/api/desk").json()
    assert (gone["muted"], fx.papers()) == ([], {})
    assert gone["undo"] == {"paper_id": pr_id, "label": "Undo: mute 'PR 418' for 1 day", "done_label": "Muted 'PR 418' for 1 day"}

    undone = undo(fx)
    assert undo_and_redo_labels(undone) == (None, "Redo: mute 'PR 418' for 1 day")
    assert (undone["muted"], fx.papers()) == ([], {})
    # If the pull request comes back, it's as the undo left it: not muted.
    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    assert list(fx.papers()) == [pr_id]
    assert standing(redo(fx), pr_id)[0] == "muted"


def test_the_action_log_keeps_only_the_most_recent_actions(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "MAX_LOGGED_ACTION_COUNT", 3)
    paper_id = fx.write_note(NOTE)
    for minimised in (True, False, True, False, True):
        fx.clock.now += 60
        act(fx, "minimise", paper_id, minimised=minimised)
    assert [action.kind for action in logged(fx).done] == ["contract", "expand", "contract"]
    assert [action.done_at for action in logged(fx).done] == [fx.clock.now - 120, fx.clock.now - 60, fx.clock.now]

    # The three it kept can be undone, and no more.
    for label in ("Undo: expand 'Today'", "Undo: contract 'Today'", None):
        assert undo(fx)["undo"] == (label and {"paper_id": paper_id, "label": label, "done_label": ANY})
    assert standing(undo(fx), paper_id) == ("on the desk", False)  # as it was before the first of the three
    assert len(logged(fx).undone) == 3


def test_the_action_log_holds_200_actions(fx: Fixture) -> None:
    paper_id = fx.write_note(NOTE)
    start = fx.clock.now
    for number in range(1, 203):
        fx.clock.now = start + number
        fx.desk.set_minimised(paper_id, minimised=number % 2 == 1)
    done = logged(fx).done
    assert len(done) == 200
    assert (done[0].done_at, done[-1].done_at) == (start + 3, start + 202)  # the first two have gone


def test_the_action_log_is_kept_when_desk_restarts(fx: Fixture) -> None:
    paper_id = fx.write_note(NOTE)
    act(fx, "minimise", paper_id, minimised=True)
    act(fx, "put-away", paper_id)
    before = undo(fx)

    restarted = Fixture(fx.db_path.parent.parent)  # another desk on the same database
    assert restarted.client.get("/api/desk").json() == before
    assert undo_and_redo_labels(before) == ("Undo: contract 'Today'", "Redo: put away 'Today'")
    assert standing(undo(restarted), paper_id) == ("on the desk", False)
    assert standing(redo(restarted), paper_id) == ("on the desk", True)


# --- desk choices ---------------------------------------------------------------

PANE_ID = "w7:pF"
SESSION_ID = "71810d70-5843-4b67-b681-c830bf33dde5"
# Where `desk post` says a status update came from, when it's run by an agent in a herdr pane.
FROM_PANE = {"pane_id": PANE_ID, "agent_session_id": SESSION_ID}
CHOICES = """choices:
  - Merge now
  - Wait for Jon
  - label: Something else
    send: "Stop and wait; Peter will come to your pane."
"""
OFFERS_CHOICES = NEEDS_AN_ANSWER + "\n" + CHOICES
MERGE_NOW_LINE = '[desk] Peter chose "Merge now" on your status update fix-auth.'


def choose(fx: Fixture, label: str, revision: int = 1, paper_id: str = STATUS_PAPER_ID):
    return fx.client.post("/api/papers/choose", json={"paper_id": paper_id, "revision": revision, "label": label})


def desk_choice(fx: Fixture) -> dict[str, Any]:
    return fx.papers()[STATUS_PAPER_ID]["desk_choice"]


WITH_CHECKBOXES = (
    NEEDS_AN_ANSWER
    + """
checkboxes:
  - "Codeowners change (PR #10301, ionics)"
  - label: "Deploy kasli reset service (PR #455, it-automation)"
    checked: true
choices:
  - label: Try and merge these
    send: Merge the ticked ones if their comments ask for nothing.
  - None of these
"""
)
CODEOWNERS = "Codeowners change (PR #10301, ionics)"
KASLI = "Deploy kasli reset service (PR #455, it-automation)"


def choose_ticked(fx: Fixture, label: str, ticked: list[str] | None):
    body = {"paper_id": STATUS_PAPER_ID, "revision": 1, "label": label, **({} if ticked is None else {"ticked": ticked})}
    return fx.client.post("/api/papers/choose", json=body)


def test_a_choice_is_sent_with_what_was_ticked_and_the_paper_keeps_it(fx: Fixture) -> None:
    fx.put(doc(WITH_CHECKBOXES), **FROM_PANE)
    assert desk_choice(fx)["checkboxes"] == [
        {"label": CODEOWNERS, "is_checked": False},
        {"label": KASLI, "is_checked": True},
    ]

    # A checkbox the update doesn't have is refused, and nothing is typed.
    assert choose_ticked(fx, "Try and merge these", [CODEOWNERS, "Something else"]).status_code == 409
    assert fx.delivery.asked == []

    assert choose_ticked(fx, "Try and merge these", [CODEOWNERS]).status_code == 200
    assert fx.delivery.asked == [
        (
            PANE_ID,
            "[desk] Peter responded to your status update fix-auth.\n"
            f"[x] {CODEOWNERS}\n"
            f"[ ] {KASLI}\n"
            "\n"
            'Peter chose "Try and merge these". Merge the ticked ones if their comments ask for nothing.',
        )
    ]
    chosen = desk_choice(fx)
    assert [box["is_checked"] for box in chosen["checkboxes"]] == [True, False]
    assert chosen["can_choose"] is False
    assert at_revision(fx, STATUS_PAPER_ID, 1).json()["desk_choice"]["checkboxes"] == chosen["checkboxes"]
    with closing(sqlite3.connect(fx.db_path)) as db:
        (detail,) = db.execute("SELECT detail FROM history WHERE kind = 'choose'").fetchone()
    assert json.loads(detail)["ticked"] == [CODEOWNERS]


def test_a_choice_can_be_sent_with_nothing_ticked_and_without_saying_what_is_ticked(fx: Fixture) -> None:
    fx.put(doc(WITH_CHECKBOXES), **FROM_PANE)
    choose_ticked(fx, "None of these", [])
    assert fx.delivery.asked[0][1].splitlines()[1:] == [f"[ ] {CODEOWNERS}", f"[ ] {KASLI}", "", 'Peter chose "None of these".']

    # A press of the revision before, with its ticks: nothing is typed, and the history doesn't say what was ticked.
    fx.put(doc(WITH_CHECKBOXES, body="# Asking again\n"), **FROM_PANE)
    choose_ticked(fx, "None of these", [CODEOWNERS])
    assert len(fx.delivery.asked) == 1
    with closing(sqlite3.connect(fx.db_path)) as db:
        details = [json.loads(detail) for (detail,) in db.execute("SELECT detail FROM history WHERE kind = 'choose' ORDER BY id")]
    assert [detail.get("ticked") for detail in details] == [[], None]
    assert [box["is_checked"] for box in desk_choice(fx)["checkboxes"]] == [False, True]  # as the agent set them

    # A page from before checkboxes sends no ticks: they're as the agent set them.
    fx.client.post("/api/papers/choose", json={"paper_id": STATUS_PAPER_ID, "revision": 2, "label": "None of these"})
    assert fx.delivery.asked[1][1].splitlines()[1:3] == [f"[ ] {CODEOWNERS}", f"[x] {KASLI}"]


def outcome_label(fx: Fixture) -> str:
    return fx.papers()[STATUS_PAPER_ID]["volatile"]["choice_outcome_label"]


def chosen_labels(fx: Fixture) -> list[str]:
    return [choice["label"] for choice in desk_choice(fx)["choices"] if choice["is_chosen"]]


def stored_status_rows(fx: Fixture) -> list[tuple[Any, ...]]:
    with closing(sqlite3.connect(fx.db_path)) as db:
        return db.execute("SELECT revision, tab_name, pane_id, changed_at FROM status_revisions ORDER BY revision").fetchall()


def stored_agent_session_ids(fx: Fixture) -> list[str | None]:
    with closing(sqlite3.connect(fx.db_path)) as db:
        return [row[0] for row in db.execute("SELECT agent_session_id FROM status_revisions ORDER BY revision")]


def test_desk_post_sends_the_pane_and_the_session_and_they_are_kept_with_the_status_update(
    fx: Fixture, tmp_path: Path
) -> None:
    status = tmp_path / "status.md"
    status.write_text(doc(OFFERS_CHOICES))
    posted_at = fx.clock.now
    cli.post(status, "http://testserver", send_to(fx), lambda: "desk 1", PANE_ID, lambda: SESSION_ID)
    assert stored_status_rows(fx) == [(1, "desk 1", PANE_ID, posted_at)]
    assert stored_agent_session_ids(fx) == [SESSION_ID]
    assert desk_choice(fx)["can_choose"] is True
    # The paper shows neither id: they're where a choice goes, not something to read.
    paper = str(fx.papers()[STATUS_PAPER_ID])
    assert PANE_ID not in paper and SESSION_ID not in paper


def herdr_did_not_answer() -> str:
    raise subprocess.TimeoutExpired(["herdr", "pane", "get", PANE_ID], cli.HERDR_TIMEOUT_SECONDS)


@pytest.mark.parametrize("find_agent_session_id", [no_agent_session, herdr_did_not_answer, herdr_said_something_else])
def test_desk_post_goes_through_without_the_session_and_the_choices_cannot_be_pressed(
    fx: Fixture, tmp_path: Path, find_agent_session_id: cli.FindAgentSessionId
) -> None:
    sent: list[dict[str, Any]] = []

    def send(url: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        sent.append(body)
        return send_to(fx)(url, body)

    status = tmp_path / "status.md"
    status.write_text(doc(OFFERS_CHOICES))
    line = cli.post(status, "http://testserver", send, no_tab_name, PANE_ID, find_agent_session_id)
    assert line.startswith("Posted able-crane/fix-auth (revision 1)")
    assert (sent[0]["pane_id"], "agent_session_id" in sent[0]) == (PANE_ID, False)
    assert stored_agent_session_ids(fx) == [None]
    # Typing into a pane without knowing whose session is in it isn't safe, so no choice can be pressed.
    assert desk_choice(fx)["can_choose"] is False
    assert desk_choice(fx)["problem"] == (
        "desk doesn't know which session of able-crane posted this, "
        "so it can't tell whether that session is the one in the pane now."
    )
    refused = choose(fx, "Merge now")
    assert refused.status_code == 409
    assert "without its agent's session" in refused.json()["error"]
    assert fx.delivery.asked == []


def test_desk_post_outside_a_pane_does_not_ask_herdr_for_a_session(fx: Fixture, tmp_path: Path) -> None:
    def must_not_be_asked() -> str:
        raise AssertionError("there's no pane to ask herdr about")

    status = tmp_path / "status.md"
    status.write_text(doc(OFFERS_CHOICES))
    cli.post(status, "http://testserver", send_to(fx), no_tab_name, None, must_not_be_asked)
    assert stored_agent_session_ids(fx) == [None]


def test_the_agent_session_is_read_from_herdr(tmp_path: Path) -> None:
    herdr_path = fake_herdr(
        tmp_path,
        """case "$*" in
  "pane get w7:pF") echo '{"id":"cli:pane:get","result":{"pane":{"agent":"claude","agent_session":{"agent":"claude","kind":"id","source":"herdr:claude","value":"71810d70-5843-4b67-b681-c830bf33dde5"},"agent_status":"working","pane_id":"w7:pF"}}}' ;;
  "pane get w7:pG") echo '{"id":"cli:pane:get","result":{"pane":{"agent_status":"unknown","pane_id":"w7:pG"}}}' ;;
  *) exit 2 ;;
esac""",
    )
    assert cli.herdr_agent_session_id(herdr_path, PANE_ID) == SESSION_ID
    assert cli.herdr_agent_session_id(herdr_path, "w7:pG") is None  # a pane with no agent session, such as a shell
    with pytest.raises(subprocess.CalledProcessError):
        cli.herdr_agent_session_id(herdr_path, "w7:pH")


def test_a_claude_session_names_itself_and_herdr_is_not_asked(tmp_path: Path) -> None:
    # herdr keeps one session for each pane: the last that reported from it. After the posting agent
    # has run another `claude` under itself, that's the other one.
    herdr_names_another_session = fake_herdr(
        tmp_path, """echo '{"result":{"pane":{"agent_session":{"value":"a-claude-that-ran-under-the-agent"}}}}'"""
    )
    assert cli.posting_agent_session_id(SESSION_ID, herdr_names_another_session, PANE_ID) == SESSION_ID
    # An agent that isn't Claude Code has no id of its own to give, so herdr's is used.
    for no_claude_session in (None, ""):
        assert (
            cli.posting_agent_session_id(no_claude_session, herdr_names_another_session, PANE_ID)
            == "a-claude-that-ran-under-the-agent"
        )


@pytest.mark.parametrize(
    "script",
    ["echo 'herdr: no server'", """echo '{"result":{}}'""", """echo '{"result":{"pane":{"agent_session":{"value":7}}}}'"""],
)
def test_herdr_answering_oddly_about_the_session_is_an_error_for_the_caller_to_shrug_off(tmp_path: Path, script: str) -> None:
    with pytest.raises((ValueError, KeyError, TypeError)):
        cli.herdr_agent_session_id(fake_herdr(tmp_path, script), PANE_ID)


@pytest.mark.parametrize("agent_session_id", ["", "s" * 513])
def test_a_session_id_that_does_not_look_like_one_is_dropped_and_never_fails_the_post(
    fx: Fixture, agent_session_id: str
) -> None:
    assert fx.put(doc(OFFERS_CHOICES), pane_id=PANE_ID, agent_session_id=agent_session_id).status_code == 200
    assert stored_agent_session_ids(fx) == [None]
    assert desk_choice(fx)["can_choose"] is False


def test_desk_post_outside_herdr_sends_no_pane_and_the_choices_cannot_be_pressed(fx: Fixture, tmp_path: Path) -> None:
    sent: list[dict[str, Any]] = []

    def send(url: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        sent.append(body)
        return send_to(fx)(url, body)

    status = tmp_path / "status.md"
    status.write_text(doc(OFFERS_CHOICES))
    cli.post(status, "http://testserver", send, no_tab_name, None, no_agent_session)
    assert "pane_id" not in sent[0]
    assert [row[2] for row in stored_status_rows(fx)] == [None]
    assert desk_choice(fx)["can_choose"] is False
    assert desk_choice(fx)["problem"] == "able-crane posted this outside herdr, so there's no pane to deliver a choice to."
    refused = choose(fx, "Merge now")
    assert refused.status_code == 409
    assert "wasn't posted from a herdr pane" in refused.json()["error"]
    assert fx.delivery.asked == []


def test_posting_again_from_another_pane_is_not_a_change(fx: Fixture) -> None:
    fx.put(doc("state: done"), **FROM_PANE)
    changed_at = fx.clock.now
    fx.clock.now += 5
    look(fx)
    fx.client.post("/api/papers/put-away", json={"paper_id": STATUS_PAPER_ID})
    fx.clock.now += 5
    fx.put(doc("state: done"), pane_id="w7:pG")  # the agent said nothing new
    fx.clock.now += 5
    fx.put(doc("state: done"))  # nor here, posted outside herdr
    assert stored_status_rows(fx) == [(1, None, PANE_ID, changed_at), (2, None, "w7:pG", changed_at), (3, None, None, changed_at)]
    assert fx.papers() == {}  # it stays put away
    fx.client.post("/api/papers/take-out", json={"paper_id": STATUS_PAPER_ID})
    assert look(fx) == {STATUS_PAPER_ID: False}


@pytest.mark.parametrize("pane_id", ["--help", "w7:pF; rm -rf ~", "w7:pF\n", "", "w" * 65, "-w7:pF"])
def test_a_pane_id_that_does_not_look_like_one_is_dropped_and_never_fails_the_post(fx: Fixture, pane_id: str) -> None:
    assert fx.put(doc(OFFERS_CHOICES), pane_id=pane_id, agent_session_id=SESSION_ID).status_code == 200
    assert [row[2] for row in stored_status_rows(fx)] == [None]
    assert desk_choice(fx)["can_choose"] is False


def test_choosing_delivers_the_line_to_the_pane_and_the_paper_says_what_was_chosen(fx: Fixture) -> None:
    fx.put(doc(OFFERS_CHOICES), **FROM_PANE)
    assert (desk_choice(fx)["can_choose"], desk_choice(fx)["problem"], outcome_label(fx)) == (True, "", "")
    fx.clock.now += 30

    reply = choose(fx, "Merge now")

    assert reply.status_code == 200
    assert reply.json() == fx.client.get("/api/desk").json()  # it answers with the whole desk
    assert fx.delivery.asked == [(PANE_ID, MERGE_NOW_LINE)]
    assert fx.delivery.agent_session_ids == [SESSION_ID]  # the session that posted, for herdr to find in the pane
    assert chosen_labels(fx) == ["Merge now"]
    assert (desk_choice(fx)["can_choose"], desk_choice(fx)["problem"]) == (False, "")
    assert outcome_label(fx) == 'You chose "Merge now" \u00b7 delivered 0s ago'
    fx.clock.now += 12
    assert outcome_label(fx) == 'You chose "Merge now" \u00b7 delivered 12s ago'


KICK_LINE = (
    "[desk] Peter kicked your status update fix-auth: he thinks it may be out of date. "
    "Check how things are now, do what you can do without him, and post the status update again as it is now."
)


def kick(fx: Fixture, revision: int = 1):
    return fx.client.post("/api/papers/kick", json={"paper_id": STATUS_PAPER_ID, "revision": revision})


def kick_of(fx: Fixture) -> tuple[bool, str, str]:
    """Whether the status update can be kicked, what went wrong with the last kick, and when it was."""
    paper = fx.papers()[STATUS_PAPER_ID]
    return paper["kick_control"]["can_kick"], paper["kick_control"]["last_kick_problem"], paper["volatile"]["kick_outcome_label"]


def test_a_kick_is_typed_into_the_agents_pane_once_for_each_revision(fx: Fixture) -> None:
    fx.put(doc(), **FROM_PANE)  # any status update can be kicked: it needn't offer choices
    assert kick_of(fx) == (True, "", "")

    reply = kick(fx)

    assert reply.status_code == 200
    assert reply.json() == fx.client.get("/api/desk").json()
    assert fx.delivery.asked == [(PANE_ID, KICK_LINE)]
    assert fx.delivery.agent_session_ids == [SESSION_ID]
    assert kick_of(fx) == (False, "", "Kicked 0s ago")
    # Kicking again changes nothing, and isn't an error.
    assert kick(fx).status_code == 200
    assert len(fx.delivery.asked) == 1
    # The agent posts the same again, which can be kicked again. The paper says nothing new, so
    # it isn't a change that's held for the update button.
    fingerprint = fx.papers()[STATUS_PAPER_ID]["fingerprint"]
    fx.put(doc(), **FROM_PANE)
    assert kick_of(fx) == (True, "", "")
    assert fx.papers()[STATUS_PAPER_ID]["fingerprint"] == fingerprint
    # A kick of the revision before types nothing: the agent has posted since Peter saw that one.
    assert kick(fx, revision=1).status_code == 200
    assert len(fx.delivery.asked) == 1
    assert kick_of(fx) == (True, "", "")
    assert kick(fx, revision=3).status_code == 404
    assert fx.client.get("/api/history").text.count("Kicked the agent of") == 1


def test_a_kick_that_is_not_delivered_says_why_and_can_be_tried_again(fx: Fixture) -> None:
    fx.put(doc(), **FROM_PANE)
    fx.delivery.outcome = AgentNotWaiting("working")
    kick(fx)
    assert kick_of(fx) == (True, "Not delivered: able-crane is busy. Try again when it's waiting.", "Tried to kick 0s ago")
    # A kick that was typed and may not have been entered can be tried again too.
    fx.delivery.outcome = NotConfirmed()
    kick(fx)
    can_kick, problem, label = kick_of(fx)
    assert (can_kick, bool(problem), label) == (True, True, "Tried to kick 0s ago")
    fx.delivery.outcome = Delivered()
    kick(fx)
    assert kick_of(fx) == (False, "", "Kicked 0s ago")
    assert len(fx.delivery.asked) == 3


def test_a_status_update_posted_outside_a_pane_cannot_be_kicked_and_other_papers_have_no_kick(fx: Fixture) -> None:
    fx.put(doc())
    control = fx.papers()[STATUS_PAPER_ID]["kick_control"]
    assert (control["can_kick"], control["tooltip"]) == (False, "able-crane posted this outside herdr, so there's no pane to kick it in.")
    assert kick(fx).status_code == 409
    assert fx.delivery.asked == []
    # Nor can a paper that's put away.
    fx.put(doc(), **FROM_PANE)
    fx.client.post("/api/papers/put-away", json={"paper_id": STATUS_PAPER_ID})
    assert kick(fx, revision=2).status_code == 409
    assert fx.delivery.asked == []
    fx.client.post("/api/papers/take-out", json={"paper_id": STATUS_PAPER_ID})
    note = fx.client.post("/api/notes", json={"text": "# Buy milk"})
    assert [paper["kick_control"] for paper in fx.papers().values() if paper["kind"] == "note"] == [None], note.text


def test_the_text_to_send_follows_the_choice_in_the_line(fx: Fixture) -> None:
    fx.put(doc(OFFERS_CHOICES), **FROM_PANE)
    choose(fx, "Something else")
    line = '[desk] Peter chose "Something else" on your status update fix-auth. Stop and wait; Peter will come to your pane.'
    assert fx.delivery.asked == [(PANE_ID, line)]
    # The paper shows Peter the line before he presses, since it's typed as if he'd typed it,
    # and which part of it is the agent's own words.
    assert [choice["delivery_line"] for choice in desk_choice(fx)["choices"]][2] == line
    assert [choice["send_text"] for choice in desk_choice(fx)["choices"]] == [
        "", "", "Stop and wait; Peter will come to your pane.",
    ]


def test_one_choice_is_delivered_for_each_revision(fx: Fixture) -> None:
    fx.put(doc(OFFERS_CHOICES), **FROM_PANE)
    choose(fx, "Merge now")
    fx.clock.now += 60
    again = choose(fx, "Wait for Jon")
    # Like the paper actions, asking again changes nothing and isn't an error: another window can be behind.
    assert again.status_code == 200
    assert fx.delivery.asked == [(PANE_ID, MERGE_NOW_LINE)]
    assert chosen_labels(fx) == ["Merge now"]
    assert outcome_label(fx) == 'You chose "Merge now" \u00b7 delivered 60s ago'


@pytest.mark.parametrize(
    ("outcome", "problem"),
    [
        (AgentNotWaiting("working"), "Not delivered: able-crane is busy. Try again when it's waiting."),
        (PaneClosed(), "Not delivered: able-crane's pane is closed."),
        (AnotherSession(), "Not delivered: another session is in able-crane's pane now."),
        (DeliveryFailed("herdr said: no herdr server is running"), "Not delivered: herdr said: no herdr server is running."),
    ],
)
def test_a_choice_that_is_not_typed_is_not_an_error_and_can_be_tried_again(
    fx: Fixture, outcome: DeliveryOutcome, problem: str
) -> None:
    fx.put(doc(OFFERS_CHOICES), **FROM_PANE)
    fx.delivery.outcome = outcome

    reply = choose(fx, "Merge now")

    assert reply.status_code == 200
    assert reply.json() == fx.client.get("/api/desk").json()
    assert (desk_choice(fx)["problem"], desk_choice(fx)["can_choose"], chosen_labels(fx)) == (problem, True, [])
    fx.clock.now += 20
    assert outcome_label(fx) == 'Tried "Merge now" 20s ago'

    fx.delivery.outcome = Delivered()
    choose(fx, "Wait for Jon")
    assert [line for _, line in fx.delivery.asked] == [
        MERGE_NOW_LINE, '[desk] Peter chose "Wait for Jon" on your status update fix-auth.',
    ]
    assert (desk_choice(fx)["problem"], desk_choice(fx)["can_choose"], chosen_labels(fx)) == ("", False, ["Wait for Jon"])
    assert outcome_label(fx) == 'You chose "Wait for Jon" \u00b7 delivered 0s ago'


@pytest.mark.parametrize(
    ("outcome", "problem"),
    [
        (
            NotConfirmed(),
            "Typed into able-crane's pane, but desk couldn't confirm able-crane started on it. Look at its pane.",
        ),
        (
            NotEntered("the text was typed into the pane, but Enter wasn't pressed (herdr said: no)"),
            "Not entered: the text was typed into the pane, but Enter wasn't pressed (herdr said: no). "
            "Look at able-crane's pane.",
        ),
        (
            NotEntered("herdr didn't answer within 2 seconds while it typed the text, so part or all of it may be in the pane"),
            "Not entered: herdr didn't answer within 2 seconds while it typed the text, "
            "so part or all of it may be in the pane. Look at able-crane's pane.",
        ),
    ],
)
def test_once_a_line_is_typed_a_second_press_types_nothing(fx: Fixture, outcome: DeliveryOutcome, problem: str) -> None:
    fx.put(doc(OFFERS_CHOICES), **FROM_PANE)
    fx.delivery.outcome = outcome

    reply = choose(fx, "Merge now")

    assert reply.status_code == 200
    assert (desk_choice(fx)["problem"], desk_choice(fx)["can_choose"], chosen_labels(fx)) == (problem, False, [])
    fx.clock.now += 20
    assert outcome_label(fx) == 'Tried "Merge now" 20s ago'

    # The line is in the agent's pane, or may be: pressing again, as a page that's behind can, types nothing more.
    fx.delivery.outcome = Delivered()
    for label in ("Merge now", "Wait for Jon"):
        assert choose(fx, label).status_code == 200
    assert fx.delivery.asked == [(PANE_ID, MERGE_NOW_LINE)]
    assert (desk_choice(fx)["problem"], desk_choice(fx)["can_choose"]) == (problem, False)
    assert outcome_label(fx) == 'Tried "Merge now" 20s ago'
    # The agent's next post offers its choices afresh.
    fx.put(doc(OFFERS_CHOICES), **FROM_PANE)
    assert (desk_choice(fx)["problem"], desk_choice(fx)["can_choose"]) == ("", True)


def test_a_new_revision_offers_its_choices_afresh(fx: Fixture) -> None:
    fx.put(doc(OFFERS_CHOICES), **FROM_PANE)
    choose(fx, "Merge now")
    fx.clock.now += 60
    fx.put(doc(NEEDS_AN_ANSWER + "\nchoices: [Delete the branch, Keep it]", body="# Merged\n"), **FROM_PANE)

    fresh = desk_choice(fx)
    assert [(choice["label"], choice["is_chosen"]) for choice in fresh["choices"]] == [
        ("Delete the branch", False), ("Keep it", False),
    ]
    assert (fresh["can_choose"], fresh["problem"], outcome_label(fx)) == (True, "", "")
    assert choose(fx, "Keep it", revision=2).status_code == 200
    assert [line for _, line in fx.delivery.asked] == [
        MERGE_NOW_LINE, '[desk] Peter chose "Keep it" on your status update fix-auth.',
    ]
    assert chosen_labels(fx) == ["Keep it"]

    # Posting the same content again is a revision too, with nothing chosen on it yet.
    fx.put(doc(NEEDS_AN_ANSWER + "\nchoices: [Delete the branch, Keep it]", body="# Merged\n"), **FROM_PANE)
    assert (desk_choice(fx)["can_choose"], chosen_labels(fx), outcome_label(fx)) == (True, [], "")
    # And a revision that offers none has no desk choice.
    fx.put(doc("state: done", body="# Merged\n"), **FROM_PANE)
    assert desk_choice(fx) is None


def test_an_earlier_revision_does_not_offer_its_choices_but_says_what_was_chosen_on_it(fx: Fixture) -> None:
    fx.put(doc(OFFERS_CHOICES), **FROM_PANE)  # r1: chosen on
    choose(fx, "Merge now")
    fx.put(doc(OFFERS_CHOICES, body="# Asking again\n"), **FROM_PANE)  # r2: tried, not delivered
    fx.delivery.outcome = PaneClosed()
    choose(fx, "Wait for Jon", revision=2)
    fx.put(doc(OFFERS_CHOICES, body="# And again\n"), **FROM_PANE)  # r3: nothing pressed
    fx.put(doc("state: done", body="# Merged\n"), **FROM_PANE)  # r4: the latest
    fx.clock.now += 2 * HOUR

    chosen_on = at_revision(fx, STATUS_PAPER_ID, 1).json()
    assert chosen_on["desk_choice"] == {"caption": "", "choices": [], "can_choose": False, "problem": "", "checkboxes": []}
    assert chosen_on["volatile"]["choice_outcome_label"] == 'You chose "Merge now" \u00b7 delivered 2 hours ago'
    for revision in (2, 3):
        not_chosen_on = at_revision(fx, STATUS_PAPER_ID, revision).json()
        assert (not_chosen_on["desk_choice"], not_chosen_on["volatile"]["choice_outcome_label"]) == (None, "")
    # A press on an earlier revision's choice goes nowhere.
    delivered_before = list(fx.delivery.asked)
    assert choose(fx, "Wait for Jon", revision=3).status_code == 200
    assert fx.delivery.asked == delivered_before


def test_a_choice_pressed_on_a_page_that_is_behind_is_not_delivered(fx: Fixture) -> None:
    fx.put(doc(OFFERS_CHOICES), **FROM_PANE)
    fx.put(doc(NEEDS_AN_ANSWER + "\nchoices: [Delete the branch, Keep it]", body="# Merged\n"), **FROM_PANE)

    # The page still showed revision 1, where "Merge now" was a choice.
    reply = choose(fx, "Merge now", revision=1)

    assert reply.status_code == 200
    assert fx.delivery.asked == []
    behind = desk_choice(fx)
    assert behind["problem"] == (
        'Not delivered: able-crane posted again after it offered "Merge now". These are its choices now.'
    )
    assert ([choice["label"] for choice in behind["choices"]], behind["can_choose"]) == (["Delete the branch", "Keep it"], True)
    assert at_revision(fx, STATUS_PAPER_ID, 1).json()["desk_choice"] is None  # nothing was chosen on revision 1


def test_a_choice_is_not_an_action_so_it_is_not_in_the_action_log(fx: Fixture) -> None:
    fx.put(doc(OFFERS_CHOICES), **FROM_PANE)
    view = choose(fx, "Merge now").json()
    assert undo_and_redo_labels(view) == (None, None)
    assert logged(fx) == ActionLog()
    undo(fx)
    assert chosen_labels(fx) == ["Merge now"]


def test_a_choice_leaves_where_the_paper_is_as_it_was(fx: Fixture) -> None:
    fx.put(doc(OFFERS_CHOICES), **FROM_PANE)
    before = fx.papers()[STATUS_PAPER_ID]
    choose(fx, "Merge now")
    after = fx.papers()[STATUS_PAPER_ID]
    assert (after["section"], after["minimised"], after["flag"]) == (before["section"], before["minimised"], before["flag"])
    assert after["fingerprint"] != before["fingerprint"]  # so another window holds it as a change


def test_what_cannot_be_chosen_is_refused_and_nothing_is_delivered(fx: Fixture) -> None:
    fx.put(doc(OFFERS_CHOICES), **FROM_PANE)
    note_paper_id = fx.write_note(NOTE)

    not_offered = choose(fx, "Force push")
    assert (not_offered.status_code, not_offered.json()["error"]) == (
        409, "status:able-crane/fix-auth doesn't offer the choice 'Force push'",
    )
    assert choose(fx, "Merge now", revision=2).status_code == 404  # a revision it doesn't have yet
    assert choose(fx, "Merge now", paper_id="status:able-crane/nope").status_code == 404
    assert choose(fx, "Merge now", paper_id=note_paper_id).status_code == 409
    assert fx.client.post("/api/papers/choose", json={"paper_id": STATUS_PAPER_ID}).status_code == 422
    # A paper that's off the desk shows no choices, so none can be pressed on it.
    act(fx, "mute", STATUS_PAPER_ID, duration="1h")
    muted = choose(fx, "Merge now")
    assert (muted.status_code, muted.json()["error"]) == (409, "status:able-crane/fix-auth is muted; unmute it first")
    assert fx.delivery.asked == []


def test_the_line_delivered_is_one_printable_line_whatever_the_agent_wrote(fx: Fixture) -> None:
    # YAML's double quotes turn \e into Escape, \t into Tab and \a into the bell.
    choices = (
        'choices:\n  - label: "Merge\\e[2J now\\a"\n'
        '    send: "Do it\\tnow \\u202Eplease\\x03"\n'
    )
    assert fx.put(doc(NEEDS_AN_ANSWER + "\n" + choices), **FROM_PANE).status_code == 200
    label = desk_choice(fx)["choices"][0]["label"]
    assert "\x1b" in label  # the label is kept as written, and the page shows it as text

    assert choose(fx, label).status_code == 200

    ((pane_id, line),) = fx.delivery.asked
    assert pane_id == PANE_ID
    assert line == '[desk] Peter chose "Merge [2J now" on your status update fix-auth. Do it now please'
    assert line.isprintable()


# --- low priority -------------------------------------------------------------

LOW = "priority: low"
LOW_QUESTION = f"{NEEDS_AN_ANSWER}\n{LOW}"


def section_of(fx: Fixture, paper_id: str = STATUS_PAPER_ID) -> str:
    return fx.papers()[paper_id]["section"]


def test_a_low_priority_update_is_a_contracted_line_in_low_priority_and_is_not_counted(fx: Fixture) -> None:
    fx.put(doc(LOW_QUESTION, body=LEGEND))
    fx.clock.now += 5 * DAY
    view = fx.client.get("/api/desk").json()
    assert [(s["id"], [p["id"] for p in s["papers"]]) for s in view["sections"]][-1] == ("low_priority", [STATUS_PAPER_ID])
    paper = fx.papers()[STATUS_PAPER_ID]
    assert (paper["minimised"], paper["flag"], paper["priority_label"]) == (True, None, "Low priority")
    assert (paper["mute_groups"], paper["can_put_away"]) == ([], True)
    assert view["tab_title"] == "Desk"
    refused = fx.client.post("/api/papers/mute", json={"paper_id": STATUS_PAPER_ID, "duration": "1h"})
    assert refused.status_code == 409  # it has no mute controls: put it away instead


def test_a_priority_that_desk_does_not_know_is_rejected_with_what_to_fix(fx: Fixture) -> None:
    reply = fx.put(doc("state: done\npriority: high"))
    assert reply.status_code == 422
    assert "priority: 'high' isn't a priority desk knows; it's `low` or `normal`" in reply.json()["error"]
    assert fx.papers() == {}


def test_a_low_priority_update_stays_as_peter_left_it_when_its_agent_asks_for_something_else(fx: Fixture) -> None:
    fx.put(doc(f"state: working\n{LOW}"))
    fx.put(doc(LOW_QUESTION))
    assert standing(fx.client.get("/api/desk").json(), STATUS_PAPER_ID) == ("on the desk", True)  # still one line
    expanded = act(fx, "minimise", STATUS_PAPER_ID, minimised=False)
    fx.put(doc(f"state: failed\n{LOW}"))
    view = fx.client.get("/api/desk").json()
    assert standing(view, STATUS_PAPER_ID) == ("on the desk", False)  # and open once he has opened it
    assert section_of(fx) == "low_priority"
    # What he did to it is still his to undo.
    assert view["undo"] == expanded["undo"]
    assert standing(undo(fx), STATUS_PAPER_ID) == ("on the desk", True)
    assert standing(redo(fx), STATUS_PAPER_ID) == ("on the desk", False)


def test_changing_the_priority_is_a_change_of_what_the_update_says(fx: Fixture) -> None:
    fx.put(doc(f"state: done\n{LOW}"))
    fx.clock.now += 60
    look(fx)
    act(fx, "put-away", STATUS_PAPER_ID)
    fx.clock.now += 60
    fx.put(doc(f"state: done\n{LOW}"))  # the same again: it stays away
    assert fx.papers() == {}
    fx.put(doc("state: done"))
    # It's back, in the section its state gives it and open, with a new revision that's marked as changed.
    paper = fx.papers()[STATUS_PAPER_ID]
    assert (paper["section"], paper["minimised"], paper["priority_label"]) == ("agents", False, "")
    assert (paper["revision"]["label"], paper["changed_since_look"]) == ("r3", True)
    # The revision from when it was low priority still says so.
    assert at_revision(fx, STATUS_PAPER_ID, 1).json()["priority_label"] == "Low priority"


def test_an_update_that_goes_from_low_to_normal_counts_how_long_it_has_asked_from_then(fx: Fixture) -> None:
    fx.put(doc(LOW_QUESTION))
    fx.clock.now += 3 * DAY
    assert (section_of(fx), fx.papers()[STATUS_PAPER_ID]["flag"]) == ("low_priority", None)
    fx.put(doc(NEEDS_AN_ANSWER))  # the same question, no longer low priority
    paper = fx.papers()[STATUS_PAPER_ID]
    assert (paper["section"], paper["flag"], paper["minimised"]) == ("needs_me", None, False)
    assert paper["volatile"]["freshness"] == "asked 0s ago"
    assert [group["default_option_id"] for group in paper["mute_groups"]] == ["1h", "1d"]
    fx.clock.now += DAY + HOUR
    assert fx.papers()[STATUS_PAPER_ID]["flag"] == {"level": "important", "label": "IMPORTANT"}


def test_an_update_that_goes_from_normal_to_low_leaves_needs_me_and_its_mute_ends(fx: Fixture) -> None:
    fx.put(doc(NEEDS_AN_ANSWER))
    fx.clock.now += 2 * DAY + HOUR
    assert fx.papers()[STATUS_PAPER_ID]["flag"]["level"] == "urgent"
    act(fx, "mute", STATUS_PAPER_ID, duration="1d")
    fx.put(doc(LOW_QUESTION))
    view = fx.client.get("/api/desk").json()
    assert standing(view, STATUS_PAPER_ID) == ("on the desk", True)
    assert (section_of(fx), fx.papers()[STATUS_PAPER_ID]["flag"], view["tab_title"]) == ("low_priority", None, "Desk")
    assert (view["undo"], view["redo"]) == (None, None)  # the mute was for the paper as it was


def test_a_choice_on_a_low_priority_update_is_delivered(fx: Fixture) -> None:
    fx.put(doc(f"{OFFERS_CHOICES}{LOW}"), **FROM_PANE)
    assert desk_choice(fx)["can_choose"] is True
    assert choose(fx, "Merge now").status_code == 200
    assert fx.delivery.asked == [(PANE_ID, MERGE_NOW_LINE)]
    assert chosen_labels(fx) == ["Merge now"]
    assert standing(fx.client.get("/api/desk").json(), STATUS_PAPER_ID) == ("on the desk", True)  # still one line


# --- the priority Peter chooses ---------------------------------------------------


def selected_priority(fx: Fixture, paper_id: str = STATUS_PAPER_ID) -> str:
    (selected,) = [option["id"] for option in fx.papers()[paper_id]["priority_options"] if option["selected"]]
    return selected


def test_peter_makes_a_status_update_urgent_then_low_priority_and_each_is_an_action(fx: Fixture) -> None:
    fx.put(doc(body=LEGEND))
    assert (section_of(fx), selected_priority(fx)) == ("agents", "normal")

    urgent = act(fx, "priority", STATUS_PAPER_ID, priority="urgent")
    assert section_of(fx) == "needs_me"
    paper = fx.papers()[STATUS_PAPER_ID]
    assert (paper["flag"], paper["tone"], paper["can_minimise"]) == ({"level": "urgent", "label": "URGENT"}, "urgent", False)
    assert urgent["undo"] == {
        "paper_id": STATUS_PAPER_ID,
        "label": "Undo: make 'Flame map legend' urgent",
        "done_label": "Made 'Flame map legend' urgent",
    }
    assert urgent["tab_title"] == "(1) Desk"

    low = act(fx, "priority", STATUS_PAPER_ID, priority="low")
    assert section_of(fx) == "low_priority"
    paper = fx.papers()[STATUS_PAPER_ID]
    assert (paper["flag"], paper["minimised"], paper["priority_label"]) == (None, True, "Low priority")
    assert low["undo"]["done_label"] == "Made 'Flame map legend' low priority"

    # Undo goes back through them, and redo comes forward.
    undo(fx)
    assert section_of(fx) == "needs_me"
    back_to_normal = undo(fx)
    assert (section_of(fx), selected_priority(fx)) == ("agents", "normal")
    assert undo_and_redo_labels(back_to_normal) == (None, "Redo: make 'Flame map legend' urgent")
    redo(fx)
    assert section_of(fx) == "needs_me"
    assert [action.kind for action in logged(fx).done] == ["make_urgent"]


def test_making_an_open_paper_low_priority_contracts_it_and_undo_opens_it_as_it_was(fx: Fixture) -> None:
    fx.put(doc(body=LEGEND))
    act(fx, "minimise", STATUS_PAPER_ID, minimised=True)
    act(fx, "minimise", STATUS_PAPER_ID, minimised=False)  # Peter's own choice: open
    low = act(fx, "priority", STATUS_PAPER_ID, priority="low")
    assert standing(low, STATUS_PAPER_ID) == ("on the desk", True)
    assert logged(fx).done[-1].changes == (
        PrefsChange("priority", before=None, after="low"),
        PrefsChange("minimised", before=False, after=None),
    )
    assert standing(undo(fx), STATUS_PAPER_ID) == ("on the desk", False)


def test_choosing_the_priority_a_paper_has_changes_nothing_and_is_not_an_action(fx: Fixture) -> None:
    fx.put(doc(body=LEGEND))
    view = act(fx, "priority", STATUS_PAPER_ID, priority="normal")
    assert (view["undo"], logged(fx).done) == (None, ())


def test_peters_priority_stands_when_the_agent_posts_again_and_choosing_the_agents_own_takes_it_off(fx: Fixture) -> None:
    fx.put(doc(body=LEGEND))
    act(fx, "priority", STATUS_PAPER_ID, priority="urgent")
    # A new question, and then the agent calls its update low priority: it's still urgent.
    fx.put(doc(NEEDS_AN_ANSWER, body=LEGEND))
    fx.put(doc(f"{NEEDS_AN_ANSWER}\npriority: low", body=LEGEND))
    assert (selected_priority(fx), section_of(fx)) == ("urgent", "needs_me")

    # Peter chooses what the agent says: his own priority comes off, so the paper follows the agent from then on.
    act(fx, "priority", STATUS_PAPER_ID, priority="low")
    assert Store(fx.db_path).all_prefs()[STATUS_PAPER_ID].priority is None
    fx.put(doc(NEEDS_AN_ANSWER, body=LEGEND))
    assert (selected_priority(fx), section_of(fx)) == ("normal", "needs_me")


def test_an_update_peter_made_low_priority_stays_as_he_left_it_when_the_agent_asks_something_new(fx: Fixture) -> None:
    fx.put(doc(body=LEGEND))
    act(fx, "priority", STATUS_PAPER_ID, priority="low")
    act(fx, "minimise", STATUS_PAPER_ID, minimised=False)
    fx.put(doc(NEEDS_AN_ANSWER, body=LEGEND))
    view = fx.client.get("/api/desk").json()
    assert (section_of(fx), standing(view, STATUS_PAPER_ID)) == ("low_priority", ("on the desk", False))
    assert view["tab_title"] == "Desk"  # it doesn't count as needing him


def test_only_a_status_update_on_the_desk_can_have_its_priority_chosen(fx: Fixture) -> None:
    fx.put(doc(body=LEGEND))
    note_id = fx.write_note("# Today")
    refused = fx.client.post("/api/papers/priority", json={"paper_id": note_id, "priority": "urgent"})
    assert (refused.status_code, refused.json()) == (409, {"error": f"{note_id} isn't a status update, so its priority can't be chosen"})
    assert fx.client.post("/api/papers/priority", json={"paper_id": STATUS_PAPER_ID, "priority": "high"}).status_code == 422
    assert fx.client.post("/api/papers/priority", json={"paper_id": "status:no/such", "priority": "low"}).status_code == 404
    act(fx, "put-away", STATUS_PAPER_ID)
    assert fx.client.post("/api/papers/priority", json={"paper_id": STATUS_PAPER_ID, "priority": "low"}).status_code == 409


# --- the history: everything Peter does, kept for good --------------------------


def history(fx: Fixture, latest: int = 50) -> dict[str, Any]:
    reply = fx.client.get("/api/history", params={"latest": latest})
    assert reply.status_code == 200, reply.text
    return reply.json()


def history_texts(fx: Fixture) -> list[str]:
    """Every event in the history as a sentence, oldest first."""
    return [line["text"] for line in reversed(history(fx, latest=1000)["latest"])]


def test_a_desk_nobody_has_used_has_an_empty_history(fx: Fixture) -> None:
    fx.put(doc(NEEDS_AN_ANSWER, body=LEGEND))  # an agent's post isn't something Peter did
    fx.client.get("/api/desk")  # and reading the desk isn't a look
    assert history(fx) == {"event_count": 0, "since_label": "", "counts": [], "days": [], "most_used_papers": [], "latest": []}


def test_everything_peter_does_is_in_the_history(fx: Fixture) -> None:
    fx.put(doc(OFFERS_CHOICES, body=LEGEND), **FROM_PANE)
    fx.client.post("/api/look")
    for action, extra, _, _ in ACTIONS:
        fx.clock.now += 60
        act(fx, action, STATUS_PAPER_ID, **extra)
    act(fx, "priority", STATUS_PAPER_ID, priority="urgent")
    undo(fx)
    redo(fx)
    fx.delivery.outcome = AgentNotWaiting("working")
    choose(fx, "Merge now")
    fx.delivery.outcome = Delivered()
    choose(fx, "Wait for Jon")
    note_id = fx.write_note("# Today\n\nBuy milk.")
    fx.rewrite_note(note_id, "# Tomorrow\n\nBuy milk.")

    assert history_texts(fx) == [
        "Looked at the desk",
        "Muted 'Flame map legend' for 1 day",
        "Unmuted 'Flame map legend'",
        "Contracted 'Flame map legend'",
        "Expanded 'Flame map legend'",
        "Put away 'Flame map legend'",
        "Took out 'Flame map legend'",
        "Made 'Flame map legend' urgent",
        "Undid: make 'Flame map legend' urgent",
        "Redid: make 'Flame map legend' urgent",
        "Chose \"Merge now\" on 'Flame map legend' (not delivered)",
        "Chose \"Wait for Jon\" on 'Flame map legend'",
        "Wrote the note 'Today'",
        "Edited the note 'Tomorrow' (r2)",
    ]
    view = history(fx)
    assert view["event_count"] == 14
    by_label = {count["label"]: count for count in view["counts"]}
    assert by_label["Pressed a desk choice"] == {
        "kind": "choose", "label": "Pressed a desk choice", "count": 2, "status_count": 2, "pr_count": 0, "note_count": 0,
    }
    assert (by_label["Looked at the desk"]["count"], by_label["Wrote a note"]["note_count"]) == (1, 1)
    assert [(paper["paper_id"], paper["event_count"]) for paper in view["most_used_papers"]] == [
        (STATUS_PAPER_ID, 11), (note_id, 2),
    ]


def test_what_changes_nothing_is_not_in_the_history(fx: Fixture) -> None:
    fx.put(doc(OFFERS_CHOICES, body=LEGEND), **FROM_PANE)
    note_id = fx.write_note("# Today")
    act(fx, "minimise", STATUS_PAPER_ID, minimised=False)  # it's open already
    act(fx, "unmute", STATUS_PAPER_ID)  # it isn't muted
    undo(fx)  # there's nothing to undo
    redo(fx)
    fx.rewrite_note(note_id, "# Today")  # the text it has
    assert fx.client.post("/api/notes", json={"text": "  "}).status_code == 422  # not a note
    assert choose(fx, "No such choice").status_code == 409
    choose(fx, "Merge now")
    choose(fx, "Wait for Jon")  # one choice for each revision: this press types nothing
    assert history_texts(fx) == ["Wrote the note 'Today'", "Chose \"Merge now\" on 'Flame map legend'"]


def test_the_history_keeps_what_the_action_log_drops(fx: Fixture) -> None:
    fx.put(doc('state: needs_input\nneeds: {kind: question, what: "A?"}', body=LEGEND))
    act(fx, "minimise", STATUS_PAPER_ID, minimised=True)
    act(fx, "put-away", STATUS_PAPER_ID)
    undo(fx)
    # A new question takes what he did to the paper out of the action log, done and undone.
    fx.put(doc('state: needs_input\nneeds: {kind: question, what: "B?"}', body=LEGEND))
    assert logged(fx) == ActionLog()
    assert history_texts(fx) == [
        "Contracted 'Flame map legend'", "Put away 'Flame map legend'", "Undid: put away 'Flame map legend'",
    ]


def test_the_history_keeps_more_actions_than_the_action_log(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "MAX_LOGGED_ACTION_COUNT", 3)
    fx.put(doc(body=LEGEND))
    for minimised in (True, False, True, False, True):
        act(fx, "minimise", STATUS_PAPER_ID, minimised=minimised)
    assert len(logged(fx).done) == 3
    assert history(fx)["event_count"] == 5


def test_the_history_lists_as_many_of_the_latest_as_it_is_asked_for(fx: Fixture) -> None:
    for _ in range(60):
        fx.client.post("/api/look")
    assert len(fx.client.get("/api/history").json()["latest"]) == 50  # when it isn't asked for a number
    assert (len(history(fx, latest=3)["latest"]), history(fx, latest=3)["event_count"]) == (3, 60)
    assert history(fx, latest=0)["latest"] == []
    assert fx.client.get("/api/history", params={"latest": -1}).status_code == 422


def test_an_agent_says_which_pull_requests_it_is_autonomerging_and_their_rows_say_so(fx: Fixture) -> None:
    def send(url: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        reply = fx.client.post(url, json=body)
        return reply.status_code, reply.json()

    def get(url: str) -> tuple[int, dict[str, Any]]:
        reply = fx.client.get(url)
        return reply.status_code, reply.json()

    def autonomerge(action: str, *prs: str) -> str:
        return cli.autonomerge("http://testserver", action, list(prs), send, get)

    fx.source.prs = [fx.pr(430, ready_ago=DAY, mine=True), fx.pr(431, ready_ago=DAY, mine=True)]
    fx.desk.refresh_prs()
    assert autonomerge("list") == "No pull request is being autonomerged."

    not_a_row = "not one of Peter's open pull requests: is it merged, or written wrongly?"
    # Capitals don't matter. The longest first, then by name.
    assert autonomerge("start", "Acme/Widgets#430", "acme/other#7") == (
        f"Autonomerging:\n  Acme/Widgets#430  since 0s\n  acme/other#7  since 0s  ({not_a_row})"
    )
    fx.clock.now += 5 * HOUR
    # Said again, as an agent does on each check: it keeps its start. The one that's new starts now.
    autonomerge("start", "acme/widgets#430", "acme/widgets#431")
    rows = fx.review_rows()
    assert (rows["pr:acme/widgets#430"]["next_step_label"], rows["pr:acme/widgets#430"]["volatile"]["autonomerging_since_label"]) == (
        "autonomerging", "since 5h",
    )
    assert rows["pr:acme/widgets#431"]["volatile"]["autonomerging_since_label"] == "since 0s"

    fx.clock.now += 3 * DAY
    assert autonomerge("stop", "acme/widgets#431", "acme/never#1") == (
        f"Autonomerging:\n  Acme/Widgets#430  since 3d  (chase)\n  acme/other#7  since 3d  (chase; {not_a_row})"
    )
    rows = fx.review_rows()
    assert (rows["pr:acme/widgets#430"]["next_step_label"], rows["pr:acme/widgets#430"]["next_step_tone"]) == (
        "chase: autonomerging", "chase",
    )
    assert rows["pr:acme/widgets#431"]["next_step_label"] == "review"

    for refused in (["widgets#430"], ["acme/widgets"], ["https://github.com/acme/widgets/pull/430"], []):
        assert fx.client.post("/api/autonomerging/start", json={"prs": refused}).status_code == 422
    with pytest.raises(cli.PostError, match="written owner/repo#123"):
        autonomerge("start", "430")
    with pytest.raises(cli.PostError, match="name the pull requests to stop"):
        autonomerge("stop")
    with pytest.raises(cli.PostError, match="don't name any"):
        autonomerge("list", "acme/widgets#430")
    with pytest.raises(cli.PostError, match="that's 51 pull requests; start at most 50 at a time"):
        autonomerge("start", *(f"acme/widgets#{number}" for number in range(1, 52)))
    # Stopped however it's written, and then nothing is being autonomerged.
    assert autonomerge("stop", "ACME/widgets#430", "acme/other#7") == "No pull request is being autonomerged."


def test_desk_history_prints_the_counts_the_days_the_papers_and_the_latest(fx: Fixture) -> None:
    def get(url: str) -> tuple[int, dict[str, Any]]:
        reply = fx.client.get(url)
        return reply.status_code, reply.json()

    assert cli.history("http://testserver", 5, get).startswith("The history is empty")

    fx.source.prs = [fx.pr(418, ready_ago=5 * DAY)]
    fx.desk.refresh_prs()
    fx.put(doc(body=LEGEND))
    fx.client.post("/api/look")
    # The pull request is an urgent review request: its paper can be muted, and not contracted.
    act(fx, "mute", "pr:acme/widgets#418", duration="1h")
    act(fx, "minimise", STATUS_PAPER_ID, minimised=True)
    act(fx, "unmute", "pr:acme/widgets#418")
    act(fx, "mute", "pr:acme/widgets#418", duration="1h")

    text = cli.history("http://testserver", 2, get)
    lines = text.splitlines()
    assert lines[0].startswith("5 things done on the desk since ")
    # Numbers are on the right of their column, and a 0 is left blank.
    assert lines[2:7] == [
        "  What                All  Status updates  Pull requests  Notes",
        "  Muted a paper         2                              2",
        "  Looked at the desk    1",
        "  Contracted a paper    1               1",
        "  Unmuted a paper       1                              1",
    ]
    assert "(muted a paper 2, looked at the desk 1, contracted a paper 1, unmuted a paper 1)" in text
    assert lines[-8:-2] == [
        "The papers with the most done to them",
        "  Times  Kind           Paper",
        "      3  Pull request   PR 418",
        "      1  Status update  Flame map legend",
        "",
        "The latest 2, newest first",
    ]
    assert lines[-2].endswith("  Muted 'PR 418' for 1 hour") and lines[-1].endswith("  Unmuted 'PR 418'")

    def refused(url: str) -> tuple[int, dict[str, Any]]:
        return 404, {"detail": "Not Found"}

    with pytest.raises(cli.PostError, match="Not Found"):
        cli.history("http://testserver", 5, refused)


# --- marks: the text Peter highlights on a status update -------------------------

MARKED_BODY = (
    "# Flame map legend\n\nCheck the legend & the colours.\n\n"
    "## What changed\n\nThe flame map uses *the same duration buckets* as the trace view.\n"
)
EXPLAIN_LINE = (
    "[desk] Peter asked you to explain part of your status update fix-auth (r1): "
    '"the same duration buckets as". Explain it in chat. Don\'t post a status update for it.'
)


def mark(
    fx: Fixture,
    quote: str,
    start: int,
    kind: str = "explain",
    block_index: int | None = 0,
    revision: int = 1,
):
    return fx.client.post(
        "/api/papers/marks",
        json={
            "paper_id": STATUS_PAPER_ID, "revision": revision, "kind": kind, "block_index": block_index,
            "start": start, "quote": quote,
        },
    )


def send_mark(fx: Fixture, mark_id: int):
    return fx.client.post("/api/papers/marks/explain", json={"mark_id": mark_id})


def status_paper(fx: Fixture) -> dict[str, Any]:
    return fx.papers()[STATUS_PAPER_ID]


def test_marked_text_is_drawn_on_its_paper_and_sent_to_the_agent(fx: Fixture) -> None:
    fx.put(doc(body=MARKED_BODY), **FROM_PANE)
    assert status_paper(fx)["mark_control"] == {"explain_problem": "", "sending_label": "Sending to able-crane…"}

    # "The flame map uses " is 19 characters. The space after the selection isn't marked.
    reply = mark(fx, "the same duration buckets as ", 19)
    assert reply.status_code == 200, reply.text
    mark_id = reply.json()["mark_id"]
    paper = status_paper(fx)
    assert paper["blocks"][0]["html"] == (
        f'<p>The flame map uses <em><mark class="chat-mark" data-mark-id="{mark_id}">the same duration buckets</mark></em>'
        f'<mark class="chat-mark" data-mark-id="{mark_id}"> as</mark> the trace view.</p>'
    )
    # It's drawn at once, and sent with the next request.
    assert fx.delivery.asked == []
    assert paper["marks"] == [
        {
            "id": mark_id, "kind": "explain", "kind_label": "Explain in chat", "comment": "", "status": "Not sent yet.", "status_tone": "",
            "can_retry": True, "remove_label": "Remove mark",
        }
    ]

    fx.clock.now += 60
    assert send_mark(fx, mark_id).json() == fx.client.get("/api/desk").json()
    assert fx.delivery.asked == [(PANE_ID, EXPLAIN_LINE)]
    assert fx.delivery.agent_session_ids == [SESSION_ID]
    (shown,) = status_paper(fx)["marks"]
    assert (shown["status"], shown["status_tone"], shown["can_retry"], shown["remove_label"]) == (
        "Sent to able-crane's chat", "sent", False, "Remove mark from paper",
    )
    assert status_paper(fx)["volatile"]["mark_label_by_id"] == {str(mark_id): ANY}
    assert status_paper(fx)["volatile"]["mark_label_by_id"][str(mark_id)].startswith("Explain in chat · r1 · ")

    # Sending it again, as a page that's behind can, types nothing more.
    send_mark(fx, mark_id)
    assert len(fx.delivery.asked) == 1


def test_an_explanation_that_is_not_typed_can_be_asked_for_again(fx: Fixture) -> None:
    fx.put(doc(body=MARKED_BODY), **FROM_PANE)
    mark_id = mark(fx, "duration", 28).json()["mark_id"]
    fx.delivery.outcome = AgentNotWaiting("working")
    send_mark(fx, mark_id)
    (shown,) = status_paper(fx)["marks"]
    assert (shown["status"], shown["status_tone"], shown["can_retry"], shown["remove_label"]) == (
        "Not delivered: able-crane is busy. Try again when it's waiting.", "failed", True, "Remove mark",
    )

    fx.delivery.outcome = Delivered()
    send_mark(fx, mark_id)
    assert len(fx.delivery.asked) == 2
    assert history_texts(fx) == [
        "Asked for an explanation of “duration” on 'Flame map legend' (r1) (not delivered)",
        "Asked again for an explanation of “duration” on 'Flame map legend' (r1)",
    ]


def test_text_below_peters_pay_grade_is_marked_with_a_comment_and_kept_in_the_history(fx: Fixture) -> None:
    fx.put(doc(body=MARKED_BODY), **FROM_PANE)
    # The lead's text is "Check the legend & the colours.": the "&" is one character.
    mark_id = mark(fx, "the colours", 19, kind="pay_grade", block_index=None).json()["mark_id"]
    paper = status_paper(fx)
    assert paper["lead_html"] == (
        f'<p>Check the legend &amp; <mark class="pay-grade-mark" data-mark-id="{mark_id}">the colours</mark>.</p>'
    )
    assert paper["marks"][0]["remove_label"] == "Remove mark"
    assert fx.delivery.asked == []  # nothing is sent to the agent

    fx.client.post("/api/papers/marks/comment", json={"mark_id": mark_id, "comment": "  Only if it changes\nwhat I review "})
    assert status_paper(fx)["marks"][0]["comment"] == "Only if it changes what I review"
    fx.client.post("/api/papers/marks/comment", json={"mark_id": mark_id, "comment": "Only if it changes what I review"})
    fx.client.post("/api/papers/marks/remove", json={"mark_id": mark_id})
    assert status_paper(fx)["marks"] == []
    assert status_paper(fx)["lead_html"] == "<p>Check the legend &amp; the colours.</p>"

    assert history_texts(fx) == [
        "Marked “the colours” on 'Flame map legend' (r1) as below my pay grade",
        'Commented on “the colours” on \'Flame map legend\': "Only if it changes what I review"',
        "Removed the mark on “the colours” from 'Flame map legend' (r1)",
    ]
    counts = {count["kind"]: count["count"] for count in history(fx)["counts"]}
    assert counts == {"pay_grade": 1, "comment_mark": 1, "remove_mark": 1}
    with closing(sqlite3.connect(fx.db_path)) as db:
        (detail,) = db.execute("SELECT detail FROM history WHERE kind = 'pay_grade'").fetchone()
    assert detail == f'{{"mark_id": {mark_id}, "quote": "the colours", "revision": 1}}'


def test_a_mark_goes_on_the_nearest_copy_of_its_text_when_the_page_counted_differently(fx: Fixture) -> None:
    fx.put(doc(body=MARKED_BODY), **FROM_PANE)
    # The text isn't at 50: the copy at 48 is nearer than the one at 19.
    mark_id = mark(fx, "the", 50).json()["mark_id"]
    assert f'buckets</em> as <mark class="chat-mark" data-mark-id="{mark_id}">the</mark> trace' in (
        status_paper(fx)["blocks"][0]["html"]
    )


@pytest.mark.parametrize(
    ("quote", "start", "block_index", "error"),
    [
        ("not in the text", 0, 0, "doesn't say"),
        ("buckets", 0, 3, "has no block 3"),
        ("duration", 30, 0, "Part of that is already marked. Remove that mark first."),
    ],
)
def test_a_mark_that_cant_go_anywhere_is_refused(
    fx: Fixture, quote: str, start: int, block_index: int, error: str
) -> None:
    fx.put(doc(body=MARKED_BODY), **FROM_PANE)
    assert mark(fx, "same duration", 23).status_code == 200

    reply = mark(fx, quote, start, block_index=block_index)
    assert (reply.status_code, error in reply.json()["error"]) == (409, True)
    assert len(status_paper(fx)["marks"]) == 1


def test_a_mark_is_shown_on_each_revision_that_says_the_same(fx: Fixture) -> None:
    fx.put(doc(body=MARKED_BODY), **FROM_PANE)
    mark_id = mark(fx, "duration", 28).json()["mark_id"]
    before = status_paper(fx)
    fx.put(doc(body=MARKED_BODY), **FROM_PANE)  # the same again, as revision 2

    # A repost of the same content keeps the marks, so the paper doesn't change.
    after = status_paper(fx)
    assert (after["revision"]["number"], after["fingerprint"]) == (2, before["fingerprint"])
    assert [shown["id"] for shown in after["marks"]] == [mark_id]
    # Text that overlaps it can't be marked on the new revision either.
    assert mark(fx, "duration", 28, revision=2).status_code == 409

    fx.put(doc(body=MARKED_BODY + "\nAnd more.\n"), **FROM_PANE)  # revision 3 says something else
    assert status_paper(fx)["marks"] == []
    earlier = fx.client.get("/api/papers/revision", params={"paper_id": STATUS_PAPER_ID, "revision": 1}).json()
    assert [shown["id"] for shown in earlier["marks"]] == [mark_id]
    assert f'data-mark-id="{mark_id}"' in earlier["blocks"][0]["html"]
    # An earlier revision can be marked too, and its explanation goes to the pane of the latest.
    later_id = mark(fx, "buckets", 37, revision=1).json()["mark_id"]
    send_mark(fx, later_id)
    ((_, line),) = fx.delivery.asked
    assert "status update fix-auth (r1): \"buckets\"" in line


def test_an_agent_outside_herdr_cant_be_asked_to_explain(fx: Fixture) -> None:
    fx.put(doc(body=MARKED_BODY))
    problem = "able-crane posted this outside herdr, so there's no pane to send it to."
    assert status_paper(fx)["mark_control"]["explain_problem"] == problem
    reply = mark(fx, "duration", 28)
    assert (reply.status_code, reply.json()["error"]) == (409, problem)
    # Below my pay grade asks nothing of the agent.
    assert mark(fx, "duration", 28, kind="pay_grade").status_code == 200


def test_marks_are_only_on_status_updates_and_need_a_mark_that_exists(fx: Fixture) -> None:
    note_id = fx.write_note("# Today\n\nBuy milk.")
    assert fx.papers()[note_id]["mark_control"] is None
    reply = fx.client.post(
        "/api/papers/marks",
        json={"paper_id": note_id, "revision": 1, "kind": "pay_grade", "block_index": None, "start": 0, "quote": "Buy"},
    )
    assert reply.status_code == 409
    for url in ("/api/papers/marks/explain", "/api/papers/marks/remove"):
        assert fx.client.post(url, json={"mark_id": 99}).status_code == 404


def test_a_mark_is_not_an_action_so_undo_leaves_it(fx: Fixture) -> None:
    fx.put(doc(body=MARKED_BODY), **FROM_PANE)
    mark(fx, "duration", 28, kind="pay_grade")
    assert fx.client.get("/api/desk").json()["undo"] is None
