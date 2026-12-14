"""desk: reading a part's text out of its HTML, placing a mark in it and drawing marks into the HTML."""

from __future__ import annotations

import pytest

from desk.cleanhtml import clean
from desk.marking import Span, place, text_of, with_marks
from desk.markdownhtml import block_html


@pytest.mark.parametrize(
    ("part_html", "text"),
    [
        ("<p>one &amp; two</p>", "one & two"),
        ("<p>a&nbsp;b &lt;c&gt;</p>", "a b <c>"),
        ("<p>&#233;t&#xE9;</p>", "été"),
        ('<p><a href="x" title="a > b">link</a> after</p>', "link after"),
        ("<p>one</p>\n<p>two</p>", "one\ntwo"),
        ("<pre>\n\nfirst</pre>", "\nfirst"),
        ("<p>line<br>next</p>", "linenext"),
        ("<p>a 😀 b</p>", "a 😀 b"),
        ("<svg><text>in svg</text></svg><p>after</p>", "in svgafter"),
    ],
)
def test_the_text_is_what_the_browser_has_in_its_text_nodes(part_html: str, text: str) -> None:
    assert text_of(part_html) == text


def test_the_text_of_rendered_markdown_counts_entities_as_one_character() -> None:
    part_html = block_html("Use `a < b` & *mind* the <gap>.")
    assert text_of(part_html) == "Use a < b & mind the ."


@pytest.mark.parametrize(
    ("start", "quote", "placed"),
    [
        (4, "duration", (4, 12)),  # where the page said
        (3, " duration ", (4, 12)),  # space at the ends isn't marked
        (0, "duration", (4, 12)),  # not there: the copy nearest to where the page said
        (30, "buckets", (24, 31)),
        (0, "missing", None),
        (2, "   ", None),
    ],
)
def test_a_mark_is_placed_where_its_text_is(start: int, quote: str, placed: tuple[int, int] | None) -> None:
    text = "the duration buckets of buckets"
    assert place(text, start, quote) == placed


def test_a_mark_goes_on_the_nearest_copy_of_its_text() -> None:
    text = "ab ab ab ab"
    assert place(text, 7, "ab") == (6, 8)
    assert place(text, 8, "ab") == (9, 11)


def test_a_mark_in_one_text_is_one_element() -> None:
    marked = with_marks("<p>the same duration buckets</p>", [Span(12, "chat-mark", 9, 17)])
    assert marked == '<p>the same <mark class="chat-mark" data-mark-id="12">duration</mark> buckets</p>'


def test_a_mark_across_elements_is_one_element_in_each() -> None:
    marked = with_marks("<p>one <em>two</em> three</p>", [Span(3, "m", 2, 9)])
    assert marked == (
        '<p>on<mark class="m" data-mark-id="3">e </mark><em><mark class="m" data-mark-id="3">two</mark></em>'
        '<mark class="m" data-mark-id="3"> t</mark>hree</p>'
    )


def test_marks_keep_the_entities_as_written() -> None:
    marked = with_marks("<p>a &amp; b</p>", [Span(1, "m", 2, 3)])
    assert marked == '<p>a <mark class="m" data-mark-id="1">&amp;</mark> b</p>'


def test_several_marks_in_one_part() -> None:
    marked = with_marks("<p>one two three</p>", [Span(2, "b", 8, 13), Span(1, "a", 0, 3)])
    assert marked == (
        '<p><mark class="a" data-mark-id="1">one</mark> two '
        '<mark class="b" data-mark-id="2">three</mark></p>'
    )


def test_the_space_between_blocks_and_list_items_isnt_marked() -> None:
    part_html = "<p>one</p>\n<ul>\n<li>two</li>\n</ul>"
    assert text_of(part_html) == "one\n\ntwo\n"
    marked = with_marks(part_html, [Span(1, "m", 0, 8)])
    assert marked == (
        '<p><mark class="m" data-mark-id="1">one</mark></p>\n<ul>\n<li><mark class="m" data-mark-id="1">two</mark>'
        "</li>\n</ul>"
    )


def test_text_in_an_svg_is_counted_but_not_marked() -> None:
    part_html = "<p>a</p><svg><text>b</text></svg><p>c</p>"
    marked = with_marks(part_html, [Span(1, "m", 0, 3)])
    assert marked == (
        '<p><mark class="m" data-mark-id="1">a</mark></p><svg><text>b</text></svg>'
        '<p><mark class="m" data-mark-id="1">c</mark></p>'
    )


def test_a_newline_the_browser_drops_isnt_counted() -> None:
    part_html = "<pre>\n\nab</pre>"
    marked = with_marks(part_html, [Span(1, "m", 1, 2)])
    assert marked == '<pre>\n\n<mark class="m" data-mark-id="1">a</mark>b</pre>'


def test_a_marked_part_is_still_clean_html() -> None:
    part_html = block_html("Some **bold** text and `code`, then a [link](https://example.com).")
    marked = with_marks(part_html, [Span(1, "chat-mark", 3, 20)])
    assert text_of(marked) == text_of(part_html)
    # Nothing in the marks is anything the cleaner would take out, but for the mark elements.
    assert clean(marked).replace("<mark>", "").replace("</mark>", "") == clean(part_html)
