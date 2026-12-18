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

import base64
import itertools
import json
import re
import socket
import threading
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
import uvicorn

from desk.app import create_app
from desk.domain import (
    AgentNotWaiting,
    Delivered,
    DeliveryOutcome,
    LocalWorktree,
    NotConfirmed,
    PrActivity,
    PullRequest,
    RequestedReviewer,
    Review,
    StatusKey,
)
from desk.papers import PaperView, Rules, UrgencyRule
from desk.service import Desk, UploadedFile
from desk.store import Store

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

BUNDLE = Path(__file__).parent.parent / "desk" / "static" / "dist" / "desk.js"
pytestmark = pytest.mark.skipif(not BUNDLE.exists(), reason="needs the built page script (poe desk-build)")

HOUR = 3600.0
DAY = 24 * HOUR
# When the desk's clock starts: a Wednesday at noon, so the days just before it are workdays. Only
# time on workdays makes a paper urgent.
START = datetime(2026, 12, 9, 12, tzinfo=UTC).timestamp()
# Where the papers' links to diffweb go. No test follows one.
DIFFWEB_URL = "http://diffweb.test"


class FakePrSource:
    def __init__(self) -> None:
        self.prs: list[PullRequest] = []
        self.forced: list[bool] = []  # of each fetch: whether it had to ask GitHub now

    def fetch(self, force: bool = False) -> list[PullRequest]:
        self.forced.append(force)
        return self.prs


class FakeDelivery:
    """Stands in for herdr: it keeps what it was asked to deliver, and answers with `outcome`.

    While `held` is set it doesn't answer, as a delivery that waits on herdr doesn't: a test
    clears it to let the delivery finish.
    """

    def __init__(self) -> None:
        self.outcome: DeliveryOutcome = Delivered()
        self.asked: list[tuple[str, str]] = []  # the pane id and the line of each delivery asked for
        self.held = threading.Event()
        self._released = threading.Event()

    def deliver(self, pane_id: str, agent_session_id: str, line: str) -> DeliveryOutcome:
        self.asked.append((pane_id, line))
        if self.held.is_set():
            assert self._released.wait(10), "the test never released the delivery it held"
        return self.outcome

    def release(self) -> None:
        self.held.clear()
        self._released.set()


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
def delivery() -> FakeDelivery:
    return FakeDelivery()


