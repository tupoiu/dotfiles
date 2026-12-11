"""Browser tests for the diffweb pages: the behaviour that lives in the page
scripts, which neither pytest's TestClient nor `bun test` can run.

The server runs in-process on a free port, and Chromium drives it. The tests
skip without the built page scripts (poe diffweb-build) or without the browser
(`uv run playwright install chromium`).
"""

from __future__ import annotations

import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
import uvicorn
import yaml

from diffweb import app as app_module
from diffweb import gitio
from diffweb.config import DiffwebConfig, load_config
from test_diffweb import world  # noqa: F401 - a fixture
from test_diffweb_pr import author, end_the_look, fake_gh, push_another, write_config  # noqa: F401 - fixtures

sync_api = pytest.importorskip("playwright.sync_api")

BUNDLE = Path(__file__).parent.parent / "diffweb" / "static" / "dist" / "worktree.js"
pytestmark = pytest.mark.skipif(not BUNDLE.exists(), reason="needs the built page scripts (poe diffweb-build)")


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
def lazy_config(world: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> DiffwebConfig:  # noqa: F811
    """Every diff loads file by file. No live reload, so the test alone starts renders."""
    cfg_path = tmp_path / "diffweb.yaml"
    cfg_path.write_text(
        yaml.safe_dump(
            {
                "roots": [f"{world['root']}/proj"],
                "state_db": str(tmp_path / "state.db"),
                "profile_log": str(tmp_path / "profiles.jsonl"),
                "pr_cache": str(tmp_path / "prs"),
                "features": {"structural": False, "live_reload": False, "pr_links": False},
                "limits": {"max_inline_files": 0},
            }
        )
    )
    monkeypatch.setenv("DIFFWEB_CONFIG", str(cfg_path))
    return load_config()


@contextmanager
def serving() -> Iterator[str]:
    """diffweb on a free port, with whatever config $DIFFWEB_CONFIG names."""
    app_module.reset_for_tests()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    srv = uvicorn.Server(uvicorn.Config(app_module.app, log_level="warning"))
    thread = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not srv.started:
        if not thread.is_alive():
            raise RuntimeError("diffweb did not start")
        threading.Event().wait(0.01)
    yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    srv.should_exit = True
    thread.join(5)
    app_module.reset_for_tests()


@pytest.fixture
def server(lazy_config: DiffwebConfig) -> Iterator[str]:
    with serving() as url:
        yield url


@pytest.fixture
def pr_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_gh: Path, author: Path  # noqa: F811
) -> Iterator[str]:
    """diffweb with pull request 7 of acme/widgets behind a fake gh (see test_diffweb_pr)."""
    write_config(tmp_path, monkeypatch, fake_gh)
    with serving() as url:
        yield url


def test_a_stale_lazy_load_does_not_add_files_to_a_newer_render(
    browser: sync_api.Browser, server: str, lazy_config: DiffwebConfig, world: dict[str, Path]  # noqa: F811
) -> None:
    """A render that a newer render replaced stops, and draws nothing more.

    The first render's first per-file load is held. While it is held, c.txt is
    deleted and a second render runs to the end. Then the held load is let go.
    Before the fix, the first render then went on through its own file list
    and added b.txt to the page a second time.
    """
    wt = next(w for w in gitio.discover(lazy_config) if w.name == "proj")
    page = browser.new_page()
    held: list[tuple[sync_api.Route, sync_api.APIResponse]] = []

    def hold_first_file_load(route: sync_api.Route) -> None:
        if "files=" in route.request.url and not held:
            held.append((route, route.fetch()))
        else:
            route.continue_()

    page.route("**/api/w/*/diff?*", hold_first_file_load)
    page.goto(f"{server}/w/{wt.id}")
    page.wait_for_function("() => document.querySelector('#diff') !== null")
    while not held:
        page.wait_for_timeout(10)

    (world["repo"] / "c.txt").unlink()
    page.dispatch_event("#start", "change")  # the second render, as live reload would start it
    page.wait_for_function(
        "() => document.querySelectorAll('#diff [data-path]').length === 2"
        " && document.querySelector('#status').textContent === ''"
    )

    route, response = held[0]
    route.fulfill(response=response)
    # Before the fix, the first render now loads b.txt and c.txt again.
    page.wait_for_timeout(300)

    paths = page.eval_on_selector_all("#diff [data-path]", "els => els.map(e => e.dataset.path)")
    assert paths == ["a.txt", "b.txt"]
    assert page.text_content("#summary").startswith("2 files")
    page.close()


