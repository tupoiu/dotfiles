"""Marks on a status update's text: the parts Peter highlighted.

A mark is kept with one part of one revision: its lead, or one of its blocks. Where it starts and
ends is counted in characters (code points) of that part's text, which is the text the browser has
in its text nodes when it draws the part's HTML. This module reads that text out of the HTML, so
that the page and the server count the same characters, and draws the marks into the HTML.

The HTML is what `cleanhtml.clean` gives, which html5ever wrote out: tags are whole, an attribute's
value is in double quotes (where `>` isn't escaped), and comments are gone.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

# What starts a tag: "<" and a letter, or "</" and a letter, or "<!" (a doctype) or "<?".
_TAG_START = re.compile(r"<(/?)([A-Za-z][^\s/>]*)|<[!?]")
_ENTITY = re.compile(r"&(?:#[0-9]+;?|#[xX][0-9a-fA-F]+;?|[A-Za-z][A-Za-z0-9]*;?)")
_VOID_ELEMENTS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
)
# The browser drops one newline straight after the start tag of these.
_DROPS_FIRST_NEWLINE = frozenset({"pre", "listing", "textarea"})
# Elements whose own text is only the space between their children ("": the part's top level). A
# mark of that space would be out of place there (in a table, the browser moves it out), and
# there'd be nothing to see.
_ELEMENTS_WITH_ONLY_SPACE_AS_TEXT = frozenset(
    {"", "table", "thead", "tbody", "tfoot", "tr", "colgroup", "ul", "ol", "dl", "details", "figure", "blockquote"}
)


@dataclass(frozen=True)
class Span:
    """A mark, as it's drawn into one part's HTML."""

    mark_id: int
    css_class: str
    start: int  # in characters of the part's text
    end: int


def text_of(part_html: str) -> str:
    """The text of a part, as the browser's text nodes hold it once the HTML is drawn."""
    return "".join(chars for _, chars, _ in _pieces(part_html))


def place(text: str, start: int, quote: str) -> tuple[int, int] | None:
    """Where a mark goes in `text`, the text of a part: `(start, end)`. None: it can't go anywhere.

    The page says where the text Peter selected starts and what it is. Space at either end of it
    isn't part of the mark. If the text isn't at `start`, the mark goes on the copy of it nearest
    to `start`: the page may have counted differently. With no copy of it, or nothing but space,
    there's nowhere to put it.
    """
    trimmed = quote.strip()
    if not trimmed:
        return None
    start += len(quote) - len(quote.lstrip())
    if text[start : start + len(trimmed)] == trimmed:
        return start, start + len(trimmed)
    found = list(_occurrences(text, trimmed))
    if not found:
        return None
    nearest = min(found, key=lambda index: (abs(index - start), index))
    return nearest, nearest + len(trimmed)


def with_marks(part_html: str, spans: Sequence[Span]) -> str:
    """The part's HTML with each span's text in `<mark>` elements.

    A span that crosses the start or end of an element is drawn as several `<mark>`s, one in each
    element, so the HTML stays well nested. Each has the span's class and `data-mark-id`. Text
    inside an `<svg>` isn't marked, and nor is space alone between the children of a list, a table or
    the like, or across a line end.
    Spans mustn't overlap.
    """
    if not spans:
        return part_html
    ordered = sorted(spans, key=lambda span: span.start)
    out: list[str] = []
    for raw, _, run in _runs(part_html, ordered):
        out.append(raw if run is None else f'<mark class="{run.css_class}" data-mark-id="{run.mark_id}">{raw}</mark>')
    return "".join(out)


def _occurrences(text: str, needle: str) -> Iterator[int]:
    index = text.find(needle)
    while index >= 0:
        yield index
        index = text.find(needle, index + 1)


@dataclass(frozen=True)
class _Tag:
    raw: str
    name: str  # lower case. "" for a doctype or the like
    closing: bool
    self_closing: bool


