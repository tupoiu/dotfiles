import { refresh as refreshKeys } from "./keys.ts";
import { filePath, parseDiff, type DiffFile } from "./diff/parse.ts";
import { addInterval, esc, renderBody, renderFile, type FileView, type Interval } from "./diff/render.ts";
import { fileLines, highlightFile, highlightLine, languageFor, type HlLine } from "./diff/highlight.ts";
import { skeletonHtml, type SkeletonResponse } from "./skeleton.ts";
import { testsHtml, total as testsTotal, type TestsResponse } from "./tests.ts";
import { attachFit, attachTips, fitCounts, mapHtml, type MapFile } from "./flame.ts";
import { initPr } from "./pr.ts";

// --- what the server sends ------------------------------------------------

type ReviewState = "reviewed" | "changed" | "new";

interface FileInfo {
  path: string;                 // numstat spelling: `dir/{old => new}` for a rename
  added: number | null;
  removed: number | null;
  binary: boolean;
  image: boolean;
  noisy: boolean;
  untracked?: boolean;
  status: string;               // git's status letter: A, D, M, R...
  old_path: string;
  // The first `emphasis` rule in diffweb.yaml the file matches.
  emphasis?: { label: string | null; color: string; header: "tinted" | "filled" } | null;
}

interface DiffResponse {
  error?: string;
  renderer: "line" | "structural";
  start: string;
  end: string;
  base: string;
  merge: boolean;
  remerge: boolean;
  files: FileInfo[];
  // Every test line in the range, test files and Rust tests inside files,
  // with a breakdown by kind. Null when `tests.paths` is empty.
  tests: {
    hidden: boolean; files: number; added: number; removed: number;
    kinds: { kind: string; files: number; added: number; removed: number }[];
  } | null;
  // With "hide tests": the line each Rust file's tests start at.
  tests_from?: Record<string, number>;
  review: Record<string, ReviewState>;
  shas: Record<string, string>;
  lazy: boolean;
  diff: string;
  profile_id?: string;
  scope: string;     // the folder or file the diff is narrowed to, "" for all
  map: MapFile[];    // the whole range, for the flame map, whatever the scope
}

interface Commit {
  sha: string;
  short: string;
  subject: string;
  when: string;
  merge: boolean;
}

interface CommitsResponse {
  error?: string;
  base: string;
  commits: Commit[];
}

type Query = Record<string, string>;

// --- page wiring ----------------------------------------------------------

const byId = <T extends HTMLElement | null>(id: string) => document.getElementById(id) as T;

// The worktree page's controls, or the PR page's: a PR is read through the
// same routes under its own id, with its range picked in the rail (pr.ts).
const el = document.querySelector<HTMLElement>(".controls[data-wt], .viewbar[data-wt]")!;
const WT = el.dataset.wt!;
const api = (p: string, q: Query) => `/api/w/${WT}/${p}?${new URLSearchParams(q)}`;

const $base = byId<HTMLSelectElement>("base");
const $start = byId<HTMLSelectElement>("start");
const $end = byId<HTMLSelectElement>("end");
const $sbs = byId<HTMLInputElement>("sbs");
const $hideReviewed = byId<HTMLInputElement>("hide-reviewed");
const $hideTests = byId<HTMLInputElement | null>("hide-tests");
const $skeleton = byId<HTMLElement>("skeleton-view");
const $mapBox = byId<HTMLInputElement>("show-map");
const $flame = byId<HTMLElement>("flame");
const $structural = byId<HTMLInputElement | null>("structural");
const $trueDiff = byId<HTMLInputElement>("true-diff");
const $status = byId<HTMLElement>("status");
const $summary = byId<HTMLElement>("summary");
const $diff = byId<HTMLElement>("diff");
const $toggleAll = byId<HTMLButtonElement>("toggle-all");
const $scopes = byId<HTMLElement>("scopes");
// Above this many bytes a file is not highlighted whole (limits.max_highlight_bytes).
const MAX_HIGHLIGHT = Number(el.dataset.highlightMax) || 1_000_000;

const MERGE_BASE = "";           // empty start means "merge base with base ref"
const WORKTREE = "";             // empty end means "working tree"
const HEAD = "HEAD";             // the last commit
const BEFORE_HEAD = "HEAD~1";    // the commit before it
const UPSTREAM = "@{upstream}";  // the last commit the remote has
const INDEX = "INDEX";           // end at the staging area

// The ranges worth a one-click shortcut, keyed by the button's data-scope.
// The PR page replaces them with its own, once it knows the PR's commits.
const SCOPES: Record<string, { start: string; end: string }> = {
  working: { start: HEAD, end: WORKTREE },
  branch: { start: MERGE_BASE, end: WORKTREE },
  "last-commit": { start: BEFORE_HEAD, end: HEAD },
  unpushed: { start: UPSTREAM, end: HEAD },
  staged: { start: MERGE_BASE, end: INDEX },
};

const pr = el.dataset.pr
  ? initPr({
      api: el.dataset.pr,
      start: $start,
      end: $end,
      want: { start: el.dataset.start ?? "", end: el.dataset.end ?? "" },
      scopes: SCOPES,
      syncScopes,
      render,
      jump: showFile,
      anchor: anchorFor,
      target: renameTarget,
    })
  : null;

// What the last render drew, for the handlers that run after it.
let currentReview: Record<string, ReviewState> = {};
let shas: Record<string, string> = {};
// Where each Rust file's tests start, while "hide tests" is on. Expanders stop
// before it, so they cannot show what the server cut out.
let testsFrom = new Map<string, number>();
let fileInfo: Record<string, FileInfo> = {};    // keyed on the numstat spelling
let infoByPath: Record<string, FileInfo> = {};  // keyed on the plain path the parser reports
let currentRange = { start: "", end: "", remerge: false };  // as the server resolved them
let canExpand = false;      // expanders only on the line diff; see INTENT-expand-context.md
let seededNoise = false;    // auto-collapse noisy files once, not on every render
// Counts the renders. A render that sees a newer one has started stops, so a
// slow per-file load cannot add stale files to the newer render's page.
let renderGen = 0;

