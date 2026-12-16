"""Parse the markdown file an agent writes into a status update.

The format (see examples/status-update.md):

- YAML frontmatter: `agent`, `task`, `state`, `needs` (with `needs_input`),
  and optionally `priority`, `waiting_on`, `links`, `choices`, `html` and `attach`.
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
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .cleanhtml import clean
from .domain import (
    AgentState,
    Block,
    Checkbox,
    Choice,
    Done,
    Failed,
    Link,
    NeedsInput,
    NeedsKind,
    Priority,
    StatusContent,
    StatusKey,
    Todo,
    Waiting,
    Working,
)
from .markdownhtml import inline_html, unclean_block_html

_NAME_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,63}$"
_PLACEHOLDER_NAME_PATTERN = re.compile(r"[A-Za-z0-9_-]+")
_FRONTMATTER_PATTERN = re.compile(r"\A---[ \t]*\n(.*?\n)?---[ \t]*\n?(.*)\Z", re.DOTALL)

MAX_HEADLINE_CHARS = 160
MAX_MARKDOWN_BYTES = 200_000
MAX_FRAGMENT_BYTES = 500_000
MAX_CHOICE_COUNT = 6
MAX_CHOICE_LABEL_CHARS = 60
MAX_CHOICE_SEND_CHARS = 500
MAX_CHECKBOX_COUNT = 30
MAX_CHECKBOX_LABEL_CHARS = 120

# What a frontmatter mistake means, in place of the validator's wording.
_PROBLEMS = {
    "string_pattern_mismatch": "use up to 64 lower case letters, digits, `.`, `_` or `-`, starting with a letter or digit",
    "string_type": "must be text; put it in double quotes",
    "extra_forbidden": "isn't a key desk knows",
    "missing": "is required",
    "dict_type": "must be a mapping, such as `- Label: https://...`",
    "list_type": "must be a list, with each item on a line of its own after `- `",
    "string_too_short": "can't be empty",
}
_TODO_PATTERN = re.compile(r"^\s*[-*] \[([ xX])\] (.+)$")
_FENCE_PATTERN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_PLACEHOLDER_PARAGRAPH_PATTERN = re.compile(r"<p>\{\{\s*([A-Za-z0-9_-]+)\s*\}\}</p>")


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
    # `low` or `normal`. `_priority` checks it, to say what to fix.
    priority: Any = "normal"
    waiting_on: str | None = None
    links: list[dict[str, str]] = Field(default_factory=list)
    # Each is a label, or a mapping with `label` and `send`. `_choices` checks them, to say what to fix.
    choices: list[Any] = Field(default_factory=list)
    # Each is a label, or a mapping with `label` and `checked`. `_checkboxes` checks them, to say what to fix.
    checkboxes: list[Any] = Field(default_factory=list)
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
        headline_html=inline_html(headline),
        lead_html=_render(lead, html_by_placeholder),
        todos=tuple(Todo(html=inline_html(text), done=done) for text, done in todos),
        blocks=tuple(Block(title=title, html=_render(text, html_by_placeholder)) for title, text in sections),
        links=tuple(_link(raw) for raw in front.links),
        choices=_choices(front.choices),
        checkboxes=_checkboxes(front.checkboxes, has_choices=bool(front.choices)),
        priority=_priority(front.priority),
    )


def _split(markdown: str) -> tuple[_Frontmatter, str]:
    match = _FRONTMATTER_PATTERN.match(markdown.removeprefix("\ufeff").replace("\r\n", "\n"))
    if not match:
        raise StatusDocError("the file must start with YAML frontmatter between two `---` lines")
    _refuse_dropped_text(match.group(1) or "")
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
            return NeedsInput(kind=front.needs.kind, what_html=inline_html(front.needs.what))
        case "waiting":
            return Waiting(on=front.waiting_on or "")
        case "done":
            return Done()
        case "failed":
            return Failed()


def _priority(raw: object) -> Priority:
    if raw == "low":
        return "low"
    if raw == "normal":
        return "normal"
    raise StatusDocError(
        f"priority: {raw!r} isn't a priority desk knows; it's `low` or `normal`, and leaving it out means `normal`"
    )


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


def _choices(raw_choices: list[Any]) -> tuple[Choice, ...]:
    if len(raw_choices) > MAX_CHOICE_COUNT:
        raise StatusDocError(f"choices: there are {len(raw_choices)}; offer at most {MAX_CHOICE_COUNT}")
    choices = tuple(_choice(raw, position) for position, raw in enumerate(raw_choices, start=1))
    labels = [choice.label for choice in choices]
    if twice := sorted({label for label in labels if labels.count(label) > 1}):
        raise StatusDocError(f"choices: {twice[0]!r} is there twice; give each choice its own label")
    return choices


def _choice(raw: object, position: int) -> Choice:
    """One item of `choices`: a label, or a mapping with `label` and, optionally, `send`."""
    field_name = f"choices: item {position}"
    if isinstance(raw, dict):
        if "label" not in raw or not set(raw) <= {"label", "send"}:
            raise StatusDocError(f'{field_name} must be a label, or a mapping with `label` and `send`, not {raw!r}')
        label = _choice_text(raw["label"], f"{field_name}'s label", MAX_CHOICE_LABEL_CHARS)
        send = raw.get("send")
        send_text = None if send is None else _choice_text(send, f"{field_name}'s `send`", MAX_CHOICE_SEND_CHARS)
        return Choice(label=label, send_text=send_text)
    return Choice(label=_choice_text(raw, field_name, MAX_CHOICE_LABEL_CHARS))


def _checkboxes(raw_checkboxes: list[Any], has_choices: bool) -> tuple[Checkbox, ...]:
    if raw_checkboxes and not has_choices:
        # What's ticked is sent with a choice, so without one it would never reach the agent.
        raise StatusDocError("checkboxes: there are no `choices`; add at least one, because what's ticked is sent with a choice")
    if len(raw_checkboxes) > MAX_CHECKBOX_COUNT:
        raise StatusDocError(f"checkboxes: there are {len(raw_checkboxes)}; offer at most {MAX_CHECKBOX_COUNT}")
    checkboxes = tuple(_checkbox(raw, position) for position, raw in enumerate(raw_checkboxes, start=1))
    labels = [checkbox.label for checkbox in checkboxes]
    if twice := sorted({label for label in labels if labels.count(label) > 1}):
        raise StatusDocError(f"checkboxes: {twice[0]!r} is there twice; give each checkbox its own label")
    return checkboxes


def _checkbox(raw: object, position: int) -> Checkbox:
    """One item of `checkboxes`: a label, or a mapping with `label` and, optionally, `checked`."""
    field_name = f"checkboxes: item {position}"
    if isinstance(raw, dict):
        if "label" not in raw or not set(raw) <= {"label", "checked"}:
            raise StatusDocError(f"{field_name} must be a label, or a mapping with `label` and `checked`, not {raw!r}")
        checked = raw.get("checked", False)
        if not isinstance(checked, bool):
            raise StatusDocError(f"{field_name}'s `checked` must be true or false, not {checked!r}")
        return Checkbox(label=_choice_text(raw["label"], f"{field_name}'s label", MAX_CHECKBOX_LABEL_CHARS), checked=checked)
    return Checkbox(label=_choice_text(raw, field_name, MAX_CHECKBOX_LABEL_CHARS))


def _choice_text(raw: object, field_name: str, max_chars: int) -> str:
    """The label of a choice or a checkbox, or a choice's `send` text. Each is typed into the agent's
    pane: one line, not too long."""
    if not isinstance(raw, str):
        # YAML reads a bare `Yes`, `No` or `2` as something other than text.
        raise StatusDocError(f"{field_name} is {raw!r}, which YAML doesn't read as text; put it in double quotes")
    text = raw.strip()
    if not text:
        raise StatusDocError(f"{field_name} can't be empty")
    if len(text.splitlines()) > 1:
        raise StatusDocError(f"{field_name} must be one line")
    if len(text) > max_chars:
        raise StatusDocError(f"{field_name} is {len(text)} characters; keep it to {max_chars}")
    return text


def _check_supplied(field: str, declared: Mapping[str, str], supplied: Mapping[str, str]) -> None:
    missing = [placeholder for placeholder in declared if placeholder not in supplied]
    if missing:
        raise StatusDocError(f"{field}: the post didn't include the file for {', '.join(missing)}")


def _refuse_dropped_text(frontmatter: str) -> None:
    """Refuse a frontmatter line whose value has a ` #455` outside quotes: YAML reads the rest of the
    line as a comment and drops it without a word, so "Deploy the service (PR #455)" would arrive
    as "Deploy the service (PR". A comment that's meant has a space after its `#`, and is fine."""
    block_indent: int | None = None  # the indent of the key whose value is a `|` or `>` block we're inside
    for number, line in enumerate(frontmatter.split("\n"), start=1):
        text = line.strip()
        indent = len(line) - len(line.lstrip())
        if block_indent is not None:
            if not text or indent > block_indent:
                continue  # the block's own text, where `#` is only a character
            block_indent = None
        if not text or text.startswith("#"):
            continue
        quote = ""
        for position, char in enumerate(line):
            if quote:
                if char == "\\" and quote == '"':
                    quote = '"\\'  # the next character is escaped
                elif quote == '"\\':
                    quote = '"'
                elif char == quote:
                    quote = ""
            elif char in "\"'":
                quote = char
            elif char == "#" and line[position - 1 : position] in (" ", "\t") and line[position + 1 : position + 2].strip():
                raise StatusDocError(
                    f"frontmatter line {number}: YAML reads ` #` as the start of a comment and would drop "
                    f"{line[position:].strip()!r}; put the value in double quotes"
                )
        if re.search(r":\s*[|>][+-]?\d*\s*$", line):
            block_indent = indent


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
            f"the headline is {len(headline)} characters; keep it to {MAX_HEADLINE_CHARS} and put the rest in the lead"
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
    rendered = unclean_block_html(markdown)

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
