"""`diffweb code_flamegraph`: the diff page's flame map, at its full depth, as an SVG or PNG.

The data is what the diff page gets: each changed file's lines, kind and
project, for the same range the page would show. Drawing it is left to the
page's own code. `code_flamegraph.ts` runs `web/flame.ts` and `static/app.css` in a
headless browser, with larger text, so the picture cannot drift from the page.
Needs bun and the dev-only playwright, as `poe diffweb-shot` does.

With `-o FILE` it writes the picture. Without, it serves it: a small page on
127.0.0.1 that shows the SVG (so its tooltips hover) and links to the file.
"""

from __future__ import annotations

import argparse
import html
import http.server
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import gitio
from .config import load_config
from .gitio import INDEX, WORKTREE

HERE = Path(__file__).parent
SCRIPT = HERE / "code_flamegraph.ts"


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="diffweb code_flamegraph",
        description="Draw a worktree's (or a range's) flame map, at full depth, as an SVG or PNG.",
        epilog="With no --start or --end it is what the diff page shows by default: the merge base "
        "with the base branch, to the working tree.",
    )
    p.add_argument("path", nargs="?", help="a worktree, or any folder in one (default: here; with --branch, the repo to look in)")
    p.add_argument("--branch", help="a branch's committed work, merge base to tip, read from git: no worktree needed. "
                   "Without a path, diffweb's repos are searched for it")
    p.add_argument("--base", help="the branch to measure from (default: the one diffweb would pick)")
    p.add_argument("--start", help="where the range starts (default: the merge base with --base)")
    p.add_argument("--end", help=f"where it ends: a commit, {INDEX} or {WORKTREE} (default {WORKTREE})")
    p.add_argument("--no-tests", action="store_true", help="leave test files out, like the page's hide tests")
    p.add_argument("--out", "-o", help="write the picture here (.svg, or .png for a screenshot) instead of serving it")
    p.add_argument("--port", type=int, default=8780, help="where to serve it, without -o (default 8780; a free one if taken)")
    p.add_argument("--width", type=int, default=1600, help="the drawing's width in CSS pixels (default 1600)")
    p.add_argument("--scale", type=float, default=2, help="device pixels per CSS pixel (default 2)")
    return p.parse_args(argv)


def map_rows(
    path: str, base: str | None, start: str | None, end: str | None, tests: bool, branch: str | None = None
) -> dict[str, object]:
    """The range and its map rows, as the diff page's first request computes them.
    With `branch`, the range ends at its tip, whatever `path` has checked out."""
    from .app import _map_rows, _range

    top = gitio.run_git(path, "rev-parse", "--show-toplevel").strip()
    if branch:
        wt = gitio.Worktree(path=top, name=repo_name(top), branch=branch, head=branch)
        end = branch
    else:
        wt = gitio.Worktree(path=top, name=Path(top).name, branch=gitio._branch_of(top))
    base = base or gitio.auto_base(top, wt.head)
    s, e = _range(wt, base, start, end)
    patterns = load_config().tests.paths
    spec = gitio.test_pathspecs(patterns if not tests else [], exclude=True)
    rows = gitio.numstat(top, s, e, spec)
    test_rows = gitio.numstat(top, s, e, gitio.test_pathspecs(patterns, exclude=False)) if patterns else []
    test_set = {gitio.rename_target(str(r["path"])) for r in test_rows}
    # The commit the range ends at (HEAD when it ends at the working tree or
    # index, which then may hold more), and its message's subject.
    tip = "HEAD" if e in (WORKTREE, INDEX) else e
    sha, subject = gitio.run_git(top, "log", "-1", "--format=%h%x00%s", tip).strip().split("\0", 1)
    dirty = {WORKTREE: " + uncommitted changes", INDEX: " + staged changes"}.get(e, "")
    return {
        "name": f"{wt.name} ({wt.branch})",
        "range": f"{start or f'merge base with {base}'} ({s[:10]}) .. {end or WORKTREE}"
        + ("" if e in (WORKTREE, INDEX) or end == e else f" ({e[:10]})"),
        "commit": f"{sha}{dirty} \u00b7 {subject}",
        "top": top,
        "root": wt.name,
        "map": _map_rows(wt, e, rows, test_set),
    }


