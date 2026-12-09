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


class FakePrSource:
    def __init__(self) -> None:
        self.prs: list[PullRequest] = []

    def fetch(self) -> list[PullRequest]:
        return self.prs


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
def pr_source() -> FakePrSource:
    return FakePrSource()


@pytest.fixture
def desk(tmp_path: Path, pr_source: FakePrSource) -> Desk:
    rule = UrgencyRule(important_after_seconds=DAY, urgent_after_seconds=2 * DAY)
    seconds = itertools.count(1_000_000)  # a clock that's a second later each time it's read
    return Desk(
        store=Store(tmp_path / "desk.db"),
        pr_source=pr_source,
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


# --- revisions ----------------------------------------------------------------

PAPER_ID = "status:able-crane/fix-auth"


def post(desk: Desk, headline: str, lead: str, state: str = "working") -> None:
    desk.post_status(
        f"---\nagent: able-crane\ntask: fix-auth\nstate: {state}\n---\n# {headline}\n\n{lead}\n",
        fragments={}, attachments={}, expected=StatusKey("able-crane", "fix-auth"), tab_name=None,
    )


def post_three_revisions(desk: Desk) -> None:
    post(desk, "Reading the code", "First lead.")
    post(desk, "Half way", "Second lead.")
    post(desk, "All green", "Third lead.", state="done")


def status_tablet(page: sync_api.Page) -> sync_api.Locator:
    return page.locator(f'.tablet[data-paper-id="{PAPER_ID}"]')


def revision_label(page: sync_api.Page) -> sync_api.Locator:
    return status_tablet(page).locator(".revision-label")


def test_choosing_an_earlier_revision_shows_it_dithered_with_no_actions(page: sync_api.Page, desk: Desk, url: str) -> None:
    post_three_revisions(desk)
    page.goto(url)
    paper = status_tablet(page)
    expect(revision_label(page)).to_have_text("r3")
    expect(paper).not_to_have_class(re.compile("is-earlier-revision"))
    expect(paper.get_by_role("button", name="Put away")).to_be_visible()
    expect(paper.get_by_role("button", name="Show the latest revision")).to_be_hidden()

    revision_label(page).click()
    choices = paper.get_by_role("menuitemradio")
    expect(choices).to_have_text([re.compile("r3.*All green.*latest"), re.compile("r2.*Half way"), re.compile("r1.*Reading the code")])
    expect(paper.get_by_role("menuitemradio", checked=True)).to_have_text(re.compile("r3"))
    expect(revision_label(page)).to_have_attribute("aria-expanded", "true")
    choices.nth(2).click()

    expect(revision_label(page)).to_have_text("r1 of 3")
    expect(revision_label(page)).to_be_focused()
    expect(paper).to_have_class(re.compile("is-earlier-revision"))
    expect(paper.locator(".tablet-title")).to_have_text("Reading the code")
    expect(paper).to_contain_text("First lead.")
    expect(paper.locator(".freshness-text")).to_have_text(re.compile("^posted "))
    expect(paper.get_by_role("menu")).to_have_count(0)
    # The actions act on the paper as it is now, so an earlier revision has none. It can still be contracted.
    expect(paper.get_by_role("button", name="Put away")).to_have_count(0)
    expect(paper.get_by_role("button", name="Contract: Reading the code")).to_be_enabled()
    # r1 has nothing before it.
    expect(paper.get_by_role("button", name="Go back one revision")).to_be_hidden()
    assert desk.view().sections[3].papers[0].title == "All green"  # the desk itself is as it was


def test_going_back_one_revision_at_a_time_and_returning_to_the_latest(page: sync_api.Page, desk: Desk, url: str) -> None:
    post_three_revisions(desk)
    page.goto(url)
    paper = status_tablet(page)
    back = paper.get_by_role("button", name="Go back one revision")
    latest = paper.get_by_role("button", name="Show the latest revision")

    back.click()
    expect(revision_label(page)).to_have_text("r2 of 3")
    expect(paper.locator(".tablet-title")).to_have_text("Half way")
    expect(back).to_be_focused()
    back.click()
    expect(revision_label(page)).to_have_text("r1 of 3")
    expect(paper.locator(".tablet-title")).to_have_text("Reading the code")
    expect(back).to_be_hidden()
    expect(revision_label(page)).to_be_focused()

    latest.click()
    expect(revision_label(page)).to_have_text("r3")
    expect(revision_label(page)).to_be_focused()
    expect(paper).not_to_have_class(re.compile("is-earlier-revision"))
    expect(paper.locator(".tablet-title")).to_have_text("All green")
    expect(paper.get_by_role("button", name="Put away")).to_be_visible()
    expect(latest).to_be_hidden()

    # Choosing the latest from the list is the same as "Latest".
    back.click()
    expect(revision_label(page)).to_have_text("r2 of 3")
    revision_label(page).click()
    paper.get_by_role("menuitemradio", name=re.compile("r3")).click()
    expect(revision_label(page)).to_have_text("r3")
    expect(paper).not_to_have_class(re.compile("is-earlier-revision"))


def test_the_list_of_revisions_works_from_the_keyboard(page: sync_api.Page, desk: Desk, url: str) -> None:
    post_three_revisions(desk)
    page.goto(url)
    paper = status_tablet(page)
    menu = paper.get_by_role("menu")
    choices = paper.get_by_role("menuitemradio")

    revision_label(page).focus()
    page.keyboard.press("Enter")
    expect(choices.nth(0)).to_be_focused()  # the revision that's showing
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)
    expect(revision_label(page)).to_be_focused()
    expect(revision_label(page)).to_have_attribute("aria-expanded", "false")

    page.keyboard.press("ArrowUp")
    expect(choices.nth(0)).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(choices.nth(1)).to_be_focused()
    page.keyboard.press("End")
    expect(choices.nth(2)).to_be_focused()
    page.keyboard.press("ArrowDown")  # round to the top
    expect(choices.nth(0)).to_be_focused()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(revision_label(page)).to_have_text("r2 of 3")
    expect(revision_label(page)).to_be_focused()
    expect(paper.locator(".tablet-title")).to_have_text("Half way")

    # A click anywhere else closes the list.
    page.keyboard.press("Enter")
    expect(paper.get_by_role("menuitemradio", checked=True)).to_be_focused()
    page.locator("h1").click()
    expect(menu).to_have_count(0)
    expect(revision_label(page)).to_have_text("r2 of 3")


