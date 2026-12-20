"""The tests of a range: each test it adds, changes or removes, by name, with
the first paragraph of its docstring. What the Tests tab shows.

A test is found by how its language marks one:

- Python: a `def test*` at module level, or a `test*` method of a `Test*`
  class (named `TestX.test_y`). Read with `ast`; the doc is its docstring.
- Rust: a `fn` under `#[test]`, `#[tokio::test]`, `#[rstest]`, `#[test_case]` or
  any `#[<path>::test]`. The doc is the `///` block above its attributes.
- TypeScript and JavaScript: a `test("...")` or `it("...")` call, named after
  its string, with the `describe("...")` blocks it sits in before it
  (`outer › inner › name`). The doc is the `//` or `/** */` comment above.

A test is matched across the range by name, in the same file (the old path,
for a rename). It is new when only the end has it, removed when only the start
has it, and changed when both have it and its text differs - attributes and
decorators included, trailing whitespace not. A renamed test is one removed
and one new.

Rust and TypeScript are read with line rules and a bracket count that skips
strings and comments, not a parser, so a bracket in a regex literal can throw
a test's extent off.
"""

from __future__ import annotations

import ast
import re
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath

from .skeleton import first_paragraph

_TS_SUFFIXES = {".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs"}


@dataclass(frozen=True)
class Test:
    name: str
    doc: str   # first paragraph, "" when there is none
    line: int  # 1-based: the `def`/`fn`/`test(` line
    text: str  # the whole test, decorators and attributes included


@dataclass(frozen=True)
class Entry:
    name: str
    state: str  # new, changed or removed
    doc: str
    line: int   # on the end side; on the start side for a removed test


@dataclass
class FileTests:
    path: str
    old_path: str
    status: str  # git's letter: A, M, D, R, C
    tests: list[Entry] = field(default_factory=list)
    error: str = ""

    def as_json(self) -> dict[str, object]:
        return {
            "path": self.path,
            "old_path": self.old_path,
            "status": self.status,
            "tests": [asdict(t) for t in self.tests],
            "error": self.error,
        }


def supported(path: str) -> bool:
    suffix = PurePosixPath(path).suffix
    return suffix in (".py", ".rs") or suffix in _TS_SUFFIXES


def tests_in(path: str, text: str) -> list[Test]:
    """Raises SyntaxError when a Python file is not Python."""
    suffix = PurePosixPath(path).suffix
    if suffix == ".py":
        return python_tests(text) if "def test" in text else []
    if suffix == ".rs":
        return rust_tests(text) if "test" in text else []
    if suffix in _TS_SUFFIXES:
        return ts_tests(text) if "test(" in text or "it(" in text else []
    return []


def compare(path: str, old: str | None, new: str | None) -> list[Entry]:
    """The tests that differ between two sides of a file, the end's first in
    the order they are written, then the removed ones in theirs."""
    before = _by_name(tests_in(path, old)) if old is not None else {}
    after = _by_name(tests_in(path, new)) if new is not None else {}
    out: list[Entry] = []
    for name, t in after.items():
        was = before.get(name)
        if was is None:
            out.append(Entry(name, "new", t.doc, t.line))
        elif _norm(was.text) != _norm(t.text):
            out.append(Entry(name, "changed", t.doc, t.line))
    out += [Entry(name, "removed", t.doc, t.line) for name, t in before.items() if name not in after]
    return out


def _by_name(tests: list[Test]) -> dict[str, Test]:
    """Keyed by name; a second test of the same name (two `mod tests`) gets `#2`."""
    out: dict[str, Test] = {}
    for t in tests:
        key, n = t.name, 1
        while key in out:
            n += 1
            key = f"{t.name} #{n}"
        out[key] = t
    return out


def _norm(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.splitlines()).strip()


# --- Python ---------------------------------------------------------------


def python_tests(text: str) -> list[Test]:
    lines = text.splitlines()
    out: list[Test] = []

    def add(node: ast.FunctionDef | ast.AsyncFunctionDef, prefix: str = "") -> None:
        first = min([d.lineno for d in node.decorator_list] + [node.lineno])
        body = "\n".join(lines[first - 1 : node.end_lineno])
        out.append(Test(prefix + node.name, first_paragraph(ast.get_docstring(node) or ""), node.lineno, body))

    funcs = (ast.FunctionDef, ast.AsyncFunctionDef)
    for node in ast.parse(text).body:
        if isinstance(node, funcs) and node.name.startswith("test"):
            add(node)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for m in node.body:
                if isinstance(m, funcs) and m.name.startswith("test"):
                    add(m, f"{node.name}.")
    return out


# --- bracket depth, for Rust and TypeScript ----------------------------------

_OPEN, _CLOSE = "([{", ")]}"
_RUST_CHAR = re.compile(r"'(?:\\.[^']*|[^\\'])'")