// --- localStorage, which can be full, corrupt or missing ------------------

function loadSet(key: string): Set<string> {
  try {
    return new Set(JSON.parse(localStorage.getItem(key) || "[]") as string[]);
  } catch {
    return new Set();
  }
}

function saveSet(key: string, values: Set<string>): void {
  try {
    localStorage.setItem(key, JSON.stringify([...values]));
  } catch { /* private mode; the state still holds for this page load */ }
}

// A checkbox whose state is remembered across pages.
function rememberCheckbox(box: HTMLInputElement, key: string, onChange: () => void): void {
  box.checked = localStorage.getItem(key) === "1";
  box.addEventListener("change", () => {
    localStorage.setItem(key, box.checked ? "1" : "0");
    onChange();
  });
}

const params = new URLSearchParams(location.search);

rememberCheckbox($sbs, "diffweb.sbs", render);
rememberCheckbox($hideReviewed, "diffweb.hide-reviewed", applyHideReviewed);
$structural?.addEventListener("change", render);
// Only meaningful on a single merge commit; the server decides when that is
// and the box is shown or hidden from its answer. It rides in the URL so a
// merge's true diff can be linked to, but is not remembered across pages:
// the resolution is the default reading every time.
$trueDiff.checked = params.get("remerge") === "0";
$trueDiff.addEventListener("change", render);
// The non-test diff. The server leaves the test files out, so the counts and
// the lazy limit are for what is on screen. It rides in the URL like the
// true-diff tick, and for the same reason is not remembered: a page that
// silently hides the tests the next time is easy to misread.
if ($hideTests) {
  $hideTests.checked = params.get("tests") === "0";
  $hideTests.addEventListener("change", render);
}

// --- collapsing -----------------------------------------------------------

// Which files are collapsed, remembered per worktree so a re-render (live
// reload, switching to side-by-side) does not throw the state away.
const COLLAPSE_KEY = `diffweb.collapsed.${WT}`;
const collapsed = loadSet(COLLAPSE_KEY);
const saveCollapsed = () => saveSet(COLLAPSE_KEY, collapsed);

// Lockfiles and generated code start collapsed, but only the first time we see
// them: after that the user's own choice wins, including deliberately opening one.
function seedNoise(files: FileInfo[]): void {
  if (seededNoise) return;
  seededNoise = true;
  const seenKey = `diffweb.noise-seeded.${WT}`;
  const alreadySeeded = loadSet(seenKey);
  const fresh = files.filter((f) => f.noisy && !alreadySeeded.has(f.path));
  if (!fresh.length) return;
  for (const f of fresh) {
    collapsed.add(f.path);
    alreadySeeded.add(f.path);
  }
  saveCollapsed();
  saveSet(seenKey, alreadySeeded);
}

function markCollapsed(wrapper: HTMLElement, path: string, value: boolean): void {
  wrapper.classList.toggle("collapsed", value);
  if (value) collapsed.add(path); else collapsed.delete(path);
}

function setCollapsed(wrapper: HTMLElement, path: string, value: boolean): void {
  markCollapsed(wrapper, path, value);
  saveCollapsed();
  refreshToggleAll();
}

const fileWrappers = () => [...$diff.querySelectorAll<HTMLElement>(".dw-file")];

function refreshToggleAll(): boolean {
  const wrappers = fileWrappers();
  const anyOpen = wrappers.some((w) => !w.classList.contains("collapsed"));
  $toggleAll.textContent = anyOpen ? "collapse all" : "expand all";
  $toggleAll.hidden = wrappers.length === 0;
  return anyOpen;
}

$toggleAll.addEventListener("click", () => {
  // If anything is still open, the button closes everything; otherwise it opens.
  const anyOpen = refreshToggleAll();
  for (const w of fileWrappers()) markCollapsed(w, w.dataset.path!, anyOpen);
  saveCollapsed();
  refreshToggleAll();
});

// The toolbar wraps on narrow viewports, so sticky file headers cannot assume
// a fixed offset.
function trackToolbarHeight(): void {
  const bar = document.querySelector<HTMLElement>(".topbar")!;
  const apply = () =>
    document.documentElement.style.setProperty("--topbar-h", `${bar.offsetHeight}px`);
  apply();
  new ResizeObserver(apply).observe(bar);
}
trackToolbarHeight();

function status(text: string, busy = false): void {
  $status.textContent = text;
  $status.classList.toggle("busy", busy);
}

function syncUrl(): void {
  const q = new URLSearchParams();
  if ($base.value) q.set("base", $base.value);
  if ($start.value) q.set("start", $start.value);
  if ($end.value) q.set("end", $end.value);
  if ($trueDiff.checked) q.set("remerge", "0");
  if ($hideTests?.checked) q.set("tests", "0");
  if (view !== "diff") q.set("view", view);
  if ($skeleton.classList.contains("show-docs")) q.set("docs", "1");
  if (scope) q.set("scope", scope);
  history.replaceState(null, "", `${location.pathname}?${q}`);
}

// --- loading --------------------------------------------------------------

async function loadCommits(): Promise<boolean> {
  if (pr) return pr.load();
  const r = await fetch(api("commits", { base: $base.value }));
  const data = (await r.json()) as CommitsResponse;
  if (!r.ok) { status(data.error || `cannot resolve base ref "${$base.value}"`); return false; }
  const want = { start: el.dataset.start, end: el.dataset.end };
  // A literal HEAD option, rather than the newest sha, so the shortcut still
  // works on a branch sitting on its own merge base with no commits listed.
  $start.replaceChildren(
    new Option(`merge base with ${data.base}`, MERGE_BASE),
    new Option("HEAD (last commit)", HEAD),
    new Option("HEAD~1 (before the last commit)", BEFORE_HEAD),
    new Option("@{upstream} (last pushed commit)", UPSTREAM),
  );
  $end.replaceChildren(
    new Option("working tree", WORKTREE),
    new Option("staging area", INDEX),
    new Option("HEAD (last commit)", HEAD),
  );
  for (const c of data.commits) {
    const label = `${c.short}  ${c.subject}${c.merge ? "  [merge]" : ""}  (${c.when})`;
    $start.appendChild(new Option(label, c.sha));
    $end.appendChild(new Option(label, c.sha));
  }
  $start.value = want.start || MERGE_BASE;
  $end.value = want.end || WORKTREE;
  syncScopes();
  el.dataset.start = el.dataset.end = "";
  status("");
  return true;
}

