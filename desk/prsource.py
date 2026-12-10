"""Pull requests from GitHub, through diffweb's `gh api graphql` runner.

One request: the open PRs that ask for my review, and my own open PRs, each
with what a row of diffweb's HUD says about it. The worktrees are matched on
this machine, with no request.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

from diffweb import gitio
from diffweb.config import DiffwebConfig
from diffweb.hud import github
from diffweb.hud.service import repo_of

from .cleanhtml import clean
from .domain import LocalWorktree, PrActivity, PullRequest

# `...activity` is diffweb's: the fields its HUD reads a PR's last activity from.
_QUERY = (
    """
query($mine: String!, $review: String!, $limit: Int!) {
  viewer { login }
  mine: search(query: $mine, type: ISSUE, first: $limit) { nodes { ...pr } }
  review: search(query: $review, type: ISSUE, first: $limit) { nodes { ...pr } }
}

fragment pr on PullRequest {
  number title url isDraft createdAt updatedAt bodyHTML headRefName
  repository { nameWithOwner }
  author { login }
  ready_events: timelineItems(last: 1, itemTypes: [READY_FOR_REVIEW_EVENT]) {
    nodes { ... on ReadyForReviewEvent { createdAt } }
  }
  requested: timelineItems(last: 30, itemTypes: [REVIEW_REQUESTED_EVENT]) {
    nodes { ... on ReviewRequestedEvent { createdAt requestedReviewer { ... on User { login } } } }
  }
  ...activity
}
"""
    + github.ACTIVITY_FRAGMENT
)

# Names a branch of a GitHub repo: the repo as owner/name in lower case, then the branch.
RepoBranch = tuple[str, str]
FindWorktrees = Callable[[], Mapping[RepoBranch, LocalWorktree]]


class PrSourceError(RuntimeError):
    """GitHub couldn't be asked, didn't answer in time, or answered with errors."""


def diffweb_worktrees(config: DiffwebConfig) -> dict[RepoBranch, LocalWorktree]:
    """The worktrees on this machine that diffweb knows of, by the branch each is on.

    It's what diffweb's HUD matches a PR's branch against: the worktree's
    `origin` remote names the repo.
    """
    worktree_by_branch: dict[RepoBranch, LocalWorktree] = {}
    for worktree in gitio.discover(config):
        repo = repo_of(gitio.remote_url(worktree.path))
        if repo:
            # Like the HUD, the first one found wins when two are on one branch.
            worktree_by_branch.setdefault((repo.lower(), worktree.branch), LocalWorktree(worktree.id, worktree.name))
    return worktree_by_branch


class GhPrSource:
    def __init__(
        self, repos: list[str], limit: int, gh_path: str | None, timeout: float, find_worktrees: FindWorktrees
    ) -> None:
        self._repos = repos
        self._limit = limit
        self._gh_path = gh_path
        self._timeout = timeout
        self._find_worktrees = find_worktrees

    def fetch(self) -> list[PullRequest]:
        # The cutoff only matters to searches this query doesn't use.
        searches = github.search_strings(self._repos, date.today())
        variables = {"mine": searches["mine"], "review": searches["review"], "limit": self._limit}
        try:
            data = github.run_graphql(_QUERY, variables, self._gh_path, self._timeout)
        except github.GitHubError as exc:
            raise PrSourceError(str(exc)) from None
        viewer = (data.get("viewer") or {}).get("login")
        worktree_by_branch = self._find_worktrees()
        return [
            _pull_request(node, mine=name == "mine", viewer=viewer, worktree_by_branch=worktree_by_branch)
            for name in ("review", "mine")
            for node in (data.get(name) or {}).get("nodes") or []
            # Search nodes that aren't PRs, or that I can't see, come back as {}.
            if node and node.get("number")
        ]


def _pull_request(
    node: dict[str, Any], mine: bool, viewer: str | None, worktree_by_branch: Mapping[RepoBranch, LocalWorktree]
) -> PullRequest:
    repo = node["repository"]["nameWithOwner"]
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
    activity = github.activity_summary(node, viewer)
    return PullRequest(
        repo=repo,
        number=node["number"],
        title=node["title"],
        url=node["url"],
        author=(node.get("author") or {}).get("login") or "someone",
        body_html=clean(node.get("bodyHTML") or ""),
        mine=mine,
        draft=bool(node.get("isDraft")),
        waiting_since=ready_at if mine else max([ready_at, *asked_me]),
        updated_at=github.timestamp(node.get("updatedAt")) or created,
        ready_at=ready_at,
        last_activity=_activity(activity["last_activity"], viewer),
        needs_reply=activity["needs_reply"],
        worktree=worktree_by_branch.get((repo.lower(), node.get("headRefName") or "")),
    )


def _activity(last: dict[str, Any] | None, viewer: str | None) -> PrActivity | None:
    """diffweb's last activity of a PR, as desk keeps it."""
    if last is None:
        return None
    actor = last["actor"]
    return PrActivity(
        kind=last["kind"],
        review_state=last.get("state"),
        actor=actor,
        by_me=actor is not None and actor == viewer,
        happened_at=last["at"],
    )