def test_a_poll_leaves_a_paper_at_the_earlier_revision_it_is_showing(page: sync_api.Page, desk: Desk, url: str) -> None:
    post_three_revisions(desk)
    desk.write_note("# Other\n\nStays put.")
    page.goto(url)
    paper = status_tablet(page)
    paper.get_by_role("button", name="Go back one revision").click()
    expect(revision_label(page)).to_have_text("r2 of 3")
    expect(paper).not_to_have_class(re.compile("arrived"))  # Peter asked for it, so it isn't marked as news
    paper.evaluate("node => { node.dataset.mark = 'not rebuilt'; }")

    # The agent posts again, and another paper changes too.
    post(desk, "Even greener", "Fourth lead.", state="done")
    desk.rewrite_note(note_id(desk, "Other"), "# Other\n\nChanged elsewhere.")
    poll(page)

    # The poll was drawn: the other paper says the new thing, and the count has the new revision.
    expect(tablet(page, "Other")).to_contain_text("Changed elsewhere.")
    expect(revision_label(page)).to_have_text("r2 of 4")
    # The paper is the same element, still showing the revision it was at.
    expect(paper).to_have_attribute("data-mark", "not rebuilt")
    expect(paper).to_have_class(re.compile("is-earlier-revision"))
    expect(paper.locator(".tablet-title")).to_have_text("Half way")
    expect(page.locator(".tablet")).to_have_count(2)

    # The list has the new revision, and an action on another paper leaves this one where it is.
    revision_label(page).click()
    expect(paper.get_by_role("menuitemradio")).to_have_text(
        [re.compile("r4.*Even greener"), re.compile("r3"), re.compile("r2"), re.compile("r1")]
    )
    page.keyboard.press("Escape")
    tablet(page, "Other").get_by_role("button", name="Contract: Other").click()
    expect(tablet(page, "Other").get_by_role("button", name="Expand: Other")).to_be_focused()
    expect(revision_label(page)).to_have_text("r2 of 4")
    expect(paper).to_have_attribute("data-mark", "not rebuilt")

    paper.get_by_role("button", name="Show the latest revision").click()
    expect(revision_label(page)).to_have_text("r4")
    expect(paper.locator(".tablet-title")).to_have_text("Even greener")


