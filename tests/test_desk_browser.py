"""Browser tests for the desk page: the behaviour that lives in the page script.

The server runs in-process on a free port, with a temporary database, and
Chromium drives it. The tests skip without the built page script (poe
desk-build) or without the browser (`uv run playwright install chromium`).

The page polls every 5 seconds. No test waits for that: `poll` makes the page
ask at once, and each test then waits for what the poll draws.
"""

from __future__ import annotations

import itertools
import json
import re
import socket
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn

from desk.app import create_app
from desk.domain import PullRequest, StatusKey
from desk.papers import Rules, UrgencyRule
from desk.service import Desk
from desk.store import Store

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

BUNDLE = Path(__file__).parent.parent / "desk" / "static" / "dist" / "desk.js"
pytestmark = pytest.mark.skipif(not BUNDLE.exists(), reason="needs the built page script (poe desk-build)")

DAY = 24 * 3600.0


class NoPrs:
    def fetch(self) -> list[PullRequest]:
        return []


@pytest.fixture(scope="module")
def browser() -> Iterator[sync_api.Browser]:
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except sync_api.Error as err:
            pytest.skip(f"no Chromium for Playwright (uv run playwright install chromium): {err}")
        yield b
        b.close()


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    rule = UrgencyRule(important_after_seconds=DAY, urgent_after_seconds=2 * DAY)
    seconds = itertools.count(1_000_000)  # a clock that's a second later each time it's read
    return Desk(
        store=Store(tmp_path / "desk.db"),
        pr_source=NoPrs(),
        rules=Rules(pr_review=rule, status_needs_input=rule, stale_after_seconds=120, diffweb_url=None),
        clock=lambda: float(next(seconds)),
    )


@pytest.fixture
def url(desk: Desk) -> Iterator[str]:
    """desk on a free port."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    app = create_app(desk, pr_refresh_seconds=None, allowed_hosts=["127.0.0.1"])
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError("desk did not start")
        threading.Event().wait(0.01)
    yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def page(browser: sync_api.Browser) -> Iterator[sync_api.Page]:
    """A page that fails its test if the page script throws or logs an error."""
    page = browser.new_page()
    problems: list[str] = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
    # The fonts are the only thing the page asks another site for. The tests don't need them.
    page.route(re.compile(r"^https://fonts\."), lambda route: route.fulfill(status=200, content_type="text/css", body=""))
    yield page
    page.close()
    assert problems == []


def note_id(desk: Desk, title: str) -> str:
    (paper,) = [p for s in desk.view().sections for p in s.papers if p.title == title]
    assert paper.editable_note is not None
    return paper.editable_note.note_id


def poll(page: sync_api.Page) -> None:
    """Make the page ask for the desk now, as it does by itself every 5 seconds."""
    with page.expect_response("**/api/desk"):
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")


def tablet(page: sync_api.Page, text: str) -> sync_api.Locator:
    return page.locator(".tablet", has_text=text)


def test_a_poll_leaves_a_note_that_is_being_edited_as_it_is(page: sync_api.Page, desk: Desk, url: str) -> None:
    desk.write_note("# Today\n\nShip notes.")
    desk.write_note("# Other\n\nStays put.")
    page.goto(url)
    tablet(page, "Ship notes.").get_by_role("button", name="Edit: Today").click()
    textarea = page.locator("textarea")
    expect(textarea).to_be_focused()
    textarea.press_sequentially(" Typed, not saved.")
    typed = "# Today\n\nShip notes. Typed, not saved."
    expect(textarea).to_have_value(typed)
    textarea.evaluate("node => { node.dataset.mark = 'not rebuilt'; node.setSelectionRange(3, 7); }")

    # Both notes change on the server, as they would from another window.
    desk.rewrite_note(note_id(desk, "Today"), "# Today\n\nChanged elsewhere.")
    desk.rewrite_note(note_id(desk, "Other"), "# Other\n\nAlso changed elsewhere.")
    poll(page)

    # The poll was drawn: the other note says the new thing.
    expect(tablet(page, "Other")).to_contain_text("Also changed elsewhere.")
    # The note being edited is the same element, with what was typed, the focus and the selection,
    # and no second tablet was drawn for it.
    expect(page.locator(".tablet")).to_have_count(2)
    expect(textarea).to_have_value(typed)
    expect(textarea).to_be_focused()
    assert textarea.evaluate("node => [node.dataset.mark, node.selectionStart, node.selectionEnd]") == ["not rebuilt", 3, 7]

    # Once the editing ends, the next poll shows what the server has.
    page.once("dialog", lambda dialog: dialog.accept())
    textarea.press("Escape")
    expect(page.locator("textarea")).to_have_count(0)
    poll(page)
    expect(tablet(page, "Today")).to_contain_text("Changed elsewhere.")


def test_a_poll_leaves_a_new_note_that_is_not_saved_yet_as_it_is(page: sync_api.Page, desk: Desk, url: str) -> None:
    page.goto(url)
    page.get_by_role("button", name="Write a note").click()
    textarea = page.locator("textarea")
    expect(textarea).to_be_focused()
    textarea.press_sequentially("Half a thought")

    desk.write_note("# Written elsewhere")  # a paper arrives in the same section
    poll(page)

    expect(tablet(page, "Written elsewhere")).to_be_visible()
    expect(page.locator(".tablet")).to_have_count(2)
    expect(textarea).to_have_value("Half a thought")
    expect(textarea).to_be_focused()

    textarea.press("Control+Enter")
    expect(page.locator("textarea")).to_have_count(0)
    expect(page.locator(".tablet-title")).to_have_text(["Half a thought", "Written elsewhere"])
    assert [p.title for s in desk.view().sections for p in s.papers] == ["Half a thought", "Written elsewhere"]


def test_with_a_server_from_before_notes_the_page_draws_no_notes_section(page: sync_api.Page, desk: Desk, url: str) -> None:
    desk.post_status(
        "---\nagent: able-crane\ntask: fix-auth\nstate: working\n---\n# Tests in progress\n",
        fragments={}, attachments={}, expected=StatusKey("able-crane", "fix-auth"), tab_name=None,
    )

    def as_before_notes(route: sync_api.Route) -> None:
        view = route.fetch().json()
        view["sections"] = [section for section in view["sections"] if section["id"] != "my_notes"]
        for section in view["sections"]:
            for paper in section["papers"]:
                del paper["editable_note"]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(view))

    page.route("**/api/desk", as_before_notes)
    page.goto(url)
    expect(tablet(page, "Tests in progress")).to_be_visible()
    assert page.locator(".area").evaluate_all("areas => areas.map(area => area.dataset.section)") == [
        "needs_me", "reviews", "agents",
    ]
    expect(page.get_by_role("button", name="Write a note")).to_have_count(0)
