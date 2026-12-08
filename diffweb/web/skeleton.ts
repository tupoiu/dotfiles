// The skeleton view: every public name a range adds, grouped by file, with its
// signature and the first paragraph of its docstring (diffweb/skeleton.py
// finds them). A name with no docstring is drawn in amber, so the view is a
// docs check too. Each file is on a panel: grey for a test file, blue for
// implementation, so it is plain which names are the change and which test it.

import { esc } from "./diff/render.ts";

// A field of a Rust struct: `pub from: u32`, or `0` for a tuple struct's first.
// Or a variant of a Rust enum: `Failed { reason: String }`, named `Failed`.
export interface SkeletonMember {
  name: string;
  signature: string;
  doc: string;
  line: number;       // end side, 1-based
}

export interface SkeletonName {
  kind: string;
  name: string;
  qual: string;       // `State.mute` or `Backend::new` for a method
  signature: string;
  doc: string;
  line: number;       // end side, 1-based
  members?: SkeletonMember[];  // a Rust struct's fields or an enum's variants
}

export interface SkeletonFile {
  path: string;
  names: SkeletonName[];
  documented: number;
  error: string;
  test?: boolean;     // a test file, by tests.paths in the config
}

export interface SkeletonResponse {
  error?: string;
  files: SkeletonFile[];
  names: number;
  documented: number;
  tests?: number;     // how many of the names are in test files
}

// The signature as highlighted code: the keyword before the name (`def`,
// `async function`, `struct`...) in its own colour, then a method's owner,
// dimmed, then the name, then the rest as plain text.
export function signatureHtml(n: SkeletonName): string {
  const at = n.signature.indexOf(n.name);
  if (at < 0) return esc(n.signature);
  // `State.` for a Python method, `Backend::` for a Rust one.
  const owner = n.qual !== n.name && n.qual.endsWith(n.name) ? n.qual.slice(0, -n.name.length) : "";
  const before = n.signature.slice(0, at);
  const keyword = before.trimEnd();
  return (keyword ? `<span class="k">${esc(keyword)}</span>${esc(before.slice(keyword.length))}` : esc(before)) +
    (owner ? `<span class="owner">${esc(owner)}</span>` : "") +
    `<span class="nm">${esc(n.name)}</span>` +
    esc(n.signature.slice(at + n.name.length));
}

// A field as highlighted code: its visibility (`pub`, `pub(crate)`) as the
// keyword, then the name, then its type. A tuple struct's field has no name in
// its text, so its number goes in front: `0: pub u8`.
export function memberHtml(m: SkeletonMember, variant = false): string {
  if (variant) {
    // `Failed { reason: String }`: the name, then what it carries.
    const v = /^((?:r#)?)([A-Za-z_]\w*)/.exec(m.signature);
    if (!v || v[2] !== m.name) return esc(m.signature);
    return `${esc(v[1] ?? "")}<span class="nm">${esc(m.name)}</span>${esc(m.signature.slice(v[0].length))}`;
  }
  const named = /^(pub(?:\([^)]*\))?\s+)?((?:r#)?)([A-Za-z_]\w*)(?=\s*:)/.exec(m.signature);
  if (!named || named[3] !== m.name) {
    return `<span class="owner">${esc(m.name)}:</span> ${esc(m.signature)}`;
  }
  const vis = (named[1] ?? "").trimEnd();
  return (vis ? `<span class="k">${esc(vis)}</span> ` : "") +
    `${esc(named[2] ?? "")}<span class="nm">${esc(m.name)}</span>${esc(m.signature.slice(named[0].length))}`;
}

// A struct's fields or an enum's variants, folded under it. Open, each shows its doc whatever the
// "show docstrings" box says: opening it is asking to read them. `key` names
// the struct across redraws, so the page can keep it open.
function membersHtml(path: string, n: SkeletonName): string {
  const ms = n.members ?? [];
  if (!ms.length) return "";
  const variants = n.kind === "enum";
  const sep = variants ? "::" : ".";
  const rows = ms.map((m) =>
    `<div class="skel-member${m.doc ? "" : " nodoc"}">` +
    `<a class="sg" href="#" data-path="${esc(path)}" data-line="${m.line}"` +
    ` title="Go to ${esc(n.qual)}${sep}${esc(m.name)} in the diff (line ${m.line})">${memberHtml(m, variants)}</a>` +
    `<div class="mdoc">${m.doc ? docHtml(m.doc) : "No docstring."}</div></div>`);
  const word = (variants ? "variant" : "field") + (ms.length === 1 ? "" : "s");
  return `<details class="skel-members" data-key="${esc(`${path}::${n.qual}`)}">` +
    `<summary>${ms.length} ${word}</summary>${rows.join("")}</details>`;
}

// Docstrings use `backticks` for code; draw those as code, everything else as
// text. A rustdoc link, [`Name`], loses its brackets: there is nothing to link to.
export function docHtml(doc: string): string {
  return esc(doc).replace(/\[?`([^`]+)`\]?/g, "<code>$1</code>");
}

// `docs`: whether the "show docstrings" box starts ticked. The docstrings are
// always drawn; the box shows or hides them with a class on the view.
export function skeletonHtml(data: SkeletonResponse, docs = false): string {
  const missing = data.names - data.documented;
  const plural = (k: number, word: string) => `${k} ${word}${k === 1 ? "" : "s"}`;
  const head =
    `<div class="skel-head"><span>${plural(data.names, "public name")} added` +
    (data.tests ? ` · ${data.tests} in tests` : "") +
    ` · ${missing} without a docstring</span>` +
    // What the two panel colours mean. Nothing to explain with no files.
    (data.files.length ? `<span class="skel-key"><span>implementation</span><span class="kt">tests</span></span>` : "") +
    `<label class="chk"><input type="checkbox" id="skel-docs"${docs ? " checked" : ""}> show docstrings</label></div>`;
  if (!data.files.length) return head + `<p class="skel-empty">This range adds no public names.</p>`;
  const groups = data.files.map((f) => {
    const items = f.names.map((n) =>
      `<div class="skel-item${n.doc ? "" : " nodoc"}">` +
      `<a class="sg" href="#" data-path="${esc(f.path)}" data-line="${n.line}"` +
      ` title="Go to ${esc(n.qual)} in the diff (line ${n.line})">${signatureHtml(n)}</a>` +
      `<div class="doc">${n.doc ? docHtml(n.doc) : "No docstring."}</div>` +
      membersHtml(f.path, n) + `</div>`,
    );
    if (f.error) items.push(`<div class="skel-item nodoc"><div class="doc err">${esc(f.error)}</div></div>`);
    return `<section class="skel-group${f.test ? " is-test" : ""}">` +
      `<div class="skel-file">${esc(f.path)}${f.test ? `<span class="kind-word">tests</span>` : ""}</div>` +
      items.join("") + `</section>`;
  });
  return head + `<div class="skel">${groups.join("")}</div>`;
}
