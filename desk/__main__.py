"""Entry point: `python -m desk serve`, `python -m desk post FILE` and `python -m desk history`.

Where the configuration is loaded and the layers are wired together.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

from . import cli
from .config import ENV_VAR, DeskConfig, load_config

if TYPE_CHECKING:
    from fastapi import FastAPI

URL_ENV_VAR = "DESK_URL"
# herdr sets these in each of its panes: that the pane is herdr's, where herdr's own program is,
# and the pane's id.
HERDR_ENV_VAR = "HERDR_ENV"
HERDR_PATH_ENV_VAR = "HERDR_BIN_PATH"
HERDR_PANE_ENV_VAR = "HERDR_PANE_ID"
# Claude Code sets this in what a session runs: the session's own id, which is also herdr's id for it.
CLAUDE_SESSION_ENV_VAR = "CLAUDE_CODE_SESSION_ID"
BUNDLE = Path(__file__).parent / "static" / "dist" / "desk.js"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="desk", description="Paperwork on a desk: PRs to review, agents' status updates and your own notes.")
    parser.add_argument("--config", metavar="PATH", help=f"the YAML config (default ${ENV_VAR}, else ~/.config/desk.yaml)")
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="run the desk")
    serve.add_argument("--port", type=int, help="the port to serve on (default: the config's, else 8787)")
    serve.add_argument("--reload", action="store_true", help="restart when the Python code changes (development)")

    post = commands.add_parser("post", help="post a status update, replacing the one with the same agent and task")
    post.add_argument("file", type=Path, help="the status document (markdown with frontmatter)")
    post.add_argument("--url", help=f"the desk to post to (default ${URL_ENV_VAR}, else the config's address)")

    history = commands.add_parser("history", help="print what you've done on the desk: counts, by day, and the latest")
    history.add_argument("--latest", type=int, default=30, metavar="N", help="how many of the latest to list (default 30)")
    history.add_argument("--url", help=f"the desk to ask (default ${URL_ENV_VAR}, else the config's address)")
    autonomerge = commands.add_parser(
        "autonomerge",
        help="say which pull requests you're getting merged without Peter, so the reviews module says so on their rows",
    )
    autonomerge.add_argument("action", choices=["start", "stop", "list"], help="start or stop autonomerging the pull requests, or list them all")
    autonomerge.add_argument("prs", nargs="*", metavar="owner/repo#123", help="the pull requests to start or stop")
    autonomerge.add_argument("--url", help=f"the desk to tell (default ${URL_ENV_VAR}, else the config's address)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    config = load_config(args.config, port=getattr(args, "port", None))
    herdr_path = _herdr_path()
    if args.command == "post":
        in_herdr = os.environ.get(HERDR_ENV_VAR) == "1"
        find_tab_name: cli.FindTabName = (lambda: cli.herdr_tab_name(herdr_path)) if in_herdr else (lambda: None)
        pane_id = os.environ.get(HERDR_PANE_ENV_VAR) if in_herdr else None
        claude_session_id = os.environ.get(CLAUDE_SESSION_ENV_VAR)
        find_agent_session_id: cli.FindAgentSessionId = (
            (lambda: cli.posting_agent_session_id(claude_session_id, herdr_path, pane_id)) if pane_id else (lambda: None)
        )
        url = args.url or os.environ.get(URL_ENV_VAR) or config.url()
        sys.exit(_post(args.file, url, find_tab_name, pane_id, find_agent_session_id))
    if args.command == "autonomerge":
        sys.exit(_autonomerge(args.url or os.environ.get(URL_ENV_VAR) or config.url(), args.action, args.prs))
    if args.command == "history":
        sys.exit(_history(args.url or os.environ.get(URL_ENV_VAR) or config.url(), args.latest))
    _serve(config, herdr_path, reload=args.reload)


def _post(
    file: Path,
    url: str,
    find_tab_name: cli.FindTabName,
    pane_id: str | None,
    find_agent_session_id: cli.FindAgentSessionId,
) -> int:
    try:
        print(cli.post(file, url, cli.http_put, find_tab_name, pane_id, find_agent_session_id))
    except cli.PostError as exc:
        print(f"desk post: {exc}", file=sys.stderr)
        return 1
    return 0


def _autonomerge(url: str, action: str, prs: list[str]) -> int:
    try:
        print(cli.autonomerge(url, action, prs, cli.http_post, cli.http_get))
    except cli.PostError as exc:
        print(f"desk autonomerge: {exc}", file=sys.stderr)
        return 1
    return 0


def _history(url: str, latest_count: int) -> int:
    try:
        print(cli.history(url, latest_count, cli.http_get))
    except cli.PostError as exc:
        print(f"desk history: {exc}", file=sys.stderr)
        return 1
    return 0


def _herdr_path() -> str:
    """herdr's program: the one whose pane this process is in, else whichever `herdr` is on the PATH."""
    return os.environ.get(HERDR_PATH_ENV_VAR, "herdr")