def repo_name(path: str) -> str:
    """The repo's own name - its main checkout's folder - whichever worktree of it `path` is."""
    common = Path(gitio.run_git(path, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    return common.parent.name if common.name == ".git" else common.name.removesuffix(".git")


def has_branch(path: str, branch: str) -> bool:
    return any(
        gitio._try_git(path, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        for ref in (f"refs/heads/{branch}", f"refs/remotes/origin/{branch}")
    )


def find_branch(branch: str) -> str:
    """A checkout of the one repo, among diffweb's, that has `branch`."""
    repos: dict[str, str] = {}  # git common dir -> one checkout of it
    for wt in gitio.discover(load_config()):
        if not wt.live:
            continue
        common = gitio._try_git(wt.path, "rev-parse", "--path-format=absolute", "--git-common-dir")
        if common and common.strip() not in repos:
            repos[common.strip()] = wt.path
    hits = [p for p in repos.values() if has_branch(p, branch)]
    if not hits:
        raise ValueError(f"no repo in diffweb's roots has a branch {branch}")
    if len(hits) > 1:
        raise ValueError(f"{branch} is in {len(hits)} repos; name one: " + ", ".join(sorted(hits)))
    return hits[0]


def draw(data: dict[str, object], out: Path, width: int, scale: float) -> bool:
    with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
        json.dump(data, f)
        f.flush()
        cmd = ["bun", str(SCRIPT), f.name, str(out), str(width), str(scale)]
        return subprocess.run(cmd, cwd=HERE).returncode == 0


def page(data: dict[str, object], svg_name: str, svg: str) -> bytes:
    title = html.escape(str(data["name"]))
    return f"""<!doctype html><meta charset="utf-8"><title>{title} · code_flamegraph</title>
<style>
  body {{ margin: 0; padding: 24px; background: #f3f5f8; color: #1b1f24; font: 15px/1.5 system-ui, sans-serif; }}
  nav {{ display: flex; gap: 18px; align-items: baseline; margin-bottom: 14px; font: 14px ui-monospace, monospace; }}
  a {{ color: #2f6feb; }}
  .plate {{ background: #fff; border: 1px solid #d9dee5; border-radius: 10px; overflow-x: auto; }}
  .plate svg {{ display: block; width: 100%; height: auto; min-width: 900px; }}
  .hint {{ color: #5b6573; font-size: 13px; margin-top: 10px; }}
</style>
<nav><a href="/{html.escape(svg_name)}">{html.escape(svg_name)}</a><a href="/redraw">redraw</a></nav>
<div class="plate">{svg}</div>
<p class="hint">Hover a bar for its path, diffstat and split. The link is the SVG itself, to save or paste into a PR comment.</p>
""".encode()


def serve(args: argparse.Namespace, path: str) -> int:
    folder = Path(tempfile.mkdtemp(prefix="code_flamegraph-"))
    state: dict[str, object] = {}

    def redraw() -> bool:
        data = map_rows(path, args.base, args.start, args.end, not args.no_tests, args.branch)
        slug = str(args.branch).replace("/", "-") if args.branch else Path(str(data["top"])).name
        name = f"{slug}-code_flamegraph.svg"
        if not draw(data, folder / name, args.width, args.scale):
            return False
        state.update(data=data, name=name)
        return True

    if not redraw():
        return 1

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server's name
            name = str(state["name"])
            if self.path == "/redraw":
                try:
                    ok = redraw()
                except (gitio.GitError, ValueError) as err:
                    self.send_error(500, str(err))
                    return
                self.send_response(303 if ok else 500)
                self.send_header("Location", "/")
                self.end_headers()
                return
            if self.path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if self.path == f"/{state['name']}":
                body, kind = (folder / name).read_bytes(), "image/svg+xml"
            elif self.path == "/":
                body = page(state["data"], name, (folder / name).read_text())  # type: ignore[arg-type]
                kind = "text/html; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: object) -> None:
            pass

    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)  # taken: any free port
    host, port = server.server_address[:2]
    print(f"code_flamegraph of {state['data']['name']} on http://{host}:{port}/  (Ctrl-C to stop)", flush=True)  # type: ignore[index]
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        shutil.rmtree(folder, ignore_errors=True)
    return 0


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    if not shutil.which("bun"):
        print("diffweb code_flamegraph: needs bun on PATH, to draw with the page's own code", file=sys.stderr)
        return 2
    try:
        if args.branch and args.end:
            raise ValueError("--branch already sets where the range ends: drop --end")
        path = args.path or ("." if not args.branch else find_branch(args.branch))
        if not Path(path).is_dir():
            raise ValueError(f"no such folder: {path}")
        if args.branch and not has_branch(path, args.branch):
            gitio.resolve_ref(path, args.branch)  # not a branch name: any rev git can read is fine
        if not args.out:
            return serve(args, path)
        data = map_rows(path, args.base, args.start, args.end, not args.no_tests, args.branch)
    except (gitio.GitError, ValueError) as err:
        print(f"diffweb code_flamegraph: {err}", file=sys.stderr)
        return 2
    out = Path(args.out).resolve()
    if not draw(data, out, args.width, args.scale):
        return 1
    print(out)
    return 0
