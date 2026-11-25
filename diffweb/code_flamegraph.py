"""`diffweb code_flamegraph`: the diff page's flame map, at its full depth, as an SVG or PNG.

The data is what the diff page gets: each changed file's lines, kind and
project, for the same range the page would show. Drawing it is left to the
page's own code. `code_flamegraph.ts` runs `web/flame.ts` and `static/app.css` in a
headless browser, with larger text, so the picture cannot drift from the page.
Needs bun and the dev-only playwright, as `poe diffweb-shot` does.
"""

from __future__ import annotations

import argparse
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
    p.add_argument("path", nargs="?", default=".", help="a worktree, or any folder in one (default: here)")
    p.add_argument("--base", help="the branch to measure from (default: the one diffweb would pick)")
    p.add_argument("--start", help="where the range starts (default: the merge base with --base)")
    p.add_argument("--end", help=f"where it ends: a commit, {INDEX} or {WORKTREE} (default {WORKTREE})")
    p.add_argument("--no-tests", action="store_true", help="leave test files out, like the page's hide tests")
    p.add_argument("--out", "-o", help="the file to write: .svg (hover a bar for its tooltip) or .png (default: ./<worktree>-code_flamegraph.svg)")
    p.add_argument("--width", type=int, default=1600, help="the drawing's width in CSS pixels (default 1600)")
    p.add_argument("--scale", type=float, default=2, help="device pixels per CSS pixel (default 2)")
    return p.parse_args(argv)


def map_rows(path: str, base: str | None, start: str | None, end: str | None, tests: bool) -> dict[str, object]:
    """The range and its map rows, as the diff page's first request computes them."""
    from .app import _map_rows, _range

    top = gitio.run_git(path, "rev-parse", "--show-toplevel").strip()
    wt = gitio.Worktree(path=top, name=Path(top).name, branch=gitio._branch_of(top))
    base = base or gitio.auto_base(top)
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


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    if not shutil.which("bun"):
        print("diffweb code_flamegraph: needs bun on PATH, to draw with the page's own code", file=sys.stderr)
        return 2
    if not Path(args.path).is_dir():
        print(f"diffweb code_flamegraph: no such folder: {args.path}", file=sys.stderr)
        return 2
    try:
        data = map_rows(args.path, args.base, args.start, args.end, not args.no_tests)
    except (gitio.GitError, ValueError) as err:
        print(f"diffweb code_flamegraph: {err}", file=sys.stderr)
        return 2
    out = Path(args.out or f"{Path(str(data['top'])).name}-code_flamegraph.svg").resolve()
    with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
        json.dump(data, f)
        f.flush()
        cmd = ["bun", str(SCRIPT), f.name, str(out), str(args.width), str(args.scale)]
        code = subprocess.run(cmd, cwd=HERE).returncode
    if code == 0:
        print(out)
    return code
