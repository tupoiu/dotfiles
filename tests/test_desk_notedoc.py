"""desk: parsing the markdown Peter types into a note."""

from __future__ import annotations

import pytest

from desk.notedoc import MAX_NOTE_BYTES, NoteError, check, parse


@pytest.mark.parametrize(
    ("text", "title", "body_html"),
    [
        ("# Today\n\nShip **notes**.\n", "Today", "<p>Ship <strong>notes</strong>.</p>"),
        ("Today\nShip notes.", "Today", "<p>Ship notes.</p>"),
        ("### Today", "Today", ""),
        ("#Today", "Today", ""),
        ("\n\n  \n# Today\n- one\n- two\n", "Today", "<ul>\n<li>one</li>\n<li>two</li>\n</ul>"),
        ("# Today\r\n\r\nShip notes.\r\n", "Today", "<p>Ship notes.</p>"),
        ("#\n\nToday", "Today", ""),
    ],
)
def test_the_first_line_is_the_title_and_the_rest_is_the_body(text: str, title: str, body_html: str) -> None:
    content = parse(text)
    assert (content.title, content.title_html, content.body_html) == (title, title, body_html)


def test_markdown_works_in_the_title() -> None:
    content = parse("# Ask Jon about `retry`")
    assert (content.title, content.title_html) == ("Ask Jon about `retry`", "Ask Jon about <code>retry</code>")


def test_a_url_written_out_becomes_a_link() -> None:
    content = parse("# Read https://example.com/doc\n\n[https://example.com/pull/8750/changes]\n")
    link = '<a href="https://example.com/pull/8750/changes" rel="noopener noreferrer">https://example.com/pull/8750/changes</a>'
    assert content.body_html == f"<p>[{link}]</p>"
    assert '<a href="https://example.com/doc"' in content.title_html


def test_a_file_name_or_an_address_without_a_scheme_is_not_a_link() -> None:
    assert parse("# Today\n\nREADME.md, desk.py, www.example.com, peter@example.com").body_html == (
        "<p>README.md, desk.py, www.example.com, peter@example.com</p>"
    )


def test_a_note_is_cleaned_like_a_status_update() -> None:
    content = parse('# Hi <script>alert(1)</script>\n\n<script>alert(2)</script><img src="https://example.com/x.png">ok')
    assert "script" not in content.title_html + content.body_html
    assert "example.com" not in content.body_html and "ok" in content.body_html


@pytest.mark.parametrize("text", ["", "   ", "\n\n", "#", "## \n\n#\n"])
def test_an_empty_note_is_refused(text: str) -> None:
    with pytest.raises(NoteError, match="can't be empty"):
        check(text)


def test_a_note_is_capped_at_20_kb() -> None:
    check("x" * MAX_NOTE_BYTES)
    with pytest.raises(NoteError, match="up to 20 kB"):
        check("x" * (MAX_NOTE_BYTES + 1))
    with pytest.raises(NoteError, match="up to 20 kB"):
        check("é" * (MAX_NOTE_BYTES // 2 + 1))  # the cap is on bytes, not characters