// Anything that throws mid-render (a missing vendored library, a diff the
// parser cannot read) would otherwise leave "loading diff…" up forever.
async function render(): Promise<void> {
  // The diff is drawn even under the skeleton, so a jump from a name to its
  // definition is instant. A skeleton out of sight is only marked stale.
  skeletonFor = testsFor = "";
  try {
    await Promise.all([
      renderDiff(),
      view === "skeleton" ? renderSkeleton() : null,
      view === "tests" ? renderTests() : null,
    ]);
  } catch (err) {
    console.error(err);
    status("loading diff failed");
  }
}

// The range both views are drawn for, as the server reads it.
function rangeQuery(): Query {
  const q: Query = {};
  if ($base.value) q.base = $base.value;  // a PR has its own base, so it names none
  if ($start.value) q.start = $start.value;
  if ($end.value) q.end = $end.value;
  if ($hideTests?.checked) q.tests = "false";
  if (scope) q.scope = scope;
  return q;
}

async function renderDiff(): Promise<void> {
  const gen = ++renderGen;
  syncUrl();
  status("loading diff…", true);
  const q = rangeQuery();
  if ($structural?.checked) q.renderer = "structural";
  if ($trueDiff.checked) q.remerge = "false";

  const fetchStart = performance.now();
  const r = await fetch(api("diff", q));
  const data = (await r.json()) as DiffResponse;
  const fetchMs = performance.now() - fetchStart;
  if (gen !== renderGen) return;
  if (!r.ok || data.error) {
    $diff.replaceChildren();
    const warn = document.createElement("span");
    warn.className = "warn";
    warn.textContent = data.error ?? `loading diff failed (${r.status})`;
    $summary.replaceChildren(warn);
    status("");
    return;
  }

  // The tickbox exists only while the range is one merge commit.
  $trueDiff.parentElement!.hidden = !data.merge;

  const files = data.files || [];
  currentReview = data.review || {};
  shas = data.shas || {};
  testsFrom = new Map(Object.entries(data.tests_from ?? {}));
  currentRange = { start: data.start, end: data.end, remerge: !!data.remerge };
  canExpand = data.renderer === "line" && !data.remerge;
  fileInfo = Object.fromEntries(files.map((f) => [f.path, f]));
  infoByPath = Object.fromEntries(files.map((f) => [renameTarget(f.path), f]));
  seedNoise(files);
  const added = files.reduce((n, f) => n + (f.added || 0), 0);
  const removed = files.reduce((n, f) => n + (f.removed || 0), 0);
  const states = Object.values(currentReview);
  const reviewed = states.filter((v) => v === "reviewed").length;
  const changed = states.filter((v) => v === "changed").length;
  setCount("diff", `${files.length} file${files.length === 1 ? "" : "s"}`);
  $summary.innerHTML =
    `${files.length} files · <span class="add">+${added}</span> <span class="del">−${removed}</span>` +
    testsStat(data) +
    ` · ${reviewed}/${files.length} reviewed` +
    (changed ? ` · <span class="warn">${changed} changed since you reviewed</span>` : "") +
    mergeNote(data) + structuralNote(data) + scopeNote(data);
  lastMap = data.map ?? [];
  drawMap();
  pr?.rendered(files, currentReview);

  const renderStart = performance.now();
  textObserver.disconnect();
  if (data.lazy) {
    $diff.replaceChildren();
    $summary.innerHTML += ` · <span class="warn">diff is large — loading per file</span>`;
    await renderLazy(emphasisedFirst(files, (f) => f), q, gen);
    if (gen !== renderGen) return;
  } else {
    draw(data.diff);
  }
  status("");
  reportProfile(data.profile_id, fetchMs, performance.now() - renderStart);
}

// How much of the range is tests, as one diffstat, and the breakdown by kind
// on hover. With "hide tests" on, the same stat says what was taken out, so
// the page never looks like the whole range.
function testsStat(data: DiffResponse): string {
  const t = data.tests;
  if (!t) return "";
  if (!t.files) return t.hidden ? ` · <span class="tests-stat">no tests in this range</span>` : "";
  const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const breakdown = t.kinds.map((k) => `${k.kind}: ${plural(k.files, "file")}, +${k.added} −${k.removed}`).join("\n");
  const title = `${t.hidden ? "Hidden by \u201chide tests\u201d" : "Tests in this range"}\n${breakdown}`;
  return ` · <span class="tests-stat" title="${esc(title)}" tabindex="0">tests${t.hidden ? " hidden" : ""} ` +
    `<span class="add">+${t.added}</span> <span class="del">−${t.removed}</span></span>`;
}

// Say which of the two readings of a merge commit is on screen, since the
// remerge one can legitimately be empty (a clean merge has no resolution).
function mergeNote(data: DiffResponse): string {
  if (!data.merge) return "";
  return data.remerge
    ? ` · <span class="merge-note">merge commit: showing only the conflict resolution` +
      ` (<code>--remerge-diff</code>); tick <i>true diff</i> for everything it brought in</span>`
    : ` · <span class="merge-note">merge commit: showing the full diff against its first parent</span>`;
}

// The structural diff is drawn by the same renderer, so say what is different
// about what it shows: lines difftastic considers unchanged are context, and
// prose is compared by its words.
function structuralNote(data: DiffResponse): string {
  if (data.renderer !== "structural") return "";
  return ` · <span class="merge-note">structural: only syntactic changes are marked;` +
    ` reformatting and rewrapping are hidden, and plain text is compared word by word (difftastic)</span>`;
}

