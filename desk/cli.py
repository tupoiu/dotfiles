"""`desk post`: send a status document to a running desk.

It reads the frontmatter to find the files the document names, and sends
them with it. The server parses the rest, cleans and stores. Run in a herdr
pane, it also sends the name of the pane's tab, so Peter can find the agent,
and the pane's id, so desk can deliver a choice of his to it.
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
# () -> the name of the herdr tab the post comes from; None when it isn't from one
FindTabName = Callable[[], str | None]
HERDR_TIMEOUT_SECONDS = 2


class PostError(Exception):
    """The post didn't go through. The message is for the agent."""


def post(path: Path, base_url: str, send: Send, find_tab_name: FindTabName, pane_id: str | None) -> str:
    """Post the document at `path`; return the line to print.

    The post goes through without a tab name if `find_tab_name` fails.
    `pane_id` is the herdr pane the post comes from. None: it isn't from one.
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
    try:
        tab_name = find_tab_name()
    except Exception:  # noqa: BLE001 - whatever went wrong, the status update matters more than its tab
        tab_name = None
    if tab_name:
        body["tab_name"] = tab_name
    if pane_id:
        body["pane_id"] = pane_id
    url = f"{base_url.rstrip('/')}/api/status/{quote(doc.key.agent)}/{quote(doc.key.task)}"
    status, reply = send(url, body)
    if status != 200:
        raise PostError(str(reply.get("error") or reply.get("detail") or f"desk answered HTTP {status}"))
    return f"Posted {reply['agent']}/{reply['task']} (revision {reply['revision']}): {reply['url']}"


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


def _herdr(herdr_path: str, *args: str) -> dict[str, Any]:
    done = subprocess.run(
        [herdr_path, *args], capture_output=True, text=True, check=True, timeout=HERDR_TIMEOUT_SECONDS
    )
    return json.loads(done.stdout)["result"]


def http_put(url: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    request = urllib.request.Request(
        url, data=json.dumps(body).encode(), method="PUT", headers={"Content-Type": "application/json"}
    )
    try:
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
