"""Parse the markdown file an agent writes into a status update.

The format (see examples/status-update.md):

- YAML frontmatter: `agent`, `task`, `state`, `needs` (with `needs_input`),
  and optionally `waiting_on`, `links`, `html` and `attach`.
- The `#` heading is the headline.
- The text between the heading and the first `##` is the lead, shown whenever
  the paper is open. A checklist in it is the TODO list.
- Each `##` section becomes a collapsed block.
- `{{key}}` in a paragraph of its own is replaced by the HTML fragment or
  picture that `html` or `attach` maps the key to.
"""

from __future__ import annotations

import html as html_escape
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

import yaml
from markdown_it import MarkdownIt
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .cleanhtml import clean
from .domain import (
    AgentState,
    Block,
    Done,
    Failed,
    Link,
    NeedsInput,
    NeedsKind,
    StatusContent,
    StatusKey,
    Todo,
    Waiting,
    Working,
)

_NAME_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,63}$"
_PLACEHOLDER_NAME_PATTERN = re.compile(r"[A-Za-z0-9_-]+")
_FRONTMATTER_PATTERN = re.compile(r"\A---[ \t]*\n(.*?\n)?---[ \t]*\n?(.*)\Z", re.DOTALL)

MAX_HEADLINE_CHARS = 160
MAX_MARKDOWN_BYTES = 200_000
MAX_FRAGMENT_BYTES = 500_000

# What a frontmatter mistake means, in place of the validator's wording.
_PROBLEMS = {
    "string_pattern_mismatch": "use up to 64 lower case letters, digits, `.`, `_` or `-`, starting with a letter or digit",
    "string_type": "must be text; put it in double quotes",
    "extra_forbidden": "isn't a key desk knows",
    "missing": "is required",
    "dict_type": "must be a mapping, such as `- Label: https://...`",
    "string_too_short": "can't be empty",
}
_TODO_PATTERN = re.compile(r"^\s*[-*] \[([ xX])\] (.+)$")
_FENCE_PATTERN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_PLACEHOLDER_PARAGRAPH_PATTERN = re.compile(r"<p>\{\{\s*([A-Za-z0-9_-]+)\s*\}\}</p>")

_markdown = MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])


class StatusDocError(ValueError):
    """The file isn't a valid status update. The message says what to fix."""


class _Needs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: NeedsKind
    what: str = Field(min_length=1)


class _Frontmatter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent: str = Field(pattern=_NAME_PATTERN)
    task: str = Field(pattern=_NAME_PATTERN)
    state: Literal["working", "needs_input", "waiting", "done", "failed"]
    needs: _Needs | None = None
    waiting_on: str | None = None
    links: list[dict[str, str]] = Field(default_factory=list)
    html: dict[str, str] = Field(default_factory=dict)
    attach: dict[str, str] = Field(default_factory=dict)


@dataclass(frozen=True)
class Outline:
    """What a sender needs from a status document: its key and the files it names.

    The paths are as the agent wrote them, by the name used in `{{...}}`.
    """

    key: StatusKey
    fragment_paths: dict[str, str]
    attachment_paths: dict[str, str]


def outline(markdown: str) -> Outline:
    front, _ = _split(markdown)
    return Outline(
        key=StatusKey(agent=front.agent, task=front.task),
        fragment_paths=dict(front.html),
        attachment_paths=dict(front.attach),
    )


def parse(markdown: str, fragments: Mapping[str, str], attachment_urls: Mapping[str, str]) -> StatusContent:
    """`fragments` and `attachment_urls` hold what the post supplied for the `html` and `attach` keys."""
    if len(markdown.encode()) > MAX_MARKDOWN_BYTES:
        raise StatusDocError(f"the document is over {MAX_MARKDOWN_BYTES // 1000} kB; put long output in a file and link to it")
    for placeholder, fragment in fragments.items():
        if len(fragment.encode()) > MAX_FRAGMENT_BYTES:
            raise StatusDocError(f"html: {placeholder} is over {MAX_FRAGMENT_BYTES // 1000} kB")
    front, body = _split(markdown)
    for placeholder in [*front.html, *front.attach]:
        if not _PLACEHOLDER_NAME_PATTERN.fullmatch(placeholder):
            raise StatusDocError(f"{placeholder!r} can't be a key: use letters, digits, `_` and `-` only")
    if both := sorted(set(front.html) & set(front.attach)):
        raise StatusDocError(f"{', '.join(both)} is a key in both `html` and `attach`; use a different key for each")
    _check_supplied("html", front.html, fragments)
    _check_supplied("attach", front.attach, attachment_urls)
    html_by_placeholder = {placeholder: fragments[placeholder] for placeholder in front.html}
    html_by_placeholder |= {
        placeholder: f'<img src="{html_escape.escape(attachment_urls[placeholder])}" alt="{html_escape.escape(placeholder)}">'
        for placeholder in front.attach
    }
    headline, lead, todos, sections = _split_body(body)
    return StatusContent(
        key=StatusKey(agent=front.agent, task=front.task),
        state=_state(front),
        headline=headline,
        headline_html=clean(_markdown.renderInline(headline)),
        lead_html=_render(lead, html_by_placeholder),
        todos=tuple(Todo(html=clean(_markdown.renderInline(text)), done=done) for text, done in todos),
        blocks=tuple(Block(title=title, html=_render(text, html_by_placeholder)) for title, text in sections),
        links=tuple(_link(raw) for raw in front.links),
    )