// Say the diff is narrowed, and offer the way back.
function scopeNote(data: DiffResponse): string {
  if (!data.scope) return "";
  return ` · <span class="scope-note">only <code>${esc(data.scope)}</code>` +
    ` <button type="button" class="linkish" id="scope-clear">show all</button></span>`;
}

// The server can time its own work but not the two stages the user waits
// longest for, so the page posts them back and the profile is the whole journey.
function reportProfile(profileId: string | undefined, fetchMs: number, renderMs: number): void {
  if (!profileId) return;
  const body = JSON.stringify({ profile_id: profileId, fetch_ms: fetchMs, render_ms: renderMs });
  // keepalive: the report must survive the user navigating straight back out.
  fetch("/api/profile", {
    method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true,
  }).catch(() => { /* profiling is never worth breaking the page over */ });
}

// --- drawing --------------------------------------------------------------

// What each drawn file was drawn from, so it can be drawn again in place.
interface Drawn {
  view: FileView;
  key: string;  // the plain path: review state, blob shas and expansions use it
}
const drawn = new WeakMap<HTMLElement, Drawn>();

// Lines the user has expanded, per file. Keyed on the end side's blob sha:
// expanded line numbers mean nothing once the file has changed.
const revealedByFile = new Map<string, Interval[]>();
const revealKey = (key: string) => `${key}\0${shaFor(key)}`;

// A stable anchor per path, for the file list's links.
function anchorFor(path: string): string {
  let h = 5381;
  for (let i = 0; i < path.length; i++) h = ((h * 33) ^ path.charCodeAt(i)) >>> 0;
  return `file-${h.toString(36)}`;
}

function fileListHtml(files: DiffFile[]): string {
  if (!files.length) return "";
  const items = files.map((f) => {
    const info = infoByPath[filePath(f)];
    const path = info?.path ?? filePath(f);
    const dot = info?.emphasis ? `<span class="em-dot em-${info.emphasis.color}"></span>` : "";
    return `<li>${dot}<a href="#${anchorFor(path)}">${esc(displayName(path))}</a></li>`;
  });
  return `<details class="dw-file-list"><summary>files (${files.length})</summary><ol>${items.join("")}</ol></details>`;
}

const displayName = (path: string) => path.replace(" => ", " → ");

// `target` is one file's holder in a lazy render; the whole page otherwise.
// Files that match an `emphasis` rule come first. The sort is stable, so each
// group keeps git's order.
function emphasisedFirst<T>(items: T[], info: (item: T) => FileInfo | undefined): T[] {
  const rank = (item: T) => (info(item)?.emphasis ? 0 : 1);
  return [...items].sort((a, b) => rank(a) - rank(b));
}

function draw(diffText: string, target?: HTMLElement): void {
  const node = target ?? $diff;
  const files = emphasisedFirst(parseDiff(diffText), (f) => infoByPath[filePath(f)]);
  // The PR page lists the files in its rail.
  const html: string[] = target || pr ? [] : [fileListHtml(files)];
  const made: [Drawn, boolean][] = [];
  for (const file of files) {
    const key = filePath(file);
    const path = infoByPath[key]?.path ?? key;
    const d: Drawn = {
      key,
      view: {
        file, sideBySide: $sbs.checked, revealed: revealedByFile.get(revealKey(key)) ?? [],
        testsFrom: testsFrom.get(key) ?? null,
      },
    };
    const ready = prepare(d);
    html.push(renderFile(d.view, { id: anchorFor(path), path, name: displayName(path) }));
    made.push([d, ready]);
  }
  node.innerHTML = html.join("");
  // Pair by order, not by id: a type change (file to symlink) is two entries
  // for one path, so two wrappers share an id.
  const wrappers = node.querySelectorAll<HTMLElement>(":scope > .dw-file");
  made.forEach(([d, ready], i) => {
    const wrapper = wrappers[i];
    if (!wrapper) return;
    drawn.set(wrapper, d);
    if (!ready) textObserver.observe(wrapper);
  });
  if (!target) decorateFiles(node);
}

async function renderLazy(files: FileInfo[], q: Query, gen: number): Promise<void> {
  for (const f of files) {
    const holder = document.createElement("div");
    $diff.appendChild(holder);
    const r = await fetch(api("diff", { ...q, files: f.path }));
    const d = (await r.json()) as DiffResponse;
    if (gen !== renderGen) return;
    if (d.diff) draw(d.diff, holder);
  }
  decorateFiles($diff);
}

function redrawBody(wrapper: HTMLElement): void {
  const d = drawn.get(wrapper);
  const body = wrapper.querySelector(".dw-file-body");
  if (d && body) body.innerHTML = renderBody(d.view);
}

// --- highlighting and expanding ---------------------------------------------
//
// A file is drawn plain first. When it comes near the viewport, the page
// fetches the text of its two sides, highlights each side whole, and draws
// the file again. The end side's text is also what the expanders show.

// One side of a file, kept for the life of the page so that a redraw (the
// side-by-side toggle, live reload) draws at once, with nothing to fetch. The
// keys cannot go stale: the old side is a commit and a path, and the new side
// is its blob sha.
interface Side {
  lines: string[];
  hl: HlLine[] | null;  // null when the language is unknown or the file is too big
}
const sideFetches = new Map<string, Promise<Side | null>>();
const sidesReady = new Map<string, Side | null>();

const textObserver = new IntersectionObserver((entries) => {
  for (const e of entries) {
    if (!e.isIntersecting) continue;
    textObserver.unobserve(e.target);
    enrich(e.target as HTMLElement).catch((err) => console.error(err));
  }
}, { rootMargin: "1200px 0px" });

async function fetchText(rev: string, path: string): Promise<string | null> {
  const r = await fetch(api("text", { rev, path }));
  return r.ok ? r.text() : null;
}

interface SideWant { key: string | null; rev: string; path: string }

