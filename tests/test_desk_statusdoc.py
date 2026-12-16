"""desk: parsing the markdown file an agent writes into a status update."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from desk.domain import Checkbox, Choice, Done, Link, NeedsInput, NeedsKind, StatusKey, Waiting, Working
from desk.statusdoc import StatusDocError, outline, parse

EXAMPLE = Path(__file__).parent.parent / "desk" / "examples" / "status-update.md"


def doc(front: str, body: str = "# Headline\n\nLead.\n") -> str:
    return f"---\nagent: able-crane\ntask: fix-auth\n{front}\n---\n{body}"


def test_the_agreed_example_parses() -> None:
    markdown = EXAMPLE.read_text()
    content = parse(
        markdown,
        fragments={"timings": "<table><tr><td>4 min</td></tr></table>"},
        attachment_urls={"legend": "/attachments/abc123"},
    )
    assert content.key == StatusKey("calm-heron", "slow-nightly")
    assert content.state == Working()
    assert content.headline == "Nightly is 4 minutes slower since Tuesday"
    assert content.lead_html == "<p>You don't need to do anything yet.</p>"
    assert [(t.html, t.done) for t in content.todos] == [
        ("Find the first slow run", True),
        ("Bisect the change", False),
    ]
    assert [b.title for b in content.blocks] == ["Run times", "Screenshot"]
    assert "<td>4 min</td>" in content.blocks[0].html
    assert content.blocks[1].html == '<img src="/attachments/abc123" alt="legend">'
    assert content.links == (Link("PR", "https://github.com/…/pull/431"),)


def test_outline_names_the_key_and_the_files_to_send() -> None:
    found = outline(EXAMPLE.read_text())
    assert found.key == StatusKey("calm-heron", "slow-nightly")
    assert found.fragment_paths == {"timings": "timings.html"}
    assert found.attachment_paths == {"legend": "legend.png"}


def test_states() -> None:
    needs = parse(doc("state: needs_input\nneeds: {kind: auth, what: Run `gcloud auth login`}"), {}, {})
    assert needs.state == NeedsInput(NeedsKind.AUTH, "Run <code>gcloud auth login</code>")
    waiting = parse(doc("state: waiting\nwaiting_on: Jon's review and CI"), {}, {})
    assert waiting.state == Waiting("Jon's review and CI")
    assert parse(doc("state: waiting"), {}, {}).state == Waiting("")
    assert parse(doc("state: done"), {}, {}).state == Done()


@pytest.mark.parametrize("state", ["working", "needs_input\nneeds: {kind: auth, what: Log in}", "waiting", "done", "failed"])
def test_an_update_of_any_state_can_be_low_priority(state: str) -> None:
    assert parse(doc(f"state: {state}\npriority: low"), {}, {}).priority == "low"


def test_priority_is_normal_when_the_document_says_so_or_leaves_it_out() -> None:
    assert parse(doc("state: done\npriority: normal"), {}, {}).priority == "normal"
    assert parse(doc("state: done"), {}, {}).priority == "normal"
    assert parse(doc("state: done\npriority: normal"), {}, {}) == parse(doc("state: done"), {}, {})


@pytest.mark.parametrize(
    ("markdown", "message"),
    [
        ("# No frontmatter\n", "must start with YAML frontmatter"),
        (doc("state: thinking"), "state"),
        (doc("state: needs_input"), "needs a `needs:` mapping"),
        (doc("state: needs_input\nneeds: {kind: question, what: Which one?}"), "double quotes"),
        (doc("state: working\nneeds: {kind: auth, what: Log in}"), "only goes with `state: needs_input`"),
        (doc("state: working\nwaiting_on: Jon"), "only goes with `state: waiting`"),
        (doc("state: working\nsurprise: 1"), "surprise isn't a key desk knows"),
        (doc("state: working\npriority: high"), "priority: 'high' isn't a priority desk knows; it's `low` or `normal`"),
        (doc("state: working\npriority:"), "priority: None isn't a priority desk knows"),
        (doc("state: working", "No headline here\n"), "must be the headline"),
        (doc("state: working", "# Headline\n\n{{chart}}\n"), "{{chart}} isn't a key"),
        (doc("state: working\nhtml: {chart: chart.html}"), "didn't include the file for chart"),
        (doc("state: working\nlinks:\n  - PR: ftp://example.com/x"), "must be an http or https URL"),
        ("---\nagent: Able Crane\ntask: t\nstate: working\n---\n# H\n", "agent use up to 64 lower case"),
        ("---\nagent: a\ntask: 9897\nstate: working\n---\n# H\n", "task must be text; put it in double quotes"),
        (doc("state: needs_input\nneeds: {kind: auth}"), "needs.what is required"),
        (doc("state: working\nhtml: {my pic: a.html}"), "can't be a key"),
        (doc("state: working\nhtml: {x: a.html}\nattach: {x: a.png}"), "both `html` and `attach`"),
        (doc("state: working", "# " + "long " * 40 + "\n"), "keep it to 160"),
    ],
)
def test_a_bad_document_says_what_to_fix(markdown: str, message: str) -> None:
    with pytest.raises(StatusDocError, match=message.replace("{", r"\{").replace("}", r"\}")):
        parse(markdown, {}, {})


def test_unsafe_html_is_removed() -> None:
    body = (
        "# Headline\n\n"
        'Lead <img src="https://evil.example/leak?secret=1"> <span onclick="steal()">text</span>\n\n'
        "## Detail\n<script>alert(1)</script><a href=\"javascript:alert(1)\">link</a>\n"
    )
    content = parse(doc("state: working", body), {}, {})
    everything = content.lead_html + content.blocks[0].html
    assert "evil.example" not in everything
    assert "onclick" not in everything
    assert "<script" not in everything
    assert "javascript:" not in everything


def test_a_fragment_is_cleaned_too() -> None:
    body = "# Headline\n\n## Chart\n{{chart}}\n"
    fragment = '<svg viewBox="0 0 10 10"><circle cx="5" cy="5" r="4" onload="x()"></circle></svg><script>1</script>'
    block = parse(doc("state: working\nhtml: {chart: chart.html}", body), {"chart": fragment}, {}).blocks[0]
    assert '<svg viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"></circle></svg>' in block.html
    assert "onload" not in block.html
    assert "script" not in block.html


def test_a_heading_inside_a_code_fence_is_not_a_section() -> None:
    body = "# Headline\n\n## Log\n```\n## not a section\n- [x] not a todo\n```\n"
    content = parse(doc("state: working", body), {}, {})
    assert [b.title for b in content.blocks] == ["Log"]
    assert "## not a section" in content.blocks[0].html
    assert content.todos == ()


def test_inline_markdown_in_a_todo_is_rendered() -> None:
    body = "# Headline\n\n- [x] Drop the `alerting:` overrides\n"
    content = parse(doc("state: working", body), {}, {})
    assert content.todos[0].html == "Drop the <code>alerting:</code> overrides"
    assert content.lead_html == ""


def test_an_unknown_key_inside_a_sentence_is_left_as_written() -> None:
    body = "# Headline\n\nThe template uses {{name}} for the name.\n"
    assert "{{name}}" in parse(doc("state: working", body), {}, {}).lead_html


def test_a_question_is_written_in_quotes() -> None:
    front = 'state: needs_input\nneeds:\n  kind: question\n  what: "Merge now, or wait for Jon: which one?"'
    assert parse(doc(front), {}, {}).state == NeedsInput(NeedsKind.QUESTION, "Merge now, or wait for Jon: which one?")


def test_a_declared_key_inside_code_is_left_as_written() -> None:
    body = "# Headline\n\nWrite `{{chart}}` where the chart goes.\n\n```\n{{chart}}\n```\n\n{{chart}}\n"
    lead = parse(doc("state: working\nhtml: {chart: chart.html}", body), {"chart": "<table></table>"}, {}).lead_html
    assert lead.count("{{chart}}") == 2
    assert lead.count("<table>") == 1


def test_a_longer_fence_can_hold_a_shorter_one_and_inline_code_is_not_a_fence() -> None:
    body = (
        "# Headline\n\n```inline``` is code, not a fence\n\n- [x] Still a todo\n\n"
        "## Example\n````\n```\n## not a section\n```\n````\n\n## Next\nText.\n"
    )
    content = parse(doc("state: working", body), {}, {})
    assert [t.html for t in content.todos] == ["Still a todo"]
    assert [b.title for b in content.blocks] == ["Example", "Next"]


def test_inline_code_in_a_headline_is_rendered_and_html_is_escaped() -> None:
    content = parse(doc("state: working", "# Posted with `desk post` & <b>no</b> markup\n"), {}, {})
    assert content.headline == "Posted with `desk post` & <b>no</b> markup"
    assert content.headline_html == "Posted with <code>desk post</code> &amp; <b>no</b> markup"


def test_an_svg_paint_that_points_at_a_url_is_removed() -> None:
    fragment = '<svg viewBox="0 0 9 9"><rect width="9" height="9" fill="url(https://evil.example/f.svg#x)"></rect></svg>'
    block = parse(doc("state: working\nhtml: {c: c.html}", "# H\n\n## Chart\n{{c}}\n"), {"c": fragment}, {}).blocks[0]
    assert "evil.example" not in block.html


def test_frontmatter_fences_may_have_trailing_spaces_and_a_bom() -> None:
    markdown = "﻿--- \nagent: able-crane\ntask: fix-auth\nstate: done\n---  \n# Headline\n"
    assert parse(markdown, {}, {}).state == Done()


# --- desk choices ---------------------------------------------------------------

CHOICES = """choices:
  - Merge now
  - "Wait for Jon"
  - label: Something else
    send: "Stop and wait; Peter will come to your pane."
