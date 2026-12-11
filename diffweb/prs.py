"""A GitHub pull request, read like a worktree.

The PR page shows a PR with the same views the worktree page has. Those views
need the PR's commits in a git repo, so diffweb keeps one bare repo per GitHub
repo under `pr_cache` and fetches each PR's head and base into it:

    refs/diffweb/pr/<number>/head   the PR's head commit
    refs/diffweb/pr/<number>/base   what it is diffed against

Nothing is written to the user's own checkouts. A local checkout of the same
repo is only borrowed from: its object store is listed as an alternate, so a
PR on a big repo fetches its own commits and nothing else. With no local
checkout the fetch leaves file contents out (`--filter=blob:none`) and git
fetches the ones a diff needs when it needs them.

What GitHub says about the PR (title, checks, reviews) comes from `gh pr view`
and is stored in the state DB, so the page paints from the stored answer and
asks again behind it.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from . import gitio
from .config import DiffwebConfig
from .forge import REFRESH_AFTER_SECONDS
from .gitio import Worktree
from .hud import service as hud_service
from .hud.github import timestamp
from .state import State

Mode = Literal["cached", "fresh", "force"]

ID_PREFIX = "pr~"
# GitHub's own alphabet for owners and repos. No `~`, so an id splits cleanly.
_NAME = r"[A-Za-z0-9_.-]+"
_URL = re.compile(rf"^(?:https?://)?(?:www\.)?github\.com/({_NAME})/({_NAME})/pull/(\d+)(?:[/?#].*)?$")
_SHORT = re.compile(rf"^({_NAME})/({_NAME})#(\d+)$")

_GH_FIELDS = (
    "number,title,url,state,isDraft,createdAt,author,baseRefName,headRefName,headRefOid,baseRefOid,"
    "body,reviewDecision,statusCheckRollup,reviewRequests,latestReviews,additions,deletions,changedFiles,"
    "isCrossRepository"
)
GH_TIMEOUT_SECONDS = 20.0
# A first fetch of a big repo with no local checkout to borrow from is slow.
FETCH_TIMEOUT_SECONDS = 600.0
# Page loads closer together than this are one look at the PR. "New since I
# looked" counts from the head the look before this one ended on.
LOOK_GAP_SECONDS = 30 * 60
RECENT_LIMIT = 10


class PrError(RuntimeError):
    """The PR cannot be shown: a bad URL, gh failing, or the fetch failing."""


@dataclass(frozen=True)
class PrRef:
    owner: str
    repo: str
    number: int

    @property
    def id(self) -> str:
        """What the diff routes and the review state know the PR as."""
        return f"{ID_PREFIX}{self.owner}~{self.repo}~{self.number}"

    @property
    def slug(self) -> str:
        return f"{self.owner}/{self.repo}"

    @property
    def url(self) -> str:
        return f"https://github.com/{self.slug}/pull/{self.number}"

    @property
    def page(self) -> str:
        return f"/pr/{self.slug}/{self.number}"

    @property
    def head_ref(self) -> str:
        return f"refs/diffweb/pr/{self.number}/head"

    @property
    def base_ref(self) -> str:
        return f"refs/diffweb/pr/{self.number}/base"


def make_ref(owner: str, repo: str, number: int | str) -> PrRef:
    """A PrRef from parts someone typed. The names end up in a path on disk."""
    for name in (owner, repo):
        if not re.fullmatch(_NAME, name) or name.startswith("."):
            raise PrError(f"{name!r} is not a GitHub owner or repo name")
    if int(number) < 1:
        raise PrError(f"{number} is not a pull request number")
    # GitHub ignores case in both names, so one PR gets one id and one repo.
    return PrRef(owner.lower(), repo.lower(), int(number))


def parse(text: str) -> PrRef:
    """A PR from its GitHub URL (any tab of it), or from `owner/repo#123`."""
    text = text.strip()
    found = _URL.match(text) or _SHORT.match(text)
    if not found:
        raise PrError("That is not a pull request URL. It should look like https://github.com/owner/repo/pull/123")
    return make_ref(*found.groups())


def from_id(pr_id: str) -> PrRef | None:
    parts = pr_id[len(ID_PREFIX) :].split("~") if pr_id.startswith(ID_PREFIX) else []
    if len(parts) != 3 or not parts[2].isdigit():
        return None
    try:
        return make_ref(parts[0], parts[1], parts[2])
    except PrError:
        return None


# --- what GitHub says about the PR ------------------------------------------


def _checks(rollup: list[dict[str, Any]]) -> dict[str, Any]:
    """Every check and status on the head commit, as one verdict and three counts."""
    counts = {"pass": 0, "fail": 0, "wait": 0}
    for item in rollup:
        if item.get("__typename") == "StatusContext":
            state = item.get("state")
            kind = "pass" if state == "SUCCESS" else "wait" if state in ("PENDING", "EXPECTED") else "fail"
        elif item.get("status") != "COMPLETED":
            kind = "wait"
        else:
            kind = "pass" if item.get("conclusion") in ("SUCCESS", "NEUTRAL", "SKIPPED") else "fail"
        counts[kind] += 1
    state = "fail" if counts["fail"] else "wait" if counts["wait"] else "pass" if counts["pass"] else None
    return {"state": state, **counts}


def _meta(raw: dict[str, Any]) -> dict[str, Any]:
    """gh's answer, cut down to what the page shows. Plain JSON: it is stored."""
    state = raw["state"]
    slug = _URL.match(raw["url"])
    return {
        "number": raw["number"],
        "title": raw["title"],
        "url": raw["url"],
        # GitHub's own spelling of the names; ours is lowercased.
        "repo": f"{slug.group(1)}/{slug.group(2)}" if slug else "",
        # The same status names the catalog chip uses, so the CSS is shared.
        "status": "draft" if raw.get("isDraft") and state == "OPEN" else state.lower(),
        "author": (raw.get("author") or {}).get("login"),
        "created_at": timestamp(raw.get("createdAt")),
        "branch": raw.get("headRefName") or "",
        "fork": bool(raw.get("isCrossRepository")),
        "base": raw.get("baseRefName") or "",
        "head_oid": raw["headRefOid"],
        "base_oid": raw.get("baseRefOid") or "",
        "body": raw.get("body") or "",
        "added": raw.get("additions") or 0,
        "removed": raw.get("deletions") or 0,
        "files": raw.get("changedFiles") or 0,
        "checks": _checks(raw.get("statusCheckRollup") or []),
        "decision": raw.get("reviewDecision") or None,
        "requested": [
            name for r in raw.get("reviewRequests") or [] if (name := r.get("login") or r.get("slug") or r.get("name"))
        ],
        "reviews": [
            {"login": (r.get("author") or {}).get("login"), "state": r.get("state")}
            for r in raw.get("latestReviews") or []
            if (r.get("author") or {}).get("login")
        ],
    }