// Which sides a file needs, and the cache key of each (null: do not cache).
function wantedSides(d: Drawn): { lang: string | null; expand: boolean; old?: SideWant; new?: SideWant } {
  const f = d.view.file;
  const lang = languageFor(filePath(f));
  const expand = canExpand && f.status !== "deleted";
  const out: ReturnType<typeof wantedSides> = { lang, expand };
  if (f.binary) return out;
  // No hunks: nothing to highlight, but the file can still be opened up and
  // read when it is there at the end of the range (a rename without changes).
  if (!f.hunks.length && !expand) return out;
  // The remerge diff's old side is git's own merge, which is in no commit.
  if (lang && f.hunks.length && f.status !== "added" && !currentRange.remerge) {
    out.old = { key: `${lang}:${currentRange.start}:${f.oldPath}`, rev: currentRange.start, path: f.oldPath };
  }
  if ((lang || expand) && f.status !== "deleted") {
    const sha = shas[d.key];
    out.new = { key: sha ? `${lang}:${sha}` : null, rev: currentRange.end, path: f.newPath };
  }
  return out;
}

function loadSide(want: SideWant, lang: string | null): Promise<Side | null> {
  const cached = want.key === null ? undefined : sideFetches.get(want.key);
  if (cached) return cached;
  const p = fetchText(want.rev, want.path).then((text) => text === null ? null : {
    lines: fileLines(text),
    hl: lang && text.length <= MAX_HIGHLIGHT ? highlightFile(text, lang) : null,
  });
  if (want.key !== null) {
    sideFetches.set(want.key, p);
    p.then((side) => sidesReady.set(want.key!, side), () => sideFetches.delete(want.key!));
  }
  return p;
}

function applySides(d: Drawn, lang: string | null, expand: boolean, old: Side | null, now: Side | null): void {
  if (lang) {
    d.view.highlight = (side, no, text): HlLine => {
      const line = (side === "old" ? old : now)?.hl?.[no - 1];
      if (line && line.map((s) => s.text).join("") === text) return line;
      return highlightLine(text, lang);
    };
  }
  const cut = testsFrom.get(d.key);
  if (cut && now) d.view.testsTo = now.lines.length;
  if (expand && now) d.view.endLines = cut ? now.lines.slice(0, cut - 1) : now.lines;
}

// Use what the cache already has. False when a side still has to be fetched.
function prepare(d: Drawn): boolean {
  const w = wantedSides(d);
  if (!w.old && !w.new) return true;
  const ready = (s?: SideWant) => !s || (s.key !== null && sidesReady.has(s.key));
  if (!ready(w.old) || !ready(w.new)) return false;
  const get = (s?: SideWant) => (s ? sidesReady.get(s.key!) ?? null : null);
  applySides(d, w.lang, w.expand, get(w.old), get(w.new));
  return true;
}

async function enrich(wrapper: HTMLElement): Promise<void> {
  const d = drawn.get(wrapper);
  if (!d) return;
  const w = wantedSides(d);
  if (!w.old && !w.new) return;
  const [old, now] = await Promise.all([
    w.old ? loadSide(w.old, w.lang) : null,
    w.new ? loadSide(w.new, w.lang) : null,
  ]);
  if (drawn.get(wrapper) !== d) return;
  applySides(d, w.lang, w.expand, old, now);
  redrawBody(wrapper);
}

// Side by side, a selection keeps to the side it starts on: the table says
// which, and the CSS makes the other side's code unselectable meanwhile, so
// a copy holds one version of the lines, not both interleaved.
$diff.addEventListener("mousedown", (e) => {
  const cell = (e.target as Element).closest<HTMLTableCellElement>("td");
  const table = cell?.closest<HTMLTableElement>("table.dw-split");
  if (!cell || !table) return;
  // Code rows are old number, old code, new number, new code.
  table.dataset.selectSide = cell.cellIndex < 2 ? "old" : "new";
});

$diff.addEventListener("click", (e) => {
  const btn = (e.target as Element).closest<HTMLButtonElement>(".dw-expand");
  const wrapper = btn?.closest<HTMLElement>(".dw-file");
  const d = wrapper && drawn.get(wrapper);
  if (!btn || !wrapper || !d) return;
  const next = addInterval(d.view.revealed ?? [], { from: Number(btn.dataset.from), to: Number(btn.dataset.to) });
  revealedByFile.set(revealKey(d.key), next);
  d.view.revealed = next;
  redrawBody(wrapper);
});

// --- decorating each file -------------------------------------------------

function tag(className: string, text: string, title?: string): HTMLSpanElement {
  const span = document.createElement("span");
  span.className = className;
  span.textContent = text;
  if (title) span.title = title;
  return span;
}