@pytest.fixture
def desk(tmp_path: Path, pr_source: FakePrSource, delivery: FakeDelivery) -> Desk:
    rule = UrgencyRule(important_after_seconds=DAY, urgent_after_seconds=2 * DAY)
    seconds = itertools.count(int(START))  # a clock that's a second later each time it's read
    return Desk(
        store=Store(tmp_path / "desk.db"),
        pr_source=pr_source,
        delivery=delivery,
        rules=Rules(pr_review=rule, status_needs_input=rule, stale_after_seconds=120, diffweb_url=DIFFWEB_URL, timezone=UTC),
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


def papers_in(desk: Desk, section_id: str) -> tuple[PaperView, ...]:
    (section,) = [s for s in desk.view().sections if s.id == section_id]
    return section.papers


# The id of each area of the desk, in the order they're drawn. The reviews module isn't a section
# of papers, so its area has no section id: it's "reviews" here.
AREA_ID_JS = "(area.dataset.section ?? (area.classList.contains('reviews-area') ? 'reviews' : null))"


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


def test_a_note_can_be_muted_and_unmuted(page: sync_api.Page, desk: Desk, url: str) -> None:
    desk.write_note("# Today\n\nShip notes.")
    page.goto(url)
    tablet(page, "Today").get_by_role("button", name="Mute for 1 hour: Today").click()
    expect(tablet(page, "Today")).to_have_count(0)
    expect(page.locator(".muted-paper", has_text="Today")).to_be_visible()
    page.locator(".muted-paper").get_by_role("button", name="Unmute").click()
    expect(tablet(page, "Today")).to_be_visible()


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


def test_a_page_from_before_desk_was_rebuilt_offers_a_reload(page: sync_api.Page, url: str) -> None:
    # It once drew "autonomerging" over the next column: an open page had the stylesheet from before that label.
    page.goto(url)
    expect_up_to_date(page)

    def as_rebuilt(route: sync_api.Route) -> None:
        response = route.fetch()
        route.fulfill(response=response, headers={**response.headers, "x-desk-page-build": "rebuilt"})

    page.route("**/api/desk", as_rebuilt)
    poll(page)
    expect_held(page, "Reload: desk has changed")
    page.unroute("**/api/desk")
    with page.expect_navigation():
        update_button(page).click()
    expect_up_to_date(page)
    poll(page)
    expect_up_to_date(page)


def test_with_a_server_from_before_notes_the_page_draws_no_notes_section(page: sync_api.Page, desk: Desk, url: str) -> None:
    desk.post_status(
        "---\nagent: able-crane\ntask: fix-auth\nstate: working\n---\n# Tests in progress\n",
        fragments={}, attachments={}, expected=StatusKey("able-crane", "fix-auth"), tab_name=None, pane_id=None, agent_session_id=None,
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
    assert page.locator(".area").evaluate_all(f"areas => areas.map(area => {AREA_ID_JS})") == [
        "needs_me", "agents", "reviews", "low_priority",
    ]
    expect(page.get_by_role("button", name="Write a note")).to_have_count(0)


# --- where the sections are ------------------------------------------------------


def post_for_each_section(desk: Desk, pr_source: FakePrSource, agents_at_work_count: int) -> None:
    """A note, one status update that needs Peter, `agents_at_work_count` agents at work, one
    low-priority update, and three pull requests for the reviews module."""
    pr_source.prs = [review_request(), reviewed_pr(), my_pr(431, "Draw the flame map legend", draft=True)]
    desk.refresh_prs()
    desk.write_note("# Today\n\nShip notes.")
    for number in range(agents_at_work_count):
        post(desk, f"Work {number}", "Its lead.", task=f"work-{number}")
    post(desk, "Merge the fix?", "The fix is ready.", state=NEEDS_AN_ANSWER, task="ask")
    post(desk, "Tidy the docs", "Whenever.", state="done\npriority: low", task="tidy")


def section_boxes(page: sync_api.Page) -> dict[str, dict[str, float]]:
    """Where each area of the desk is on the page, by its id, in the order they're drawn."""
    expect(page.locator(".tablet").first).to_be_visible()  # the desk is drawn, so it can be measured
    return page.locator(".area").evaluate_all(
        f"""areas => Object.fromEntries(areas.map(area => {{
            const box = area.getBoundingClientRect();
            return [{AREA_ID_JS}, {{left: box.left, right: box.right, top: box.top + scrollY, bottom: box.bottom + scrollY}}];
        }}))"""
    )


# With 12 agents at work, that section is far taller than "Needs me".
@pytest.mark.parametrize("agents_at_work_count", [1, 12])
def test_the_reviews_module_is_across_the_desk_under_needs_me_and_agents_at_work_and_above_low_priority(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str, agents_at_work_count: int
) -> None:
    page.set_viewport_size({"width": 1440, "height": 900})
    post_for_each_section(desk, pr_source, agents_at_work_count)
    page.goto(url)
    boxes = section_boxes(page)
    assert list(boxes) == ["my_notes", "needs_me", "agents", "reviews", "low_priority"]
    needs_me, agents, reviews, low_priority = boxes["needs_me"], boxes["agents"], boxes["reviews"], boxes["low_priority"]
    # "Agents at work" is to the right of "Needs me", from the same top, and it's the wider.
    assert agents["left"] > needs_me["right"]
    assert agents["top"] == needs_me["top"]
    assert agents["right"] - agents["left"] > needs_me["right"] - needs_me["left"]
    assert (agents["bottom"] > needs_me["bottom"]) == (agents_at_work_count == 12)
    # The module is across both, straight under the taller of them.
    assert (reviews["left"], reviews["right"]) == (needs_me["left"], agents["right"])
    assert 0 < reviews["top"] - max(needs_me["bottom"], agents["bottom"]) <= 40
    expect(page.locator(".reviews-area .area-title")).to_have_text("Reviews")
    expect(page.locator(".reviews-area .review-row[data-review-row]")).to_have_count(3)
    # The notes are above all three and the low-priority updates below, across the desk.
    assert boxes["my_notes"]["bottom"] <= needs_me["top"]
    assert low_priority["top"] >= reviews["bottom"]
    assert (low_priority["left"], low_priority["right"]) == (reviews["left"], reviews["right"])
    # Seven columns: the reviewers are beside the title, not under it.
    row = review_row(page, 430)
    assert row.locator(".review-reviewers").evaluate(
        "(reviewers) => reviewers.getBoundingClientRect().left >= reviewers.parentElement.querySelector('.review-about').getBoundingClientRect().right"
    )
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


@pytest.mark.parametrize("width", [390, 860])
def test_a_narrow_desk_is_one_column_of_areas_with_the_reviews_module_above_low_priority(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str, width: int
) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    post_for_each_section(desk, pr_source, agents_at_work_count=1)
    page.goto(url)
    boxes = section_boxes(page)
    assert list(boxes) == ["my_notes", "needs_me", "agents", "reviews", "low_priority"]
    areas = list(boxes.values())
    for above, below in zip(areas, areas[1:]):
        assert above["bottom"] <= below["top"]
        assert (above["left"], above["right"]) == (below["left"], below["right"])
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    # Nothing in the module reaches past its screen, which cuts off what does.
    screen = page.locator(".reviews-screen")
    assert screen.evaluate("node => node.scrollWidth <= node.clientWidth")
    for row in page.locator(".review-row[data-review-row]").all():
        assert row.evaluate(
            """(row) => {
                const edge = row.getBoundingClientRect();
                // An element that's empty isn't drawn at this width, so it has no box.
                const drawn = [...row.querySelectorAll('*')].filter((node) => node.getClientRects().length > 0);
                return drawn.every((node) => {
                    const box = node.getBoundingClientRect();
                    return box.left >= edge.left - 0.5 && box.right <= edge.right + 0.5;
                });
            }"""
        )
    # The title is whole, on as many lines as it needs, and the reviewers are under it.
    row = review_row(page, 418)
    expect(row.locator(".review-title")).to_have_text(LONG_TITLE)
    expect(row.locator(".review-title")).to_be_visible()
    assert review_row(page, 430).locator(".review-reviewers").evaluate(
        "(reviewers) => reviewers.getBoundingClientRect().top >= reviewers.parentElement.querySelector('.review-about').getBoundingClientRect().bottom"
    )


# --- revisions ----------------------------------------------------------------

PAPER_ID = "status:able-crane/fix-auth"


def post(desk: Desk, headline: str, lead: str, state: str = "working", task: str = "fix-auth") -> None:
    desk.post_status(
        f"---\nagent: able-crane\ntask: {task}\nstate: {state}\n---\n# {headline}\n\n{lead}\n",
        fragments={}, attachments={}, expected=StatusKey("able-crane", task), tab_name=None, pane_id=None, agent_session_id=None,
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
    assert papers_in(desk, "agents")[0].title == "All green"  # the desk itself is as it was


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
    pr_source.prs = [review_request(ready_ago=3 * DAY)]  # ignored long enough to be urgent, so it has a paper
    desk.refresh_prs()
    page.goto(url)
    paper = tablet(page, LONG_TITLE)
    expect(paper).to_have_class(re.compile("is-open"))
    expect(paper.locator(".signature")).to_be_visible()
    expect(paper.locator(".signature")).to_have_text("acme/widgets")
    expect(paper.locator(".revision-corner")).to_have_count(0)


# --- an urgent review request's paper, and its first two lines: what a row of diffweb's HUD says ---

LONG_TITLE = "Add retry to the waveform upload when the server answers 503, and say so in the run's log"


def review_request(ready_ago: float = 3.5 * HOUR) -> PullRequest:
    """A review request as desk fetches it, with what the HUD's row says. The desk's clock starts at START.

    It's a row of the reviews module. Ignored for 2 days or more, it's urgent, and a paper in "Needs me" too.
    """
    return PullRequest(
        repo="acme/widgets", number=418, title=LONG_TITLE, url="https://github.com/acme/widgets/pull/418",
        author="jon", body_html="<p>Body.</p>", mine=False, draft=False,
        waiting_since=START - ready_ago, updated_at=START - ready_ago,
        ready_at=START - ready_ago,
        last_activity=PrActivity(kind="review", review_state="APPROVED", actor="amy", by_me=False, happened_at=START - 2.5 * HOUR),
        worktree=LocalWorktree(id="ab12", name="widgets.retry-upload"),
    )


def entry_line_count(paper: sync_api.Locator) -> int:
    """How many lines the entries under a paper's title take."""
    return paper.locator(".entry-line").evaluate(
        "line => new Set([...line.children].map((entry) => Math.round((entry.offsetTop + entry.offsetHeight / 2) / 8))).size"
    )


def expect_the_huds_two_lines(paper: sync_api.Locator, ready_for: str) -> None:
    # The first line: the repo, the number, the link to diffweb, and the title in full.
    expect(paper.locator(".title-line .entry-repo")).to_have_text("widgets")
    number = paper.get_by_role("link", name="#418", exact=True)
    expect(number).to_have_attribute("href", "https://github.com/acme/widgets/pull/418")
    expect(number).to_have_attribute("title", "open on GitHub")
    expect(paper.get_by_role("link", name="#418 in diffweb")).to_have_attribute("href", f"{DIFFWEB_URL}/pr/acme/widgets/418")
    title = paper.locator(".tablet-title")
    expect(title).to_have_text(LONG_TITLE)
    assert title.evaluate("node => getComputedStyle(node).whiteSpace") == "normal"  # it wraps; it isn't cut
    # The second line: the rest of the HUD's row, in its order.
    expect(paper.locator(".entry-line .entry")).to_have_text(["worktree", "jon", ready_for, "amy approved · 2h"])
    expect(paper.get_by_role("link", name="worktree", exact=True)).to_have_attribute("href", f"{DIFFWEB_URL}/w/ab12")
    assert entry_line_count(paper) == 1


def test_an_urgent_review_request_is_an_open_paper_that_leads_with_the_two_lines_and_cannot_be_contracted(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str
) -> None:
    pr_source.prs = [review_request(ready_ago=3 * DAY)]
    desk.refresh_prs()
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(url)
    paper = page.locator('[data-section="needs_me"] .tablet', has_text=LONG_TITLE)
    expect(paper).to_have_class(re.compile("is-open"))
    expect(paper.locator(".priority.urgent")).to_have_text("URGENT")
    expect_the_huds_two_lines(paper, ready_for="ready for 3d")
    # The title takes the lines it needs, in the narrow section, and nothing reaches past the paper's edge.
    assert paper.locator(".tablet-title").evaluate("node => node.getClientRects().length") > 1
    assert paper.evaluate("node => node.scrollWidth <= node.clientWidth")
    expect(paper.get_by_role("button", name=f"Contract: {LONG_TITLE}")).to_be_disabled()
    # Under the two lines: how long it's been ignored, the description, the links and the mute controls.
    expect(paper.locator(".wait-note")).to_have_text("Ignored 3 days")
    expect(paper.locator("summary", has_text="PR description")).to_be_visible()
    expect(paper.locator(".links a")).to_have_text(["Open in diffweb", "GitHub PR", "Worktree widgets.retry-upload"])
    expect(paper.get_by_role("button", name=f"Mute for 1 hour: {LONG_TITLE}")).to_be_visible()
    expect(paper.get_by_role("button", name=f"Mute for 1 day: {LONG_TITLE}")).to_be_visible()
    expect(paper.get_by_role("button", name=re.compile("^Put away"))).to_have_count(0)


def test_an_entrys_age_keeps_up_without_an_update_and_a_new_last_activity_is_held(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str
) -> None:
    pr_source.prs = [review_request(ready_ago=3 * DAY)]
    desk.refresh_prs()
    page.goto(url)
    paper = tablet(page, LONG_TITLE)
    entries = paper.locator(".entry-line .entry")
    expect(entries).to_have_text(["worktree", "jon", "ready for 3d", "amy approved · 2h"])
    paper.evaluate("node => { node.dataset.mark = 'not rebuilt'; }")

    # Only the ages differ: they're drawn in place, and nothing is held.
    earlier = replace(review_request(ready_ago=3 * DAY), ready_at=START - 5.5 * DAY)
    pr_source.prs = [earlier]
    desk.refresh_prs()
    poll(page)
    expect(entries).to_have_text(["worktree", "jon", "ready for 5d", "amy approved · 2h"])
    expect(paper).to_have_attribute("data-mark", "not rebuilt")
    expect_up_to_date(page)

    # Something happened on the pull request: that's a change, held until the update button is pressed.
    committed = PrActivity(kind="commit", review_state=None, actor="jon", by_me=False, happened_at=START - 1.5 * HOUR)
    pr_source.prs = [replace(earlier, last_activity=committed)]
    desk.refresh_prs()
    poll(page)
    expect_held(page, "Show 1 update, 1 needs you")
    expect(entries).to_have_text(["worktree", "jon", "ready for 5d", "amy approved · 2h"])
    update_button(page).click()
    expect(entries).to_have_text(["worktree", "jon", "ready for 5d", "author committed · 90m"])


def test_with_a_server_from_before_entries_a_pull_request_is_drawn_without_them(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str
) -> None:
    def as_before_entries(route: sync_api.Route) -> None:
        response = route.fetch()
        view = response.json()
        for section in view["sections"]:
            for paper in section["papers"]:
                del paper["entries_before_title"], paper["entries_under_title"], paper["volatile"]["entry_age_by_id"]
        route.fulfill(response=response, json=view)

    page.route("**/api/desk", as_before_entries)
    page.route("**/api/look", as_before_entries)
    pr_source.prs = [review_request(ready_ago=3 * DAY)]
    desk.refresh_prs()
    page.goto(url)
    paper = tablet(page, LONG_TITLE)
    expect(paper.locator(".tablet-title")).to_have_text(LONG_TITLE)
    expect(paper.locator(".chip")).to_have_text("From jon")
    expect(paper.locator(".compact-age")).to_have_text("3d")
    expect(paper.locator(".entry")).to_have_count(0)
    expect(paper.locator(".wait-note")).to_have_text("Ignored 3 days")


# --- the reviews module: every pull request as a row -------------------------------


def my_pr(number: int, title: str, **changes: object) -> PullRequest:
    """One of my own open pull requests, as desk fetches it."""
    pull_request = PullRequest(
        repo="acme/widgets", number=number, title=title, url=f"https://github.com/acme/widgets/pull/{number}",
        author="peter", body_html="", mine=True, draft=False,
        waiting_since=START - 2 * DAY, updated_at=START - 5 * HOUR, ready_at=START - 2 * DAY,
    )
    return replace(pull_request, **changes)


def reviewed_pr() -> PullRequest:
    """One of my own that two people reviewed, and that a team and one more person are still asked to."""
    return my_pr(
        430,
        "Keep the upload's progress across a retry",
        decision="CHANGES_REQUESTED",
        ci="FAILURE",
        reviews=(Review("amy", "APPROVED", bot=False), Review("bob-the-reviewer", "CHANGES_REQUESTED", bot=False)),
        requested_reviewers=(RequestedReviewer("team", "acme/waveform-science"), RequestedReviewer("user", "carol")),
    )


def review_row(page: sync_api.Page, number: int) -> sync_api.Locator:
    return page.locator(f'.review-row[data-review-row="pr:acme/widgets#{number}"]')


def test_the_module_draws_each_pull_request_as_a_row_in_its_group(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str
) -> None:
    pr_source.prs = [review_request(), reviewed_pr(), my_pr(431, "Draw the flame map legend", draft=True)]
    desk.refresh_prs()
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(url)
    # A review request that isn't urgent, and my own pull requests, are rows only.
    expect(page.locator(".review-rows[data-review-group]")).to_have_count(2)
    expect(page.locator(".tablet")).to_have_count(0)
    expect(page.locator(".review-group-title")).to_have_text(["Waiting for my review 1", "My open PRs 2"])
    assert page.locator(".review-rows").evaluate_all("groups => groups.map(group => group.dataset.reviewGroup)") == [
        "to_review", "mine",
    ]
    # My own are under their repo, so their rows don't say it again. A review request's row does.
    expect(page.locator(".review-repo-heading")).to_have_text(["acme/widgets"])
    expect(review_row(page, 418).locator(".review-repo")).to_have_text("widgets")
    expect(review_row(page, 430).locator(".review-repo")).to_have_count(0)
    expect(page.locator(".review-counter")).to_have_count(0)
    # The left edge: a review request is my move, and my own that waits on others isn't.
    expect(review_row(page, 418)).to_have_class(re.compile(r"\bis-my-move\b"))
    expect(review_row(page, 430)).not_to_have_class(re.compile(r"\bis-my-move\b"))
    expect(page.locator(".reviews-edge-legend")).to_have_text("your movenew since you looked")
    expect(page.locator(".reviews-checked")).to_have_text(re.compile(r"^checked \d+s ago$"))

    to_review = page.locator('.review-rows[data-review-group="to_review"]').locator(review_row(page, 418))
    expect(to_review.locator(".review-number")).to_have_attribute("href", "https://github.com/acme/widgets/pull/418")
    expect(to_review.get_by_role("link", name=LONG_TITLE)).to_have_attribute("href", f"{DIFFWEB_URL}/pr/acme/widgets/418")
    expect(to_review.get_by_role("link", name="widgets.retry-upload")).to_have_attribute("href", f"{DIFFWEB_URL}/w/ab12")
    expect(to_review.locator(".review-next-step.ask")).to_have_text("review")
    expect(to_review.locator(".review-activity")).to_have_text("amy approved · 2h")
    expect(to_review.locator(".review-wait")).to_have_text("ready 3h")

    waiting = page.locator('.review-rows[data-review-group="mine"]').locator(review_row(page, 430))
    expect(waiting.locator(".review-decision.changes")).to_have_text("changes requested")
    expect(waiting.get_by_role("img", name="CI failed")).to_have_text("✗")
    expect(page.locator('.review-rows[data-review-group="mine"]').locator(review_row(page, 431))).to_be_visible()
    expect(review_row(page, 431).locator(".review-number")).to_have_class(re.compile("is-draft"))


def test_with_a_server_from_before_sublists_the_page_draws_each_groups_rows(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str
) -> None:
    pr_source.prs = [review_request(), reviewed_pr()]
    desk.refresh_prs()

    def as_before_sublists(route: sync_api.Route) -> None:
        view = route.fetch().json()
        for group in view["reviews"]["groups"]:
            del group["sublists"], group["count"]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(view))

    page.route("**/api/desk", as_before_sublists)
    without_looks(page)
    page.goto(url)
    expect(page.locator(".review-group-title")).to_have_text(["Waiting for my review 1", "My open PRs 1"])
    expect(review_row(page, 418)).to_be_visible()
    expect(review_row(page, 430)).to_be_visible()
    expect(page.locator(".review-repo-heading")).to_have_count(0)
    poll(page)
    expect(review_row(page, 430)).to_be_visible()


def test_a_row_with_a_coloured_edge_still_has_the_hover_background(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str
) -> None:
    pr_source.prs = [review_request()]
    desk.refresh_prs()
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(url)
    row = review_row(page, 418)
    expect(row).to_have_class(re.compile(r"\bis-my-move\b"))
    expect(row).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    row.hover()
    expect(row).not_to_have_css("background-color", "rgba(0, 0, 0, 0)")


@pytest.mark.parametrize("width", [390, 1440])
def test_a_rows_reviewers_follow_the_word_that_covers_them_and_each_word_starts_a_line(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str, width: int
) -> None:
    me_asked = (RequestedReviewer("team", "acme/waveform-science"), RequestedReviewer("user", "peter", is_me=True))
    pr_source.prs = [replace(review_request(), reviews=reviewed_pr().reviews, requested_reviewers=me_asked)]
    desk.refresh_prs()
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(url)
    row = review_row(page, 418)
    expect(row.locator(".reviewer-group-label")).to_have_text(["reviewed", "waiting on"])
    expect(row.locator(".review-under-title .review-author")).to_have_text("by @jon")
    chip = row.locator(".review-pr").get_by_role("link", name="#418 in diffweb")
    expect(chip).to_have_attribute("href", f"{DIFFWEB_URL}/pr/acme/widgets/418")
    expect(chip.locator("svg")).to_be_visible()
    reviewers = row.locator(".review-reviewers .reviewer")
    expect(reviewers).to_have_text(["✓@amy", "✗@bob-the-reviewer", "acme/waveform-science", "you"])
    expect(row.locator(".reviewer.approved")).to_have_attribute("title", "amy approved")
    expect(row.locator(".reviewer.team")).to_have_text("acme/waveform-science")

    # As on the HUD: each word starts a line at the column's left edge, and its reviewers follow it.
    boxes = row.locator(".review-reviewers").evaluate(
        """(column) => [...column.querySelectorAll('.reviewer-group-label, .reviewer')].map((line) => {
            const box = line.getBoundingClientRect();
            return {text: line.textContent, left: box.left, top: box.top, bottom: box.bottom, right: box.right};
        })"""
    )
    assert [box["text"] for box in boxes] == [
        "reviewed", "✓@amy", "✗@bob-the-reviewer", "waiting on", "acme/waveform-science", "you",
    ]
    reviewed, waiting_on = boxes[0], boxes[3]
    assert waiting_on["top"] >= max(box["bottom"] for box in boxes[:3])
    assert waiting_on["left"] == reviewed["left"]
    # And none is wider than the column.
    column_right = row.locator(".review-reviewers").evaluate("column => column.getBoundingClientRect().right")
    assert all(box["right"] <= column_right + 0.5 for box in boxes), (column_right, boxes)


def test_an_urgent_review_request_is_a_tablet_in_needs_me_and_a_row_and_muting_it_leaves_the_row(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str
) -> None:
    pr_source.prs = [review_request(ready_ago=3 * DAY), my_pr(430, "Keep the upload's progress across a retry")]
    desk.refresh_prs()
    page.goto(url)
    paper = page.locator('[data-section="needs_me"] .tablet', has_text=LONG_TITLE)
    expect(paper.locator(".priority.urgent")).to_have_text("URGENT")
    expect(page.locator(".tablet")).to_have_count(1)  # my own pull request has no paper
    row = page.locator('.review-rows[data-review-group="to_review"]').locator(review_row(page, 418))
    expect(row.locator(".review-title")).to_have_text(LONG_TITLE)
    expect(row.locator(".review-next-step.late")).to_have_text("review")
    expect(row.locator(".review-wait.late")).to_have_text("ignored 3d")
    expect(review_row(page, 430)).to_be_visible()
    expect(page).to_have_title("(1) Desk")

    # Muted, the paper is off the desk, and the pull request is still a row.
    paper.get_by_role("button", name=f"Mute for 1 hour: {LONG_TITLE}").click()
    expect(page.locator(".tablet")).to_have_count(0)
    expect(page.locator("#muted")).to_contain_text(LONG_TITLE)
    expect(row.locator(".review-wait.late")).to_have_text("ignored 3d")
    expect(page.locator(".review-row[data-review-row]")).to_have_count(2)
    expect(page).to_have_title("Desk")
    expect_up_to_date(page)


def test_the_refresh_button_asks_github_now_and_draws_the_rows_it_answers(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str
) -> None:
    pr_source.prs = [review_request()]
    desk.refresh_prs()
    page.goto(url)
    expect(review_row(page, 418)).to_be_visible()

    # A pull request desk hasn't fetched yet: the button fetches it, and its row isn't held for the update button.
    pr_source.prs = [review_request(), my_pr(430, "Keep the upload's progress across a retry")]
    refresh = page.get_by_role("button", name="Ask GitHub again")
    refresh.focus()
    page.keyboard.press("Enter")
    expect(review_row(page, 430)).to_be_visible()
    assert pr_source.forced == [False, True]
    expect(refresh).to_be_focused()
    expect(refresh).not_to_have_class(re.compile("is-spinning"))


def test_a_row_says_how_long_an_agent_has_been_autonomerging_it(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str
) -> None:
    pr_source.prs = [my_pr(430, "Keep the upload's progress across a retry")]
    desk.refresh_prs()
    desk.start_autonomerging(["pr:acme/widgets#430"])
    page.goto(url)
    next_step = review_row(page, 430).locator(".review-next-step")
    expect(next_step).to_have_text(re.compile(r"^autonomerging since \d+s$"))
    expect(next_step).to_have_class(re.compile(r"\bauto\b"))
    # It stays in its column: it isn't drawn over the last activity beside it.
    assert next_step.evaluate("cell => cell.scrollWidth <= cell.clientWidth")
    # How long keeps up without the update button.
    at_first = next_step.inner_text()
    poll(page)
    expect(next_step).not_to_have_text(at_first)
    expect_up_to_date(page)


def test_a_rows_age_keeps_up_without_an_update_and_a_changed_row_is_held(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str
) -> None:
    pr_source.prs = [review_request(), my_pr(430, "Keep the upload's progress across a retry")]
    desk.refresh_prs()
    page.goto(url)
    row, other_row = review_row(page, 418), review_row(page, 430)
    expect(row.locator(".review-wait")).to_have_text("ready 3h")
    expect(row.locator(".review-activity")).to_have_text("amy approved · 2h")

    # Only the ages differ: they're drawn, and nothing is held.
    earlier = replace(
        review_request(),
        ready_at=START - 5.5 * HOUR,
        last_activity=PrActivity(kind="review", review_state="APPROVED", actor="amy", by_me=False, happened_at=START - 4.5 * HOUR),
    )
    pr_source.prs = [earlier, my_pr(430, "Keep the upload's progress across a retry")]
    desk.refresh_prs()
    poll(page)
    expect(row.locator(".review-wait")).to_have_text("ready 5h")
    expect(row.locator(".review-activity")).to_have_text("amy approved · 4h")
    expect_up_to_date(page)

    # Someone reviewed my pull request, and a new review request arrived: both are changes, held
    # until the update button is pressed.
    reviewed = my_pr(430, "Keep the upload's progress across a retry", decision="APPROVED", reviews=(Review("amy", "APPROVED", bot=False),))
    new = replace(review_request(ready_ago=HOUR), number=440, title="Say why an upload failed", url="https://github.com/acme/widgets/pull/440")
    pr_source.prs = [replace(earlier, ready_at=START - 7.5 * HOUR), reviewed, new]
    desk.refresh_prs()
    poll(page)
    expect_held(page, "Show 2 updates")
    expect(other_row.locator(".reviewer")).to_have_count(0)
    expect(other_row.locator(".review-decision")).to_have_count(0)
    expect(review_row(page, 440)).to_have_count(0)
    expect(page.locator(".review-group-title").first).to_have_text("Waiting for my review 1")
    # The row that didn't change still keeps up with the time.
    expect(row.locator(".review-wait")).to_have_text("ready 7h")

    update_button(page).click()
    expect(other_row.locator(".reviewer")).to_have_text(["✓@amy"])
    expect(other_row.locator(".review-decision.approved")).to_have_text("approved")
    expect(review_row(page, 440).locator(".review-title")).to_have_text("Say why an upload failed")
    expect(page.locator(".review-group-title").first).to_have_text("Waiting for my review 2")
    expect_up_to_date(page)


def test_with_a_server_from_before_the_reviews_module_the_page_draws_no_reviews_area(
    page: sync_api.Page, desk: Desk, pr_source: FakePrSource, url: str
) -> None:
    def as_before_the_module(route: sync_api.Route) -> None:
        response = route.fetch()
        view = response.json()
        del view["reviews"]
        route.fulfill(response=response, json=view)

    page.route("**/api/desk", as_before_the_module)
    page.route("**/api/look", as_before_the_module)
    pr_source.prs = [review_request(ready_ago=3 * DAY), my_pr(430, "Keep the upload's progress across a retry")]
    desk.refresh_prs()
    post(desk, "Reading the code", "First lead.")
    page.goto(url)
    expect(tablet(page, LONG_TITLE)).to_be_visible()
    expect(status_tablet(page)).to_be_visible()
    expect(page.locator(".reviews-area")).to_have_count(0)
    expect(page.locator(".review-row")).to_have_count(0)
    assert page.locator(".area").evaluate_all(f"areas => areas.map(area => {AREA_ID_JS})") == [
        "my_notes", "needs_me", "agents", "low_priority",
    ]
    # A poll and the update button work as they did.
    post(desk, "Half way", "Second lead.")
    poll(page)
    expect_held(page, "Show 1 update")
    update_button(page).click()
    expect(status_tablet(page).locator(".tablet-title")).to_have_text("Half way")
    expect(page.locator(".reviews-area")).to_have_count(0)
    expect_up_to_date(page)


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


def test_a_look_that_is_answered_before_peter_acts_and_arrives_after_does_not_put_the_paper_back(
    page: sync_api.Page, desk: Desk, url: str
) -> None:
    post(desk, "Reading the code", "First lead.")
    post(desk, "Other work", "Its lead.", task="other")
    page.goto(url)
    expect(page.locator(".tablet")).to_have_count(2)
    post(desk, "Half way", "Second lead.")
    poll(page)
    expect_held(page, "Show 1 update")

    # The server answers the look at once, and the answer is slow to reach the page.
    answered_looks: list[tuple[sync_api.Route, sync_api.APIResponse]] = []
    page.route("**/api/look", lambda route: answered_looks.append((route, route.fetch())))
    update_button(page).click()
    while not answered_looks:
        page.wait_for_timeout(10)  # lets Playwright call the route
    # Meanwhile Peter puts a paper away, which is drawn at once.
    tablet(page, "Other work").get_by_role("button", name="Put away").click()
    expect(tablet(page, "Other work")).to_have_count(0)
    expect(page.locator(".muted-paper")).to_contain_text("Other work")

    route, answer = answered_looks[0]
    route.fulfill(response=answer)

    # The look is drawn, with what it found changed outlined, and the paper he put away stays away.
    expect(status_tablet(page).locator(".tablet-title")).to_have_text("Half way")
    expect(changed_tablets(page).locator(".tablet-title")).to_have_text(["Half way"])
    expect(page.locator(".tablet")).to_have_count(1)
    expect(page.locator(".muted-paper")).to_contain_text("Other work")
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


def test_there_is_one_last_look_and_a_look_in_another_window_replaces_it(
    page: sync_api.Page, browser: sync_api.Browser, desk: Desk, url: str
) -> None:
    post(desk, "Reading the code", "First lead.")
    page.goto(url)
    expect(status_tablet(page)).to_be_visible()
    post(desk, "Half way", "Second lead.")

    # A window that opens now outlines what changed since the first window's look.
    other_window = browser.new_page()
    other_window.route(re.compile(r"^https://fonts\."), lambda route: route.fulfill(status=200, content_type="text/css", body=""))
    other_window.goto(url)
    expect(changed_tablets(other_window).locator(".tablet-title")).to_have_text(["Half way"])
    other_window.close()

    # Opening it was a look, and the last one: when the first window updates, the change is no longer new.
    poll(page)
    expect_held(page, "Show 1 update")
    update_button(page).click()
    expect(status_tablet(page).locator(".tablet-title")).to_have_text("Half way")
    expect(changed_tablets(page)).to_have_count(0)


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


# --- the action log: undo and redo ----------------------------------------------

CONFIRMATION_MS = 8_000  # how long the page keeps a confirmation (desk.ts)


def undo_button(page: sync_api.Page) -> sync_api.Locator:
    return page.locator(".undo-control .undo")


def redo_button(page: sync_api.Page) -> sync_api.Locator:
    return page.locator(".undo-control .redo")


def confirmation(page: sync_api.Page) -> sync_api.Locator:
    return page.locator(".confirmation")


def expect_offers(button: sync_api.Locator, label: str) -> None:
    """Wait for the undo or the redo button to say what it would do, in its text and in its name."""
    expect(button).to_have_accessible_name(label)
    expect(button).to_have_text(label)
    expect(button).to_be_enabled()


def expect_offers_nothing(button: sync_api.Locator, name: str) -> None:
    expect(button).to_have_accessible_name(name)
    expect(button).to_have_text("")
    expect(button).to_be_disabled()


def test_the_undo_and_redo_buttons_say_what_they_would_do_and_do_it(page: sync_api.Page, desk: Desk, url: str) -> None:
    post(desk, "Flame map legend", "The legend is drawn.", state="done")
    page.goto(url)
    expect(status_tablet(page)).to_be_visible()
    expect_offers_nothing(undo_button(page), "Nothing to undo")
    expect_offers_nothing(redo_button(page), "Nothing to redo")

    status_tablet(page).get_by_role("button", name="Put away").click()
    expect(status_tablet(page)).to_have_count(0)
    expect_offers(undo_button(page), "Undo: put away 'Flame map legend'")
    expect_offers_nothing(redo_button(page), "Nothing to redo")

    undo_button(page).click()
    expect(status_tablet(page)).to_be_visible()
    expect(page.locator(".muted-paper")).to_have_count(0)
    expect_offers_nothing(undo_button(page), "Nothing to undo")
    expect_offers(redo_button(page), "Redo: put away 'Flame map legend'")

    # The buttons work from the keyboard.
    redo_button(page).focus()
    page.keyboard.press("Enter")
    expect(status_tablet(page)).to_have_count(0)
    expect(page.locator(".muted-paper")).to_contain_text("Flame map legend")
    expect_offers(undo_button(page), "Undo: put away 'Flame map legend'")

    # The log is the server's, so undo still works after a reload.
    page.reload()
    expect_offers(undo_button(page), "Undo: put away 'Flame map legend'")
    undo_button(page).click()
    expect(status_tablet(page)).to_be_visible()


def test_ctrl_z_undoes_and_ctrl_shift_z_or_ctrl_y_redoes(page: sync_api.Page, desk: Desk, url: str) -> None:
    post(desk, "Stuck on a question", "Which way?", state=NEEDS_AN_ANSWER, task="ask")
    post(desk, "Reading the code", "First lead.")
    desk.write_note("# Today\n\nShip notes.")
    page.goto(url)
    question, today = tablet(page, "Stuck on a question"), tablet(page, "Today")
    question.get_by_role("button", name="Mute for 1 day").click()
    today.get_by_role("button", name="Contract: Today").click()
    status_tablet(page).get_by_role("button", name="Put away").click()
    expect_offers(undo_button(page), "Undo: put away 'Reading the code'")
    expect(page.locator(".tablet")).to_have_count(1)

    # Three presses, one after the other without a wait, undo the three actions.
    for _ in range(3):
        page.keyboard.press("Control+z")
    expect(status_tablet(page)).to_be_visible()
    expect(question).to_be_visible()
    expect(today.get_by_role("button", name="Contract: Today")).to_be_visible()
    expect(page.locator(".muted-paper")).to_have_count(0)
    expect_offers_nothing(undo_button(page), "Nothing to undo")
    expect_offers(redo_button(page), "Redo: mute 'Stuck on a question' for 1 day")
    page.keyboard.press("Control+z")  # with nothing to undo it does nothing
    expect_offers(redo_button(page), "Redo: mute 'Stuck on a question' for 1 day")

    page.keyboard.press("Control+Shift+z")
    expect(page.locator(".muted-paper")).to_contain_text("Stuck on a question")
    page.keyboard.press("Control+y")
    expect(today.get_by_role("button", name="Expand: Today")).to_be_visible()
    expect_offers(undo_button(page), "Undo: contract 'Today'")
    expect_offers(redo_button(page), "Redo: put away 'Reading the code'")

    # Cmd does the same, as on a Mac.
    page.keyboard.press("Meta+z")
    expect(today.get_by_role("button", name="Contract: Today")).to_be_visible()
    page.keyboard.press("Meta+Shift+z")
    expect(today.get_by_role("button", name="Expand: Today")).to_be_visible()

    # A new action discards what could have been redone.
    today.get_by_role("button", name="Expand: Today").click()
    expect_offers(undo_button(page), "Undo: expand 'Today'")
    expect_offers_nothing(redo_button(page), "Nothing to redo")
    page.keyboard.press("Control+y")
    expect(status_tablet(page)).to_be_visible()  # still on the desk: the put away wasn't redone
    assert [p.title for s in desk.view().sections for p in s.papers] == ["Today", "Reading the code"]


def test_ctrl_z_in_a_notes_text_undoes_the_typing_and_not_a_desk_action(page: sync_api.Page, desk: Desk, url: str) -> None:
    post(desk, "Reading the code", "First lead.")
    desk.write_note("# Today\n\nShip notes.")
    page.goto(url)
    status_tablet(page).get_by_role("button", name="Put away").click()
    expect_offers(undo_button(page), "Undo: put away 'Reading the code'")
    undos_and_redos: list[str] = []
    page.on("request", lambda request: undos_and_redos.append(request.url) if request.url.endswith(("/api/undo", "/api/redo")) else None)

    tablet(page, "Today").get_by_role("button", name="Edit: Today").click()
    textarea = page.locator("textarea")
    expect(textarea).to_be_focused()
    textarea.press_sequentially(" More.")
    expect(textarea).to_have_value("# Today\n\nShip notes. More.")
    textarea.press("Control+z")
    expect(textarea).to_have_value("# Today\n\nShip notes.")  # the typing is what's undone
    textarea.press("Control+Shift+z")
    expect(textarea).to_have_value("# Today\n\nShip notes. More.")
    textarea.press("Control+z")
    textarea.press("Control+y")
    expect(textarea).to_have_value("# Today\n\nShip notes. More.")

    # The desk's own action is as it was: the paper is still put away, and the server wasn't asked.
    poll(page)
    expect(status_tablet(page)).to_have_count(0)
    expect_offers(undo_button(page), "Undo: put away 'Reading the code'")
    assert undos_and_redos == []

    # The same goes for a new note's text.
    textarea.press("Control+Enter")
    expect(page.locator("textarea")).to_have_count(0)
    page.get_by_role("button", name="Write a note").click()
    page.locator("textarea").press_sequentially("Tomorrow")
    page.locator("textarea").press("Control+z")
    expect(page.locator("textarea")).to_have_value("")
    assert undos_and_redos == []

    # Out of the text box, the same key undoes the desk's last action.
    page.locator("textarea").press("Escape")
    expect(page.locator("textarea")).to_have_count(0)
    page.keyboard.press("Control+z")
    expect(status_tablet(page)).to_be_visible()
    assert [url.rsplit("/", 1)[1] for url in undos_and_redos] == ["undo"]


def test_an_action_is_confirmed_with_an_undo_and_the_confirmation_goes_away_by_itself(
    page: sync_api.Page, desk: Desk, url: str
) -> None:
    page.clock.install()  # the test moves the page's clock on, and waits for nothing
    post(desk, "Flame map legend", "The legend is drawn.", state="done")
    desk.write_note("# Today\n\nShip notes.")
    page.goto(url)
    expect(status_tablet(page)).to_be_visible()
    expect(confirmation(page)).to_be_hidden()

    status_tablet(page).get_by_role("button", name="Put away").click()
    expect(confirmation(page).locator(".confirmation-text")).to_have_text("Put away 'Flame map legend'")
    expect(confirmation(page)).to_have_role("status")
    undo_in_confirmation = confirmation(page).get_by_role("button")
    expect(undo_in_confirmation).to_have_text("Undo")
    expect(undo_in_confirmation).to_have_accessible_name("Undo: put away 'Flame map legend'")

    # It's one Shift+Tab from the undo button, and Enter presses it.
    undo_button(page).focus()
    page.keyboard.press("Shift+Tab")
    expect(undo_in_confirmation).to_be_focused()
    page.keyboard.press("Enter")
    expect(status_tablet(page)).to_be_visible()
    expect(confirmation(page)).to_be_hidden()
    expect_offers(redo_button(page), "Redo: put away 'Flame map legend'")

    # Each action's confirmation takes the place of the one before, and undo or redo takes it away.
    tablet(page, "Today").get_by_role("button", name="Contract: Today").click()
    expect(confirmation(page).locator(".confirmation-text")).to_have_text("Contracted 'Today'")
    status_tablet(page).get_by_role("button", name="Put away").click()
    expect(confirmation(page).locator(".confirmation-text")).to_have_text("Put away 'Flame map legend'")
    expect(confirmation(page).get_by_role("button")).to_have_count(1)
    page.keyboard.press("Control+z")
    expect(status_tablet(page)).to_be_visible()
    expect(confirmation(page)).to_be_hidden()

    # It stays while the keyboard is on it, and goes once it has been left alone for a while.
    status_tablet(page).get_by_role("button", name="Put away").click()
    expect(confirmation(page)).to_be_visible()
    page.mouse.move(0, 0)
    page.clock.fast_forward(CONFIRMATION_MS - 1000)
    expect(confirmation(page)).to_be_visible()
    undo_in_confirmation.focus()
    page.clock.fast_forward(CONFIRMATION_MS)
    expect(confirmation(page)).to_be_visible()
    undo_in_confirmation.blur()
    page.clock.fast_forward(CONFIRMATION_MS)
    expect(confirmation(page)).to_be_hidden()
    # The undo button still offers it.
    expect_offers(undo_button(page), "Undo: put away 'Flame map legend'")


def test_an_action_that_changes_nothing_is_confirmed_only_if_undo_is_about_that_paper(
    page: sync_api.Page, desk: Desk, url: str
) -> None:
    post(desk, "Flame map legend", "The legend is drawn.", state="done")
    desk.write_note("# Today\n\nShip notes.")
    page.goto(url)
    # The note is contracted in another window, and this one hasn't heard.
    desk.set_minimised(f"note:{note_id(desk, 'Today')}", True)
    # This window puts the legend away twice, as a double click would: the second changes nothing.
    put_away = status_tablet(page).get_by_role("button", name="Put away")
    put_away.dblclick()
    expect(status_tablet(page)).to_have_count(0)
    expect(confirmation(page).locator(".confirmation-text")).to_have_text("Put away 'Flame map legend'")
    page.keyboard.press("Control+z")
    expect(status_tablet(page)).to_be_visible()
    expect(confirmation(page)).to_be_hidden()

    # Contracting the note here changes nothing, and what undo would reverse is about another
    # paper: there's nothing to confirm.
    desk.put_away(PAPER_ID)
    with page.expect_response("**/api/papers/minimise"):
        tablet(page, "Today").get_by_role("button", name="Contract: Today").click()
    expect(tablet(page, "Today").get_by_role("button", name="Expand: Today")).to_be_visible()
    expect(confirmation(page)).to_be_hidden()
    expect_offers(undo_button(page), "Undo: put away 'Flame map legend'")


def test_undo_and_redo_are_drawn_at_once_and_held_changes_stay_held(page: sync_api.Page, desk: Desk, url: str) -> None:
    post(desk, "Reading the code", "First lead.")
    post(desk, "Other work", "Its lead.", task="other")
    page.goto(url)
    other = tablet(page, "Other work")
    other.evaluate("node => { node.dataset.mark = 'not rebuilt'; }")
    status_tablet(page).get_by_role("button", name="Put away").click()
    expect(status_tablet(page)).to_have_count(0)

    post(desk, "Other work, further on", "Second lead.", task="other")
    post(desk, "Brand new", "Its lead.", task="new")
    poll(page)
    expect_held(page, "Show 2 updates")

    # Undoing brings the paper back onto the desk at once. The two held changes stay held.
    page.keyboard.press("Control+z")
    expect(status_tablet(page)).to_be_visible()
    expect(page.locator(".muted-paper")).to_have_count(0)
    expect(page.locator(".tablet-title")).to_have_text(["Other work", "Reading the code"])
    expect(other).to_have_attribute("data-mark", "not rebuilt")
    expect_held(page, "Show 2 updates")

    # So does redoing.
    redo_button(page).click()
    expect(status_tablet(page)).to_have_count(0)
    expect(page.locator(".muted-paper")).to_contain_text("Reading the code")
    expect(page.locator(".tablet-title")).to_have_text(["Other work"])
    expect(other).to_have_attribute("data-mark", "not rebuilt")
    expect_held(page, "Show 2 updates")

    # An action in another window shows on the buttons at the next poll, without moving a paper.
    desk.undo()
    poll(page)
    expect_offers(redo_button(page), "Redo: put away 'Reading the code'")
    expect_offers_nothing(undo_button(page), "Nothing to undo")
    expect(status_tablet(page)).to_have_count(0)
    expect_held(page, "Show 3 updates")
    update_button(page).click()
    expect(page.locator(".tablet-title")).to_have_text(["Brand new", "Other work, further on", "Reading the code"])
    expect_up_to_date(page)


def test_with_a_server_from_before_the_action_log_the_page_has_no_undo(page: sync_api.Page, desk: Desk, url: str) -> None:
    def as_before_the_action_log(route: sync_api.Route) -> None:
        response = route.fetch()
        view = response.json()
        if isinstance(view, dict):
            view.pop("undo", None)
            view.pop("redo", None)
        route.fulfill(response=response, json=view)

    page.route("**/api/**", as_before_the_action_log)
    requests: list[str] = []
    page.on("request", lambda request: requests.append(request.url.rsplit("/", 1)[1]))
    post(desk, "Flame map legend", "The legend is drawn.", state="done")
    page.goto(url)
    expect(status_tablet(page)).to_be_visible()
    expect(page.locator(".undo-control")).to_be_hidden()
    expect_up_to_date(page)
    expect(page.locator(".zoom-control")).to_be_visible()

    # The actions work as they did, with no confirmation, and the keys ask the server for nothing.
    status_tablet(page).get_by_role("button", name="Put away").click()
    expect(status_tablet(page)).to_have_count(0)
    expect(confirmation(page)).to_be_hidden()
    page.keyboard.press("Control+z")
    page.keyboard.press("Control+Shift+z")
    page.keyboard.press("Control+y")
    poll(page)
    expect(status_tablet(page)).to_have_count(0)
    expect(page.locator(".undo-control")).to_be_hidden()
    assert "undo" not in requests and "redo" not in requests


def overlap(a: dict[str, float], b: dict[str, float]) -> bool:
    """Whether two boxes on the page share any area."""
    return (
        a["x"] < b["x"] + b["width"] and b["x"] < a["x"] + a["width"]
        and a["y"] < b["y"] + b["height"] and b["y"] < a["y"] + a["height"]
    )


@pytest.mark.parametrize("width", [390, 700, 1440])
def test_undo_and_redo_fit_in_the_corner_with_the_longest_labels(page: sync_api.Page, desk: Desk, url: str, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    long_headline = "A headline that takes all of the hundred and sixty characters a status update may have " * 2
    post(desk, long_headline[:160].strip(), "First lead.")
    post(desk, long_headline[:150].strip(), "Its lead.", task="other")
    page.goto(url)
    for paper in (status_tablet(page), tablet(page, "Its lead.")):
        paper.get_by_role("button", name="Put away").click()
        expect(paper).to_have_count(0)
    page.keyboard.press("Control+z")
    for task in ("one", "two"):
        post(desk, f"Stuck on question {task}", "Which way?", state=NEEDS_AN_ANSWER, task=task)
    poll(page)
    expect_held(page, "Show 2 updates, 2 need you")
    # Both buttons have a label that's cut short on the page, and whole in the button's name and tooltip.
    expect(undo_button(page)).to_have_accessible_name(f"Undo: put away '{long_headline[:160].strip()}'")
    expect(redo_button(page)).to_have_attribute("title", f"Redo: put away '{long_headline[:150].strip()}'")

    def expect_tidy(*controls: sync_api.Locator) -> None:
        boxes = [control.bounding_box() for control in controls]
        for box in boxes:
            assert box and box["x"] >= 8 and box["x"] + box["width"] <= width - 8, box
            assert box["y"] + box["height"] <= 800 - 8, box
        for position, box in enumerate(boxes):
            assert not any(overlap(box, other) for other in boxes[position + 1 :]), boxes
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")

    corner = (undo_button(page), redo_button(page), update_button(page), page.locator(".zoom-control"))
    expect_tidy(*corner)
    for button in (undo_button(page), redo_button(page)):
        assert (button.bounding_box() or {})["width"] >= 32  # still big enough to press

    # The confirmation of a long title sits above them, inside the window.
    tablet(page, "Its lead.").get_by_role("button", name="Put away").click()
    expect(confirmation(page)).to_be_visible()
    expect_tidy(confirmation(page), *corner)


# --- desk choices ---------------------------------------------------------------

PANE_ID = "w7:pF"
CHOICES = (
    "choices:\n  - Merge now\n  - Wait for Jon\n"
    '  - label: Something else\n    send: "Stop and wait; Peter will come to your pane."'
)
MERGE_NOW_LINE = '[desk] Peter chose "Merge now" on your status update fix-auth.'
BUSY = "Not delivered: able-crane is busy. Try again when it's waiting."


def post_choices(
    desk: Desk, headline: str = "Merge the fix?", choices: str = CHOICES, pane_id: str | None = PANE_ID, lead: str = "The fix is ready."
) -> None:
    """Post a status update that needs an answer and offers `choices`, with a TODO list and a section under them."""
    desk.post_status(
        f"---\nagent: able-crane\ntask: fix-auth\nstate: {NEEDS_AN_ANSWER}\n{choices}\n---\n"
        f"# {headline}\n\n{lead}\n\n- [x] Fix it\n- [ ] Merge it\n\n## Details\n\nThe detail of it.\n",
        fragments={}, attachments={}, expected=StatusKey("able-crane", "fix-auth"), tab_name="desk 1", pane_id=pane_id,
        agent_session_id="71810d70-5843-4b67-b681-c830bf33dde5",
    )


def desk_choice(page: sync_api.Page) -> sync_api.Locator:
    return status_tablet(page).locator(".desk-choice")


CHECKBOXES_AND_CHOICES = (
    "checkboxes:\n  - Codeowners change (PR 10301)\n  - label: Deploy kasli reset service (PR 455)\n    checked: true\n"
    'choices:\n  - label: Try and merge these\n    send: "Merge the ticked ones."\n  - None of these'
)


def test_checkboxes_are_ticked_and_sent_with_a_choice(page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str) -> None:
    post_choices(desk, choices=CHECKBOXES_AND_CHOICES)
    page.goto(url)
    expect(desk_choice(page).locator(".choice-caption")).to_have_text("Tick what you mean, then send able-crane one of these")
    codeowners = desk_choice(page).get_by_role("checkbox", name="Codeowners change (PR 10301)")
    kasli = desk_choice(page).get_by_role("checkbox", name="Deploy kasli reset service (PR 455)")
    # They start as the agent set them, above the buttons.
    expect(codeowners).not_to_be_checked()
    expect(kasli).to_be_checked()
    assert codeowners.bounding_box()["y"] < desk_choice(page).get_by_role("button", name="Try and merge these").bounding_box()["y"]

    codeowners.check()
    kasli.uncheck()
    # What's ticked and not sent yet is kept when the paper is drawn again.
    post_choices(desk, choices=CHECKBOXES_AND_CHOICES, lead="The fix is ready, and so is its test.")
    poll(page)
    update_button(page).click()
    expect(status_tablet(page)).to_contain_text("and so is its test")
    expect(codeowners).to_be_checked()
    expect(kasli).not_to_be_checked()

    # When the agent sets the checkboxes another way, they start afresh: his ticks were on the others.
    other_defaults = CHECKBOXES_AND_CHOICES.replace("  - Codeowners change (PR 10301)", "  - label: Codeowners change (PR 10301)\n    checked: true")
    post_choices(desk, choices=other_defaults)
    poll(page)
    update_button(page).click()
    expect(codeowners).to_be_checked()
    expect(kasli).to_be_checked()
    kasli.uncheck()

    desk_choice(page).get_by_role("button", name="Try and merge these").click()
    expect(choice_outcome(page)).to_have_text(re.compile(r'^You chose "Try and merge these" \u00b7 delivered \d+s ago$'))
    assert delivery.asked == [
        (
            PANE_ID,
            "[desk] Peter responded to your status update fix-auth.\n"
            "[x] Codeowners change (PR 10301)\n"
            "[ ] Deploy kasli reset service (PR 455)\n"
            "\n"
            'Peter chose "Try and merge these". Merge the ticked ones.',
        )
    ]
    # Once it's sent they say what was ticked, and can't be changed.
    for box, ticked in ((codeowners, True), (kasli, False)):
        expect(box).to_be_disabled()
        expect(box).to_be_checked(checked=ticked)
    page.reload()
    expect(codeowners).to_be_checked()
    expect(codeowners).to_be_disabled()


def choice(page: sync_api.Page, label: str) -> sync_api.Locator:
    return desk_choice(page).get_by_role("button", name=label, exact=True)


def choice_problem(page: sync_api.Page) -> sync_api.Locator:
    return desk_choice(page).locator(".choice-problem")


def choice_outcome(page: sync_api.Page) -> sync_api.Locator:
    return desk_choice(page).locator(".choice-outcome")


def test_pressing_a_choice_delivers_it_and_the_paper_says_what_was_chosen(
    page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str
) -> None:
    post_choices(desk)
    post(desk, "Other work", "Its first lead.", task="other")
    page.goto(url)
    expect(status_tablet(page).get_by_role("group", name="Send able-crane one of these: Merge the fix?")).to_be_visible()
    expect(desk_choice(page).locator(".choice-caption")).to_have_text("Send able-crane one of these")
    expect(desk_choice(page).get_by_role("button")).to_have_text(["Merge now", "Wait for Jon", "Something else"])
    for label in ("Merge now", "Wait for Jon", "Something else"):
        expect(choice(page, label)).to_be_enabled()
    # Each button says what pressing it types into the agent's pane.
    expect(choice(page, "Merge now")).to_have_attribute("title", MERGE_NOW_LINE)
    expect(choice(page, "Something else")).to_have_attribute("title", re.compile(r"fix-auth\. Stop and wait; Peter will come"))
    # And under the buttons the paper says, in the agent's own words, what a choice sends after its label.
    expect(desk_choice(page).locator(".choice-sends li")).to_have_text(
        ['"Something else" also sends: Stop and wait; Peter will come to your pane.']
    )
    expect(choice_problem(page)).to_be_hidden()
    expect(choice_outcome(page)).to_be_hidden()

    post(desk, "Other work, further on", "Its second lead.", task="other")
    poll(page)
    expect_held(page, "Show 1 update")

    choice(page, "Merge now").click()

    expect(choice_outcome(page)).to_have_text(re.compile(r'^You chose "Merge now" \u00b7 delivered \d+s ago$'))
    assert delivery.asked == [(PANE_ID, MERGE_NOW_LINE)]
    # One choice for each revision: the others can't be pressed, and the one chosen is marked.
    for label in ("Merge now", "Wait for Jon", "Something else"):
        expect(choice(page, label)).to_be_disabled()
    expect(desk_choice(page).locator('button[aria-pressed="true"]')).to_have_text(["Merge now"])
    expect(choice_problem(page)).to_be_hidden()
    expect(desk_choice(page)).to_be_focused()
    # It's drawn at once on that paper only: the other paper's change is still held.
    expect(tablet(page, "Other work")).to_contain_text("Its first lead.")
    expect_held(page, "Show 1 update")
    # A choice can't be undone, so it isn't confirmed with an "Undo" and undo has nothing to do.
    expect(confirmation(page)).to_be_hidden()
    expect_offers_nothing(undo_button(page), "Nothing to undo")

    # The time it tells keeps up, and a reload shows the same.
    at_first = choice_outcome(page).inner_text()
    poll(page)
    expect(choice_outcome(page)).not_to_have_text(at_first)
    page.reload()
    expect(choice_outcome(page)).to_have_text(re.compile(r'^You chose "Merge now" \u00b7 delivered \d+s ago$'))
    expect(choice(page, "Wait for Jon")).to_be_disabled()
    assert len(delivery.asked) == 1


def test_the_kick_button_is_beside_put_away_and_says_what_became_of_the_kick(
    page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str
) -> None:
    post_choices(desk)
    delivery.outcome = AgentNotWaiting("working")
    page.goto(url)
    actions = page.locator(".tablet .actions")
    kick = actions.get_by_role("button", name=re.compile("^Kick "))
    expect(actions.locator("button").last).to_have_text("Kick")  # after the mutes and "Put away"
    expect(kick).to_have_attribute("title", "Ask able-crane whether this is still how things are, and to post it again")

    # Every button that types into the agent's pane has the agent icon in its corner, an outline
    # until its press is delivered. "Put away" doesn't go to the agent, so it has none.
    expect(kick.locator("svg.to-agent-icon")).to_have_count(1)
    expect(choice(page, "Merge now").locator("svg.to-agent-icon")).to_have_count(1)
    expect(actions.get_by_role("button", name="Put away").locator("svg")).to_have_count(0)
    expect(kick).not_to_have_class(re.compile(r"\bis-delivered\b"))
    icon_box, kick_box = kick.locator("svg.to-agent-icon").bounding_box(), kick.bounding_box()
    assert icon_box and kick_box
    assert icon_box["x"] - kick_box["x"] < 5 and icon_box["y"] - kick_box["y"] < 5  # its top left corner
    kick.click()
    expect(actions.locator(".kick-problem")).to_have_text(BUSY)
    expect(kick).not_to_have_class(re.compile(r"\bis-delivered\b"))
    expect(actions.locator(".kick-outcome")).to_have_text(re.compile(r"^Tried to kick \d+s ago$"))
    expect(kick).to_be_enabled()
    expect(kick).to_be_focused()

    delivery.outcome = Delivered()
    kick.click()
    expect(actions.locator(".kick-outcome")).to_have_text(re.compile(r"^Kicked \d+s ago$"))
    expect(actions.locator(".kick-problem")).to_be_hidden()
    expect(kick).to_be_disabled()
    expect(actions.locator(".kick-status")).to_be_focused()  # the button can't hold the keyboard now
    expect(kick).to_have_class(re.compile(r"\bis-delivered\b"))  # its icon is filled
    assert [line for _, line in delivery.asked][1].startswith("[desk] Peter kicked your status update fix-auth:")
    # The choices are still his to press: a kick isn't a choice.
    expect(choice(page, "Merge now")).to_be_enabled()


def test_a_choice_that_is_not_delivered_says_why_and_can_be_pressed_again(
    page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str
) -> None:
    post_choices(desk)
    delivery.outcome = AgentNotWaiting("working")
    page.goto(url)

    choice(page, "Merge now").click()

    expect(choice_problem(page)).to_have_text(BUSY)
    expect(choice_outcome(page)).to_have_text(re.compile(r'^Tried "Merge now" \d+s ago$'))
    for label in ("Merge now", "Wait for Jon", "Something else"):
        expect(choice(page, label)).to_be_enabled()
    expect(desk_choice(page).locator('button[aria-pressed="true"]')).to_have_count(0)
    expect(choice(page, "Merge now")).to_be_focused()  # ready to be pressed again

    # The same again: the paper says the same, and can still be pressed.
    choice(page, "Merge now").click()
    expect(choice(page, "Merge now")).to_be_enabled()
    expect(choice_problem(page)).to_have_text(BUSY)
    assert len(delivery.asked) == 2

    delivery.outcome = Delivered()
    choice(page, "Wait for Jon").click()
    expect(choice_outcome(page)).to_have_text(re.compile(r'^You chose "Wait for Jon" \u00b7 delivered \d+s ago$'))
    expect(choice_problem(page)).to_be_hidden()
    expect(choice(page, "Merge now")).to_be_disabled()
    assert [line for _, line in delivery.asked][2] == '[desk] Peter chose "Wait for Jon" on your status update fix-auth.'


def test_a_choice_pressed_after_the_same_content_was_posted_again_is_delivered(
    page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str
) -> None:
    post_choices(desk)
    page.goto(url)
    expect(revision_label(page)).to_have_text("r1")
    status_tablet(page).evaluate("node => { node.dataset.mark = 'not rebuilt'; }")
    post_choices(desk)  # the agent says the same again
    poll(page)
    # The paper isn't rebuilt, and shows that it's at the new revision.
    expect(revision_label(page)).to_have_text("r2")
    expect(status_tablet(page)).to_have_attribute("data-mark", "not rebuilt")

    choice(page, "Merge now").click()

    # The choice is for the revision the paper shows, so it isn't refused as one from before the post.
    expect(choice_outcome(page)).to_have_text(re.compile(r'^You chose "Merge now" \u00b7 delivered \d+s ago$'))
    expect(choice_problem(page)).to_be_hidden()
    assert delivery.asked == [(PANE_ID, MERGE_NOW_LINE)]


def test_once_a_choice_is_typed_the_buttons_cannot_be_pressed_and_the_paper_says_to_look_at_the_pane(
    page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str
) -> None:
    post_choices(desk)
    delivery.outcome = NotConfirmed()
    page.goto(url)

    choice(page, "Merge now").click()

    expect(choice_problem(page)).to_have_text(
        "Typed into able-crane's pane, but desk couldn't confirm able-crane started on it. Look at its pane."
    )
    expect(choice_outcome(page)).to_have_text(re.compile(r'^Tried "Merge now" \d+s ago$'))
    # A second press would type the line into the pane again.
    for label in ("Merge now", "Wait for Jon", "Something else"):
        expect(choice(page, label)).to_be_disabled()
    expect(desk_choice(page).locator('button[aria-pressed="true"]')).to_have_count(0)
    expect(desk_choice(page)).to_be_focused()
    assert len(delivery.asked) == 1


def test_a_choice_works_from_the_keyboard_and_cannot_be_pressed_twice_while_it_is_delivered(
    page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str
) -> None:
    post_choices(desk)
    delivery.held.set()
    page.goto(url)
    # The choices come straight after the paper's corner button in the tab order.
    status_tablet(page).locator(".tablet-control").focus()
    page.keyboard.press("Tab")
    expect(choice(page, "Merge now")).to_be_focused()
    page.keyboard.press("Tab")
    expect(choice(page, "Wait for Jon")).to_be_focused()

    page.keyboard.press("Enter")

    # While herdr is asked, no choice can be pressed.
    expect(desk_choice(page)).to_have_class(re.compile("is-sending"))
    for label in ("Merge now", "Wait for Jon", "Something else"):
        expect(choice(page, label)).to_be_disabled()
    delivery.release()
    expect(choice_outcome(page)).to_have_text(re.compile(r'^You chose "Wait for Jon"'))
    expect(desk_choice(page)).not_to_have_class(re.compile("is-sending"))
    expect(desk_choice(page)).to_be_focused()
    assert [line for _, line in delivery.asked] == ['[desk] Peter chose "Wait for Jon" on your status update fix-auth.']


def test_choices_posted_outside_herdr_are_drawn_disabled_with_the_reason(page: sync_api.Page, desk: Desk, url: str) -> None:
    post_choices(desk, pane_id=None)
    page.goto(url)
    expect(desk_choice(page).get_by_role("button")).to_have_text(["Merge now", "Wait for Jon", "Something else"])
    for label in ("Merge now", "Wait for Jon", "Something else"):
        expect(choice(page, label)).to_be_disabled()
    expect(choice_problem(page)).to_have_text(
        "able-crane posted this outside herdr, so there's no pane to deliver a choice to."
    )


def test_a_choice_pressed_on_a_paper_that_is_behind_is_not_delivered_and_the_paper_shows_its_choices_now(
    page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str
) -> None:
    post_choices(desk)
    page.goto(url)
    expect(choice(page, "Merge now")).to_be_enabled()
    post_choices(desk, headline="Delete the branch?", choices="choices: [Delete the branch, Keep it]")
    poll(page)
    expect_held(page, "Show 1 update, 1 needs you")
    expect(choice(page, "Merge now")).to_be_enabled()  # the paper still shows what it showed

    choice(page, "Merge now").click()

    expect(status_tablet(page).locator(".tablet-title")).to_have_text("Delete the branch?")
    expect(desk_choice(page).get_by_role("button")).to_have_text(["Delete the branch", "Keep it"])
    expect(choice_problem(page)).to_have_text(
        'Not delivered: able-crane posted again after it offered "Merge now". These are its choices now.'
    )
    expect_up_to_date(page)
    assert delivery.asked == []
    choice(page, "Keep it").click()
    expect(choice_outcome(page)).to_have_text(re.compile(r'^You chose "Keep it"'))
    assert delivery.asked == [(PANE_ID, '[desk] Peter chose "Keep it" on your status update fix-auth.')]


def test_an_earlier_revision_shows_what_was_chosen_on_it_and_does_not_offer_its_choices(
    page: sync_api.Page, desk: Desk, url: str
) -> None:
    post_choices(desk)
    desk.choose(PAPER_ID, 1, "Merge now")
    post(desk, "Merged", "All done.", state="done")
    page.goto(url)
    expect(status_tablet(page).locator(".tablet-title")).to_have_text("Merged")
    expect(desk_choice(page)).to_have_count(0)

    status_tablet(page).get_by_role("button", name="Go back one revision").click()

    expect(revision_label(page)).to_have_text("r1 of 2")
    expect(status_tablet(page).locator(".tablet-title")).to_have_text("Merge the fix?")
    expect(choice_outcome(page)).to_have_text(re.compile(r'^You chose "Merge now" \u00b7 delivered \d+s ago$'))
    expect(desk_choice(page).get_by_role("button")).to_have_count(0)
    expect(desk_choice(page).locator(".choice-caption")).to_have_count(0)


def test_with_a_server_from_before_desk_choices_the_page_draws_the_paper_without_them(
    page: sync_api.Page, desk: Desk, url: str
) -> None:
    def as_before_desk_choices(route: sync_api.Route) -> None:
        response = route.fetch()
        view = response.json()
        papers = [paper for section in view.get("sections", []) for paper in section["papers"]] if "sections" in view else [view]
        for paper in papers:
            paper.pop("desk_choice", None)
            paper.get("volatile", {}).pop("choice_outcome_label", None)
        route.fulfill(response=response, json=view)

    page.route("**/api/**", as_before_desk_choices)
    post_choices(desk)
    page.goto(url)
    expect(status_tablet(page)).to_contain_text("The fix is ready.")
    expect(status_tablet(page).locator(".paper-note")).to_have_text("Needs your answer: Merge now?")
    expect(page.locator(".desk-choice")).to_have_count(0)
    # The rest of the paper works as it did.
    post_choices(desk, headline="Still waiting", choices="choices: [Yes please]")
    poll(page)
    expect_held(page, "Show 1 update, 1 needs you")
    update_button(page).click()
    expect(status_tablet(page).locator(".tablet-title")).to_have_text("Still waiting")
    expect(status_tablet(page).locator(".freshness-text")).to_have_text(re.compile("^asked "))
    status_tablet(page).get_by_role("button", name="Go back one revision").click()
    expect(revision_label(page)).to_have_text("r1 of 2")
    expect(status_tablet(page).locator(".tablet-title")).to_have_text("Merge the fix?")
    expect(page.locator(".desk-choice")).to_have_count(0)
    status_tablet(page).get_by_role("button", name="Show the latest revision").click()
    status_tablet(page).get_by_role("button", name="Put away").click()
    expect(status_tablet(page)).to_have_count(0)


@pytest.mark.parametrize("width", [390, 1440])
def test_the_desk_choice_sits_under_the_lead_and_fits_the_paper(
    page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str, width: int
) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    # The most a desk choice can hold: six choices, each with the longest label.
    labels = [(f"{n} " + "a long label " * 5)[:59] + "." for n in range(1, 7)]
    assert all(len(label) == 60 for label in labels)
    # Two of them send the most a choice can: 500 characters, one of them with nowhere to break.
    send_texts = ["Then stop and wait for Peter. " * 16 + "Do nothing else now.", "x" * 500]
    assert all(len(send_text) == 500 for send_text in send_texts)
    choices = "".join(f'\n  - "{label}"' for label in labels[2:]) + "".join(
        f'\n  - label: "{label}"\n    send: "{send_text}"' for label, send_text in zip(labels, send_texts)
    )
    post_choices(desk, choices="choices:" + choices)
    delivery.outcome = AgentNotWaiting("working")
    page.goto(url)
    expect(desk_choice(page).get_by_role("button")).to_have_count(6)
    desk_choice(page).get_by_role("button").first.click()
    expect(choice_problem(page)).to_have_text(BUSY)

    def box(locator: sync_api.Locator) -> dict[str, float]:
        found = locator.bounding_box()
        assert found
        return found

    paper, menu = box(status_tablet(page)), box(desk_choice(page))
    lead, todos = box(status_tablet(page).locator(".status-lead")), box(status_tablet(page).locator(".disclosure").first)
    put_away = box(status_tablet(page).get_by_role("button", name="Put away"))
    # Under the lead, above the TODO list and well above desk's own controls.
    assert lead["y"] + lead["height"] <= menu["y"]
    assert menu["y"] + menu["height"] <= todos["y"] <= put_away["y"]
    for button in desk_choice(page).get_by_role("button").all():
        found = box(button)
        assert found["height"] >= put_away["height"]  # as easy to press as desk's own buttons
        assert paper["x"] <= found["x"] and found["x"] + found["width"] <= paper["x"] + paper["width"]
    # What the two choices send is listed whole under the buttons, inside the paper.
    sends = desk_choice(page).locator(".choice-sends li")
    expect(sends).to_have_count(2)
    expect(sends.nth(1)).to_contain_text("x" * 500)
    row = box(desk_choice(page).locator(".choices"))
    for send in sends.all():
        found = box(send)
        assert row["y"] + row["height"] <= found["y"]
        assert paper["x"] <= found["x"] and found["x"] + found["width"] <= paper["x"] + paper["width"]
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


# --- low priority -------------------------------------------------------------

LOW_PRIORITY_CHOICES = f"{CHOICES}\npriority: low"


def low_priority_area(page: sync_api.Page) -> sync_api.Locator:
    return page.locator('.area[data-section="low_priority"]')


def priority_label(page: sync_api.Page) -> sync_api.Locator:
    return status_tablet(page).locator(".priority.low")


@pytest.mark.parametrize("width", [390, 1440])
def test_a_low_priority_update_is_a_labelled_line_across_the_bottom_of_the_desk_that_opens_and_works(
    page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str, width: int
) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    post_choices(desk, headline="Consider the option D flow, which is an idea for whenever you have time", choices=LOW_PRIORITY_CHOICES)
    post(desk, "Other work", "Its lead.", task="other")
    page.goto(url)

    def box(locator: sync_api.Locator) -> dict[str, float]:
        found = locator.bounding_box()
        assert found
        return found

    # The section is the last one, below "Agents at work", and as wide as the desk.
    expect(low_priority_area(page).locator(".area-title")).to_have_text("Low priority")
    expect(status_tablet(page)).to_be_visible()  # the desk is drawn, so it can be measured
    assert page.locator(".area").evaluate_all("areas => areas.map(area => area.dataset.section)")[-1] == "low_priority"
    area, agents, surface = box(low_priority_area(page)), box(page.locator('.area[data-section="agents"]')), box(page.locator("#surface"))
    assert agents["y"] + agents["height"] <= area["y"]
    assert abs(area["width"] - surface["width"]) < 1
    # Its paper is one line, with its priority label, and the papers that need Peter don't count it.
    expect(low_priority_area(page).locator(".tablet")).to_have_count(1)
    expect(status_tablet(page)).not_to_contain_class("is-open")
    expect(priority_label(page)).to_have_text("Low priority")
    expect(priority_label(page)).to_be_visible()
    expect(status_tablet(page).locator(".priority.urgent, .priority.important")).to_have_count(0)
    expect(page).to_have_title("Desk")
    paper, label = box(status_tablet(page)), box(priority_label(page))
    assert paper["height"] < 60
    assert paper["x"] <= label["x"] and label["x"] + label["width"] <= paper["x"] + paper["width"]

    status_tablet(page).get_by_role("button", name=re.compile("^Expand: Consider the option D flow")).click()

    # Open, its priority list says "Low" in the label's place, and it's still in "Low priority".
    # It has "Put away" and no mute controls.
    expect(status_tablet(page)).to_contain_class("is-open")
    expect(low_priority_area(page).locator(".tablet")).to_have_count(1)
    expect(priority_label(page)).to_be_hidden()
    expect(status_tablet(page).locator(".priority-control select")).to_have_value("low")
    expect(status_tablet(page).locator(".paper-note")).to_have_text("Needs your answer: Merge now?")
    expect(status_tablet(page).get_by_role("button", name="Put away")).to_be_visible()
    expect(status_tablet(page).locator(".mute-control")).to_have_count(0)
    # The page doesn't scroll sideways.
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    # Its choices are delivered like any other paper's.
    choice(page, "Merge now").click()
    expect(choice_outcome(page)).to_have_text(re.compile(r'^You chose "Merge now" \u00b7 delivered \d+s ago$'))
    assert delivery.asked == [(PANE_ID, MERGE_NOW_LINE)]

    # Peter's choice to open it is kept, and undo contracts it again.
    page.reload()
    expect(status_tablet(page)).to_contain_class("is-open")
    undo_button(page).click()
    expect(status_tablet(page)).not_to_contain_class("is-open")
    expect(priority_label(page)).to_be_visible()


def test_a_held_low_priority_update_is_not_counted_as_needing_peter(page: sync_api.Page, desk: Desk, url: str) -> None:
    page.goto(url)
    expect(low_priority_area(page).locator(".empty")).to_have_text("Nothing here.")
    post_choices(desk, choices=LOW_PRIORITY_CHOICES)
    poll(page)
    expect_held(page, "Show 1 update")
    expect(page).to_have_title("Desk")
    post(desk, "Which one?", "Its lead.", state=NEEDS_AN_ANSWER, task="other")
    poll(page)
    expect_held(page, "Show 2 updates, 1 needs you")
    expect(page).to_have_title("(1) Desk")
    update_button(page).click()
    expect(low_priority_area(page).locator(".tablet-title")).to_have_text(["Merge the fix?"])
    expect(page.locator('.area[data-section="needs_me"] .tablet-title')).to_have_text(["Which one?"])
    expect(low_priority_area(page).locator(".empty")).to_have_count(0)


def test_with_a_server_from_before_priorities_the_page_draws_no_low_priority_section_and_no_priority_label(
    page: sync_api.Page, desk: Desk, url: str
) -> None:
    def as_before_priorities(route: sync_api.Route) -> None:
        response = route.fetch()
        view = response.json()
        view["sections"] = [section for section in view["sections"] if section["id"] != "low_priority"]
        for section in view["sections"]:
            for paper in section["papers"]:
                del paper["priority_label"]
        route.fulfill(response=response, json=view)

    page.route(re.compile(r"/api/(desk|look)$"), as_before_priorities)
    post(desk, "Tests in progress", "Its lead.")
    page.goto(url)
    expect(status_tablet(page)).to_contain_text("Its lead.")
    expect(low_priority_area(page)).to_have_count(0)
    expect(page.locator(".priority")).to_have_count(0)


# --- the priority Peter chooses ---------------------------------------------------


def priority_list(page: sync_api.Page) -> sync_api.Locator:
    return status_tablet(page).locator(".priority-control select")


@pytest.mark.parametrize("width", [390, 1440])
def test_peter_chooses_a_status_updates_priority_from_a_list_beside_its_corner_button(
    page: sync_api.Page, desk: Desk, url: str, width: int
) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    post(desk, "Draft stops deploying the orchestrator stack to four systems; three loose ends are left", "Its lead.")
    post(desk, "Other work", "Its lead.", task="other")
    page.goto(url)

    def box(locator: sync_api.Locator) -> dict[str, float]:
        found = locator.bounding_box()
        assert found
        return found

    def area_of_paper() -> str:
        return status_tablet(page).evaluate("tablet => tablet.closest('.area').dataset.section")

    # The list is on the open paper, on the line of the corner button and just before it, and reads "Normal".
    expect(priority_list(page)).to_have_accessible_name(re.compile("^Priority: Draft stops deploying"))
    expect(priority_list(page)).to_have_value("normal")
    assert priority_list(page).locator("option").all_text_contents() == ["Urgent", "Normal", "Low"]
    assert priority_list(page).locator("option").evaluate_all("options => options.map(o => o.ariaLabel)") == ["Urgent", "Normal", "Low priority"]
    # The line has room for it: the chip beside the kind isn't cut short.
    assert status_tablet(page).locator(".chip").evaluate("chip => chip.scrollWidth <= chip.clientWidth")
    control, corner = box(page.locator(f'.tablet[data-paper-id="{PAPER_ID}"] .priority-control')), box(status_tablet(page).locator(".tablet-control"))
    assert not overlap(control, corner)
    assert 0 <= corner["x"] - (control["x"] + control["width"]) < 16
    assert corner["y"] <= control["y"] and control["y"] + control["height"] <= corner["y"] + corner["height"]
    assert not overlap(control, box(status_tablet(page).locator(".tablet-title")))
    assert area_of_paper() == "agents"

    # Urgent: the paper moves to "Needs me" straight away, flagged, and the list reads "Urgent".
    priority_list(page).select_option("urgent")
    expect(status_tablet(page).locator(".priority.urgent")).to_have_text("URGENT")
    assert area_of_paper() == "needs_me"
    expect(priority_list(page)).to_have_value("urgent")
    expect(priority_list(page)).to_be_focused()
    expect(confirmation(page)).to_contain_text("Made 'Draft stops deploying")
    expect(page).to_have_title("(1) Desk")
    assert not overlap(box(status_tablet(page).locator(".priority.urgent")), box(priority_list(page)))
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")

    # Low priority: it's one line across the bottom of the desk, with its label and no list.
    priority_list(page).select_option("low")
    expect(status_tablet(page)).not_to_contain_class("is-open")
    assert area_of_paper() == "low_priority"
    expect(status_tablet(page).locator(".priority.low")).to_have_text("Low priority")
    expect(priority_list(page)).to_have_count(0)
    expect(status_tablet(page).locator(".tablet-control")).to_be_focused()
    expect(page).to_have_title("Desk")
    # The other paper has its own list, and nothing happened to it.
    expect(tablet(page, "Other work").locator(".priority-control select")).to_have_value("normal")

    # Opened, it has the list again, reading "Low", so its label isn't shown as well. Undo, twice, makes it urgent again.
    status_tablet(page).locator(".tablet-control").click()
    expect(priority_list(page)).to_have_value("low")
    expect(status_tablet(page).locator(".priority.low")).to_be_hidden()
    undo_button(page).click()
    undo_button(page).click()
    expect(priority_list(page)).to_have_value("urgent")
    assert area_of_paper() == "needs_me"

    # It's kept: a reload shows the same.
    page.reload()
    expect(priority_list(page)).to_have_value("urgent")


def test_a_pull_request_a_note_and_an_earlier_revision_have_no_priority_list(page: sync_api.Page, desk: Desk, url: str) -> None:
    post(desk, "First", "Its lead.")
    post(desk, "Second", "Its lead.")
    desk.write_note("# Today")
    page.goto(url)
    expect(priority_list(page)).to_have_count(1)
    expect(page.locator(".priority-control")).to_have_count(1)
    status_tablet(page).locator(".revision-back").click()
    expect(status_tablet(page)).to_contain_text("First")
    expect(priority_list(page)).to_have_count(0)


# --- marks: text Peter highlights on a status update ------------------------------

MARKED_DOC = (
    "# Flame map legend\n\n"
    "Check the legend &amp; the colours, `a < b` and 😀 too.\n\n"
    "## What changed\n\n"
    "The flame map uses *the same duration buckets* as the trace view.\n\n"
    "- one\n- two\n\n"
    '<svg viewBox="0 0 10 10"><text x="1" y="5">in svg</text></svg>\n\n'
    "After the picture.\n"
)
EXPLAIN_LINE = (
    "[desk] Peter asked you to explain part of your status update fix-auth (r1): "
    '"the same duration buckets". Explain it in chat. Don\'t post a status update for it.'
)


def post_marked(desk: Desk, pane_id: str | None = PANE_ID) -> None:
    desk.post_status(
        f"---\nagent: able-crane\ntask: fix-auth\nstate: working\n---\n{MARKED_DOC}",
        fragments={}, attachments={}, expected=StatusKey("able-crane", "fix-auth"), tab_name="desk 1", pane_id=pane_id,
        agent_session_id="71810d70-5843-4b67-b681-c830bf33dde5",
    )


def open_what_changed(page: sync_api.Page) -> None:
    status_tablet(page).locator("summary", has_text="What changed").click()


def select_text(page: sync_api.Page, text: str) -> None:
    """Select the first copy of `text` in the status update's lead or blocks, as Peter would with the mouse."""
    expect(status_tablet(page)).to_be_visible()
    found = page.evaluate(
        """(text) => {
            for (const part of document.querySelectorAll('[data-mark-part]')) {
                const walker = document.createTreeWalker(part, NodeFilter.SHOW_TEXT);
                for (let node = walker.nextNode(); node; node = walker.nextNode()) {
                    const at = node.data.indexOf(text);
                    if (at < 0) continue;
                    const range = document.createRange();
                    range.setStart(node, at);
                    range.setEnd(node, at + text.length);
                    const selection = document.getSelection();
                    selection.removeAllRanges();
                    selection.addRange(range);
                    return true;
                }
            }
            return false;
        }""",
        text,
    )
    assert found, f"no {text!r} on the page"


def mark_float(page: sync_api.Page) -> sync_api.Locator:
    return page.locator("body > .float")


def test_the_page_counts_the_same_characters_as_the_server(page: sync_api.Page, desk: Desk, url: str) -> None:
    from desk.marking import text_of

    post_marked(desk)
    page.goto(url)
    open_what_changed(page)
    (paper,) = papers_in(desk, "agents")
    texts = page.evaluate(
        """() => [...document.querySelectorAll('[data-mark-part]')].map((part) => {
            const range = document.createRange();
            range.selectNodeContents(part);
            return [part.dataset.markPart, range.toString()];
        })"""
    )
    assert texts == [["lead", text_of(paper.lead_html)], ["0", text_of(paper.blocks[0].html)]]


def test_explain_in_chat_marks_the_text_and_sends_it_to_the_agent(
    page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str
) -> None:
    post_marked(desk)
    page.goto(url)
    open_what_changed(page)
    select_text(page, "the same duration buckets")

    toolbar = mark_float(page)
    expect(toolbar).to_have_attribute("role", "group")
    expect(toolbar.get_by_role("button")).to_have_text(["Explain in chat", "Below my pay grade"])
    # It's above the selected text, and nothing on the paper moved.
    selected = page.evaluate("(() => { const r = document.getSelection().getRangeAt(0).getClientRects()[0]; return r.top; })()")
    box = toolbar.bounding_box()
    assert box is not None and box["y"] + box["height"] <= selected

    toolbar.get_by_role("button", name="Explain in chat").click()

    expect(toolbar).to_have_text("Sent to able-crane's chat")
    expect(toolbar).to_have_class(re.compile(r"\bis-sent\b"))
    assert delivery.asked == [(PANE_ID, EXPLAIN_LINE)]
    mark = status_tablet(page).locator("mark.chat-mark")
    expect(mark).to_have_text("the same duration buckets")
    expect(mark.locator("svg.mark-icon")).to_have_count(1)
    # The receipt goes by itself.
    expect(toolbar).to_be_hidden(timeout=8000)

    # Pressing the mark says what it is, and what became of it.
    mark.click()
    expect(toolbar).to_contain_text(re.compile(r"Explain in chat · r1 · today \d\d:\d\d"))
    expect(toolbar).to_contain_text("Sent to able-crane's chat")
    expect(toolbar.get_by_role("button")).to_have_text(["Add comment", "Remove mark from paper"])
    page.keyboard.press("Escape")
    expect(toolbar).to_be_hidden()

    # It's kept: a reload draws it again.
    page.reload()
    open_what_changed(page)
    expect(status_tablet(page).locator("mark.chat-mark")).to_have_text("the same duration buckets")


def test_an_explanation_that_is_not_delivered_can_be_tried_again(
    page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str
) -> None:
    post_marked(desk)
    page.goto(url)
    delivery.outcome = AgentNotWaiting("working")
    select_text(page, "the colours")
    mark_float(page).get_by_role("button", name="Explain in chat").click()

    expect(mark_float(page)).to_contain_text(BUSY)
    expect(mark_float(page)).to_have_class(re.compile(r"\bis-failed\b"))
    delivery.outcome = Delivered()
    mark_float(page).get_by_role("button", name="Try again").click()
    expect(mark_float(page)).to_have_text("Sent to able-crane's chat")
    assert len(delivery.asked) == 2


def test_below_my_pay_grade_marks_the_text_and_takes_a_comment(
    page: sync_api.Page, desk: Desk, delivery: FakeDelivery, url: str
) -> None:
    post_marked(desk)
    page.goto(url)
    select_text(page, "the legend")
    mark_float(page).get_by_role("button", name="Below my pay grade").click()

    comment = mark_float(page).get_by_role("textbox", name="Why (optional)")
    expect(comment).to_be_focused()
    expect(mark_float(page)).to_contain_text("Enter saves · Esc closes · kept for the retro")
    mark = status_tablet(page).locator("mark.pay-grade-mark")
    expect(mark).to_have_text("the legend")
    page.keyboard.type("Only if it changes what I review")
    page.keyboard.press("Enter")
    expect(mark_float(page)).to_be_hidden()
    assert delivery.asked == []  # nothing is sent to the agent

    # From the keyboard: the mark can be reached, pressed, and left again.
    mark = status_tablet(page).locator("mark.pay-grade-mark")
    expect(mark).to_be_focused()
    page.keyboard.press("Enter")
    expect(mark_float(page)).to_contain_text("Only if it changes what I review")
    expect(mark_float(page).get_by_role("button", name="Edit comment")).to_be_focused()
    page.keyboard.press("Escape")
    expect(mark).to_be_focused()

    mark.click()
    mark_float(page).get_by_role("button", name="Remove mark").click()
    expect(status_tablet(page).locator("mark")).to_have_count(0)
    texts = [line.text for line in desk.history(10).latest]
    assert texts == [
        "Removed the mark on “the legend” from 'Flame map legend' (r1)",
        "Commented on “the legend” on 'Flame map legend': \"Only if it changes what I review\"",
        "Marked “the legend” on 'Flame map legend' (r1) as below my pay grade",
        "Looked at the desk",
    ]


def test_explain_in_chat_cant_be_pressed_for_an_agent_outside_herdr(page: sync_api.Page, desk: Desk, url: str) -> None:
    post_marked(desk, pane_id=None)
    page.goto(url)
    select_text(page, "the legend")
    explain = mark_float(page).get_by_role("button", name="Explain in chat")
    expect(explain).to_be_disabled()
    expect(explain).to_have_attribute("title", "able-crane posted this outside herdr, so there's no pane to send it to.")
    expect(mark_float(page).get_by_role("button", name="Below my pay grade")).to_be_enabled()


def test_text_that_is_already_marked_or_in_a_picture_cant_be_marked_again(page: sync_api.Page, desk: Desk, url: str) -> None:
    post_marked(desk)
    page.goto(url)
    open_what_changed(page)
    select_text(page, "in svg")
    page.mouse.move(0, 0)
    expect(mark_float(page)).to_be_hidden()

    select_text(page, "the same duration buckets")
    mark_float(page).get_by_role("button", name="Below my pay grade").click()
    expect(mark_float(page).get_by_role("textbox")).to_be_focused()
    page.keyboard.press("Escape")
    expect(mark_float(page)).to_be_hidden()
    select_text(page, "duration")
    expect(mark_float(page)).to_have_text("Part of that is already marked")


def test_marking_a_paper_whose_newer_revision_is_held_keeps_it_at_the_revision_marked(
    page: sync_api.Page, desk: Desk, url: str
) -> None:
    post_marked(desk)
    page.goto(url)
    expect(status_tablet(page)).to_be_visible()
    desk.post_status(
        f"---\nagent: able-crane\ntask: fix-auth\nstate: working\n---\n{MARKED_DOC}\nSomething new.\n",
        fragments={}, attachments={}, expected=StatusKey("able-crane", "fix-auth"), tab_name="desk 1", pane_id=PANE_ID,
        agent_session_id="71810d70-5843-4b67-b681-c830bf33dde5",
    )
    poll(page)
    expect_held(page, "Show 1 update")

    select_text(page, "the legend")
    mark_float(page).get_by_role("button", name="Below my pay grade").click()

    expect(mark_float(page).get_by_role("textbox", name="Why (optional)")).to_be_focused()
    expect(status_tablet(page).locator("mark.pay-grade-mark")).to_have_text("the legend")
    expect(revision_label(page)).to_have_text("r1 of 2")


# --- a picture shown bigger ------------------------------------------------------

# A 1x1 PNG.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def test_pressing_a_picture_shows_it_bigger_and_a_press_or_escape_closes_it(
    page: sync_api.Page, desk: Desk, url: str
) -> None:
    desk.post_status(
        "---\nagent: able-crane\ntask: fix-auth\nstate: working\nattach: {shot: shot.png}\n---\n"
        "# Auth test fixed\n\nHere it is.\n\n{{shot}}\n",
        fragments={}, attachments={"shot": UploadedFile("shot.png", PNG)}, expected=StatusKey("able-crane", "fix-auth"),
        tab_name=None, pane_id=None, agent_session_id=None,
    )
    page.set_viewport_size({"width": 1200, "height": 800})
    page.goto(url)
    viewer = page.get_by_role("dialog", name="Picture")
    expect(viewer).to_be_hidden()

    status_tablet(page).locator(".rich img").click()
    expect(viewer).to_be_visible()
    # Scaled up to fit the window: 800 high, less the room left around it.
    box = viewer.locator("img").bounding_box()
    assert box is not None and 700 <= box["height"] <= 800

    page.keyboard.press("Escape")
    expect(viewer).to_be_hidden()
    status_tablet(page).locator(".rich img").click()
    expect(viewer).to_be_visible()
    page.mouse.click(10, 10)
    expect(viewer).to_be_hidden()
