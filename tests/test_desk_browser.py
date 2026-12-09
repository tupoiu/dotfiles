"""Browser tests for the desk page: the behaviour that lives in the page script.

The server runs in-process on a free port, with a temporary database, and
Chromium drives it. The tests skip without the built page script (poe
desk-build) or without the browser (`uv run playwright install chromium`).

The page polls every 5 seconds. No test waits for that: `poll` makes the page
ask at once. What a poll brings is held until the update button is pressed, so
a test waits for that button to say how much is held, and then for what
pressing it draws.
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

    def note_console_error(message: sync_api.ConsoleMessage) -> None:
        # Chromium logs the 404 that a server from before looks answers one with (see `without_looks`).
        the_missing_look = message.location["url"].endswith("/api/look") and "404" in message.text
        if message.type == "error" and not the_missing_look:
            problems.append(message.text)

    page.on("console", note_console_error)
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


def update_button(page: sync_api.Page) -> sync_api.Locator:
    return page.locator(".update-desk")


def expect_held(page: sync_api.Page, name: str) -> None:
    """Wait for the update button to say how much is held: "Show 2 updates"."""
    expect(update_button(page)).to_have_accessible_name(name)
    expect(update_button(page)).to_be_enabled()


def expect_up_to_date(page: sync_api.Page) -> None:
    expect(update_button(page)).to_have_accessible_name("Up to date")
    expect(update_button(page)).to_be_disabled()


def without_looks(page: sync_api.Page) -> None:
    """Answer the page as a server from before looks does: it has no POST /api/look."""
    page.route("**/api/look", lambda route: route.fulfill(status=404, content_type="application/json", body="{}"))


def test_a_poll_and_an_update_leave_a_note_that_is_being_edited_as_it_is(page: sync_api.Page, desk: Desk, url: str) -> None:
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
    expect_held(page, "Show 2 updates")
    expect(textarea).to_be_focused()
    update_button(page).click()

    # The update was drawn: the other note says the new thing.
    expect(tablet(page, "Other")).to_contain_text("Also changed elsewhere.")
    expect_up_to_date(page)
    # The note being edited is the same element, with what was typed and the selection,
    # and no second tablet was drawn for it.
    expect(page.locator(".tablet")).to_have_count(2)
    expect(textarea).to_have_value(typed)
    assert textarea.evaluate("node => [node.dataset.mark, node.selectionStart, node.selectionEnd]") == ["not rebuilt", 3, 7]

    # Once the editing ends, the note is drawn as the update had it.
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
    expect_held(page, "Show 1 update")
    expect(textarea).to_be_focused()
    update_button(page).click()

    expect(tablet(page, "Written elsewhere")).to_be_visible()
    expect(page.locator(".tablet")).to_have_count(2)
    expect(textarea).to_have_value("Half a thought")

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
    without_looks(page)
    page.goto(url)
    expect(tablet(page, "Tests in progress")).to_be_visible()
    assert page.locator(".area").evaluate_all("areas => areas.map(area => area.dataset.section)") == [
        "needs_me", "reviews", "agents",
    ]
    expect(page.get_by_role("button", name="Write a note")).to_have_count(0)


# --- revisions ----------------------------------------------------------------

PAPER_ID = "status:able-crane/fix-auth"


def post(desk: Desk, headline: str, lead: str, state: str = "working", task: str = "fix-auth") -> None:
    desk.post_status(
        f"---\nagent: able-crane\ntask: {task}\nstate: {state}\n---\n# {headline}\n\n{lead}\n",
        fragments={}, attachments={}, expected=StatusKey("able-crane", task), tab_name=None,
    )


NEEDS_AN_ANSWER = 'needs_input\nneeds: {kind: question, what: "Merge now?"}'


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


def test_a_poll_and_an_update_leave_a_paper_at_the_earlier_revision_it_is_showing(
    page: sync_api.Page, desk: Desk, url: str
) -> None:
    post_three_revisions(desk)
    desk.write_note("# Other\n\nStays put.")
    page.goto(url)
    paper = status_tablet(page)
    paper.get_by_role("button", name="Go back one revision").click()
    expect(revision_label(page)).to_have_text("r2 of 3")
    paper.evaluate("node => { node.dataset.mark = 'not rebuilt'; }")

    # The agent posts again, and another paper changes too.
    post(desk, "Even greener", "Fourth lead.", state="done")
    desk.rewrite_note(note_id(desk, "Other"), "# Other\n\nChanged elsewhere.")
    poll(page)

    # The poll keeps the count of revisions up, without the update button. The pinned paper would
    # stay as it is, so only the other paper's change is held.
    expect(revision_label(page)).to_have_text("r2 of 4")
    expect_held(page, "Show 1 update")
    update_button(page).click()
    expect(tablet(page, "Other")).to_contain_text("Changed elsewhere.")
    expect_up_to_date(page)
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
    without_looks(page)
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


# --- papers stay still, and what changed since the last look ---------------------


def post_with_details(desk: Desk, headline: str, lead: str) -> None:
    post(desk, headline, f"{lead}\n\n## Details\n\nThe detail of it.")


def changed_tablets(page: sync_api.Page) -> sync_api.Locator:
    return page.locator(".tablet.is-changed-since-look")


def test_a_post_while_the_page_is_open_is_not_drawn_until_update_is_pressed(page: sync_api.Page, desk: Desk, url: str) -> None:
    post_with_details(desk, "Reading the code", "First lead.")
    page.goto(url)
    paper = status_tablet(page)
    expect(paper).to_contain_text("First lead.")
    expect_up_to_date(page)
    expect(page).to_have_title("Desk")
    expect(page.locator("#desk-count")).to_have_text("1 paper on the desk")
    paper.locator("summary", has_text="Details").click()
    page.evaluate("getSelection().selectAllChildren(document.querySelector('.disclosure .rich'))")
    paper.evaluate("node => { node.dataset.mark = 'not rebuilt'; }")

    post_with_details(desk, "Half way", "Second lead.")
    post(desk, "Stuck on a question", "Which way?", state=NEEDS_AN_ANSWER, task="ask")
    poll(page)

    # Both are held, and the page says so in its corner, its heading and the browser tab.
    expect_held(page, "Show 2 updates, 1 needs you")
    expect(update_button(page).locator(".needs-me")).to_have_text("1 needs you")
    expect(page).to_have_title("(1) Desk")
    expect(page.locator("#desk-count")).to_have_text("2 papers on the desk")
    # Nothing on the desk changed: the paper is the same element, with its block open and the selection in it.
    expect(page.locator(".tablet")).to_have_count(1)
    expect(paper).to_have_attribute("data-mark", "not rebuilt")
    expect(paper.locator(".tablet-title")).to_have_text("Reading the code")
    expect(paper.locator("details")).to_have_attribute("open", "")
    assert page.evaluate("getSelection().toString()") == "The detail of it."

    # The button works from the keyboard.
    update_button(page).focus()
    page.keyboard.press("Enter")
    expect(paper.locator(".tablet-title")).to_have_text("Half way")
    expect(paper).to_contain_text("Second lead.")
    expect(tablet(page, "Stuck on a question")).to_be_visible()
    expect(page.locator(".tablet")).to_have_count(2)
    expect_up_to_date(page)


def test_the_text_that_tells_the_time_keeps_up_without_an_update(page: sync_api.Page, desk: Desk, url: str) -> None:
    post(desk, "Reading the code", "First lead.")
    post(desk, "Other work", "Its lead.", task="other")
    page.goto(url)
    freshness = tablet(page, "Other work").locator(".freshness-text")
    expect(freshness).to_have_text(re.compile(r"^updated \d+s ago$"))
    at_first = freshness.inner_text()
    held_freshness = status_tablet(page).locator(".freshness-text").inner_text()
    tablet(page, "Other work").evaluate("node => { node.dataset.mark = 'not rebuilt'; }")

    post(desk, "Half way", "Second lead.")
    poll(page)
    expect_held(page, "Show 1 update")

    expect(freshness).to_have_text(re.compile(r"^updated \d+s ago$"))
    expect(freshness).not_to_have_text(at_first)
    expect(tablet(page, "Other work")).to_have_attribute("data-mark", "not rebuilt")
    # The paper with a held change stays wholly as it was: the newer time is about what it says now.
    expect(status_tablet(page).locator(".freshness-text")).to_have_text(held_freshness)


def test_what_peter_does_to_a_paper_is_drawn_at_once_and_held_changes_stay_held(page: sync_api.Page, desk: Desk, url: str) -> None:
    post(desk, "Reading the code", "First lead.")
    post(desk, "Stuck on a question", "Which way?", state=NEEDS_AN_ANSWER, task="ask")
    desk.write_note("# Today\n\nShip notes.")
    page.goto(url)
    paper = status_tablet(page)
    paper.evaluate("node => { node.dataset.mark = 'not rebuilt'; }")

    post(desk, "Half way", "Second lead.")
    post(desk, "Brand new", "Its lead.", task="new")
    poll(page)
    expect_held(page, "Show 2 updates")

    # Muting takes that paper off the desk. The two held changes stay held.
    tablet(page, "Stuck on a question").get_by_role("button", name="Mute for 1 hour").click()
    expect(tablet(page, "Stuck on a question")).to_have_count(0)
    expect(page.locator(".muted-paper")).to_contain_text("Stuck on a question")
    expect_held(page, "Show 2 updates")
    expect(page.locator(".tablet-title")).to_have_text(["Today", "Reading the code"])
    expect(paper).to_have_attribute("data-mark", "not rebuilt")

    # So do unmuting, contracting another paper and saving a note.
    page.locator(".muted-paper").get_by_role("button", name="Unmute").click()
    expect(tablet(page, "Stuck on a question")).to_be_visible()
    tablet(page, "Today").get_by_role("button", name="Contract: Today").click()
    expect(tablet(page, "Today").get_by_role("button", name="Expand: Today")).to_be_focused()
    tablet(page, "Today").get_by_role("button", name="Expand: Today").click()
    tablet(page, "Today").get_by_role("button", name="Edit: Today").click()
    page.locator("textarea").fill("# Today\n\nShipped.")
    page.locator("textarea").press("Control+Enter")
    expect(tablet(page, "Today")).to_contain_text("Shipped.")
    page.get_by_role("button", name="Write a note").click()
    page.locator("textarea").fill("# Tomorrow")
    page.locator("textarea").press("Control+Enter")
    expect(page.locator(".tablet-title")).to_have_text(["Tomorrow", "Today", "Stuck on a question", "Reading the code"])
    expect(paper).to_have_attribute("data-mark", "not rebuilt")
    expect_held(page, "Show 2 updates")

    # A paper he acts on is drawn as it is now, so its own held change comes with it.
    paper.get_by_role("button", name="Put away").click()
    expect(status_tablet(page)).to_have_count(0)
    expect(page.locator(".muted-paper")).to_contain_text("Half way")
    expect_held(page, "Show 1 update")
    update_button(page).click()
    expect(tablet(page, "Brand new")).to_be_visible()
    expect_up_to_date(page)


def test_what_changed_since_the_last_look_is_outlined_until_the_next_look(page: sync_api.Page, desk: Desk, url: str) -> None:
    post(desk, "Reading the code", "First lead.")
    desk.write_note("# Today\n\nShip notes.")
    page.goto(url)
    expect(page.locator(".tablet")).to_have_count(2)
    expect(changed_tablets(page)).to_have_count(0)  # Peter had never looked: nothing is new to him
    paper = status_tablet(page)

    post(desk, "Half way", "Second lead.")
    post(desk, "Brand new", "Its lead.", task="new")
    desk.rewrite_note(note_id(desk, "Today"), "# Today\n\nShipped.")
    poll(page)
    expect_held(page, "Show 3 updates")
    expect(changed_tablets(page)).to_have_count(0)
    update_button(page).click()

    # The status update that changed and the new one are outlined, and say so. His own note isn't.
    expect(tablet(page, "Shipped.")).to_be_visible()
    expect(changed_tablets(page).locator(".tablet-title")).to_have_text(["Brand new", "Half way"])
    expect(paper.get_by_text("New or changed since you last looked.")).to_be_visible()  # to a screen reader
    expect(tablet(page, "Today").get_by_text("New or changed since you last looked.")).to_be_hidden()
    # They stay outlined while the page polls, and when Peter contracts or expands one.
    poll(page)
    paper.get_by_role("button", name="Contract: Half way").click()
    expect(paper.get_by_role("button", name="Expand: Half way")).to_be_focused()
    expect(changed_tablets(page).locator(".tablet-title")).to_have_text(["Brand new", "Half way"])
    tablet(page, "Brand new").evaluate("node => { node.dataset.mark = 'not rebuilt'; }")

    # The next look outlines what came with it, and no longer the ones before. A paper that only
    # loses its outline isn't rebuilt.
    post(desk, "A third thing", "Its lead.", task="third")
    poll(page)
    expect_held(page, "Show 1 update")
    update_button(page).click()
    expect(changed_tablets(page).locator(".tablet-title")).to_have_text(["A third thing"])
    expect(tablet(page, "Brand new")).to_have_attribute("data-mark", "not rebuilt")
    expect(paper.get_by_text("New or changed since you last looked.")).to_be_hidden()

    # Loading the page is a look too.
    page.reload()
    expect(page.locator(".tablet")).to_have_count(4)
    expect(changed_tablets(page)).to_have_count(0)


def test_the_last_look_is_the_servers_so_another_window_marks_the_same_papers(
    page: sync_api.Page, browser: sync_api.Browser, desk: Desk, url: str
) -> None:
    post(desk, "Reading the code", "First lead.")
    page.goto(url)
    expect(status_tablet(page)).to_be_visible()
    post(desk, "Half way", "Second lead.")

    other_window = browser.new_page()
    other_window.route(re.compile(r"^https://fonts\."), lambda route: route.fulfill(status=200, content_type="text/css", body=""))
    other_window.goto(url)
    expect(changed_tablets(other_window).locator(".tablet-title")).to_have_text(["Half way"])
    other_window.close()


def test_with_a_server_from_before_looks_nothing_is_outlined_and_the_update_button_works(
    page: sync_api.Page, desk: Desk, url: str
) -> None:
    def as_before_looks(route: sync_api.Route) -> None:
        view = route.fetch().json()
        for section in view["sections"]:
            for paper in section["papers"]:
                del paper["changed_since_look"]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(view))

    looks: list[str] = []
    page.on("request", lambda request: looks.append(request.url) if request.url.endswith("/api/look") else None)
    page.route("**/api/desk", as_before_looks)
    without_looks(page)
    post(desk, "Reading the code", "First lead.")
    page.goto(url)
    expect(status_tablet(page)).to_contain_text("First lead.")
    expect_up_to_date(page)

    post(desk, "Half way", "Second lead.")
    poll(page)
    expect_held(page, "Show 1 update")
    expect(status_tablet(page)).to_contain_text("First lead.")
    update_button(page).click()
    expect(status_tablet(page)).to_contain_text("Second lead.")
    expect_up_to_date(page)
    expect(changed_tablets(page)).to_have_count(0)
    assert len(looks) == 1  # the page asked once, and didn't ask a server without looks again


@pytest.mark.parametrize("width", [390, 1440])
def test_the_update_button_and_the_zoom_control_share_the_corner(page: sync_api.Page, desk: Desk, url: str, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    post(desk, "Reading the code", "First lead.")
    page.goto(url)
    expect_up_to_date(page)
    for task in ("one", "two"):
        post(desk, f"Stuck on question {task}", "Which way?", state=NEEDS_AN_ANSWER, task=task)
    poll(page)
    expect_held(page, "Show 2 updates, 2 need you")  # the longest the label gets, give or take a digit

    button, zoom = update_button(page).bounding_box(), page.locator(".zoom-control").bounding_box()
    assert button and zoom
    for box in (button, zoom):
        assert box["x"] >= 0 and box["x"] + box["width"] <= width - 8
        assert box["y"] + box["height"] <= 800 - 8
    beside = button["x"] + button["width"] <= zoom["x"]
    above = button["y"] + button["height"] <= zoom["y"]
    assert beside or above
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    # The corner stays in the window's corner when the page is scrolled.
    page.evaluate("scrollTo(0, document.body.scrollHeight)")
    assert update_button(page).bounding_box() == button