// The collapse control, the counts and the review tick on each file header.
function decorateFiles(root: HTMLElement): void {
  for (const wrapper of root.querySelectorAll<HTMLElement>(".dw-file")) {
    const header = wrapper.querySelector<HTMLElement>(".dw-file-header");
    if (!header || header.querySelector(".chevron")) continue;
    // The numstat spelling (`dir/{old => new}`) is the key for collapsing.
    const path = wrapper.dataset.path!;
    // Review state and blob shas come from `git diff --raw`, keyed on the plain new path.
    const reviewKey = renameTarget(path);

    const chevron = document.createElement("button");
    chevron.className = "chevron";
    chevron.type = "button";
    chevron.setAttribute("aria-label", "collapse file");
    header.prepend(chevron);

    // The whole header is the hit target, minus the controls sitting on it.
    header.addEventListener("click", (e) => {
      if ((e.target as Element).closest(".review-tick, a")) return;
      setCollapsed(wrapper, path, !wrapper.classList.contains("collapsed"));
    });

    const info = fileInfo[path];
    if (info) {
      const stats = document.createElement("span");
      stats.className = "file-stats";
      stats.innerHTML = info.binary
        ? '<span class="dim">binary</span>'
        : `<span class="add">+${info.added}</span> <span class="del">−${info.removed}</span>`;
      header.appendChild(stats);
      if (info.image) queueImagePane(wrapper, info);
      if (info.untracked) {
        header.appendChild(tag("untracked-tag", "untracked", "not yet added to git; shown as a new file"));
      }
      if (info.noisy) {
        header.appendChild(
          tag("noise-tag", "generated", "matches noise.collapse_by_default; collapsed on first sight"));
      }
      const em = info.emphasis;
      if (em) {
        // The colour and header style are names the config allows, so safe as classes.
        wrapper.classList.add("em", `em-${em.color}`, `em-${em.header}`);
        if (em.label) header.appendChild(tag("em-chip", em.label, "matches an emphasis rule in diffweb.yaml"));
      }
    }

    const stateForFile = currentReview[reviewKey];
    if (stateForFile !== undefined) {
      const label = document.createElement("label");
      label.className = "review-tick";
      const box = document.createElement("input");
      box.type = "checkbox";
      box.checked = stateForFile === "reviewed";
      label.append(box, document.createTextNode("reviewed"));
      header.appendChild(label);

      if (stateForFile === "changed") {
        header.appendChild(tag("badge-changed", "changed since you reviewed"));
        collapsed.delete(path);  // reopen it: there is something new to look at
      } else if (box.checked) {
        collapsed.add(path);
      }

      box.addEventListener("change", () => {
        setCollapsed(wrapper, path, box.checked);
        // Keep the filter honest without waiting for the next render.
        wrapper.classList.toggle("is-reviewed", box.checked);
        applyHideReviewed();
        pr?.reviewed(reviewKey, box.checked);
        fetch(api("reviewed", { path: reviewKey, blob_sha: shaFor(reviewKey), reviewed: String(box.checked) }),
              { method: "POST" });
      });
    }

    wrapper.classList.toggle("collapsed", collapsed.has(path));
    wrapper.classList.toggle("is-reviewed", stateForFile === "reviewed");
  }
  saveCollapsed();
  refreshToggleAll();
  refreshKeys();
  applyHideReviewed();
}

// --- images ---------------------------------------------------------------
//
// git can only say "Binary files differ" about an image, so the page fetches
// each side from /blob and shows them next to each other. The panes are added
// after the diff has painted, and each <img> is loading="lazy", so a branch
// full of screenshots costs nothing until you scroll to one.

function blobUrl(rev: string, path: string): string {
  return api("blob", { rev, path });
}

function queueImagePane(wrapper: HTMLElement, info: FileInfo): void {
  requestAnimationFrame(() => addImagePane(wrapper, info));
}

function addImagePane(wrapper: HTMLElement, info: FileInfo): void {
  const body = wrapper.querySelector(".dw-file-body");
  if (!body || wrapper.querySelector(".image-diff")) return;
  const newPath = renameTarget(info.path);
  const sides: { label: string; url: string; cls: string }[] = [];
  // The remerge diff's "before" is the mechanical merge, which exists nowhere
  // we can fetch it from, so only the resolved result is shown.
  if (info.status !== "A" && !currentRange.remerge) {
    sides.push({ label: "before", url: blobUrl(currentRange.start, info.old_path || newPath), cls: "del" });
  }
  if (info.status !== "D") {
    sides.push({ label: "after", url: blobUrl(currentRange.end, newPath), cls: "add" });
  }
  const pane = document.createElement("div");
  pane.className = "image-diff";
  for (const side of sides) {
    const fig = document.createElement("figure");
    fig.className = `image-side ${side.cls}`;
    const cap = document.createElement("figcaption");
    cap.textContent = side.label;
    const link = document.createElement("a");
    link.href = side.url;
    link.target = "_blank";
    link.rel = "noopener";
    link.title = "open full size";
    const img = document.createElement("img");
    img.loading = "lazy";
    img.decoding = "async";
    img.alt = `${side.label}: ${newPath}`;
    img.src = side.url;
    img.addEventListener("load", () => {
      cap.textContent = `${side.label} · ${img.naturalWidth}×${img.naturalHeight}`;
    });
    img.addEventListener("error", () => {
      cap.textContent = `${side.label} · could not load`;
      fig.classList.add("failed");
    });
    link.appendChild(img);
    fig.append(cap, link);
    pane.appendChild(fig);
  }
  // The pane follows the body rather than sitting in it, so drawing the body
  // again (highlighting, expanding) leaves it alone. A binary file's body is
  // only the "Binary file" note, which the pictures replace; an SVG keeps its
  // text diff and gets the pictures underneath.
  if (info.binary) body.remove();
  wrapper.appendChild(pane);
}

// git's numstat spelling of a rename, `dir/{old => new}.ext`, back to the new path.
function renameTarget(name: string): string {
  const m = name.match(/^(.*)\{(.*) => (.*)\}(.*)$/);
  if (m) return `${m[1]}${m[3]}${m[4]}`;
  return name.includes(" => ") ? name.split(" => ")[1]! : name;
}

function shaFor(path: string): string { return shas[path] || "worktree"; }

// Late in a review most files are ticked off; hiding them leaves just the work.
function applyHideReviewed(): void {
  const on = $hideReviewed.checked;
  document.body.classList.toggle("hide-reviewed", on);
  const hidden = on ? $diff.querySelectorAll(".dw-file.is-reviewed").length : 0;
  $hideReviewed.parentElement!.title = hidden ? `${hidden} reviewed files hidden` : "";
  refreshKeys();
}

// --- range controls -------------------------------------------------------

// Light up whichever shortcut matches the range that is actually selected.
function syncScopes(): void {
  for (const btn of $scopes.querySelectorAll<HTMLElement>(".scope-btn")) {
    const want = SCOPES[btn.dataset.scope!];
    const on = !!want && $start.value === want.start && $end.value === want.end;
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  }
  pr?.syncRange();
}

$scopes.addEventListener("click", (e) => {
  const btn = (e.target as Element).closest<HTMLElement>(".scope-btn");
  const want = btn && SCOPES[btn.dataset.scope!];
  if (!want) return;
  $start.value = want.start;
  $end.value = want.end;
  syncScopes();
  render();
});

