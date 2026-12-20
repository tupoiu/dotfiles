"""diffweb: the Tests tab - each test a range adds, changes or removes."""

from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from diffweb import gitio, testlist
from diffweb.config import load_config

GIT_ENV = {
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}


def git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env={**os.environ, **GIT_ENV})
    assert proc.returncode == 0, f"git {args} failed: {proc.stderr}"
    return proc.stdout


def src(text: str) -> str:
    return textwrap.dedent(text).lstrip("\n")


def found(path: str, text: str) -> list[tuple[str, str, int]]:
    return [(t.name, t.doc, t.line) for t in testlist.tests_in(path, text)]


def states(path: str, old: str | None, new: str | None) -> list[tuple[str, str]]:
    return [(e.state, e.name) for e in testlist.compare(path, old, new)]


PY = src('''
    import pytest

    def helper():
        pass

    def test_plain():
        """Says what it checks.

        More detail, not shown."""
        assert True

    @pytest.mark.parametrize("x", [1, 2])
    async def test_decorated(x):
        assert x

    class TestGroup:
        def test_in_class(self):
            pass

        def helper(self):
            pass

    class NotTests:
        def test_ignored(self):
            pass
''')


def test_python_tests_are_test_functions_and_test_class_methods() -> None:
    assert found("t.py", PY) == [
        ("test_plain", "Says what it checks.", 6),
        ("test_decorated", "", 13),
        ("TestGroup.test_in_class", "", 17),
    ]
    # A test starts at its first decorator, so changing that changes the test.
    t = testlist.tests_in("t.py", PY)[1]
    assert t.text.startswith("@pytest.mark.parametrize")


RS = src('''
    pub fn code() {}

    #[cfg(test)]
    mod tests {
        use super::*;

        /// A store that was never read is not trusted,
        /// whatever its errors.
        #[test]
        fn never_read() {
            let s = "}";  // a brace in a string, and in a comment: }
            assert!(s.len() == 1);
        }

        #[tokio::test]
        #[ignore]
        async fn times_out() {
            let c = '}';
            fn inner() {}
        }

        #[test_case(1 ; "one")]
        fn each(n: u8)
        {
            let _x: &'static str = "a";
        }

        fn helper() {}
    }
''')


def test_rust_tests_are_fns_under_a_test_attribute() -> None:
    assert found("lib.rs", RS) == [
        ("never_read", "A store that was never read is not trusted, whatever its errors.", 10),
        ("times_out", "", 17),
        ("each", "", 23),
    ]
    never_read, times_out, each = testlist.tests_in("lib.rs", RS)
    # Its text runs from its doc to its closing brace, past braces in strings and comments.
    assert never_read.text.startswith("    /// A store") and never_read.text.endswith("assert!(s.len() == 1);\n    }")
    assert times_out.text.splitlines()[-1] == "    }" and "fn inner" in times_out.text
    assert each.text.endswith('let _x: &\'static str = "a";\n    }')


TS = src('''
    import { describe, expect, test } from "bun:test";

    describe("outer", () => {
      // What the first one checks.
      test("one", () => {
        expect("{").toBe("{");
      });

      describe("inner", () => {
        it.skip("two", () => expect(1).toBe(1));
      });
    });

    /** A test at the top. */
    test(`three`, () => {
      expect(`a ${"}"} b`).toBeTruthy();
    });
''')


def test_typescript_tests_are_named_with_their_describe_blocks() -> None:
    assert found("x.test.ts", TS) == [
        ("outer › one", "What the first one checks.", 5),
        ("outer › inner › two", "", 10),
        ("three", "A test at the top.", 15),
    ]
    one = testlist.tests_in("x.test.ts", TS)[0]
    assert one.text.splitlines()[-1] == "  });"


