"""Parse the markdown Peter types into a note.

There's no frontmatter. The first line that says something is the title, with
any leading `#`s taken off, and the rest is the body.
"""

from __future__ import annotations

from .domain import NoteContent
from .markdownhtml import block_html, inline_html

MAX_NOTE_BYTES = 20_000


class NoteError(ValueError):
    """The text can't be saved as a note. The message says why."""


def check(text: str) -> None:
    """Refuse text that can't be a note. What passes, `parse` can always read."""
    if not _title_and_body(text)[0]:
        raise NoteError("A note can't be empty.")
    if len(text.encode()) > MAX_NOTE_BYTES:
        raise NoteError(
            f"A note can be up to {MAX_NOTE_BYTES // 1000} kB, and this one is longer. "
            "Shorten it, or split it into two notes."
        )


def parse(text: str) -> NoteContent:
    title, body = _title_and_body(text)
    return NoteContent(title=title, title_html=inline_html(title), body_html=block_html(body))


def _title_and_body(text: str) -> tuple[str, str]:
    """The title is "" when no line says anything."""
    lines = text.replace("\r\n", "\n").split("\n")
    for position, line in enumerate(lines):
        title = line.lstrip("#").strip()
        if title:
            return title, "\n".join(lines[position + 1 :])
    return "", ""
