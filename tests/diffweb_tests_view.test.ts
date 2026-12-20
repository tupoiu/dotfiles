// The Tests tab's drawing (web/tests.ts): marks, docs, links and the head line.

import { describe, expect, test } from "bun:test";
import { testHtml, testsHtml, type TestsResponse } from "../diffweb/web/tests.ts";

const data: TestsResponse = {
  files: [
    {
      path: "src/lib.rs", old_path: "src/old.rs", status: "R090", error: "",
      tests: [
        { name: "a_new_one", state: "new", doc: "Checks <this>.", line: 12 },
        { name: "an_edited_one", state: "changed", doc: "", line: 30 },
      ],
    },
    { path: "gone.py", old_path: "gone.py", status: "D", error: "", tests: [{ name: "test_gone", state: "removed", doc: "", line: 4 }] },
  ],
  new: 1, changed: 1, removed: 1,
};

describe("testsHtml", () => {
  test("the head counts the tests and leaves out states with none", () => {
    const html = testsHtml(data);
    expect(html).toContain("<b>3 tests</b> in 2 files");
    expect(html).toContain("+ 1 new");
    expect(html).toContain("~ 1 changed");
    expect(html).toContain("− 1 removed");
    expect(testsHtml({ ...data, changed: 0 })).not.toContain("changed</span>");
  });

  test("a file shows its path, git's tag and the old path of a rename", () => {
    const html = testsHtml(data);
    expect(html).toContain('<span class="tl-path" title="was src/old.rs">src/lib.rs</span><span class="dw-tag dw-tag-renamed">renamed</span>');
    expect(html).toContain('<span class="dw-tag dw-tag-deleted">deleted</span>');
  });

  test("a range with no test changes says so", () => {
    expect(testsHtml({ files: [], new: 0, changed: 0, removed: 0 })).toContain("No tests added, changed or removed");
  });
});

describe("testHtml", () => {
  test("a test links to its line, with its doc escaped under it", () => {
    const html = testHtml("src/lib.rs", data.files[0]!.tests[0]!);
    expect(html).toContain('class="tl-test tl-new"');
    expect(html).toContain('data-path="src/lib.rs" data-line="12"');
    expect(html).toContain('<div class="tl-doc">Checks &lt;this&gt;.</div>');
  });

  test("a removed test links only to its file, and has no doc line when it has no doc", () => {
    const html = testHtml("gone.py", data.files[1]!.tests[0]!);
    expect(html).toContain('class="tl-test tl-removed"');
    expect(html).toContain('data-line="0"');
    expect(html).not.toContain("tl-doc");
  });
});