def _tokens(part_html: str) -> Iterator[_Tag | str]:
    """The tags of the HTML, and the text between them (as written, with its entities)."""
    i, length = 0, len(part_html)
    while i < length:
        if part_html.startswith("<!--", i):
            end = part_html.find("-->", i + 4)
            end = length if end < 0 else end + 3
            yield _Tag(part_html[i:end], "", closing=False, self_closing=True)
            i = end
            continue
        start = _TAG_START.match(part_html, i)
        if start:
            end = _tag_end(part_html, start.end())
            raw = part_html[i:end]
            name = (start.group(2) or "").lower()
            yield _Tag(raw, name, closing=bool(start.group(1)), self_closing=not name or raw.endswith("/>"))
            i = end
            continue
        next_tag = part_html.find("<", i + 1)
        end = length if next_tag < 0 else next_tag
        yield part_html[i:end]
        i = end


def _tag_end(part_html: str, i: int) -> int:
    """Where the tag that's open at `i` ends: past its ">". A ">" in a quoted attribute value doesn't end it."""
    quote: str | None = None
    after_equals = False
    for index in range(i, len(part_html)):
        char = part_html[index]
        if quote:
            if char == quote:
                quote = None
        elif char in "\"'" and after_equals:
            quote = char
        elif char == ">":
            return index + 1
        if not char.isspace():
            after_equals = char == "="
    return len(part_html)


def _pieces(part_html: str) -> Iterator[tuple[str, str, tuple[str, ...]]]:
    """The HTML in pieces: each as written, the text it is in the browser ("" for a tag, or for a
    newline the browser drops), and the names of the elements it's in, outermost first.

    A piece of text is one character, or one entity.
    """
    open_elements: list[str] = []
    drop_newline = False
    for token in _tokens(part_html):
        if isinstance(token, _Tag):
            yield token.raw, "", tuple(open_elements)
            if token.closing:
                if token.name in open_elements:
                    del open_elements[len(open_elements) - 1 - open_elements[::-1].index(token.name) :]
            elif not token.self_closing and token.name not in _VOID_ELEMENTS:
                open_elements.append(token.name)
            drop_newline = not token.closing and token.name in _DROPS_FIRST_NEWLINE
            continue
        enclosing = tuple(open_elements)
        i = 0
        while i < len(token):
            entity = _ENTITY.match(token, i) if token[i] == "&" else None
            raw = entity.group() if entity else token[i]
            chars = html.unescape(raw) if entity else raw
            if drop_newline and i == 0 and chars == "\n":
                chars = ""
            yield raw, chars, enclosing
            i += len(raw)
        drop_newline = False


def _runs(part_html: str, ordered: Sequence[Span]) -> Iterator[tuple[str, str, Span | None]]:
    """The HTML in runs that are each marked by one span or by none: each as written, its text,
    and its span. Spans are in order of where they start."""
    position = 0
    span_index = 0
    raw_run: list[str] = []
    text_run: list[str] = []
    run_span: Span | None = None
    run_enclosing: tuple[str, ...] = ()

    def finished() -> tuple[str, str, Span | None]:
        text = "".join(text_run)
        span = run_span
        if span is not None and not _markable(text, run_enclosing):
            span = None
        return "".join(raw_run), text, span

    for raw, chars, enclosing in _pieces(part_html):
        while span_index < len(ordered) and ordered[span_index].end <= position:
            span_index += 1
        span: Span | None = None
        if chars and span_index < len(ordered) and ordered[span_index].start <= position:
            span = ordered[span_index]
        # A tag ends the run, and so does a change of span.
        if raw_run and (not chars or span is not run_span or enclosing != run_enclosing):
            yield finished()
            raw_run, text_run = [], []
        if not chars:
            yield raw, "", None
            continue
        raw_run.append(raw)
        text_run.append(chars)
        run_span, run_enclosing = span, enclosing
        position += len(chars)
    if raw_run:
        yield finished()


def _markable(text: str, enclosing: tuple[str, ...]) -> bool:
    if "svg" in enclosing:
        return False
    if text.strip():
        return True
    # Only space: between the children of a list, a table or the like, or between two lines.
    return (enclosing[-1] if enclosing else "") not in _ELEMENTS_WITH_ONLY_SPACE_AS_TEXT and "\n" not in text
