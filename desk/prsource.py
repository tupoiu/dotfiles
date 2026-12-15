"""Pull requests from diffweb's HUD: `GET /api/hud`, `/api/hud/details` and `/api/hud/checks`.

desk and the HUD share diffweb's cache this way: whichever asks first once the
stored answer is two minutes old makes the GitHub request, and the two can't
disagree about a pull request. What a review, a reply or "ready to merge" means
is diffweb's rule, so desk takes its answer as it is. None of the three counts as
Peter looking at a pull request.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

from .cleanhtml import clean
from .domain import LocalWorktree, PrActivity, PullRequest, Review, ReviewRequest

# A URL -> the JSON it answers. Raises PrSourceError.
FetchJson = Callable[[str], Any]


class PrSourceError(RuntimeError):
    """diffweb couldn't be asked, didn't answer in time, or couldn't ask GitHub."""


def http_json(timeout: float) -> FetchJson:
    """GET a URL and read its JSON, in `timeout` seconds."""

    def fetch(url: str) -> Any:
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise PrSourceError(
                    f"diffweb has no HUD at {url}: its HUD is off (features.hud) or names no repos (hud.repos)"
                ) from None
            raise PrSourceError(f"diffweb answered {exc.code} to {url}") from None
        except (urllib.error.URLError, TimeoutError) as exc:
            reason = exc.reason if isinstance(exc, urllib.error.URLError) else "timed out"
            raise PrSourceError(f"diffweb didn't answer at {url}: {reason}") from None
        except ValueError:
            raise PrSourceError(f"diffweb's answer to {url} isn't JSON") from None

    return fetch


class DiffwebPrSource:
    """The open pull requests that ask for my review, and my own, with their reviews and CI."""

    def __init__(self, diffweb_url: str, fetch_json: FetchJson) -> None:
        self._diffweb_url = diffweb_url.rstrip("/")
        self._fetch_json = fetch_json

    def fetch(self) -> list[PullRequest]:
        # The overview first: details and checks answer for the overview diffweb has stored.
        hud = self._data("/api/hud")
        details = self._data("/api/hud/details")
        checks = self._data("/api/hud/checks")
        viewer = hud.get("viewer")
        sections = hud.get("sections") or {}
        return [
            _pull_request(pr, details.get(pr["id"]) or {}, checks.get(pr["id"]) or {}, mine=name == "mine", viewer=viewer)
            for name in ("review", "mine")
            for pr in (sections.get(name) or {}).get("prs") or []
            if pr.get("status") in ("open", "draft")
        ]

    def _data(self, path: str) -> dict[str, Any]:
        # "fresh": diffweb asks GitHub again only if what it has is more than two minutes old.
        url = f"{self._diffweb_url}{path}?mode=fresh"
        answer = self._fetch_json(url)
        # When asking GitHub fails, diffweb answers with what it had and says why. desk keeps
        # what it had too, and shows the error.
        if answer.get("error"):
            raise PrSourceError(f"diffweb couldn't refresh {path}: {answer['error']}")
        if answer.get("data") is None:
            raise PrSourceError(f"diffweb has nothing for {path} yet")
        return answer["data"]


def _pull_request(
    pr: Mapping[str, Any], detail: Mapping[str, Any], check: Mapping[str, Any], mine: bool, viewer: str | None
) -> PullRequest:
    # A PR that was never a draft was ready the moment it was opened.
    ready_at = pr.get("ready_at") or pr["created_at"]
    worktree = pr.get("worktree")
    return PullRequest(
        repo=pr["repo"],
        number=pr["number"],
        title=pr["title"],
        url=pr["url"],
        author=pr.get("author") or "someone",
        body_html=clean(detail.get("body_html") or ""),
        mine=mine,
        draft=pr["status"] == "draft",
        # A review request waits from when my review was last asked for, or from when it became
        # ready, if that's later. A team being asked doesn't count: diffweb has no time for that.
        waiting_since=ready_at if mine else max(ready_at, pr.get("review_requested_at") or ready_at),
        updated_at=pr.get("updated_at") or pr["created_at"],
        ready_at=ready_at,
        last_activity=_activity(detail.get("last_activity"), viewer),
        needs_reply=bool(detail.get("needs_reply")),
        worktree=LocalWorktree(worktree["id"], worktree["name"]) if worktree else None,
        decision=detail.get("decision"),
        reviewed=tuple(Review(r["name"], r["state"], bool(r.get("bot"))) for r in detail.get("reviewed") or ()),
        pending=tuple(ReviewRequest(r["kind"], r["name"]) for r in detail.get("pending") or ()),
        ci=check.get("ci"),
        ready_to_merge=bool(check.get("ready_to_merge")),
    )


def _activity(last: Mapping[str, Any] | None, viewer: str | None) -> PrActivity | None:
    """diffweb's last activity of a PR, as desk keeps it."""
    if not last:
        return None
    actor = last.get("actor")
    return PrActivity(
        kind=last["kind"],
        review_state=last.get("state"),
        actor=actor,
        by_me=actor is not None and actor == viewer,
        happened_at=last["at"],
    )