"""


def test_choices_are_labels_or_a_label_with_other_text_to_send() -> None:
    content = parse(doc('state: needs_input\nneeds: {kind: question, what: "Merge now?"}\n' + CHOICES), {}, {})
    assert content.choices == (
        Choice("Merge now"),
        Choice("Wait for Jon"),
        Choice("Something else", send_text="Stop and wait; Peter will come to your pane."),
    )


@pytest.mark.parametrize("state", ["state: working", "state: waiting", "state: done", "state: failed"])
def test_choices_go_with_any_state(state: str) -> None:
    assert parse(doc(f"{state}\nchoices: [Retry, Stop]"), {}, {}).choices == (Choice("Retry"), Choice("Stop"))


def test_a_document_without_choices_or_with_an_empty_list_offers_none() -> None:
    assert parse(doc("state: working"), {}, {}).choices == ()
    assert parse(doc("state: working\nchoices: []"), {}, {}).choices == ()


def test_a_choice_is_trimmed_and_may_be_as_long_as_the_limits() -> None:
    content = parse(
        doc(f'state: working\nchoices:\n  - "  Merge now  "\n  - label: "{"l" * 60}"\n    send: "{"s" * 500}"'), {}, {}
    )
    assert content.choices == (Choice("Merge now"), Choice("l" * 60, send_text="s" * 500))
    six = "".join(f"\n  - Choice {n}" for n in range(6))
    assert len(parse(doc(f"state: working\nchoices:{six}"), {}, {}).choices) == 6


@pytest.mark.parametrize(
    ("choices", "message"),
    [
        ("choices: Merge now", "choices must be a list"),
        ("choices:" + "".join(f"\n  - Choice {n}" for n in range(7)), "choices: there are 7; offer at most 6"),
        (f'choices: ["{"l" * 61}"]', "choices: item 1 is 61 characters; keep it to 60"),
        (f'choices:\n  - label: Other\n    send: "{"s" * 501}"', "item 1's `send` is 501 characters; keep it to 500"),
        ("choices: [Merge now, Yes]", "choices: item 2 is True, which YAML doesn't read as text; put it in double quotes"),
        ("choices: [7]", "choices: item 1 is 7, which YAML doesn't read as text"),
        ('choices: ["Merge\\nnow"]', "choices: item 1 must be one line"),
        ("choices:\n  - label: Other\n    send: |\n      Stop.\n      Then wait.", "item 1's `send` must be one line"),
        ('choices: ["  "]', "choices: item 1 can't be empty"),
        ('choices:\n  - label: Other\n    send: ""', "item 1's `send` can't be empty"),
        ("choices:\n  - send: Stop", "item 1 must be a label, or a mapping with `label` and `send`"),
        ("choices:\n  - label: Other\n    sned: Stop", "item 1 must be a label, or a mapping with `label` and `send`"),
        ("choices:\n  - label: 7", "item 1's label is 7, which YAML doesn't read as text"),
        ("choices: [Merge now, Wait, Merge now]", "choices: 'Merge now' is there twice; give each choice its own label"),
    ],
)
def test_choices_that_break_the_limits_are_refused_with_what_to_fix(choices: str, message: str) -> None:
    with pytest.raises(StatusDocError, match=re.escape(message)):
        parse(doc(f"state: working\n{choices}"), {}, {})


CHECKBOXES = """checkboxes:
  - "Codeowners change (PR #10301, ionics)"
  - label: "Deploy kasli reset service (PR #455, it-automation)"
    checked: true
