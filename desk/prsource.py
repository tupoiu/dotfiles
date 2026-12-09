"""Pull requests from GitHub, through diffweb's `gh api graphql` runner.

One request: the open PRs that ask for my review, and my own open PRs.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from diffweb.hud import github

from .cleanhtml import clean
from .domain import PullRequest

_QUERY = """
query($mine: String!, $review: String!, $limit: Int!) {
  viewer { login }
  mine: search(query: $mine, type: ISSUE, first: $limit) { nodes { ...pr } }
  review: search(query: $review, type: ISSUE, first: $limit) { nodes { ...pr } }
}

fragment pr on PullRequest {
  number title url isDraft createdAt updatedAt bodyHTML
  repository { nameWithOwner }
  author { login }
  ready_events: timelineItems(last: 1, itemTypes: [READY_FOR_REVIEW_EVENT]) {
    nodes { ... on ReadyForReviewEvent { createdAt } }
  }
  requested: timelineItems(last: 30, itemTypes: [REVIEW_REQUESTED_EVENT]) {
    nodes { ... on ReviewRequestedEvent { createdAt requestedReviewer { ... on User { login } } } }
  }
}
"""


class PrSourceError(RuntimeError):
    """GitHub couldn't be asked, didn't answer in time, or answered with errors."""


class GhPrSource:
    def __init__(self, repos: list[str], limit: int, gh_path: str | None, timeout: float) -> None:
        self._repos = repos
        self._limit = limit
        self._gh_path = gh_path
        self._timeout = timeout

    def fetch(self) -> list[PullRequest]:
        # The cutoff only matters to searches this query doesn't use.
        searches = github.search_strings(self._repos, date.today())
        variables = {"mine": searches["mine"], "review": searches["review"], "limit": self._limit}
        try:
            data = github.run_graphql(_QUERY, variables, self._gh_path, self._timeout)
        except github.GitHubError as exc:
            raise PrSourceError(str(exc)) from None
        viewer = (data.get("viewer") or {}).get("login")
        return [
            _pull_request(node, mine=name == "mine", viewer=viewer)
            for name in ("review", "mine")
            for node in (data.get(name) or {}).get("nodes") or []
            # Search nodes that aren't PRs, or that I can't see, come back as {}.
            if node and node.get("number")
        ]


def _pull_request(node: dict[str, Any], mine: bool, viewer: str | None) -> PullRequest:
    created = github.timestamp(node.get("createdAt")) or 0.0
    ready_events = [n for n in (node.get("ready_events") or {}).get("nodes") or [] if n]
    # A PR that was never a draft was ready the moment it was opened.
    ready_at = (github.timestamp(ready_events[-1].get("createdAt")) if ready_events else None) or created
    asked_me = [
        at
        for n in (node.get("requested") or {}).get("nodes") or []
        if n and (n.get("requestedReviewer") or {}).get("login") == viewer
        if (at := github.timestamp(n.get("createdAt")))
    ]
    return PullRequest(
        repo=node["repository"]["nameWithOwner"],
        number=node["number"],
        title=node["title"],
        url=node["url"],
        author=(node.get("author") or {}).get("login") or "someone",
        body_html=clean(node.get("bodyHTML") or ""),
        mine=mine,
        draft=bool(node.get("isDraft")),
        waiting_since=ready_at if mine else max([ready_at, *asked_me]),
        updated_at=github.timestamp(node.get("updatedAt")) or created,
    )
