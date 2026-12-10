"""desk: pull requests from GitHub, against a `gh` that answers from a file."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from desk.domain import LocalWorktree, PrActivity
from desk.prsource import GhPrSource, PrSourceError, diffweb_worktrees
from diffweb import gitio
from diffweb.config import DiffwebConfig
from diffweb.hud import github

ME = "peter"


def at(iso_time: str) -> float:
    found = github.timestamp(iso_time)
    assert found is not None
    return found


def node(number: int, author: str, **fields: object) -> dict:
    return {
        "number": number,
        "title": f"PR {number}",
        "url": f"https://github.com/acme/widgets/pull/{number}",
        "isDraft": False,
        "createdAt": "2026-10-01T09:00:00Z",
        "updatedAt": "2026-10-03T09:00:00Z",
        "bodyHTML": "<p>Body.</p>",
        "headRefName": f"branch-{number}",
        "repository": {"nameWithOwner": "acme/Widgets"},
        "author": {"login": author},
        "ready_events": {"nodes": []},
        "requested": {"nodes": []},
        "activity": {"nodes": []},
        **fields,
    }


def commit(login: str, iso_time: str) -> dict:
    return {"__typename": "PullRequestCommit", "commit": {"committedDate": iso_time, "author": {"user": {"login": login}}}}


def comment(login: str, iso_time: str, bot: bool = False) -> dict:
    return {"__typename": "IssueComment", "createdAt": iso_time, "author": {"__typename": "Bot" if bot else "User", "login": login}}


def review(login: str, iso_time: str, state: str) -> dict:
    return {
        "__typename": "PullRequestReview", "submittedAt": iso_time, "state": state,
        "author": {"__typename": "User", "login": login},
    }


ANSWER = {
    "data": {
        "viewer": {"login": ME},
        "review": {
            "nodes": [
                node(
                    1,
                    "jon",
                    isDraft=True,
                    ready_events={"nodes": [{"createdAt": "2026-10-02T09:00:00Z"}]},
                    requested={
                        "nodes": [
                            {"createdAt": "2026-10-02T09:00:05Z", "requestedReviewer": {"login": "amy"}},
                            {"createdAt": "2026-10-02T12:00:00Z", "requestedReviewer": {"login": ME}},
                        ]
                    },
                    activity={
                        "nodes": [
                            commit("jon", "2026-10-02T08:00:00Z"),
                            review("amy", "2026-10-03T08:00:00Z", "CHANGES_REQUESTED"),
                            comment(ME, "2026-10-02T13:00:00Z"),
                        ]
                    },
                ),
                {},  # a search hit that isn't a pull request I can see
            ]
        },
        "mine": {
            "nodes": [
                node(2, ME, activity={"nodes": [commit(ME, "2026-10-01T09:00:00Z"), comment("amy", "2026-10-02T09:00:00Z")]}),
                node(3, ME),
            ]
        },
    }
}


@pytest.fixture
def fake_gh(tmp_path: Path) -> Path:
    """A `gh` that answers every request with ANSWER, and writes each request's body as a line of `gh-requests`."""
    (tmp_path / "answer.json").write_text(json.dumps(ANSWER))
    script = tmp_path / "gh"
    script.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        f"here = {str(tmp_path)!r}\n"
        "open(os.path.join(here, 'gh-requests'), 'a').write(sys.stdin.read() + '\\n')\n"
        "if os.path.exists(os.path.join(here, 'gh-fail')):\n"
        "    print('error connecting to api.github.com', file=sys.stderr)\n"
        "    sys.exit(1)\n"
        "print(open(os.path.join(here, 'answer.json')).read())\n"
    )
    script.chmod(0o755)
    return script


def source(fake_gh: Path, worktree_by_branch: dict[tuple[str, str], LocalWorktree] | None = None) -> GhPrSource:
    return GhPrSource(
        repos=["acme/widgets"], limit=30, gh_path=str(fake_gh), timeout=10, find_worktrees=lambda: worktree_by_branch or {}
    )


