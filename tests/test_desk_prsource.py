"""desk: pull requests from diffweb's HUD, against answers held in a dict and a local HTTP server."""

from __future__ import annotations

import http.server
import socket
import threading
from collections.abc import Iterator
from typing import Any

import pytest

from desk.domain import LocalWorktree, PrActivity, RequestedReviewer, Review
from desk.prsource import DiffwebPrSource, PrSourceError, http_json

ME = "peter"
DIFFWEB = "http://diffweb.test"


def hud_pr(number: int, author: str, status: str = "open", **fields: object) -> dict[str, Any]:
    """A pull request as `GET /api/hud` has it."""
    return {
        "id": f"PR_{number}",
        "number": number,
        "title": f"PR {number}",
        "url": f"https://github.com/acme/widgets/pull/{number}",
        "repo": "acme/widgets",
        "branch": f"branch-{number}",
        "author": author,
        "status": status,
        "created_at": 1000.0,
        "updated_at": 3000.0,
        "closed_at": None,
        "ready_at": 1000.0,
        "review_requested_at": None,
        "worktree": None,
        **fields,
    }


def detail(**fields: object) -> dict[str, Any]:
    """A pull request's entry in `GET /api/hud/details`."""
    return {
        "body_html": "<p>Body.</p>",
        "decision": None,
        "pending": [],
        "reviewed": [],
        "last_activity": None,
        "needs_reply": False,
        **fields,
    }


def answer(data: object, error: str | None = None) -> dict[str, Any]:
    return {"data": data, "checked_at": 5000.0, "stale": False, "error": error}


def answers() -> dict[str, Any]:
    """diffweb's answers, by URL."""
    return {
        f"{DIFFWEB}/api/hud?mode=fresh": answer(
            {
                "viewer": ME,
                "cutoff": "2026-10-01",
                "sections": {
                    "review": {
                        "total": 1,
                        # Ready at 2000, then my review was asked for again at 2500.
                        "prs": [hud_pr(1, "jon", ready_at=2000.0, review_requested_at=2500.0)],
                    },
                    "mine": {
                        "total": 3,
                        "prs": [
                            hud_pr(2, ME, worktree={"id": "ab12", "name": "widgets.branch-2"}),
                            hud_pr(3, ME, status="draft"),
                            hud_pr(9, ME, status="merged"),  # not a section desk shows, but just in case
                        ],
                    },
                    # Not desk's: my PRs closed since the cutoff, and others' PRs I reviewed.
                    "closed": {"total": 1, "prs": [hud_pr(4, ME, status="closed")]},
                    "reviewed": {"total": 1, "prs": [hud_pr(5, "amy")]},
                },
            }
        ),
        f"{DIFFWEB}/api/hud/details?mode=fresh": answer(
            {
                "PR_1": detail(
                    body_html='<p>Fix it.</p><script>alert("no")</script>',
                    decision="REVIEW_REQUIRED",
                    pending=[{"kind": "team", "name": "acme/science"}, {"kind": "user", "name": ME}],
                    reviewed=[{"name": "claude", "state": "COMMENTED", "bot": True}],
                    last_activity={"kind": "comment", "actor": "claude", "bot": True, "at": 2600.0},
                    needs_reply=True,
                ),
                "PR_2": detail(
                    decision="CHANGES_REQUESTED",
                    reviewed=[{"name": "amy", "state": "CHANGES_REQUESTED", "bot": False}],
                    last_activity={"kind": "commit", "actor": ME, "bot": False, "at": 2900.0},
                ),
                # PR_3 is missing: an answer for an older overview.
            }
        ),
        f"{DIFFWEB}/api/hud/checks?mode=fresh": answer({"PR_2": {"ci": "SUCCESS", "ready_to_merge": False}}),
    }


def test_a_forced_fetch_has_diffweb_ask_github_now() -> None:
    by_url = {url.replace("mode=fresh", "mode=force"): answer for url, answer in answers().items()}
    asked: list[str] = []
    assert len(source(by_url, asked).fetch(force=True)) == 3
    assert asked == [
        f"{DIFFWEB}/api/hud?mode=force",
        f"{DIFFWEB}/api/hud/details?mode=force",
        f"{DIFFWEB}/api/hud/checks?mode=force",
    ]


def source(by_url: dict[str, Any], asked: list[str] | None = None) -> DiffwebPrSource:
    def fetch(url: str) -> Any:
        if asked is not None:
            asked.append(url)
        return by_url[url]

    return DiffwebPrSource(DIFFWEB + "/", fetch)


def test_the_pull_requests_are_the_huds_with_their_reviews_and_ci() -> None:
    asked: list[str] = []
    review_request, mine, draft = source(answers(), asked).fetch()

    # The overview first, because the other two answer for the overview diffweb has stored.
    assert asked == [
        f"{DIFFWEB}/api/hud?mode=fresh",
        f"{DIFFWEB}/api/hud/details?mode=fresh",
        f"{DIFFWEB}/api/hud/checks?mode=fresh",
    ]

    assert (review_request.number, review_request.mine, review_request.author) == (1, False, "jon")
    # Waiting since my review was last asked for, which was after it became ready.
    assert (review_request.ready_at, review_request.waiting_since) == (2000.0, 2500.0)
    # The description is cleaned here: diffweb passes GitHub's on as it is.
    assert review_request.body_html == "<p>Fix it.</p>"
    assert review_request.decision == "REVIEW_REQUIRED"
    assert review_request.reviews == (Review("claude", "COMMENTED", bot=True),)
    # It's me who's asked, as well as a team.
    assert review_request.requested_reviewers == (
        RequestedReviewer("team", "acme/science"),
        RequestedReviewer("user", ME, is_me=True),
    )
    assert review_request.last_activity == PrActivity("comment", None, "claude", by_me=False, happened_at=2600.0)
    assert review_request.needs_reply is True
    # diffweb checks CI only on my open pull requests that aren't drafts.
    assert (review_request.ci, review_request.ready_to_merge) == (None, False)

    assert (mine.number, mine.mine, mine.draft, mine.waiting_since) == (2, True, False, 1000.0)
    assert mine.worktree == LocalWorktree(id="ab12", name="widgets.branch-2")
    assert mine.last_activity == PrActivity("commit", None, ME, by_me=True, happened_at=2900.0)
    assert (mine.decision, mine.ci, mine.ready_to_merge) == ("CHANGES_REQUESTED", "SUCCESS", False)

    # Missing from the details: none of what they'd say.
    assert (draft.number, draft.draft, draft.body_html, draft.reviews, draft.last_activity) == (3, True, "", (), None)


