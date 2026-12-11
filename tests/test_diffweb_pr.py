"""The PR page: a GitHub pull request read through the worktree page's routes.

GitHub is a bare repo under tmp_path that holds `refs/pull/7/head`, and `gh`
is a script that prints a stored answer, so nothing here touches the network.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from diffweb import prs
from diffweb.config import DiffwebConfig, load_config
from diffweb.state import State
from test_diffweb import commit, git

PR = "/api/pr/acme/widgets/7"
WT = "/api/w/pr~acme~widgets~7"


def rev(repo: Path, ref: str) -> str:
    return git(repo, "rev-parse", ref).strip()


def publish(tmp_path: Path, **fields: object) -> None:
    """Store what `gh pr view` says about PR 7, from what the hub holds now."""
    hub = tmp_path / "hub.git"
    answer = {
        "number": 7,
        "title": "Shout the second line",
        "url": "https://github.com/Acme/Widgets/pull/7",
        "state": "OPEN",
        "isDraft": False,
        "createdAt": "2026-11-20T10:00:00Z",
        "author": {"login": "ada"},
        "baseRefName": "master",
        "headRefName": "feature",
        "headRefOid": rev(hub, "refs/pull/7/head"),
        "baseRefOid": rev(hub, "refs/heads/master"),
        "body": "Why: it was too quiet.",
        "reviewDecision": "REVIEW_REQUIRED",
        "statusCheckRollup": [
            {"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SUCCESS"},
            {"__typename": "StatusContext", "state": "PENDING"},
        ],
        "reviewRequests": [{"__typename": "User", "login": "peter"}],
        "latestReviews": [{"author": {"login": "grace"}, "state": "APPROVED"}],
        "additions": 3,
        "deletions": 1,
        "changedFiles": 2,
        "isCrossRepository": False,
    }
    (tmp_path / "pr.json").write_text(json.dumps({**answer, **fields}))


@pytest.fixture
def author(tmp_path: Path) -> Path:
    """The hub, and the PR author's clone: master, then two commits on `feature`, pushed as PR 7."""
    hub = tmp_path / "hub.git"
    git(tmp_path, "init", "--bare", "-b", "master", str(hub))
    # A real server lets a client ask for a commit by its sha, and for no file contents.
    git(hub, "config", "uploadpack.allowAnySHA1InWant", "true")
    git(hub, "config", "uploadpack.allowFilter", "true")
    work = tmp_path / "author"
    git(tmp_path, "init", "-b", "master", str(work))
    commit(work, "a.txt", "one\ntwo\nthree\n", "initial")
    commit(work, "b.txt", "beta\n", "add b")
    git(work, "push", str(hub), "master")
    git(work, "checkout", "-b", "feature")
    commit(work, "a.txt", "one\nTWO\nthree\n", "change a")
    commit(work, "c.py", "def gamma():\n    return 3\n", "add c")
    git(work, "push", str(hub), "feature:refs/pull/7/head")
    publish(tmp_path)
    return work


@pytest.fixture
def fake_gh(tmp_path: Path) -> Path:
    """Answers `gh pr view <url> --json ...` with pr.json, and logs the call. `gh-fail` makes it fail."""
    script = tmp_path / "gh"
    script.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        f"here = {str(tmp_path)!r}\n"
        "open(os.path.join(here, 'gh-calls'), 'a').write(' '.join(sys.argv[1:4]) + '\\n')\n"
        "if os.path.exists(os.path.join(here, 'gh-fail')):\n"
        "    print('error connecting to api.github.com', file=sys.stderr)\n"
        "    sys.exit(1)\n"
        "print(open(os.path.join(here, 'pr.json')).read())\n"
    )
    script.chmod(0o755)
    return script


def gh_calls(tmp_path: Path) -> int:
    log = tmp_path / "gh-calls"
    return len(log.read_text().splitlines()) if log.exists() else 0