def test_a_test_is_new_changed_or_removed_by_name() -> None:
    old = src('''
        def test_kept():
            assert 1

        def test_edited():
            assert 1

        def test_gone():
            pass
    ''')
    new = src('''
        def test_added():
            pass

        def test_kept():
            assert 1

        def test_edited():
            assert 2
    ''')
    # Trailing whitespace is no change (added here in code: an editor or hook would trim it);
    # the new ones come in the end's order, then the removed.
    new = new.replace("def test_kept():\n    assert 1\n", "def test_kept():\n    assert 1   \n")
    assert "assert 1   \n" in new
    assert states("t.py", old, new) == [("new", "test_added"), ("changed", "test_edited"), ("removed", "test_gone")]
    assert states("t.py", None, new) == [("new", "test_added"), ("new", "test_kept"), ("new", "test_edited")]
    assert states("t.py", old, None) == [("removed", "test_kept"), ("removed", "test_edited"), ("removed", "test_gone")]
    # A removed test's line is on the start side.
    gone = testlist.compare("t.py", old, new)[-1]
    assert gone.line == 7


def test_two_tests_of_one_name_are_told_apart() -> None:
    text = "#[test]\nfn same() {}\n\nmod b {\n#[test]\nfn same() {}\n}\n"
    assert states("lib.rs", None, text) == [("new", "same"), ("new", "same #2")]


def test_only_test_bearing_languages_are_read() -> None:
    assert testlist.supported("a.py") and testlist.supported("a.rs") and testlist.supported("a.spec.tsx")
    assert not testlist.supported("README.md")
    assert testlist.tests_in("README.md", "def test_x(): pass") == []
    with pytest.raises(SyntaxError):
        testlist.tests_in("broken.py", "def test_x(:\n")


# --- the endpoint ------------------------------------------------------------


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    repo = tmp_path / "proj"
    git(tmp_path, "init", "-q", "-b", "master", str(repo))
    (repo / "tests").mkdir()
    (repo / "tests" / "test_lib.py").write_text("def test_old():\n    pass\n\n\ndef test_gone():\n    pass\n")
    (repo / "old.rs").write_text("#[test]\nfn moved_away() {}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    git(repo, "checkout", "-q", "-b", "feature")
    (repo / "tests" / "test_lib.py").write_text(
        'def test_old():\n    assert True\n\n\ndef test_new():\n    """Checks the new thing."""\n'
    )
    git(repo, "rm", "-q", "old.rs")
    (repo / "lib.rs").write_text("pub fn f() {}\n\n#[cfg(test)]\nmod tests {\n    #[test]\n    fn f_works() {}\n}\n")
    (repo / "broken.py").write_text("def test_x(:\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "change")

    cfg = tmp_path / "diffweb.yaml"
    cfg.write_text(yaml.safe_dump({
        "roots": [str(repo)], "state_db": str(tmp_path / "state.db"),
        "profile_log": str(tmp_path / "profiles.jsonl"), "tests": {"paths": ["tests/**"]},
    }))
    monkeypatch.setenv("DIFFWEB_CONFIG", str(cfg))
    from diffweb import app as app_module

    app_module.reset_for_tests()
    with TestClient(app_module.app) as c:
        c.wt = gitio.discover(load_config())[0].id  # type: ignore[attr-defined]
        yield c
    app_module.reset_for_tests()


def test_tests_endpoint_lists_each_file_s_test_changes(client: TestClient) -> None:
    r = client.get(f"/api/w/{client.wt}/tests", params={"base": "master"})  # type: ignore[attr-defined]
    assert r.status_code == 200
    data = r.json()
    by_file = {f["path"]: f for f in data["files"]}
    assert set(by_file) == {"tests/test_lib.py", "old.rs", "lib.rs", "broken.py"}
    assert [(t["state"], t["name"], t["doc"]) for t in by_file["tests/test_lib.py"]["tests"]] == [
        ("changed", "test_old", ""),
        ("new", "test_new", "Checks the new thing."),
        ("removed", "test_gone", ""),
    ]
    # Rust's tests are found in its code files, and a deleted file's tests are removed.
    assert [(t["state"], t["name"], t["line"]) for t in by_file["lib.rs"]["tests"]] == [("new", "f_works", 6)]
    assert (by_file["old.rs"]["status"], [t["state"] for t in by_file["old.rs"]["tests"]]) == ("D", ["removed"])
    assert by_file["broken.py"]["error"].startswith("not readable as Python")
    assert (data["new"], data["changed"], data["removed"]) == (2, 1, 2)

    # scope narrows it as it does the diff.
    r = client.get(f"/api/w/{client.wt}/tests", params={"base": "master", "scope": "tests"})  # type: ignore[attr-defined]
    assert [f["path"] for f in r.json()["files"]] == ["tests/test_lib.py"]
