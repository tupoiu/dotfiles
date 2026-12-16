"""`desk post`, `desk history` and `desk autonomerge`: the commands that talk to a running desk.

`desk post` sends a status document. It reads the frontmatter to find the
files the document names, and sends them with it. The server parses the rest,
cleans and stores. Run in a herdr pane, it also sends the name of the pane's
tab, so Peter can find the agent, and the pane's id with the id of the agent
session that's posting, so desk can deliver a choice of his to that session.

`desk history` prints what Peter has done on the desk, as the server counted it.

`desk autonomerge` tells the desk which pull requests an agent is getting merged without Peter.
"""

from __future__ import annotations

import base64
import json
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .statusdoc import StatusDocError, outline

# (url, body) -> (HTTP status, the reply's JSON)
Send = Callable[[str, dict[str, Any]], tuple[int, dict[str, Any]]]
# url -> (HTTP status, the reply's JSON)
Get = Callable[[str], tuple[int, dict[str, Any]]]
# () -> the name of the herdr tab the post comes from; None when it isn't from one
FindTabName = Callable[[], str | None]
# () -> the id of the agent session that's posting from the pane; None when there's none to name
FindAgentSessionId = Callable[[], str | None]
# How long each herdr command gets to answer.
HERDR_TIMEOUT_SECONDS = 2


class PostError(Exception):
    """The post didn't go through, or the desk didn't answer. The message is for whoever ran the command."""


def post(
    path: Path,
    base_url: str,
    send: Send,
    find_tab_name: FindTabName,
    pane_id: str | None,
    find_agent_session_id: FindAgentSessionId,
) -> str:
    """Post the document at `path`; return the line to print.

    `pane_id` is the herdr pane the post comes from. None: it isn't from one, and
    `find_agent_session_id` isn't asked. The post goes through without a tab name
    if `find_tab_name` fails, and without the agent session if `find_agent_session_id` does.
    """
    try:
        markdown = path.read_text()
    except OSError as exc:
        raise PostError(f"can't read {path}: {exc.strerror}") from None
    except UnicodeDecodeError:
        raise PostError(f"{path} isn't UTF-8 text") from None
    try:
        doc = outline(markdown)
    except StatusDocError as exc:
        raise PostError(str(exc)) from None
    folder = path.parent
    body = {
        "markdown": markdown,
        "fragments": {placeholder: _text(_beside(folder, name)) for placeholder, name in doc.fragment_paths.items()},
        "attachments": {
            placeholder: {
                "filename": Path(name).name,
                "data_base64": base64.b64encode(_read(_beside(folder, name))).decode(),
            }
            for placeholder, name in doc.attachment_paths.items()
        },
    }
    tab_name = _found(find_tab_name)
    if tab_name:
        body["tab_name"] = tab_name
    if pane_id:
        body["pane_id"] = pane_id
        agent_session_id = _found(find_agent_session_id)
        if agent_session_id:
            body["agent_session_id"] = agent_session_id
    url = f"{base_url.rstrip('/')}/api/status/{quote(doc.key.agent)}/{quote(doc.key.task)}"
    status, reply = send(url, body)
    if status != 200:
        raise PostError(str(reply.get("error") or reply.get("detail") or f"desk answered HTTP {status}"))
    return f"Posted {reply['agent']}/{reply['task']} (revision {reply['revision']}): {reply['url']}"


def history(base_url: str, latest_count: int, get: Get) -> str:
    """What Peter has done on the desk, as text to print, with his latest `latest_count` events listed."""
    status, view = get(f"{base_url.rstrip('/')}/api/history?latest={latest_count}")
    if status != 200:
        raise PostError(str(view.get("error") or view.get("detail") or f"desk answered HTTP {status}"))
    if not view["event_count"]:
        return "The history is empty: nothing has been done on the desk since it was first kept."
    lines = [f"{view['event_count']} things done on the desk since {view['since_label']}", ""]
    lines += _table(
        ("What", "All", "Status updates", "Pull requests", "Notes"),
        [
            (count["label"], count["count"], count["status_count"], count["pr_count"], count["note_count"])
            for count in view["counts"]
        ],
    )
    lines += ["", "By day"]
    for day in view["days"]:
        counts = ", ".join(f"{count['label'].lower()} {count['count']}" for count in day["counts"])
        lines.append(f"  {day['label']}: {day['event_count']} ({counts})")
    lines += ["", "The papers with the most done to them"]
    lines += _table(
        ("Times", "Kind", "Paper"),
        [(paper["event_count"], paper["kind_label"], paper["title"]) for paper in view["most_used_papers"]],
    )
    if view["latest"]:
        lines += ["", f"The latest {len(view['latest'])}, newest first"]
        lines += [f"  {line['at_label']}  {line['text']}" for line in view["latest"]]
    return "\n".join(lines)