def _serve(config: DeskConfig, herdr_path: str, reload: bool) -> None:
    import uvicorn

    if not BUNDLE.exists():
        print("desk: page script not built; run `poe desk-build` (or `poe desk`)", file=sys.stderr)
    print(f"desk on {config.url()}", flush=True)
    if reload:
        # The reloader starts a new process for each restart and needs something
        # it can import there, so it gets the factory's name, not an app.
        uvicorn.run(
            "desk.__main__:app_from_argv",
            factory=True,
            reload=True,
            reload_dirs=[str(Path(__file__).parent)],
            host=config.server.host,
            port=config.server.port,
        )
    else:
        uvicorn.run(_build_app(config, herdr_path), host=config.server.host, port=config.server.port)


def app_from_argv() -> FastAPI:
    """The app for the command line this process was started with.

    The reloader's worker is a new process with the same `sys.argv` and environment,
    so it loads the config and finds herdr the way `main` did.
    """
    args = parse_args(sys.argv[1:])
    return _build_app(load_config(args.config, port=args.port), _herdr_path())


def _build_app(config: DeskConfig, herdr_path: str) -> FastAPI:
    from diffweb.config import load_config as load_diffweb_config

    from .app import create_app
    from .delivery import HerdrDelivery
    from .papers import Rules, UrgencyRule
    from .prsource import DiffwebPrSource, http_json
    from .service import Desk
    from .store import Store

    diffweb = load_diffweb_config()
    diffweb_url = config.diffweb_url or f"http://{diffweb.server.host}:{diffweb.server.port}"
    hour = 3600.0

    def rule(hours_important: float, hours_urgent: float) -> UrgencyRule:
        return UrgencyRule(important_after_seconds=hours_important * hour, urgent_after_seconds=hours_urgent * hour)

    urgency = config.urgency
    desk = Desk(
        store=Store(config.resolved_db_path()),
        pr_source=DiffwebPrSource(diffweb_url, http_json(config.pull_requests.timeout_seconds)),
        delivery=HerdrDelivery(
            herdr_path=herdr_path,
            deliverable_agent_statuses=frozenset(config.choice_delivery.deliverable_agent_statuses),
            timeout_seconds=config.choice_delivery.herdr_timeout_seconds,
        ),
        rules=Rules(
            pr_review=rule(urgency.pr_review.important_after_hours, urgency.pr_review.urgent_after_hours),
            status_needs_input=rule(
                urgency.status_needs_input.important_after_hours, urgency.status_needs_input.urgent_after_hours
            ),
            stale_after_seconds=config.stale_after_seconds,
            diffweb_url=diffweb_url,
        ),
        clock=time.time,
    )
    return create_app(
        desk,
        pr_refresh_seconds=config.pull_requests.refresh_seconds,
        allowed_hosts=[config.server.host, "127.0.0.1", "localhost"],
    )


if __name__ == "__main__":
    main()