def depths(text: str, *, rust: bool) -> list[tuple[int, int]]:
    """Each line's bracket depth at its start and at its end, counting (, [ and
    { alike and skipping strings, char literals and comments."""
    out: list[tuple[int, int]] = []
    depth = 0
    in_block = False  # inside /* */, which may span lines
    raw_end: str | None = None  # inside a Rust raw string, until this
    in_tpl = False  # inside a JS template literal, which may span lines
    for line in text.splitlines():
        start = depth
        i, n = 0, len(line)
        while i < n:
            c = line[i]
            if raw_end is not None:
                k = line.find(raw_end, i)
                if k < 0:
                    break
                i, raw_end = k + len(raw_end), None
                continue
            if in_block:
                k = line.find("*/", i)
                if k < 0:
                    break
                i, in_block = k + 2, False
                continue
            if in_tpl:
                if c == "\\":
                    i += 2
                    continue
                if c == "`":
                    in_tpl = False
                i += 1
                continue
            if line.startswith("//", i):
                break
            if line.startswith("/*", i):
                in_block = True
                i += 2
                continue
            if rust and c == "r" and (m := re.match(r'r(#*)"', line[i:])) and (i == 0 or not (line[i - 1].isalnum() or line[i - 1] == "_")):
                raw_end = '"' + m.group(1)
                i += len(m.group(0))
                continue
            if c == '"' or (c == "'" and not rust):
                i = _string_end(line, i, c)
                continue
            if c == "'" and rust:
                m = _RUST_CHAR.match(line, i)
                i = m.end() if m else i + 1  # a lifetime: 'a
                continue
            if c == "`" and not rust:
                in_tpl = True
                i += 1
                continue
            if c in _OPEN:
                depth += 1
            elif c in _CLOSE:
                depth = max(0, depth - 1)
            i += 1
        out.append((start, depth))
    return out


def _string_end(line: str, i: int, quote: str) -> int:
    j = i + 1
    while j < len(line):
        if line[j] == "\\":
            j += 2
            continue
        if line[j] == quote:
            return j + 1
        j += 1
    return len(line)  # a string that runs on (Rust allows it): the line ends it


def _extent(d: list[tuple[int, int]], lines: list[str], first: int, *, needs: str = "") -> int:
    """The last line (0-based) of the construct starting on line `first`: where
    the depth comes back to its starting level, once `needs` has been seen."""
    base = d[first][0]
    seen = not needs
    for j in range(first, len(lines)):
        seen = seen or needs in lines[j]
        if seen and d[j][1] <= base:
            return j
    return len(lines) - 1


# --- Rust -----------------------------------------------------------------

_RS_TEST_ATTR = re.compile(r"^#\[\s*(?:[\w:]+::)?(?:test|rstest|test_case)\b")
_RS_FN = re.compile(r"\bfn\s+(r#)?([A-Za-z_]\w*)")


def rust_tests(text: str) -> list[Test]:
    lines = text.splitlines()
    d = depths(text, rust=True)
    out: list[Test] = []
    i = 0
    while i < len(lines):
        if not _RS_TEST_ATTR.match(lines[i].strip()):
            i += 1
            continue
        # The attributes and docs above belong to it too.
        top = i
        docs: list[str] = []
        while top > 0 and (above := lines[top - 1].strip()).startswith(("#[", "///")):
            top -= 1
            if above.startswith("///"):
                docs.insert(0, above[3:].removeprefix(" "))
        f = next((j for j in range(i, min(i + 40, len(lines))) if _RS_FN.search(lines[j])), None)
        if f is None:
            i += 1
            continue
        docs += [s[3:].removeprefix(" ") for s in (x.strip() for x in lines[i:f]) if s.startswith("///")]
        end = _extent(d, lines, f, needs="{")
        name = _RS_FN.search(lines[f]).group(2)  # type: ignore[union-attr]
        out.append(Test(name, first_paragraph("\n".join(docs)), f + 1, "\n".join(lines[top : end + 1])))
        i = end + 1
    return out


# --- TypeScript and JavaScript --------------------------------------------

_TS_CALL = re.compile(
    r"^\s*(describe|test|it)(?:\.(?:only|skip|todo|failing|concurrent|serial))*\(\s*(['\"`])((?:\\.|(?!\2).)*)\2"
)


def ts_tests(text: str) -> list[Test]:
    lines = text.splitlines()
    d = depths(text, rust=False)
    out: list[Test] = []
    blocks: list[tuple[str, int]] = []  # the describe() blocks open here: (name, last line)
    for i, line in enumerate(lines):
        while blocks and i > blocks[-1][1]:
            blocks.pop()
        m = _TS_CALL.match(line)
        if not m:
            continue
        end = _extent(d, lines, i)
        if m.group(1) == "describe":
            blocks.append((m.group(3), end))
            continue
        name = " › ".join([b for b, _ in blocks] + [m.group(3)])
        out.append(Test(name, _comment_above(lines, i), i + 1, "\n".join(lines[i : end + 1])))
    return out


def _comment_above(lines: list[str], i: int) -> str:
    """The `//` or `/** */` block right above line i, as prose."""
    j = i - 1
    taken: list[str] = []
    while j >= 0:
        s = lines[j].strip()
        if s.startswith("//"):
            taken.insert(0, s[2:].strip())
        elif s.startswith(("/**", "/*", "*")) or s.endswith("*/"):
            taken.insert(0, s.removeprefix("/**").removeprefix("/*").removesuffix("*/").lstrip("*").strip())
        else:
            break
        j -= 1
    return first_paragraph("\n".join(taken))