def test_an_earlier_revision_stays_showing_while_its_paper_is_contracted_and_expanded(
    page: sync_api.Page, desk: Desk, url: str
) -> None:
    post_three_revisions(desk)
    page.goto(url)
    paper = status_tablet(page)
    paper.get_by_role("button", name="Go back one revision").click()
    expect(revision_label(page)).to_have_text("r2 of 3")

    paper.get_by_role("button", name="Contract: Half way").click()
    expect(paper.get_by_role("button", name="Expand: Half way")).to_be_focused()
    expect(paper).to_have_class(re.compile("is-earlier-revision"))
    expect(revision_label(page)).to_be_hidden()
    paper.get_by_role("button", name="Expand: Half way").click()
    expect(paper.get_by_role("button", name="Contract: Half way")).to_be_focused()
    expect(revision_label(page)).to_be_visible()
    expect(revision_label(page)).to_have_text("r2 of 3")
    expect(paper.get_by_text("Second lead.")).to_be_visible()


def test_posting_the_same_content_again_updates_the_revision_without_rebuilding_the_paper(
    page: sync_api.Page, desk: Desk, url: str
) -> None:
    post(desk, "Reading the code", "First lead.")
    page.goto(url)
    paper = status_tablet(page)
    expect(revision_label(page)).to_have_text("r1")
    expect(paper.get_by_role("button", name="Go back one revision")).to_be_hidden()
    paper.evaluate("node => { node.dataset.mark = 'not rebuilt'; }")

    post(desk, "Reading the code", "First lead.")
    poll(page)

    expect(revision_label(page)).to_have_text("r2")
    expect(paper.get_by_role("button", name="Go back one revision")).to_be_visible()
    expect(paper).to_have_attribute("data-mark", "not rebuilt")


def test_a_note_shows_its_revisions_and_an_earlier_one_cannot_be_edited(page: sync_api.Page, desk: Desk, url: str) -> None:
    desk.write_note("# Today\n\nShip notes.")
    desk.rewrite_note(note_id(desk, "Today"), "# Tomorrow\n\nRest.")
    page.goto(url)
    paper = page.locator(".tablet")
    label = paper.locator(".revision-label")
    expect(label).to_have_text("r2")
    expect(paper.get_by_role("button", name="Edit: Tomorrow")).to_be_visible()

    label.click()
    expect(paper.get_by_role("menuitemradio")).to_have_text([re.compile("r2.*Tomorrow"), re.compile("r1.*Today")])
    paper.get_by_role("menuitemradio", name=re.compile("r1")).click()
    expect(label).to_have_text("r1 of 2")
    expect(paper).to_have_class(re.compile("is-earlier-revision"))
    expect(paper).to_contain_text("Ship notes.")
    expect(paper.locator(".freshness-text")).to_have_text(re.compile("^written "))
    expect(paper.get_by_role("button", name=re.compile("^Edit"))).to_have_count(0)
    expect(paper.get_by_role("button", name="Put away")).to_have_count(0)

    paper.get_by_role("button", name="Show the latest revision").click()
    expect(paper.get_by_role("button", name="Edit: Tomorrow")).to_be_visible()


def test_with_a_server_from_before_revisions_the_page_shows_no_revision_label(page: sync_api.Page, desk: Desk, url: str) -> None:
    post_three_revisions(desk)

    def as_before_revisions(route: sync_api.Route) -> None:
        view = route.fetch().json()
        for section in view["sections"]:
            for paper in section["papers"]:
                del paper["revision"]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(view))

    page.route("**/api/desk", as_before_revisions)
    page.goto(url)
    expect(status_tablet(page)).to_contain_text("Third lead.")
    expect(status_tablet(page).locator(".freshness-text")).to_have_text(re.compile("^finished "))
    expect(page.locator(".revision-corner")).to_have_count(0)


def test_a_pull_request_has_no_revision_label(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str
) -> None:
    pr_source.prs = [
        PullRequest(
            repo="acme/widgets", number=418, title="Add retry", url="https://github.com/acme/widgets/pull/418",
            author="jon", body_html="<p>Body.</p>", mine=True, draft=False, waiting_since=999_000.0, updated_at=999_000.0,
        )
    ]
    desk.refresh_prs()
    page.goto(url)
    paper = tablet(page, "Add retry")
    paper.get_by_role("button", name="Expand: Add retry").click()
    expect(paper.get_by_role("button", name="Contract: Add retry")).to_be_focused()
    expect(paper.locator(".signature")).to_be_visible()
    expect(paper.locator(".signature")).to_have_text("acme/widgets")
    expect(paper.locator(".revision-corner")).to_have_count(0)
