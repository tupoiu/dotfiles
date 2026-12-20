// The skeleton view's HTML (web/skeleton.ts). Plain strings, so no browser.

import { expect, test } from "bun:test";
import { docHtml, memberHtml, signatureHtml, skeletonHtml, type SkeletonResponse } from "../diffweb/web/skeleton.ts";

const data: SkeletonResponse = {
  names: 2,
  documented: 1,
  files: [{
    path: "diffweb/state.py",
    documented: 1,
    error: "",
    names: [
      { kind: "method", name: "mute", qual: "State.mute", signature: "def mute(self) -> None", doc: "Mute `pr`.", line: 7 },
      { kind: "function", name: "loud", qual: "loud", signature: "def loud()", doc: "", line: 12 },
    ],
  }],
};

test("names link to their line, with the class before a method", () => {
  const html = skeletonHtml(data);
  expect(html).toContain('data-path="diffweb/state.py" data-line="7"');
  expect(html).toContain('<span class="k">def</span> <span class="owner">State.</span><span class="nm">mute</span>(self) -&gt; None');
  expect(html).not.toContain("documented</span>");  // no per-file count
  expect(html).toContain("2 public names added · 1 without a docstring");
});

test("a Rust method shows its impl type", () => {
  const n = { kind: "method", name: "new", qual: "Backend::new", signature: "fn new() -> Self", doc: "", line: 3 };
  const html = skeletonHtml({ names: 1, documented: 0, files: [{ path: "a.rs", documented: 0, error: "", names: [n] }] });
  expect(html).toContain('<span class="k">fn</span> <span class="owner">Backend::</span><span class="nm">new</span>() -&gt; Self');
});

test("a name with no docstring is flagged, with its docstring line ready to show", () => {
  const html = skeletonHtml(data);
  expect(html).toContain('<div class="skel-item nodoc">');
  expect(html).toContain('<div class="doc">No docstring.</div>');
  expect(html).toContain('<div class="doc">Mute <code>pr</code>.</div>');
  expect(html).not.toContain("only undocumented");
});

test("the show docstrings box starts as asked, off by default", () => {
  expect(skeletonHtml(data)).toContain('<input type="checkbox" id="skel-docs"> show docstrings');
  expect(skeletonHtml(data, true)).toContain('<input type="checkbox" id="skel-docs" checked> show docstrings');
});

test("a file that cannot be read says so whether or not docstrings show", () => {
  const html = skeletonHtml({ names: 0, documented: 0, files: [{ path: "m.py", documented: 0, error: "SyntaxError: line 1", names: [] }] });
  expect(html).toContain('<div class="doc err">SyntaxError: line 1</div>');
});

test("docstrings draw backticks as code and escape everything else", () => {
  expect(docHtml("Read `path` <now>")).toBe("Read <code>path</code> &lt;now&gt;");
  expect(docHtml("A [`Backend`] for it")).toBe("A <code>Backend</code> for it");
});

test("a test file is on its own kind of panel, and its names are counted", () => {
  const n = { kind: "function", name: "test_mute", qual: "test_mute", signature: "def test_mute()", doc: "", line: 3 };
  const withTests: SkeletonResponse = {
    names: 3, documented: 1, tests: 1,
    files: [...data.files, { path: "tests/test_state.py", documented: 0, error: "", names: [n], test: true }],
  };
  const html = skeletonHtml(withTests);
  expect(html).toContain("3 public names added · 1 in tests · 2 without a docstring");
  expect(html).toContain('<span class="skel-key"><span>implementation</span><span class="kt">tests</span></span>');
  expect(html).toContain('<section class="skel-group"><div class="skel-file">diffweb/state.py</div>');
  expect(html).toContain('<section class="skel-group is-test"><div class="skel-file">tests/test_state.py<span class="kind-word">tests</span></div>');
});

test("with no names in tests, the count leaves them out", () => {
  const html = skeletonHtml(data);
  expect(html).not.toContain("in tests");
  expect(html).not.toContain("is-test");
});

test("an empty range says so", () => {
  const html = skeletonHtml({ names: 0, documented: 0, files: [] });
  expect(html).toContain("adds no public names");
  expect(html).not.toContain("skel-key");  // no panels, so no key to them
});

test("the keyword before the name is coloured as code, whatever its length", () => {
  const n = (signature: string, name: string) => ({ kind: "function", name, qual: name, signature, doc: "", line: 1 });
  expect(signatureHtml(n("async function load(p: string): Promise<void>", "load")))
    .toBe('<span class="k">async function</span> <span class="nm">load</span>(p: string): Promise&lt;void&gt;');
  expect(signatureHtml(n("struct Span<T>", "Span"))).toBe('<span class="k">struct</span> <span class="nm">Span</span>&lt;T&gt;');
  expect(signatureHtml(n("odd", "odd"))).toBe('<span class="nm">odd</span>');
});

test("a struct folds its fields under it, each linked, with its doc", () => {
  const struct = {
    kind: "struct", name: "Jobs", qual: "Jobs", signature: "struct Jobs", doc: "Jobs.", line: 3,
    members: [
      { name: "client", signature: "pub client: C", doc: "The `cluster`.", line: 5 },
      { name: "timeout", signature: "timeout: Duration", doc: "", line: 7 },
    ],
  };
  const html = skeletonHtml({ names: 1, documented: 1, files: [{ path: "a.rs", documented: 1, error: "", names: [struct] }] });
  expect(html).toContain('<details class="skel-members" data-key="a.rs::Jobs"><summary>2 fields</summary>');
  expect(html).toContain('data-path="a.rs" data-line="5" title="Go to Jobs.client in the diff (line 5)">');
  expect(html).toContain('<div class="mdoc">The <code>cluster</code>.</div>');
  expect(html).toContain('<div class="skel-member nodoc">');
  // A struct with no fields, and every other name, has nothing to fold.
  expect(skeletonHtml(data)).not.toContain("skel-members");
});

test("a field shows its visibility as the keyword; a tuple field its number", () => {
  expect(memberHtml({ name: "client", signature: "pub(crate) client: C", doc: "", line: 1 }))
    .toBe('<span class="k">pub(crate)</span> <span class="nm">client</span>: C');
  expect(memberHtml({ name: "type", signature: "r#type: Vec<u8>", doc: "", line: 1 }))
    .toBe('r#<span class="nm">type</span>: Vec&lt;u8&gt;');
  expect(memberHtml({ name: "0", signature: "pub u8", doc: "", line: 1 }))
    .toBe('<span class="owner">0:</span> pub u8');
});

test("an enum folds its variants under it, each named in bold before what it carries", () => {
  const en = {
    kind: "enum", name: "Outcome", qual: "Outcome", signature: "enum Outcome", doc: "How it stands.", line: 3,
    members: [
      { name: "Running", signature: "Running", doc: "Still going.", line: 5 },
      { name: "Failed", signature: "Failed { reason: String }", doc: "", line: 7 },
    ],
  };
  const html = skeletonHtml({ names: 1, documented: 1, files: [{ path: "a.rs", documented: 1, error: "", names: [en] }] });
  expect(html).toContain('<summary>2 variants</summary>');
  expect(html).toContain('title="Go to Outcome::Failed in the diff (line 7)"');
  expect(memberHtml(en.members[1]!, true)).toBe('<span class="nm">Failed</span> { reason: String }');
  expect(memberHtml({ name: "Type", signature: "r#Type = 4", doc: "", line: 1 }, true))
    .toBe('r#<span class="nm">Type</span> = 4');
});
