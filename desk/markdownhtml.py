"""Markdown to HTML: the one renderer for what's written in markdown, status documents and notes alike."""

from __future__ import annotations

from markdown_it import MarkdownIt

from .cleanhtml import clean

_markdown = MarkdownIt("commonmark", {"html": True, "linkify": True}).enable(["table", "strikethrough", "linkify"])
# A URL written out with its scheme (https://...) becomes a link. Text that only looks like an
# address doesn't: "README.md" and "desk.py" end in country codes, and they're file names here.
_markdown.linkify.set({"fuzzy_link": False, "fuzzy_email": False})


def inline_html(markdown: str) -> str:
    """One line of markdown as clean HTML, with no paragraph around it."""
    return clean(_markdown.renderInline(markdown))


def block_html(markdown: str) -> str:
    """Markdown as clean HTML."""
    return clean(unclean_block_html(markdown)).strip()


def unclean_block_html(markdown: str) -> str:
    """Markdown as HTML that isn't clean yet, for a caller that adds HTML of its own before cleaning it all."""
    return _markdown.render(markdown)