// The base picker lists the branches this one is built on; "other ref…" asks
// for anything else, and a ref that resolves joins the list.
let lastBase = $base.value;
// Undefined when cancelled; otherwise the option it added, if any.
function chooseOtherBase(): { added: HTMLOptionElement | null } | undefined {
  const ref = prompt("Base ref (branch, tag or commit):", lastBase)?.trim();
  if (!ref) return undefined;
  const listed = [...$base.options].find((o) => o.value === ref && !o.dataset.other);
  const opt = listed ?? new Option(ref, ref);
  if (!listed) $base.insertBefore(opt, $base.querySelector("option[data-other]"));
  opt.selected = true;
  return { added: listed ? null : opt };
}
$base.addEventListener("change", async () => {
  let added: HTMLOptionElement | null = null;
  if ($base.selectedOptions[0]?.dataset.other) {
    const chosen = chooseOtherBase();
    if (!chosen) { $base.value = lastBase; return; }
    added = chosen.added;
  }
  const r = await fetch(api("base", { base: $base.value }), { method: "POST" });
  if (!r.ok) {
    const { error } = (await r.json()) as { error?: string };
    status(error || `cannot resolve base ref "${$base.value}"`);
    added?.remove();
    $base.value = lastBase;
    return;
  }
  lastBase = $base.value;
  if (await loadCommits()) render();
});
$start.addEventListener("change", () => { syncScopes(); render(); });
$end.addEventListener("change", () => { syncScopes(); render(); });

// --- flame map --------------------------------------------------------------

// Where the change is, by project, above the diff. Clicking a bar narrows the
// diff to that folder or file; the narrowing rides in the URL, while showing
// the map and its depth are remembered per browser.
let scope = params.get("scope") ?? "";
let lastMap: MapFile[] | null = null;
const MAP_KEY = "diffweb.map";
const LEVELS_KEY = "diffweb.map-levels";
let levels = 3;
try {
  $mapBox.checked = localStorage.getItem(MAP_KEY) !== "0";  // on unless turned off
  levels = Number(localStorage.getItem(LEVELS_KEY)) || 3;
} catch { $mapBox.checked = true; }

function drawMap(): void {
  $flame.hidden = !$mapBox.checked || lastMap === null;
  if (lastMap === null) return;
  $flame.innerHTML = mapHtml(lastMap, levels, scope, el.dataset.wtName || "repo root");
  fitCounts($flame);
}

function setScope(next: string): void {
  scope = next;
  void render();
}

attachTips($flame);
attachFit($flame);
$mapBox.addEventListener("change", () => {
  try { localStorage.setItem(MAP_KEY, $mapBox.checked ? "1" : "0"); } catch { /* private mode */ }
  drawMap();
});
$flame.addEventListener("click", (e) => {
  const t = e.target as Element;
  const lv = t.closest<HTMLElement>("[data-levels]");
  if (lv) {
    levels = Number(lv.dataset.levels);
    try { localStorage.setItem(LEVELS_KEY, String(levels)); } catch { /* private mode */ }
    drawMap();
    return;
  }
  const bar = t.closest<HTMLElement>(".fbar[data-scope]");
  if (bar) setScope(bar.dataset.scope === scope ? "" : bar.dataset.scope!);
});
$summary.addEventListener("click", (e) => {
  if ((e.target as Element).closest("#scope-clear")) setScope("");
});

// --- skeleton ---------------------------------------------------------------

// The page reads the range three ways - the diff, its skeleton, its tests -
// each a tab. Only the diff has its own controls (side-by-side, hide tests...),
// and they show only under its tab. The tab rides in the URL as view=;
// skeleton=1 is the older spelling of view=skeleton.
type View = "diff" | "skeleton" | "tests";
const VIEWS: View[] = ["diff", "skeleton", "tests"];
const $tests = byId<HTMLElement>("tests-view");
const $diffOpts = byId<HTMLElement>("diff-opts");
const $tabs = [...document.querySelectorAll<HTMLButtonElement>(".view-tab")];
function viewFromUrl(): View {
  const v = params.get("view");
  if (VIEWS.includes(v as View)) return v as View;
  return params.get("skeleton") === "1" ? "skeleton" : "diff";
}
let view: View = viewFromUrl();

// The figure next to a tab's name, once that reading has been loaded.
function setCount(v: View, text: string): void {
  const n = document.getElementById(`count-${v}`);
  if (n) n.textContent = text;
}

let skeletonFor = "";  // the range the drawn skeleton is for; "" when stale
const openStructs = new Set<string>();  // `path::qual` of the structs showing their fields
let skeletonGen = 0;

// Docstrings under each name, or signatures only (the default): a compact
// table of contents. The URL's docs= wins over what this browser last chose.
const DOCS_KEY = "diffweb.skeleton-docs";
let docsOn = false;
try { docsOn = localStorage.getItem(DOCS_KEY) === "1"; } catch { /* private mode */ }
if (params.has("docs")) docsOn = params.get("docs") === "1";
$skeleton.classList.toggle("show-docs", docsOn);

function showView(v: View): void {
  view = v;
  $diff.hidden = v !== "diff";
  $diffOpts.hidden = v !== "diff";
  $skeleton.hidden = v !== "skeleton";
  $tests.hidden = v !== "tests";
  for (const t of $tabs) t.setAttribute("aria-selected", String(t.dataset.view === v));
}

function setView(v: View): void {
  if (v === view) return;
  showView(v);
  syncUrl();
  if (v === "skeleton" && skeletonFor !== JSON.stringify(skeletonQuery())) void renderSkeleton();
  if (v === "tests" && testsFor !== JSON.stringify(skeletonQuery())) void renderTests();
}

for (const t of $tabs) t.addEventListener("click", () => setView(t.dataset.view as View));
// For the keys: n flips between the diff and the skeleton, 1-3 pick a tab.
document.addEventListener("diffweb:view", (e) => {
  const want = (e as CustomEvent<string>).detail;
  if (want === "toggle-skeleton") setView(view === "skeleton" ? "diff" : "skeleton");
  else if (VIEWS.includes(want as View)) setView(want as View);
});

