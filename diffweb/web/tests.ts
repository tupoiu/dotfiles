// The Tests tab: each test a range adds, changes or removes, grouped by file,
// by name, with the first paragraph of its docstring small and grey under it
// (diffweb/testlist.py finds them). A mark says what happened to it: + new,
// ~ changed, − removed, struck through. A name is a link to the test in the
// diff; a removed one goes to its file.

import { esc } from "./diff/render.ts";

export type TestState = "new" | "changed" | "removed";

export interface TestEntry {
  name: string;
  state: TestState;
  doc: string;
  line: number;  // end side; start side for a removed test
}

export interface TestsFile {
  path: string;
  old_path: string;
  status: string;  // git's letter: A, M, D, R, C
  tests: TestEntry[];
  error: string;
}

export interface TestsResponse {
  error?: string;
  files: TestsFile[];
  new: number;
  changed: number;
  removed: number;
}

const MARK: Record<TestState, string> = { new: "+", changed: "~", removed: "−" };
const TAG: Record<string, string> = { A: "added", D: "deleted", R: "renamed", C: "copied" };

export function total(d: TestsResponse): number {
  return d.new + d.changed + d.removed;
}

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

export function testHtml(path: string, t: TestEntry): string {
  // A removed test is not on the end side, so its link only finds the file.
  const line = t.state === "removed" ? 0 : t.line;
  const doc = t.doc ? `<div class="tl-doc">${esc(t.doc)}</div>` : "";
  return `<li class="tl-test tl-${t.state}"><span class="tl-mk" aria-label="${t.state}">${MARK[t.state]}</span>` +
    `<div class="tl-body"><a class="tl-name" href="#" data-path="${esc(path)}" data-line="${line}"` +
    ` title="${t.state === "removed" ? "Go to its file in the diff" : `Go to it in the diff (line ${line})`}">${esc(t.name)}</a>${doc}</div></li>`;
}

export function testsHtml(d: TestsResponse): string {
  const n = total(d);
  if (!n) return `<div class="tl-head">No tests added, changed or removed in this range.</div>`;
  const counts = [
    d.new ? `<span class="add">+ ${d.new} new</span>` : "",
    d.changed ? `<span class="tl-chg">~ ${d.changed} changed</span>` : "",
    d.removed ? `<span class="del">− ${d.removed} removed</span>` : "",
  ].filter(Boolean).join(" ");
  const head = `<div class="tl-head"><b>${plural(n, "test")}</b> in ${plural(d.files.length, "file")} ${counts}` +
    ` <span class="tl-dim">· click a name to open it in the diff</span></div>`;
  const files = d.files.map((f) => {
    const tag = TAG[f.status.charAt(0)];
    const renamed = f.old_path !== f.path ? ` title="was ${esc(f.old_path)}"` : "";
    const err = f.error ? `<div class="tl-err">${esc(f.error)}</div>` : "";
    return `<section class="tl-file"><div class="tl-fhead"><span class="tl-path"${renamed}>${esc(f.path)}</span>` +
      (tag ? `<span class="dw-tag dw-tag-${tag}">${tag}</span>` : "") +
      `<span class="tl-count">${plural(f.tests.length, "test")}</span></div>${err}` +
      `<ol class="tl-list">${f.tests.map((t) => testHtml(f.path, t)).join("")}</ol></section>`;
  });
  return head + files.join("");
}