def test_one_request_brings_the_pull_requests_with_what_the_huds_row_says(fake_gh: Path, tmp_path: Path) -> None:
    worktree = LocalWorktree(id="ab12", name="widgets.branch-1")
    # The repo is matched whatever its case, as diffweb's HUD matches it.
    review_request, mine, quiet = source(fake_gh, {("acme/widgets", "branch-1"): worktree}).fetch()

    (request,) = (tmp_path / "gh-requests").read_text().splitlines()
    asked = json.loads(request)
    assert "fragment activity on PullRequest" in asked["query"] and "headRefName" in asked["query"]
    assert asked["variables"]["limit"] == 30

    assert (review_request.number, review_request.mine, review_request.draft) == (1, False, True)
    # Ready when it left draft, and waiting since my review was asked for after that.
    assert review_request.ready_at == at("2026-10-02T09:00:00Z")
    assert review_request.waiting_since == at("2026-10-02T12:00:00Z")
    # The last thing that happened, whoever did it.
    assert review_request.last_activity == PrActivity(
        kind="review", review_state="CHANGES_REQUESTED", actor="amy", by_me=False, happened_at=at("2026-10-03T08:00:00Z")
    )
    assert review_request.worktree == worktree

    # My own: a pull request that was never a draft was ready when it was opened.
    assert (mine.number, mine.mine, mine.ready_at) == (2, True, at("2026-10-01T09:00:00Z"))
    assert mine.last_activity == PrActivity(
        kind="comment", review_state=None, actor="amy", by_me=False, happened_at=at("2026-10-02T09:00:00Z")
    )
    assert mine.needs_reply is True and mine.worktree is None
    # Nothing has happened on the third.
    assert (quiet.number, quiet.last_activity, quiet.needs_reply, quiet.worktree) == (3, None, False, None)


def test_my_own_activity_is_marked_as_mine(fake_gh: Path, tmp_path: Path) -> None:
    answer = {"data": {"viewer": {"login": ME}, "review": {"nodes": []}, "mine": {"nodes": [node(2, ME, activity={"nodes": [commit(ME, "2026-10-01T09:00:00Z")]})]}}}
    (tmp_path / "answer.json").write_text(json.dumps(answer))
    (mine,) = source(fake_gh).fetch()
    assert mine.last_activity is not None and (mine.last_activity.actor, mine.last_activity.by_me) == (ME, True)
    assert mine.needs_reply is False


def test_a_gh_that_fails_is_a_pr_source_error_and_the_worktrees_are_not_looked_for(fake_gh: Path, tmp_path: Path) -> None:
    (tmp_path / "gh-fail").touch()

    def find_worktrees() -> dict[tuple[str, str], LocalWorktree]:
        raise AssertionError("there are no pull requests to match worktrees to")

    failing = GhPrSource(repos=["acme/widgets"], limit=30, gh_path=str(fake_gh), timeout=10, find_worktrees=find_worktrees)
    with pytest.raises(PrSourceError, match="gh api graphql failed"):
        failing.fetch()


GIT_ENV = {
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env={**os.environ, **GIT_ENV})


def test_the_worktrees_are_diffwebs_by_the_github_repo_and_branch_each_is_on(tmp_path: Path) -> None:
    checkout = tmp_path / "widgets"
    git(tmp_path, "init", "-b", "retry-upload", str(checkout))
    (checkout / "a.txt").write_text("a\n")
    git(checkout, "add", "a.txt")
    git(checkout, "commit", "-m", "initial")
    git(checkout, "remote", "add", "origin", "git@github.com:Acme/Widgets.git")
    no_remote = tmp_path / "scratch"
    git(tmp_path, "init", "-b", "main", str(no_remote))
    config = DiffwebConfig.model_validate({"roots": [str(checkout), str(no_remote)]})

    found = diffweb_worktrees(config)

    # Only the one whose `origin` is on GitHub, with the id that names its page on diffweb.
    (worktree,) = [w for w in gitio.discover(config) if w.branch == "retry-upload"]
    assert found == {("acme/widgets", "retry-upload"): LocalWorktree(id=worktree.id, name="widgets")}