@pytest.mark.parametrize("max_inline_files", [300, 0], ids=["whole", "lazy"])
def test_emphasised_files_come_first(
    browser: sync_api.Browser, server: str, lazy_config: DiffwebConfig, max_inline_files: int, tmp_path: Path
) -> None:
    """git lists a.txt, b.txt, c.txt; with c.txt emphasised, it is drawn first."""
    cfg_path = tmp_path / "diffweb.yaml"
    data = yaml.safe_load(cfg_path.read_text())
    data["limits"] = {"max_inline_files": max_inline_files}
    data["emphasis"] = [{"label": "watch", "paths": ["c.txt"], "color": "teal"}]
    cfg_path.write_text(yaml.safe_dump(data))
    app_module.reset_for_tests()  # the server reads the new config on its next request

    wt = next(w for w in gitio.discover(lazy_config) if w.name == "proj")
    page = browser.new_page()
    page.goto(f"{server}/w/{wt.id}")
    page.wait_for_function("() => document.querySelectorAll('#diff [data-path]').length === 3")
    paths = page.eval_on_selector_all("#diff [data-path]", "els => els.map(e => e.dataset.path)")
    assert paths == ["c.txt", "a.txt", "b.txt"]
    if max_inline_files:  # the file list only exists when the diff is drawn whole
        listed = page.eval_on_selector_all(".dw-file-list li a", "els => els.map(e => e.textContent)")
        assert listed == ["c.txt", "a.txt", "b.txt"]
    page.close()



DRAWN = "() => document.querySelectorAll('#diff [data-path]').length === %d && document.querySelector('#status').textContent === ''"


def drawn_paths(page: sync_api.Page) -> list[str]:
    return page.eval_on_selector_all("#diff [data-path]", "els => els.map(e => e.dataset.path)")


def test_the_pr_page_picks_its_range_in_the_rail(browser: sync_api.Browser, pr_server: str) -> None:
    """The rail lists the commits and files; a commit narrows the diff, and a review tick shows in the rail."""
    page = browser.new_page()
    page.goto(f"{pr_server}/pr/acme/widgets/7")
    page.wait_for_function(DRAWN % 2)
    assert page.text_content("#pr-title") == "Shout the second line"
    assert page.text_content("#commits-n") == "2 · showing all"
    assert page.eval_on_selector_all("#commits .sub", "els => els.map(e => e.textContent)") == ["change a", "add c"]
    # The ends are named, so the order reads without knowing it.
    assert page.eval_on_selector_all("#commits .end-mark", "els => els.map(e => e.textContent)") == ["oldest", "newest · head"]
    # Each commit's test lines arrive last; neither of these has any.
    page.wait_for_function("() => [...document.querySelectorAll('#commits .ctests')].every(e => e.textContent)")
    assert page.eval_on_selector_all("#commits .ctests", "els => els.map(e => e.textContent)") == ["no tests", "no tests"]
    assert page.eval_on_selector_all("#tree li[data-path] a", "els => els.map(e => e.textContent)") == ["a.txt", "c.py"]
    assert page.query_selector(".dw-file-list") is None  # the rail is the file list
    assert not page.is_visible("#scope-new")  # nothing is new on a first look

    page.click("#commits .commit >> nth=0")
    page.wait_for_function(DRAWN % 1)
    assert drawn_paths(page) == ["a.txt"]
    assert page.text_content("#commits-n") == "2 · showing 1"
    pressed = page.eval_on_selector_all("#commits .commit", "els => els.map(e => e.getAttribute('aria-pressed'))")
    assert pressed == ["true", "false"]
    assert "end=" in page.url  # the range rides in the URL

    page.click("#scopes [data-scope=pr]")
    page.wait_for_function(DRAWN % 2)
    page.click("#diff .dw-file[data-path='c.py'] .review-tick input")
    page.wait_for_function("() => document.querySelector('#files-n').textContent.startsWith('1 / 2 reviewed')")
    assert page.eval_on_selector_all("#tree li.done", "els => els.map(e => e.dataset.path)") == ["c.py"]

    page.evaluate("document.activeElement.blur()")  # keys are not taken from a focused tickbox
    page.keyboard.press("b")
    assert "rail-collapsed" in page.get_attribute("#pr-layout", "class")
    assert page.is_visible("#rail-mini") and not page.is_visible("#tree")
    page.reload()
    page.wait_for_function(DRAWN % 2)
    assert "rail-collapsed" in page.get_attribute("#pr-layout", "class")  # remembered
    page.close()