def write_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_gh: Path, **extra: object) -> DiffwebConfig:
    data = {
        "roots": [],
        "state_db": str(tmp_path / "state.db"),
        "profile_log": str(tmp_path / "profiles.jsonl"),
        "pr_cache": str(tmp_path / "prs"),
        "features": {"live_reload": False, "pr_links": False, "profiling": False},
        "tools": {"gh_path": str(fake_gh)},
        **extra,
    }
    path = tmp_path / "diffweb.yaml"
    path.write_text(yaml.safe_dump(data))
    monkeypatch.setenv("DIFFWEB_CONFIG", str(path))
    # "GitHub" is the hub on disk.
    monkeypatch.setattr(prs, "remote_url", lambda ref: str(tmp_path / "hub.git"))
    return load_config()


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_gh: Path, author: Path) -> DiffwebConfig:
    return write_config(tmp_path, monkeypatch, fake_gh)


@pytest.fixture
def client(config: DiffwebConfig):
    from diffweb import app as app_module

    app_module.reset_for_tests()
    with TestClient(app_module.app) as c:
        yield c
    app_module.reset_for_tests()


# --- naming a PR ------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "https://github.com/Acme/Widgets/pull/7",
        "https://github.com/acme/widgets/pull/7/files",
        "https://github.com/acme/widgets/pull/7/commits/abc123",
        "https://github.com/acme/widgets/pull/7?diff=split#discussion_r1",
        "  github.com/acme/widgets/pull/7  ",
        "acme/widgets#7",
    ],
)
def test_a_pr_is_named_by_any_of_its_urls(text: str) -> None:
    ref = prs.parse(text)
    assert (ref.owner, ref.repo, ref.number) == ("acme", "widgets", 7)
    assert ref.id == "pr~acme~widgets~7"
    assert prs.from_id(ref.id) == ref


@pytest.mark.parametrize(
    "text",
    [
        "",
        "https://github.com/acme/widgets",
        "https://github.com/acme/widgets/issues/7",
        "https://gitlab.com/acme/widgets/pull/7",
        "https://github.com/acme/../pull/7",
        "https://github.com/.git/widgets/pull/7",
        "acme/widgets#0",
        "#7",
    ],
)
def test_anything_else_is_refused(text: str) -> None:
    with pytest.raises(prs.PrError):
        prs.parse(text)


@pytest.mark.parametrize("pr_id", ["pr~acme~widgets", "pr~acme~widgets~x", "pr~..~widgets~7", "abc123", "pr~a~b~c~7"])
def test_a_bad_id_names_no_pr(pr_id: str) -> None:
    assert prs.from_id(pr_id) is None


# --- the landing page -------------------------------------------------------


def test_the_header_links_to_the_pr_page(client: TestClient) -> None:
    assert '<a class="topnav" href="/pr">PR</a>' in client.get("/").text
    assert '<a class="topnav current" href="/pr">PR</a>' in client.get("/pr").text