choices: [Try and merge these, None of these]
"""


def test_checkboxes_are_labels_or_a_label_that_starts_ticked() -> None:
    content = parse(doc("state: working\n" + CHECKBOXES), {}, {})
    assert content.checkboxes == (
        Checkbox("Codeowners change (PR #10301, ionics)"),
        Checkbox("Deploy kasli reset service (PR #455, it-automation)", starts_checked=True),
    )
    assert parse(doc("state: working\nchoices: [Retry]"), {}, {}).checkboxes == ()
    assert parse(doc("state: working\ncheckboxes: []"), {}, {}).checkboxes == ()


@pytest.mark.parametrize(
    ("front", "message"),
    [
        ("checkboxes: [One]", "checkboxes: there are no `choices`; add at least one"),
        (f"choices: [Go]\ncheckboxes: [{', '.join(f'Box {n}' for n in range(31))}]", "checkboxes: there are 31; offer at most 30"),
        (f"choices: [Go]\ncheckboxes: [{'x' * 121}]", "checkboxes: item 1 is 121 characters; keep it to 120"),
        ("choices: [Go]\ncheckboxes: [7]", "checkboxes: item 1 is 7, which YAML doesn't read as text"),
        ('choices: [Go]\ncheckboxes: ["One\\ntwo"]', "checkboxes: item 1 must be one line"),
        ("choices: [Go]\ncheckboxes: [One, Two, One]", "checkboxes: 'One' is there twice; give each checkbox its own label"),
        ("choices: [Go]\ncheckboxes:\n  - checked: true", "item 1 must be a label, or a mapping with `label` and `checked`"),
        ("choices: [Go]\ncheckboxes:\n  - label: One\n    ticked: true", "item 1 must be a label, or a mapping with `label` and `checked`"),
        ('choices: [Go]\ncheckboxes:\n  - label: One\n    checked: "yes"', "item 1's `checked` must be true or false, not 'yes'"),
    ],
)
def test_checkboxes_that_break_the_limits_are_refused_with_what_to_fix(front: str, message: str) -> None:
    with pytest.raises(StatusDocError, match=re.escape(message)):
        parse(doc(f"state: working\n{front}"), {}, {})


@pytest.mark.parametrize(
    ("front", "dropped"),
    [
        ("choices: [Go]\ncheckboxes:\n  - Deploy the service (PR #455, it-automation)", "'#455, it-automation)'"),
        ("choices:\n  - label: Merge\n    send: Merge PR #455 now", "'#455 now'"),
        ("links:\n  - PR #455: https://github.com/acme/widgets/pull/455", "'#455: https://github.com/acme/widgets/pull/455'"),
        # An apostrophe in the value doesn't open a quoted string.
        ("choices: [Go]\ncheckboxes:\n  - Peter's change (PR #455, it)", "'#455, it)'"),
        # The key after a block that started on the `- ` line isn't part of the block.
        ("choices:\n  - send: >-\n      Merge them\n    label: Merge PR #455", "'#455'"),
    ],
)
def test_text_that_yaml_would_drop_as_a_comment_is_refused(front: str, dropped: str) -> None:
    with pytest.raises(StatusDocError, match=re.escape(f"would drop {dropped}; put the value in double quotes")):
        parse(doc(f"state: working\n{front}"), {}, {})


def test_a_hash_that_yaml_keeps_is_not_refused() -> None:
    front = (
        "state: waiting  # a comment that's meant\n"
        "# a line that's only a comment\n"
        'waiting_on: "reviewers of PR #455"\n'
        "links:\n  - PR: https://github.com/acme/widgets/pull/455#discussion\n"
        "checkboxes:\n  - >-\n    A block's PR #455\n  - \"A value on\n    two lines, PR #456\"\n"
        "choices:\n  - label: 'Merge #455'\n    send: \"Say \\\"go\\\" on PR #455\"\n"
    )
    content = parse(doc(front), {}, {})
    assert content.choices == (Choice("Merge #455", send_text='Say "go" on PR #455'),)
    assert content.checkboxes == (Checkbox("A block's PR #455"), Checkbox("A value on two lines, PR #456"))