def test_a_review_and_a_request_for_one_say_when_they_are_mine() -> None:
    by_url = answers()
    by_url[f"{DIFFWEB}/api/hud/details?mode=fresh"]["data"]["PR_1"] = detail(
        reviewed=[
            {"name": ME, "state": "COMMENTED", "bot": False},
            {"name": "amy", "state": "APPROVED", "bot": False},
        ],
        # A team with my login for its name isn't me.
        pending=[{"kind": "user", "name": ME}, {"kind": "user", "name": "amy"}, {"kind": "team", "name": ME}],
    )
    review_request, *_ = source(by_url).fetch()
    assert review_request.reviews == (
        Review(ME, "COMMENTED", bot=False, by_me=True),
        Review("amy", "APPROVED", bot=False, by_me=False),
    )
    assert [(reviewer.kind, reviewer.name, reviewer.is_me) for reviewer in review_request.requested_reviewers] == [
        ("user", ME, True), ("user", "amy", False), ("team", ME, False),
    ]


def test_without_a_viewer_from_diffweb_no_review_or_request_is_mine() -> None:
    by_url = answers()
    del by_url[f"{DIFFWEB}/api/hud?mode=fresh"]["data"]["viewer"]
    review_request, *_ = source(by_url).fetch()
    assert [review.by_me for review in review_request.reviews] == [False]
    assert [reviewer.is_me for reviewer in review_request.requested_reviewers] == [False, False]


def test_a_review_request_that_only_asked_a_team_waits_from_when_it_became_ready() -> None:
    by_url = answers()
    by_url[f"{DIFFWEB}/api/hud?mode=fresh"]["data"]["sections"]["review"]["prs"] = [hud_pr(1, "jon", ready_at=2000.0)]
    review_request, *_ = source(by_url).fetch()
    assert review_request.waiting_since == 2000.0


def test_when_diffweb_couldnt_refresh_the_pull_requests_desk_keeps_what_it_had() -> None:
    by_url = answers()
    # diffweb answers with what it had, and says why it couldn't refresh it.
    by_url[f"{DIFFWEB}/api/hud?mode=fresh"]["error"] = "gh timed out after 20s"
    with pytest.raises(PrSourceError, match="diffweb couldn't refresh /api/hud: gh timed out after 20s"):
        source(by_url).fetch()


def test_with_no_pull_requests_from_diffweb_yet_desk_says_so() -> None:
    by_url = answers()
    by_url[f"{DIFFWEB}/api/hud?mode=fresh"] = answer(None)
    with pytest.raises(PrSourceError, match="diffweb has no pull requests yet"):
        source(by_url).fetch()


def test_when_only_the_reviews_or_ci_couldnt_be_refreshed_the_pull_requests_still_come() -> None:
    by_url = answers()
    # The details as diffweb had them before, with why it couldn't refresh them.
    by_url[f"{DIFFWEB}/api/hud/details?mode=fresh"]["error"] = "gh timed out after 20s"
    # And no checks at all: the first time diffweb asked for them, GitHub refused.
    by_url[f"{DIFFWEB}/api/hud/checks?mode=fresh"] = answer(None, error="Resource not accessible")
    review_request, mine, _ = source(by_url).fetch()
    assert review_request.needs_reply is True  # from the details diffweb had
    assert (mine.decision, mine.ci) == ("CHANGES_REQUESTED", None)


# --- http_json, against a real server ------------------------------------------------


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/drop":
            # Close the connection without answering, as a diffweb that's restarting does.
            self.close_connection = True
            return
        status, body = {
            "/ok": (200, b'{"data": 1}'),
            "/not-json": (200, b"<html>"),
            "/a-list": (200, b"[1, 2]"),
            "/broken": (500, b"{}"),
        }.get(self.path, (404, b'{"detail": "Not Found"}'))
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[str]:
    httpd = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


def test_http_json_reads_the_answer(server: str) -> None:
    assert http_json(timeout=5)(f"{server}/ok") == {"data": 1}


@pytest.mark.parametrize(
    ("path", "message"),
    [
        ("/api/hud", "its HUD is off"),
        ("/broken", "diffweb answered 500"),
        ("/not-json", "isn't JSON"),
        ("/a-list", "isn't a JSON object"),
        ("/drop", "diffweb didn't finish answering at .*/drop: RemoteDisconnected"),
    ],
)
def test_http_json_says_what_went_wrong(server: str, path: str, message: str) -> None:
    with pytest.raises(PrSourceError, match=message):
        http_json(timeout=5)(f"{server}{path}")


def test_http_json_says_when_nothing_answers() -> None:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()  # nothing listens on it now
    with pytest.raises(PrSourceError, match=f"diffweb didn't answer at http://127.0.0.1:{port}/api/hud"):
        http_json(timeout=5)(f"http://127.0.0.1:{port}/api/hud")