def test_commits_pushed_since_the_last_look_are_one_click_away(
    browser: sync_api.Browser, pr_server: str, tmp_path: Path, author: Path  # noqa: F811
) -> None:
    page = browser.new_page()
    page.goto(f"{pr_server}/pr/acme/widgets/7")
    page.wait_for_function(DRAWN % 2)
    end_the_look(load_config())
    push_another(tmp_path, author)

    page.click("#pr-refresh")  # asks GitHub again, and finds the new head
    page.wait_for_function(DRAWN % 3)
    assert page.text_content("#commits .seen-mark") == "you looked up to here · 1 new"
    assert page.text_content("#commits-n") == "3 · showing all"
    page.click("#scope-new")
    page.wait_for_function(DRAWN % 1)
    assert drawn_paths(page) == ["d.txt"]
    page.close()


def test_the_landing_page_lists_what_was_opened(browser: sync_api.Browser, pr_server: str) -> None:
    page = browser.new_page()
    page.goto(f"{pr_server}/pr")
    page.wait_for_selector("#recent:not([hidden])")
    assert page.text_content("#section-recent") == "No pull request opened here yet."
    page.fill("#pr-url", "https://github.com/acme/widgets/pull/7")
    page.keyboard.press("Enter")
    page.wait_for_function(DRAWN % 2)
    page.goto(f"{pr_server}/pr")
    page.wait_for_selector("#section-recent table")
    assert page.get_attribute("#section-recent td.hud-pr a.pr-chip", "href") == "/pr/acme/widgets/7"
    assert page.text_content("#section-recent td.hud-pr a.pr-chip") == "#7"
    page.close()


def test_the_tabs_swap_the_reading_and_keep_the_diff_controls_with_the_diff(
    browser: sync_api.Browser, server: str, lazy_config: DiffwebConfig  # noqa: F811
) -> None:
    """An old skeleton=1 link opens the Skeleton tab, and the URL then says
    view=skeleton. Side-by-side and the other diff controls show only under
    the Diff tab. The keys pick the tabs too."""
    wt = next(w for w in gitio.discover(lazy_config) if w.name == "proj")
    page = browser.new_page()
    page.goto(f"{server}/w/{wt.id}?skeleton=1")
    page.wait_for_function(DRAWN % 3)
    selected = "() => document.querySelector('.view-tab[aria-selected=true]').dataset.view"
    assert page.evaluate(selected) == "skeleton"
    assert page.is_hidden("#diff") and page.is_hidden("#diff-opts") and page.is_visible("#skeleton-view")
    assert "view=skeleton" in page.url and "skeleton=1" not in page.url

    page.click(".view-tab[data-view=diff]")
    assert page.evaluate(selected) == "diff"
    assert page.is_visible("#diff") and page.is_visible("#sbs") and page.is_hidden("#skeleton-view")
    assert "view=" not in page.url
    assert page.text_content("#count-diff") == "3 files"

    page.keyboard.press("2")
    assert page.evaluate(selected) == "skeleton"
    page.keyboard.press("n")
    assert page.evaluate(selected) == "diff"

    # The world's files are text, so the Tests tab has nothing to list, and says so.
    page.keyboard.press("3")
    assert page.evaluate(selected) == "tests"
    page.wait_for_selector("#tests-view .tl-head")
    assert "No tests added" in page.text_content("#tests-view")
    assert page.text_content("#count-tests") == "0"
    assert page.is_hidden("#diff") and page.is_hidden("#diff-opts") and "view=tests" in page.url
    page.close()


def test_a_side_by_side_selection_keeps_to_the_side_it_starts_on(
    browser: sync_api.Browser, server: str, lazy_config: DiffwebConfig  # noqa: F811
) -> None:
    """Dragging down the old side of a side-by-side diff selects only the old
    lines; before, the new side's lines were selected and copied too."""
    wt = next(w for w in gitio.discover(lazy_config) if w.name == "proj")
    page = browser.new_page()
    page.goto(f"{server}/w/{wt.id}")
    page.wait_for_function(DRAWN % 3)
    page.click("#sbs")
    page.wait_for_selector('.dw-file[data-path="a.txt"] table.dw-split td.dw-del')
    rows = page.locator('.dw-file[data-path="a.txt"] table.dw-split tr:not(.dw-hunk)')

    def drag(col: int) -> str:
        page.mouse.click(1, 1)
        a = rows.first.locator(f"td:nth-child({col})").bounding_box()
        b = rows.last.locator(f"td:nth-child({col})").bounding_box()
        assert a and b
        page.mouse.move(a["x"] + 20, a["y"] + a["height"] / 2)
        page.mouse.down()
        page.mouse.move(b["x"] + 200, b["y"] + b["height"] / 2, steps=5)
        page.mouse.up()
        return page.evaluate("window.getSelection().toString()")

    old = drag(2)
    assert "two" in old and "TWO" not in old
    new = drag(4)
    assert "TWO" in new and "two" not in new
    page.close()