// "hide tests" is the diff's: the skeleton always reads the whole range, and
// marks which of its files are tests.
function skeletonQuery(): Query {
  const q = rangeQuery();
  delete q.tests;
  return q;
}

async function renderSkeleton(): Promise<void> {
  const gen = ++skeletonGen;
  const q = skeletonQuery();
  const want = JSON.stringify(q);
  if (!$skeleton.childElementCount) $skeleton.textContent = "reading the range’s public names…";
  const r = await fetch(api("skeleton", q));
  const data = (await r.json()) as SkeletonResponse;
  if (gen !== skeletonGen) return;
  if (!r.ok || data.error) {
    $skeleton.innerHTML = `<span class="warn">${esc(data.error ?? `loading skeleton failed (${r.status})`)}</span>`;
    return;
  }
  $skeleton.innerHTML = skeletonHtml(data, $skeleton.classList.contains("show-docs"));
  setCount("skeleton", `${data.names} name${data.names === 1 ? "" : "s"}`);
  // A struct opened to show its fields stays open through a redraw.
  for (const d of $skeleton.querySelectorAll<HTMLDetailsElement>("details.skel-members")) {
    d.open = openStructs.has(d.dataset.key!);
  }
  skeletonFor = want;
}

$skeleton.addEventListener("change", (e) => {
  const box = e.target as HTMLInputElement;
  if (box.id !== "skel-docs") return;
  $skeleton.classList.toggle("show-docs", box.checked);
  try { localStorage.setItem(DOCS_KEY, box.checked ? "1" : "0"); } catch { /* private mode */ }
  syncUrl();
});
// `toggle` does not bubble, so it is caught on the way down.
$skeleton.addEventListener("toggle", (e) => {
  const d = e.target as HTMLElement;
  if (!(d instanceof HTMLDetailsElement) || !d.classList.contains("skel-members")) return;
  if (d.open) openStructs.add(d.dataset.key!); else openStructs.delete(d.dataset.key!);
}, true);
$skeleton.addEventListener("click", (e) => {
  const link = (e.target as Element).closest<HTMLElement>("a.sg");
  if (!link) return;
  e.preventDefault();
  setView("diff");
  void jumpTo(link.dataset.path!, Number(link.dataset.line));
});

// --- tests ------------------------------------------------------------------

// Each test the range adds, changes or removes. Like the skeleton it reads the
// whole range: "hide tests" is the diff's. A name opens the test in the diff,
// turning "hide tests" off first if it would hide it.
let testsFor = "";  // the range the drawn tests are for; "" when stale
let testsGen = 0;

async function renderTests(): Promise<void> {
  const gen = ++testsGen;
  const q = skeletonQuery();
  const want = JSON.stringify(q);
  if (!$tests.childElementCount) $tests.textContent = "reading the range’s tests…";
  const r = await fetch(api("tests", q));
  const data = (await r.json()) as TestsResponse;
  if (gen !== testsGen) return;
  if (!r.ok || data.error) {
    $tests.innerHTML = `<span class="warn">${esc(data.error ?? `loading tests failed (${r.status})`)}</span>`;
    return;
  }
  $tests.innerHTML = testsHtml(data);
  setCount("tests", String(testsTotal(data)));
  testsFor = want;
}

$tests.addEventListener("click", async (e) => {
  const link = (e.target as Element).closest<HTMLElement>("a.tl-name");
  if (!link) return;
  e.preventDefault();
  setView("diff");
  // The diff drawn without its tests has the file, but not the test's line:
  // wait for the one with them before looking.
  if ($hideTests?.checked) {
    $hideTests.checked = false;
    await render();
  }
  void jumpTo(link.dataset.path!, Number(link.dataset.line));
});

// Show `line` (end side) of `path` in the diff. A large range loads file by
// file, so the file may not be drawn yet: wait a little for it.
async function jumpTo(path: string, line: number): Promise<void> {
  const id = anchorFor(infoByPath[path]?.path ?? path);
  let wrapper: HTMLElement | null = null;
  for (let tries = 0; tries < 100 && !(wrapper = document.getElementById(id)); tries++) {
    await new Promise((done) => setTimeout(done, 100));
  }
  if (!wrapper) { status(`${path} is not in the diff`); return; }
  if (wrapper.classList.contains("collapsed")) setCollapsed(wrapper, wrapper.dataset.path!, false);
  if (wrapper.offsetParent === null) { status(`${path} is hidden by “hide reviewed”`); return; }
  // The end side's number is the last number cell of a row, in either layout.
  const row = [...wrapper.querySelectorAll<HTMLTableRowElement>("tr")].find((tr) => {
    const nums = tr.querySelectorAll("td.dw-num");
    return nums[nums.length - 1]?.textContent === String(line);
  });
  const target = row ?? wrapper;
  target.scrollIntoView({ block: "center" });
  if (row) {
    row.classList.add("dw-target");
    setTimeout(() => row.classList.remove("dw-target"), 2000);
  }
}

// Bring a file of the diff to the top of the page, under the top bar.
function showFile(path: string): void {
  const wrapper = document.getElementById(anchorFor(path));
  if (!wrapper) { status(`${renameTarget(path)} is not drawn yet`); return; }
  setView("diff");
  if (wrapper.offsetParent === null) { status(`${renameTarget(path)} is hidden by “hide reviewed”`); return; }
  status("");
  const bar = document.querySelector(".topbar")?.getBoundingClientRect().height ?? 0;
  window.scrollTo({ top: wrapper.getBoundingClientRect().top + window.scrollY - bar - 8 });
}

// Only which view is shown: the first render() draws it, once the range is known.
showView(view);

if (el.dataset.live === "1") {
  const es = new EventSource(`/events/${WT}`);
  es.addEventListener("changed", () => {
    const y = window.scrollY;
    render().then(() => window.scrollTo(0, y));
  });
}

loadCommits().then((ok) => { if (ok) render(); });