def _split(markdown: str) -> tuple[_Frontmatter, str]:
    match = _FRONTMATTER_PATTERN.match(markdown.removeprefix("\ufeff").replace("\r\n", "\n"))
    if not match:
        raise StatusDocError("the file must start with YAML frontmatter between two `---` lines")
    try:
        raw = yaml.safe_load(match.group(1) or "")
    except yaml.YAMLError as exc:
        raise StatusDocError(
            f"the frontmatter isn't valid YAML: {exc}. Put a value in double quotes if it contains `?`, `:`, `,` or `#`"
        ) from None
    if not isinstance(raw, dict):
        raise StatusDocError("the frontmatter must be a YAML mapping with `agent`, `task` and `state`")
    try:
        return _Frontmatter.model_validate(raw), match.group(2)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'frontmatter'} {_PROBLEMS.get(e['type'], e['msg'])}"
            for e in exc.errors()
        )
        raise StatusDocError(f"frontmatter: {problems}") from None


def _state(front: _Frontmatter) -> AgentState:
    if front.needs is not None and front.state != "needs_input":
        raise StatusDocError("`needs` only goes with `state: needs_input`")
    if front.waiting_on is not None and front.state != "waiting":
        raise StatusDocError("`waiting_on` only goes with `state: waiting`")
    match front.state:
        case "working":
            return Working()
        case "needs_input":
            if front.needs is None:
                raise StatusDocError(
                    '`state: needs_input` needs a `needs:` mapping with `kind: question|approval|auth` '
                    'and `what: "what Peter should do"`'
                )
            return NeedsInput(kind=front.needs.kind, what_html=clean(_markdown.renderInline(front.needs.what)))
        case "waiting":
            return Waiting(on=front.waiting_on or "")
        case "done":
            return Done()
        case "failed":
            return Failed()


def _link(raw: dict[str, str]) -> Link:
    if set(raw) == {"label", "url"}:
        label, url = raw["label"], raw["url"]
    elif len(raw) == 1:
        ((label, url),) = raw.items()
    else:
        raise StatusDocError(f"links: write each link as `- Label: https://...`, not {raw!r}")
    if not url.startswith(("http://", "https://")):
        raise StatusDocError(f"links: {label!r} must be an http or https URL, not {url!r}")
    return Link(label=label, url=url)


def _check_supplied(field: str, declared: Mapping[str, str], supplied: Mapping[str, str]) -> None:
    missing = [placeholder for placeholder in declared if placeholder not in supplied]
    if missing:
        raise StatusDocError(f"{field}: the post didn't include the file for {', '.join(missing)}")


def _split_body(body: str) -> tuple[str, str, list[tuple[str, bool]], list[tuple[str, str]]]:
    """The headline, the lead markdown, the TODO items and the `##` sections."""
    lines = body.split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines or not lines[0].startswith("# "):
        raise StatusDocError("the first line after the frontmatter must be the headline: `# ...`")
    headline = lines[0][2:].strip()
    if not headline:
        raise StatusDocError("the headline is empty")
    if len(headline) > MAX_HEADLINE_CHARS:
        raise StatusDocError(
            f"the headline is {len(headline)} characters; keep it under {MAX_HEADLINE_CHARS} and put the rest in the lead"
        )

    lead: list[str] = []
    todos: list[tuple[str, bool]] = []
    sections: list[tuple[str, list[str]]] = []
    fence = ""  # the marker that opened the code fence we're inside, if any
    for line in lines[1:]:
        fenced = bool(fence)
        fence = _fence_after(line, fence)
        fenced = fenced or bool(fence)
        if not fenced and line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif sections:
            sections[-1][1].append(line)
        elif not fenced and (todo := _TODO_PATTERN.match(line)):
            todos.append((todo.group(2).strip(), todo.group(1) != " "))
        else:
            lead.append(line)
    return headline, "\n".join(lead), todos, [(title, "\n".join(text)) for title, text in sections]


def _fence_after(line: str, fence: str) -> str:
    """The open code fence's marker after this line ("" when outside a fence)."""
    match = _FENCE_PATTERN.match(line)
    if not match:
        return fence
    marker, rest = match.groups()
    if not fence:
        # An opening backtick fence can't have a backtick after it: that's inline code.
        return "" if marker[0] == "`" and "`" in rest else marker
    closes = marker[0] == fence[0] and len(marker) >= len(fence) and not rest.strip()
    return "" if closes else fence


def _render(markdown: str, html_by_placeholder: Mapping[str, str]) -> str:
    rendered = _markdown.render(markdown)

    def block_insert(match: re.Match[str]) -> str:
        placeholder = match.group(1)
        if placeholder not in html_by_placeholder:
            raise StatusDocError(
                f"{{{{{placeholder}}}}} isn't a key in `html` or `attach` "
                f"(known: {', '.join(html_by_placeholder) or 'none'})"
            )
        return html_by_placeholder[placeholder]

    # Only a paragraph of its own is replaced: inside a sentence or a code
    # sample, `{{x}}` is left as written.
    return clean(_PLACEHOLDER_PARAGRAPH_PATTERN.sub(block_insert, rendered)).strip()
