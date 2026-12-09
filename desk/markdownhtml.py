"""Markdown to HTML: the one renderer for what's written in markdown, status documents and notes alike."""

from __future__ import annotations

from markdown_it import MarkdownIt

from .cleanhtml import clean

_markdown = MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])


def inline_html(markdown: str) -> str:
    """One line of markdown as clean HTML, with no paragraph around it."""
    return clean(_markdown.renderInline(markdown))


def block_html(markdown: str) -> str:
    """Markdown as clean HTML."""
    return clean(unclean_block_html(markdown)).strip()


def unclean_block_html(markdown: str) -> str:
    """Markdown as HTML that isn't clean yet, for a caller that adds HTML of its own before cleaning it all."""
    return _markdown.render(markdown)