def test_the_url_box_goes_to_the_pr(client: TestClient) -> None:
    r = client.get("/pr", params={"url": "https://github.com/Acme/Widgets/pull/7/files"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/pr/acme/widgets/7"


def test_a_bad_url_comes_back_with_what_is_wrong(client: TestClient) -> None:
    r = client.get("/pr", params={"url": "https://example.com/nope"})
    assert r.status_code == 200
    assert "not a pull request URL" in r.text
    assert 'value="https://example.com/nope"' in r.text


def test_the_landing_page_asks_nothing_of_github(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/pr").status_code == 200
    assert client.get("/api/pr").json() == {"recent": [], "review": None}
    assert gh_calls(tmp_path) == 0


def test_opened_prs_are_listed_with_their_review_progress(client: TestClient) -> None:
    client.get(PR)
    shas = client.get(f"{WT}/diff").json()["shas"]
    client.post(f"{WT}/reviewed", params={"path": "a.txt", "blob_sha": shas["a.txt"]})
    [row] = client.get("/api/pr").json()["recent"]
    assert row["page"] == "/pr/acme/widgets/7"
    assert (row["number"], row["title"], row["repo"], row["status"]) == (7, "Shout the second line", "Acme/Widgets", "open")
    assert (row["added"], row["removed"], row["reviewed"], row["files"]) == (3, 1, 1, 2)
    assert row["opened_at"] > 0


def test_prs_waiting_for_my_review_come_from_the_huds_stored_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_gh: Path, author: Path
) -> None:
    from diffweb.hud import service

    config = write_config(tmp_path, monkeypatch, fake_gh, hud={"repos": ["acme/widgets"]})
    state = State(config.state_db_path())
    assert prs.landing(state, config)["review"] is None  # the HUD has never loaded

    def waiting(n: int, status: str = "open") -> dict:
        return {"id": f"PR_{n}", "number": n, "title": f"PR {n}", "repo": "acme/widgets", "status": status,
                "url": f"https://github.com/acme/widgets/pull/{n}", "ready_at": 1700000000.0}

    overview = {"sections": {"review": {"prs": [waiting(7), waiting(8, "draft"), waiting(9)]}}}
    scope, _ = service._overview_scope(config, __import__("datetime").date.today())
    state.save_cached("hud:overview", {"scope": scope, "value": overview}, time.time())
    state.mute_hud_pr("PR_9", time.time() + 3600)
    [row] = prs.landing(state, config)["review"]
    assert (row["page"], row["number"], row["ready_at"]) == ("/pr/acme/widgets/7", 7, 1700000000.0)
    assert row["added"] is None  # never opened here, so not counted


# --- opening a PR -----------------------------------------------------------


def test_the_pr_page_is_a_shell_that_names_the_pr(client: TestClient, tmp_path: Path) -> None:
    r = client.get("/pr/Acme/Widgets/7", params={"start": "abc~1"})
    assert r.status_code == 200
    assert 'data-wt="pr~acme~widgets~7"' in r.text
    assert 'data-pr="/api/pr/acme/widgets/7"' in r.text
    assert 'data-start="abc~1"' in r.text
    assert gh_calls(tmp_path) == 0  # the page opens the PR itself, after it has painted
    assert client.get("/pr/acme/..%2F/7").status_code == 404


def test_opening_a_pr_fetches_it_and_says_what_github_says(client: TestClient, tmp_path: Path, author: Path) -> None:
    data = client.get(PR).json()
    assert data["head"] == rev(author, "feature")
    assert data["merge_base"] == rev(author, "master")
    assert [c["subject"] for c in data["commits"]] == ["add c", "change a"]
    assert data["seen"] is None and data["error"] is None and data["worktree"] is None
    pr = data["pr"]
    assert (pr["repo"], pr["status"], pr["author"], pr["branch"], pr["base"]) == (
        "Acme/Widgets", "open", "ada", "feature", "master")
    assert pr["checks"] == {"state": "wait", "pass": 1, "fail": 0, "wait": 1}
    assert pr["requested"] == ["peter"]
    assert pr["reviews"] == [{"login": "grace", "state": "APPROVED"}]
    assert pr["body"] == "Why: it was too quiet."
    # Nothing was written to the author's clone: the commits are in diffweb's own repo.
    assert (tmp_path / "prs" / "acme" / "widgets.git" / "HEAD").exists()


@pytest.mark.parametrize(
    ("rollup", "state"),
    [
        ([], None),
        ([{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SKIPPED"}], "pass"),
        ([{"__typename": "CheckRun", "status": "IN_PROGRESS", "conclusion": ""}], "wait"),
        ([{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "FAILURE"},
          {"__typename": "CheckRun", "status": "QUEUED"}], "fail"),
        ([{"__typename": "StatusContext", "state": "SUCCESS"}], "pass"),
        ([{"__typename": "StatusContext", "state": "ERROR"}], "fail"),
    ],
)
def test_checks_roll_up_to_one_verdict(rollup: list[dict], state: str | None) -> None:
    assert prs._checks(rollup)["state"] == state


def test_the_stored_answer_is_used_until_asked_to_refresh(client: TestClient, tmp_path: Path) -> None:
    client.get(PR)
    client.get(PR)
    client.get(PR, params={"mode": "fresh"})  # stored a moment ago, so still fresh
    assert gh_calls(tmp_path) == 1
    client.get(PR, params={"mode": "force"})
    assert gh_calls(tmp_path) == 2


def test_a_stale_answer_is_refreshed_by_fresh(client: TestClient, tmp_path: Path, config: DiffwebConfig) -> None:
    client.get(PR)
    state = State(config.state_db_path())
    state.save_pr_view("pr~acme~widgets~7", state.pr_view("pr~acme~widgets~7")["payload"], time.time() - 600)
    assert client.get(PR).json()["stale"] is True
    assert gh_calls(tmp_path) == 1
    assert client.get(PR, params={"mode": "fresh"}).json()["stale"] is False
    assert gh_calls(tmp_path) == 2


def test_a_failed_refresh_keeps_the_stored_answer(client: TestClient, tmp_path: Path) -> None:
    client.get(PR)
    (tmp_path / "gh-fail").touch()
    data = client.get(PR, params={"mode": "force"}).json()
    assert data["pr"]["title"] == "Shout the second line"
    assert "error connecting" in data["error"]


def test_a_pr_that_cannot_be_read_says_why(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "gh-fail").touch()
    r = client.get(PR)
    assert r.status_code == 502
    assert "error connecting to api.github.com" in r.json()["error"]
    assert client.get(f"{WT}/diff").status_code == 404  # nothing was fetched


def test_a_missing_gh_says_how_to_get_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, author: Path) -> None:
    monkeypatch.setattr(prs.shutil, "which", lambda name: None)
    with pytest.raises(prs.PrError, match="gh is not installed"):
        prs.view(prs.parse("acme/widgets#7"))


# --- the diff routes read it ------------------------------------------------


def test_the_diff_is_the_whole_pr_by_default(client: TestClient, author: Path) -> None:
    client.get(PR)
    data = client.get(f"{WT}/diff").json()
    assert (data["start"], data["end"]) == (rev(author, "master"), rev(author, "feature"))
    assert sorted(f["path"] for f in data["files"]) == ["a.txt", "c.py"]
    assert "+TWO" in data["diff"] and "+def gamma():" in data["diff"]
    assert [m["path"] for m in data["map"]] == ["a.txt", "c.py"]


def test_one_commit_is_a_range_from_its_parent(client: TestClient, author: Path) -> None:
    client.get(PR)
    first = rev(author, "feature~1")
    data = client.get(f"{WT}/diff", params={"start": f"{first}~1", "end": first}).json()
    assert [f["path"] for f in data["files"]] == ["a.txt"]
    last = rev(author, "feature")
    data = client.get(f"{WT}/diff", params={"start": f"{last}~1"}).json()
    assert [f["path"] for f in data["files"]] == ["c.py"]


def test_text_and_skeleton_come_from_the_prs_commits(client: TestClient, author: Path) -> None:
    client.get(PR)
    head = rev(author, "feature")
    assert client.get(f"{WT}/text", params={"rev": head, "path": "a.txt"}).text == "one\nTWO\nthree\n"
    assert client.get(f"{WT}/text", params={"rev": rev(author, "master"), "path": "a.txt"}).text == "one\ntwo\nthree\n"
    skeleton = client.get(f"{WT}/skeleton").json()
    assert [n["name"] for f in skeleton["files"] for n in f["names"]] == ["gamma"]


def test_commit_stats_are_per_commit(client: TestClient, author: Path) -> None:
    client.get(PR)
    stats = client.get(f"{PR}/commit-stats").json()
    assert stats == {rev(author, "feature"): [2, 0], rev(author, "feature~1"): [1, 1]}


def test_commit_tests_leave_out_commits_without_tests(client: TestClient) -> None:
    client.get(PR)
    assert client.get(f"{PR}/commit-tests").json() == {}


def test_a_pr_has_no_working_tree(client: TestClient) -> None:
    client.get(PR)
    # The repo is bare, so its own files (config, HEAD) must not be readable as a "working tree".
    for rev_name in ("WORKTREE", "INDEX"):
        assert client.get(f"{WT}/text", params={"rev": rev_name, "path": "config"}).status_code == 400
        assert client.get(f"{WT}/blob", params={"rev": rev_name, "path": "a.png"}).status_code == 400
        assert client.get(f"{WT}/diff", params={"end": rev_name}).status_code == 400
    assert client.get("/events/pr~acme~widgets~7").status_code == 404


def test_the_worktree_page_sends_a_pr_to_its_own_page(client: TestClient) -> None:
    r = client.get("/w/pr~acme~widgets~7", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/pr/acme/widgets/7"


def test_review_ticks_are_kept_per_pr(client: TestClient) -> None:
    client.get(PR)
    shas = client.get(f"{WT}/diff").json()["shas"]
    client.post(f"{WT}/reviewed", params={"path": "c.py", "blob_sha": shas["c.py"]})
    assert client.get(f"{WT}/diff").json()["review"] == {"a.txt": "new", "c.py": "reviewed"}


# --- new since I looked -------------------------------------------------------


def push_another(tmp_path: Path, author: Path, name: str = "d.txt") -> str:
    commit(author, name, "delta\n", f"add {name}")
    git(author, "push", "--force", str(tmp_path / "hub.git"), "feature:refs/pull/7/head")
    publish(tmp_path)
    return rev(author, "feature")


def end_the_look(config: DiffwebConfig) -> None:
    """Make the last visit an hour ago, so the next one is a new look."""
    state = State(config.state_db_path())
    row = state.pr_view("pr~acme~widgets~7")
    state.set_pr_seen("pr~acme~widgets~7", row["seen_head"], row["prev_head"], time.time() - 3600)


def test_commits_pushed_since_the_last_look_are_new(
    client: TestClient, tmp_path: Path, author: Path, config: DiffwebConfig
) -> None:
    before = client.get(PR).json()["head"]
    assert client.get(PR).json()["seen"] is None  # the same look
    end_the_look(config)
    head = push_another(tmp_path, author)
    data = client.get(PR, params={"mode": "force"}).json()
    assert data["head"] == head
    assert data["seen"] == {"sha": before, "new": 1}
    assert [c["subject"] for c in data["commits"]][0] == "add d.txt"
    # Still new on a reload: the look is not over.
    assert client.get(PR).json()["seen"] == {"sha": before, "new": 1}
    # The next look starts from this head, so nothing is new.
    end_the_look(config)
    assert client.get(PR).json()["seen"] is None


def test_a_push_during_the_first_look_is_new_too(client: TestClient, tmp_path: Path, author: Path) -> None:
    before = client.get(PR).json()["head"]
    push_another(tmp_path, author)
    assert client.get(PR, params={"mode": "force"}).json()["seen"] == {"sha": before, "new": 1}


def test_a_rewritten_branch_has_no_line_to_draw(
    client: TestClient, tmp_path: Path, author: Path, config: DiffwebConfig
) -> None:
    before = client.get(PR).json()["head"]
    end_the_look(config)
    git(author, "commit", "--amend", "-m", "add c, reworded")
    push_another(tmp_path, author)
    assert client.get(PR, params={"mode": "force"}).json()["seen"] == {"sha": before, "new": None}


# --- where the commits come from ----------------------------------------------


def test_a_merged_pr_is_diffed_against_the_base_it_had(client: TestClient, tmp_path: Path, author: Path) -> None:
    hub = tmp_path / "hub.git"
    base = rev(hub, "refs/heads/master")
    git(author, "push", str(hub), "feature:master")  # merged: master now holds the PR
    publish(tmp_path, state="MERGED", baseRefOid=base)
    data = client.get(PR).json()
    assert data["pr"]["status"] == "merged"
    assert data["merge_base"] == base
    assert sorted(f["path"] for f in client.get(f"{WT}/diff").json()["files"]) == ["a.txt", "c.py"]


def test_a_local_checkout_is_borrowed_from_and_linked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_gh: Path, author: Path
) -> None:
    from diffweb import app as app_module

    git(author, "remote", "add", "origin", "git@github.com:Acme/Widgets.git")
    write_config(tmp_path, monkeypatch, fake_gh, roots=[str(author)])
    app_module.reset_for_tests()
    with TestClient(app_module.app) as client:
        data = client.get(PR).json()
        assert data["worktree"]["name"] == "author"
        alternates = tmp_path / "prs" / "acme" / "widgets.git" / "objects" / "info" / "alternates"
        assert alternates.read_text() == f"{author}/.git/objects\n"
        assert "+TWO" in client.get(f"{WT}/diff").json()["diff"]
        # Borrowing only reads: the checkout has no new refs.
        assert "diffweb" not in git(author, "for-each-ref")
    app_module.reset_for_tests()


def test_a_forks_branch_is_not_matched_to_a_local_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_gh: Path, author: Path
) -> None:
    git(author, "remote", "add", "origin", "git@github.com:acme/widgets.git")
    config = write_config(tmp_path, monkeypatch, fake_gh, roots=[str(author)])
    publish(tmp_path, isCrossRepository=True)
    data = prs.open_pr(State(config.state_db_path()), config, prs.parse("acme/widgets#7"))
    assert data["worktree"] is None