def autonomerge(base_url: str, action: str, prs: list[str], send: Send, get: Get) -> str:
    """Tell a desk which pull requests an agent is autonomerging (`action` "start" or "stop"), or
    ask it (`action` "list"). The answer is the list to print: every one that's being autonomerged."""
    url = f"{base_url.rstrip('/')}/api/autonomerging"
    if action == "list":
        if prs:
            raise PostError("`list` lists every pull request that's being autonomerged: don't name any")
        status, answer = get(url)
    else:
        if not prs:
            raise PostError(f"name the pull requests to {action}, as owner/repo#123")
        if len(prs) > 50:
            raise PostError(f"that's {len(prs)} pull requests; {action} at most 50 at a time")
        status, answer = send(f"{url}/{action}", {"prs": prs})
    if status == 422:
        raise PostError("each pull request is written owner/repo#123, such as OxIonics/ionics#10250")
    if status != 200:
        raise PostError(str(answer.get("error") or answer.get("detail") or f"desk answered HTTP {status}"))
    if not answer["prs"]:
        return "No pull request is being autonomerged."
    lines = ["Autonomerging:"]
    for pr in answer["prs"]:
        notes = [
            *(["chase"] if pr["is_to_chase"] else []),
            # So that a merged one, or one written wrongly, is seen and stopped.
            *([] if pr["has_row"] else ["not one of Peter's open pull requests: is it merged, or written wrongly?"]),
        ]
        lines.append(f"  {pr['pr_ref']}  {pr['since_label']}{'  (' + '; '.join(notes) + ')' if notes else ''}")
    return "\n".join(lines)


def _table(headings: tuple[str, ...], rows: list[tuple[str | int, ...]]) -> list[str]:
    """The lines of a table. Numbers are on the right of their column, and a 0 is left blank."""
    cells = [headings, *(tuple("" if cell == 0 else str(cell) for cell in row) for row in rows)]
    widths = [max(len(row[column]) for row in cells) for column in range(len(headings))]
    numeric = [all(isinstance(row[column], int) for row in rows) for column in range(len(headings))]
    return [
        "  "
        + "  ".join(
            cell.rjust(width) if is_number else cell.ljust(width)
            for cell, width, is_number in zip(row, widths, numeric, strict=True)
        ).rstrip()
        for row in cells
    ]


def _found(find: Callable[[], str | None]) -> str | None:
    """What `find` finds out about where the post comes from. None: nothing, or it failed."""
    try:
        return find()
    except Exception:  # noqa: BLE001 - whatever went wrong, the status update matters more than where it's from
        return None


def _beside(folder: Path, name: str) -> Path:
    """The named file, which must be in the document's folder or below it."""
    found = (folder / name).resolve()
    if not found.is_relative_to(folder.resolve()):
        raise PostError(f"{name} is outside the status document's folder; put the file beside the document")
    return found


def _text(path: Path) -> str:
    try:
        return _read(path).decode()
    except UnicodeDecodeError:
        raise PostError(f"{path} isn't UTF-8 text") from None


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise PostError(f"can't read {path}: {exc.strerror}") from None


def herdr_tab_name(herdr_path: str) -> str:
    """The name of the herdr tab that this process's pane is in. Raises if herdr can't say."""
    tab_id = _herdr(herdr_path, "pane", "current")["pane"]["tab_id"]
    tab_name = _herdr(herdr_path, "tab", "get", tab_id)["tab"]["label"]
    if not isinstance(tab_name, str):
        raise TypeError(f"herdr gave {tab_name!r} as the tab's label")
    return tab_name


def posting_agent_session_id(claude_session_id: str | None, herdr_path: str, pane_id: str) -> str | None:
    """The id of the agent session that's posting from a pane. None: there's none to name.

    `claude_session_id` is the id Claude Code gives a session of its own in its environment, and
    it's used when there is one. herdr is asked only without it: herdr keeps one session for each
    pane, the last that reported from it, so while an agent runs another `claude` under itself
    herdr names that one, not the agent that's posting. Raises if herdr is asked and can't say.
    """
    return claude_session_id or herdr_agent_session_id(herdr_path, pane_id)


def herdr_agent_session_id(herdr_path: str, pane_id: str) -> str | None:
    """herdr's id for the agent session in a pane. None: herdr knows of none there. Raises if herdr can't say."""
    session = _herdr(herdr_path, "pane", "get", pane_id)["pane"].get("agent_session")
    if session is None:
        return None
    agent_session_id = session["value"]
    if not isinstance(agent_session_id, str):
        raise TypeError(f"herdr gave {agent_session_id!r} as the agent session's id")
    return agent_session_id


def _herdr(herdr_path: str, *args: str) -> dict[str, Any]:
    done = subprocess.run(
        [herdr_path, *args], capture_output=True, text=True, check=True, timeout=HERDR_TIMEOUT_SECONDS
    )
    return json.loads(done.stdout)["result"]


def http_put(url: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    return _request(url, "PUT", body)


def http_post(url: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    return _request(url, "POST", body)


def http_get(url: str) -> tuple[int, dict[str, Any]]:
    return _request(url, "GET", None)


def _request(url: str, method: str, body: dict[str, Any] | None) -> tuple[int, dict[str, Any]]:
    """Send a request to a desk: the HTTP status and the JSON it answers with."""
    try:
        request = urllib.request.Request(
            url,
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={} if body is None else {"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.load(response)
    except json.JSONDecodeError:
        raise PostError(f"{url} didn't answer like desk. Is that the right address?") from None
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.load(exc)
        except json.JSONDecodeError:
            return exc.code, {}
    except ValueError:
        raise PostError(f"{url} isn't a URL. Give the desk's address, such as http://127.0.0.1:8787") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        reason = getattr(exc, "reason", exc)
        raise PostError(f"desk isn't answering at {url} ({reason}). Is it running? Start it with `poe desk`.") from None