def view(ref: PrRef, gh_path: str | None = None, timeout: float = GH_TIMEOUT_SECONDS) -> dict[str, Any]:
    """Ask gh about the PR."""
    gh = gh_path or shutil.which("gh")
    if not gh:
        raise PrError("gh is not installed. The PR page reads pull requests with it: install it, then `gh auth login`.")
    try:
        proc = subprocess.run(
            [gh, "pr", "view", ref.url, "--json", _GH_FIELDS], capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        raise PrError(f"gh timed out after {timeout:g}s") from None
    except OSError as exc:
        raise PrError(f"gh could not run: {exc}") from None
    if proc.returncode != 0:
        raise PrError(f"gh pr view failed: {proc.stderr.strip() or 'no output'}")
    try:
        return _meta(json.loads(proc.stdout))
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise PrError(f"gh pr view gave an answer diffweb cannot read: {exc}") from None


# --- the PR's commits -------------------------------------------------------


def remote_url(ref: PrRef) -> str:
    return f"https://github.com/{ref.slug}.git"


def repo_path(config: DiffwebConfig, ref: PrRef) -> Path:
    return config.pr_cache_path() / ref.owner / f"{ref.repo}.git"


def _git(repo: Path, *args: str, timeout: float = 30.0) -> str:
    try:
        return gitio.run_git(repo, *args, env={"GIT_TERMINAL_PROMPT": "0"}, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise gitio.GitError(f"git {args[0]} timed out after {timeout:g}s") from None


def _rev(repo: Path, ref: str) -> str | None:
    out = gitio._try_git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    return out.strip() if out else None


def _local_object_stores(config: DiffwebConfig, ref: PrRef) -> list[str]:
    """The object stores of the local checkouts of this repo, to borrow from.

    A shallow checkout is left out: its history stops short, and a repo that
    borrows from it would take the history for complete.
    """
    stores: list[str] = []
    for wt in gitio.discover(config):
        if (hud_service.repo_of(gitio.remote_url(wt.path)) or "").lower() != ref.slug:
            continue
        if (gitio._try_git(wt.path, "rev-parse", "--is-shallow-repository") or "").strip() != "false":
            continue
        common = (gitio._try_git(wt.path, "rev-parse", "--path-format=absolute", "--git-common-dir") or "").strip()
        store = str(Path(common) / "objects") if common else ""
        if store and Path(store).is_dir() and store not in stores:
            stores.append(store)
    return stores


def _ensure_repo(config: DiffwebConfig, ref: PrRef) -> tuple[Path, bool]:
    """The bare repo for the PR's GitHub repo, and whether it can borrow from a local checkout."""
    repo = repo_path(config, ref)
    if not (repo / "HEAD").exists():
        repo.mkdir(parents=True, exist_ok=True)
        _git(repo, "init", "--bare", "--quiet")
        _git(repo, "config", "remote.origin.url", remote_url(ref))
        # A promisor remote: git may fetch a file it finds missing, whichever
        # way the commits got here.
        _git(repo, "config", "remote.origin.promisor", "true")
        _git(repo, "config", "remote.origin.partialclonefilter", "blob:none")
        gh = config.tools.gh_path or shutil.which("gh")
        if gh:
            # gh is logged in or `gh pr view` would have failed; let git use
            # its token, so a private repo needs no other setup.
            _git(repo, "config", "credential.helper", f"!{shlex.quote(gh)} auth git-credential")
    stores = _local_object_stores(config, ref)
    alternates = repo / "objects" / "info" / "alternates"
    alternates.parent.mkdir(parents=True, exist_ok=True)
    wanted = "".join(f"{s}\n" for s in stores)
    if (alternates.read_text() if alternates.exists() else "") != wanted:
        alternates.write_text(wanted)
    return repo, bool(stores)


def fetch(config: DiffwebConfig, ref: PrRef, meta: dict[str, Any], force: bool = False) -> None:
    """Bring the PR's head and base into its repo, unless they are there already."""
    repo, borrows = _ensure_repo(config, ref)
    closed = meta["status"] in ("closed", "merged")
    base_now = _rev(repo, ref.base_ref)
    up_to_date = (
        _rev(repo, ref.head_ref) == meta["head_oid"]
        and base_now is not None
        # Once a PR is merged its base branch holds the PR, so the branch is
        # no base to diff against: the commit GitHub recorded is.
        and (not closed or base_now == meta["base_oid"])
    )
    if up_to_date and not force:
        return
    by_branch = f"+refs/heads/{meta['base']}:{ref.base_ref}"
    by_commit = f"+{meta['base_oid']}:{ref.base_ref}"
    # The other one is the fallback: a merged PR's base branch may be gone,
    # and a server may refuse a fetch by commit.
    bases = [by_commit, by_branch] if closed else [by_branch, by_commit]
    how = ["--no-filter"] if borrows else ["--filter=blob:none"]
    error = ""
    for base in bases:
        try:
            _git(
                repo, "fetch", "--quiet", "--no-tags", *how, "origin",
                f"+refs/pull/{ref.number}/head:{ref.head_ref}", base,
                timeout=FETCH_TIMEOUT_SECONDS,
            )
            return
        except gitio.GitError as exc:
            error = error or str(exc)
    raise PrError(f"fetching the pull request failed: {error}")


def source(ref: PrRef, config: DiffwebConfig) -> Worktree | None:
    """The PR as the diff routes read it, or None when it has not been fetched."""
    repo = repo_path(config, ref)
    if not (repo / "HEAD").exists():
        return None
    refs = (gitio._try_git(repo, "for-each-ref", "--format=%(refname)", f"refs/diffweb/pr/{ref.number}/") or "").split()
    if ref.head_ref not in refs or ref.base_ref not in refs:
        return None
    return Worktree(
        path=str(repo), name=f"{ref.slug}#{ref.number}", branch=f"#{ref.number}",
        key=ref.id, head=ref.head_ref, base=ref.base_ref, live=False,
    )


# --- opening a PR -----------------------------------------------------------

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _looked(state: State, ref: PrRef, head: str, now: float) -> str | None:
    """Record that the page showed `head`. Returns the head the look before this one ended on."""
    row = state.pr_view(ref.id) or {}
    seen, prev = row.get("seen_head"), row.get("prev_head")
    if seen is None:
        prev = None
    elif now - row["opened_at"] > LOOK_GAP_SECONDS:
        prev = seen  # a new look starts: the last one ended on `seen`
    elif head != seen and prev is None:
        prev = seen  # pushed to during the very first look
    state.set_pr_seen(ref.id, head, prev, now)
    return prev


def open_pr(state: State, config: DiffwebConfig, ref: PrRef, mode: Mode = "cached") -> dict[str, Any]:
    """Everything the PR page needs before it asks for a diff.

    `mode` is how fresh GitHub's answer must be, as on the HUD: `cached` takes
    what is stored, however old, and only a PR never opened before waits on
    GitHub; `fresh` asks again when the stored answer is old; `force` asks now.
    A refresh that fails keeps the stored answer and reports the error.
    """
    def wanted(record: dict | None) -> bool:
        if record is None or mode == "force" or source(ref, config) is None:
            return True
        return mode == "fresh" and time.time() - record["checked_at"] > REFRESH_AFTER_SECONDS

    record = state.pr_view(ref.id)
    error = None
    if wanted(record):
        asked_at = time.time()
        with _lock_for(ref.id):
            # Another request may have refreshed it while this one waited.
            record = state.pr_view(ref.id)
            if wanted(record) and not (record and record["checked_at"] >= asked_at):
                try:
                    meta = view(ref, config.tools.gh_path)
                    fetch(config, ref, meta, force=mode == "force")
                except (PrError, gitio.GitError) as exc:
                    error = str(exc)
                else:
                    state.save_pr_view(ref.id, meta, time.time())
                    record = state.pr_view(ref.id)
    wt = source(ref, config)
    if record is None or wt is None:
        raise PrError(error or "the pull request has not been fetched")

    meta = record["payload"]
    head = gitio.resolve_ref(wt.path, wt.head)
    merge_base = gitio.merge_base(wt.path, wt.base, wt.head)
    commits = gitio.commits(wt.path, merge_base, wt.head)
    prev = _looked(state, ref, head, time.time())
    seen = None
    if prev and prev != head:
        shas = [c["sha"] for c in commits]  # newest first
        # Not among the commits: the branch was rewritten since, so there is
        # no line to draw between what was seen and what is new.
        seen = {"sha": prev, "new": shas.index(prev) if prev in shas else None}
    # A fork's branch can share its name with one of ours, so only a PR from
    # the repo itself is matched to a local worktree.
    local = None if meta.get("fork") else hud_service._local_worktrees(config).get((ref.slug, meta["branch"]))
    return {
        "id": ref.id,
        "pr": meta,
        "checked_at": record["checked_at"],
        "stale": time.time() - record["checked_at"] > REFRESH_AFTER_SECONDS,
        "error": error,
        "head": head,
        "merge_base": merge_base,
        "commits": commits,
        "seen": seen,
        "worktree": local,
    }


def commit_stats(config: DiffwebConfig, ref: PrRef) -> dict[str, tuple[int, int]]:
    """Lines added and removed by each of the PR's commits.

    Apart from open_pr because it can be slow: in a repo fetched without file
    contents, git fetches each commit's files to count their lines.
    """
    wt = source(ref, config)
    if wt is None:
        raise PrError("the pull request has not been fetched")
    return gitio.commit_stats(wt.path, gitio.merge_base(wt.path, wt.base, wt.head), wt.head)


def commit_test_stats(config: DiffwebConfig, ref: PrRef) -> dict[str, tuple[int, int]]:
    """Test lines added and removed by each of the PR's commits: test files and
    Rust tests inside other files, as *hide tests* reads them. The page asks for
    these last, after `commit_stats`, because the Rust half reads every `.rs`
    file each commit changes."""
    wt = source(ref, config)
    if wt is None:
        raise PrError("the pull request has not been fetched")
    base = gitio.merge_base(wt.path, wt.base, wt.head)
    return gitio.commit_test_stats(wt.path, base, wt.head, config.tests.paths)


# --- the landing page -------------------------------------------------------


def _reviewed_count(state: State, config: DiffwebConfig, ref: PrRef) -> tuple[int, int] | None:
    """(files reviewed, files) for the whole PR, or None when it cannot be read."""
    wt = source(ref, config)
    if wt is None:
        return None
    try:
        start = gitio.merge_base(wt.path, wt.base, wt.head)
        shas = gitio.blob_shas(wt.path, start, gitio.resolve_ref(wt.path, wt.head))
    except (gitio.GitError, ValueError):
        return None
    states = state.review_status(ref.id, shas).values()
    return sum(1 for s in states if s == "reviewed"), len(shas)


def _row(state: State, config: DiffwebConfig, ref: PrRef, meta: dict[str, Any]) -> dict[str, Any]:
    counts = _reviewed_count(state, config, ref)
    return {
        "page": ref.page,
        "number": meta["number"],
        "title": meta["title"],
        "repo": meta["repo"] or ref.slug,
        "status": meta["status"],
        "added": meta["added"],
        "removed": meta["removed"],
        "reviewed": counts[0] if counts else None,
        "files": counts[1] if counts else None,
    }


def landing(state: State, config: DiffwebConfig) -> dict[str, Any]:
    """The lists under the URL box: PRs opened here, and PRs that wait for my review.

    Nothing here asks GitHub. The review list is the HUD's stored one, so it is
    absent when the HUD is off or has never loaded.
    """
    opened = state.pr_views(RECENT_LIMIT)
    known = {row["pr"]: row for row in opened}
    recent = []
    for row in opened:
        ref = from_id(row["pr"])
        if ref:
            recent.append({**_row(state, config, ref, row["payload"]), "opened_at": row["opened_at"]})

    review = None
    stored = hud_service.stored_overview(state, config) if config.hud_enabled() else None
    if stored:
        muted = state.hud_mutes()
        review = []
        for pr in stored["sections"]["review"]["prs"]:
            if pr["status"] != "open" or pr["id"] in muted:
                continue
            try:
                ref = parse(pr["url"])
            except PrError:
                continue
            row = {
                "page": ref.page, "number": pr["number"], "title": pr["title"], "repo": pr["repo"],
                "status": pr["status"], "added": None, "removed": None, "reviewed": None, "files": None,
            }
            if ref.id in known:  # opened here before: its counts are known
                row = _row(state, config, ref, known[ref.id]["payload"])
            review.append({**row, "ready_at": pr.get("ready_at")})
    return {"recent": recent, "review": review}
