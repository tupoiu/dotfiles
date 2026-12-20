// The PR page's own parts: the header, and the rail of facts, commits and
// files. The diff beside it is the worktree page's, drawn by worktree.ts,
// which calls in here through a PrPage.
//
// The range on screen lives in the two hidden <select>s worktree.ts reads, so
// there is one source of truth: a click in the rail sets them, and the rail
// lights up from whatever they hold.
// Text from GitHub and git (titles, logins, subjects) is always escaped.

import { age, age2, ago } from "./age.ts";
import { esc } from "./diff/render.ts";
import { markdownHtml } from "./markdown.ts";

// --- what the server sends --------------------------------------------------

interface Meta {
  number: number;
  title: string;
  url: string;
  repo: string;
  status: string;   // open, draft, merged, closed
  author: string | null;
  created_at: number | null;
  branch: string;
  base: string;
  body: string;
  checks: { state: "pass" | "fail" | "wait" | null; pass: number; fail: number; wait: number };
  decision: string | null;
  requested: string[];
  reviews: { login: string; state: string }[];
}

export interface Commit {
  sha: string;
  short: string;
  subject: string;
  author: string;
  when: string;
  at: number;       // unix seconds, committer time
  merge: boolean;
}

interface Opened {
  error: string | null;   // with a PR: the refresh failed, and this is the stored answer
  pr: Meta;
  checked_at: number;
  stale: boolean;
  head: string;
  merge_base: string;
  commits: Commit[];      // newest first, as git logs them
  // The head the look before this one ended on, and how many commits are
  // newer. `new` is null when the branch was rewritten since.
  seen: { sha: string; new: number | null } | null;
  worktree: { id: string; name: string } | null;
}

// --- what worktree.ts gives and gets ----------------------------------------

export interface RailFile {
  path: string;   // numstat spelling: `dir/{old => new}` for a rename
  added: number | null;
  removed: number | null;
  binary: boolean;
  emphasis?: { color: string } | null;
}

type Range = { start: string; end: string };

export interface PrHost {
  api: string;                    // /api/pr/owner/repo/123
  start: HTMLSelectElement;
  end: HTMLSelectElement;
  want: Range;                    // the range the URL asked for
  scopes: Record<string, Range>;  // the range each button under the commits picks
  syncScopes(): void;             // light the buttons up for the range selected
  render(): void | Promise<void>;
  jump(path: string): void;       // bring a file of the diff into view
  anchor(path: string): string;   // the id of a file's wrapper in the diff
  target(path: string): string;   // a numstat spelling as the plain new path
}

export interface PrPage {
  load(): Promise<boolean>;
  syncRange(): void;
  rendered(files: RailFile[], review: Record<string, string>): void;
  reviewed(path: string, on: boolean): void;
}

const byId = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const RAIL_KEY = "diffweb.rail";

export function initPr(host: PrHost): PrPage {
  const $layout = byId("pr-layout");
  const $rail = byId("rail");
  const $toggle = byId<HTMLButtonElement>("rail-toggle");
  const $mini = byId("rail-mini");
  const $commits = byId("commits");
  const $tree = byId("tree");
  const $refresh = byId<HTMLButtonElement>("pr-refresh");
  const $summary = byId("summary");

  let opened: Opened | null = null;
  let commits: Commit[] = [];       // oldest first: the order the rail lists them in
  let stats: Record<string, [number, number]> = {};
  // Each commit's test lines, asked for after `stats` (they're slower to
  // count); null until they arrive. A commit with no tests has no entry.
  let testStats: Record<string, [number, number]> | null = null;
  let files: RailFile[] = [];
  let review: Record<string, string> = {};
  let anchorAt: number | null = null;  // where a shift-click range starts

  // --- the range ------------------------------------------------------------

  const last = () => commits.length - 1;

  // Commits `from` to `to`, as the two ends the diff routes take. An empty
  // start is the merge base and an empty end is the PR's head.
  function rangeOf(from: number, to: number): Range {
    return {
      start: from <= 0 ? "" : `${commits[from]!.sha}~1`,
      end: to >= last() ? "" : commits[to]!.sha,
    };
  }

  // The commits the selected range covers, or null when it is not one the
  // rail can make (a range typed into the URL).
  function selected(): { from: number; to: number } | null {
    const { value: start } = host.start;
    const { value: end } = host.end;
    const from = start === "" ? 0 : commits.findIndex((c) => `${c.sha}~1` === start);
    const to = end === "" ? last() : commits.findIndex((c) => c.sha === end);
    return from < 0 || to < from ? null : { from, to };
  }

  function option(select: HTMLSelectElement, value: string): void {
    if (![...select.options].some((o) => o.value === value)) select.add(new Option(value, value));
  }

  function setRange(range: Range): void {
    option(host.start, range.start);
    option(host.end, range.end);
    host.start.value = range.start;
    host.end.value = range.end;
    host.syncScopes();
    void host.render();
  }

  // The first new commit's place in the list, or null when nothing is new.
  function firstNew(): number | null {
    const n = opened?.seen?.new;
    return n ? commits.length - n : null;
  }

  // Everything a range can be made of, as options, so a value can be set.
  // `keep` is the range to hold on to: the URL's at first, then the current one.
  function fillSelects(keep: Range): void {
    host.start.replaceChildren(new Option("merge base", ""));
    host.end.replaceChildren(new Option("PR head", ""));
    for (const c of commits) {
      host.start.add(new Option(c.short, `${c.sha}~1`));
      host.end.add(new Option(c.short, c.sha));
    }
    const all = { start: "", end: "" };
    for (const key of Object.keys(host.scopes)) delete host.scopes[key];
    host.scopes.pr = all;
    host.scopes.last = commits.length ? rangeOf(last(), last()) : all;
    const from = firstNew();
    if (from !== null) host.scopes.new = rangeOf(from, last());
    byId("scope-new").hidden = from === null;
    // A range of commits that are gone (the branch was rewritten) falls back
    // to the whole PR. Anything else from the URL is kept as it is.
    const gone = (v: string) => /^[0-9a-f]{40}(~1)?$/.test(v) && ![...host.start.options, ...host.end.options].some((o) => o.value === v);
    const range = gone(keep.start) || gone(keep.end) ? all : keep;
    option(host.start, range.start);
    option(host.end, range.end);
    host.start.value = range.start;
    host.end.value = range.end;
    host.syncScopes();
  }

  // --- drawing ----------------------------------------------------------------

  function drawHeader(d: Opened): void {
    const pr = d.pr;
    document.title = `#${pr.number} ${pr.title} · diffweb`;
    if (pr.repo) byId("pr-repo").textContent = pr.repo;
    const chip = byId<HTMLAnchorElement>("pr-chip");
    chip.className = `pr-chip pr-${pr.status}`;
    chip.title = `${pr.status}: open on GitHub`;
    byId("pr-title").textContent = pr.title;
    drawHeadNote();
    const desc = byId("pr-desc");
    desc.hidden = !pr.body.trim();
    byId("pr-desc-body").innerHTML = markdownHtml(pr.body);
  }

  function drawHeadNote(): void {
    if (!opened) return;
    const failed = opened.error
      ? ` · <span class="warn" title="${esc(opened.error)}">GitHub did not answer</span>` : "";
    byId("pr-head").innerHTML =
      `head <code>${esc(opened.head.slice(0, 7))}</code> · checked ${age(Date.now() / 1000 - opened.checked_at)} ago${failed}`;
  }

  const chips = (names: string[]) => names.map((n) => `<span class="hud-reviewer">${esc(n)}</span>`).join("");

  function checksHtml(pr: Meta): string {
    const c = pr.checks;
    if (!c.state) return `<span class="dim">none</span>`;
    const text = c.state === "pass" ? "✓ passed"
      : c.state === "fail" ? `✗ ${c.fail} failed`
      : `● ${c.wait} running`;
    return `<a class="hud-ci hud-ci-${c.state}" href="${esc(pr.url)}/checks" target="_blank" rel="noopener"` +
      ` title="${c.pass} passed, ${c.fail} failed, ${c.wait} running">${text}</a>`;
  }

  function reviewsHtml(pr: Meta): string {
    const by = (state: string) => pr.reviews.filter((r) => r.state === state).map((r) => r.login);
    const parts: string[] = [];
    const approved = by("APPROVED");
    const changes = by("CHANGES_REQUESTED");
    if (changes.length) parts.push(`<span class="hud-decision hud-changes">changes requested by</span>${chips(changes)}`);
    if (approved.length) parts.push(`<span class="hud-decision hud-approved">approved by</span>${chips(approved)}`);
    if (pr.requested.length) parts.push(`<span class="hud-waiting">waiting on</span>${chips(pr.requested)}`);
    return parts.join(" ") || `<span class="dim">none yet</span>`;
  }

  function drawFacts(d: Opened): void {
    const pr = d.pr;
    const rows: [string, string][] = [
      ["author", esc(pr.author ?? "unknown") + (pr.created_at ? ` · opened ${ago(pr.created_at)}` : "")],
      ["branch", `<span class="branch">${esc(pr.branch)}</span><span class="arrow">&rarr;</span><span class="branch">${esc(pr.base)}</span>`],
    ];
    if (pr.status !== "open") rows.push(["state", esc(pr.status)]);
    rows.push(["checks", checksHtml(pr)], ["reviews", reviewsHtml(pr)]);
    if (d.worktree) {
      rows.push(["local", `<a class="hud-wt" href="/w/${esc(d.worktree.id)}"` +
        ` title="A local worktree is on this branch: open its diff page">${esc(d.worktree.name)}</a>`]);
    }
    byId("pr-facts").innerHTML = rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("");
  }

  // Nothing for a commit with no lines of its own, which is what a merge is.
  const statHtml = (sha: string): string => {
    const s = stats[sha];
    return s && (s[0] || s[1]) ? ` · <span class="add">+${s[0]}</span> <span class="del">−${s[1]}</span>` : "";
  };

  // Nothing until the counts arrive, and nothing for a merge.
  const testsHtml = (c: Commit): string => {
    if (!testStats || c.merge) return "";
    const s = testStats[c.sha];
    return s ? `tests <span class="add">+${s[0]}</span> <span class="del">−${s[1]}</span>` : "no tests";
  };

  const commitAge = (at: number): string => age2(Date.now() / 1000 - at);

  // The ages move on while the page is open; only their text is redrawn.
  function tickCommitAges(): void {
    for (const span of $commits.querySelectorAll<HTMLElement>(".cwhen")) {
      span.textContent = commitAge(Number(span.dataset.at));
    }
  }

  function drawCommits(): void {
    const mark = firstNew();
    const seen = opened?.seen;
    const items = commits.map((c, i) => {
      const line = mark === i
        ? `<li class="seen-mark">you looked up to here · ${commits.length - i} new</li>` : "";
      const title = `${c.author}, ${c.when} (${new Date(c.at * 1000).toLocaleString()})\nClick: this commit on its own. Shift-click: every commit from the last one clicked to this one.`;
      return `${line}<li><button type="button" class="commit" data-i="${i}" aria-pressed="false" title="${esc(title)}">` +
        `<span class="dot"></span><span><span class="sub">${esc(c.subject)}</span>` +
        `<span class="sha"><span>${esc(c.short)}${c.merge ? " · merge" : ""}<span class="cstat" data-sha="${c.sha}">${statHtml(c.sha)}</span></span>` +
        `<span class="cwhen" data-at="${c.at}">${commitAge(c.at)}</span></span>` +
        `<span class="ctests" data-i="${i}">${testsHtml(c)}</span></span></button></li>`;
    });
    // Name the ends, so it's plain which way the list runs.
    if (commits.length > 1) {
      items.unshift(`<li class="end-mark">oldest</li>`);
      items.push(`<li class="end-mark">newest · head</li>`);
    }
    if (seen && seen.new === null) {
      items.unshift(`<li class="seen-mark">rewritten since you looked</li>`);
    }
    if (!commits.length) items.push(`<li class="empty-note">No commits: the head is on its base.</li>`);
    $commits.innerHTML = items.join("");
    syncRange();
  }

  function syncRange(): void {
    const sel = selected();
    for (const btn of $commits.querySelectorAll<HTMLElement>(".commit")) {
      const i = Number(btn.dataset.i);
      btn.setAttribute("aria-pressed", sel && i >= sel.from && i <= sel.to ? "true" : "false");
    }
    const n = commits.length;
    const shown = sel ? sel.to - sel.from + 1 : 0;
    byId("commits-n").textContent = !n ? "0"
      : !sel ? `${n} · another range`
      : shown === n ? `${n} · showing all`
      : `${n} · showing ${shown}`;
  }

  // --- the files ------------------------------------------------------------

  interface Dir { name: string; dirs: Map<string, Dir>; files: { name: string; file: RailFile }[] }

  function tree(): Dir {
    const root: Dir = { name: "", dirs: new Map(), files: [] };
    for (const file of files) {
      const parts = host.target(file.path).split("/");
      let dir = root;
      for (const part of parts.slice(0, -1)) {
        let next = dir.dirs.get(part);
        if (!next) dir.dirs.set(part, (next = { name: part, dirs: new Map(), files: [] }));
        dir = next;
      }
      dir.files.push({ name: parts[parts.length - 1]!, file });
    }
    return root;
  }

  const indent = (depth: number) => `style="padding-left: ${10 + 14 * depth}px"`;

  function dirHtml(dir: Dir, depth: number): string {
    const rows = dir.files.map(({ name, file }) => {
      const key = host.target(file.path);
      const state = review[key];
      const done = state === "reviewed";
      const dot = file.emphasis ? `<span class="em-dot em-${esc(file.emphasis.color)}"></span>` : "";
      const counts = file.binary ? `<span class="dim">binary</span>`
        : `<span class="add">+${file.added ?? 0}</span> <span class="del">−${file.removed ?? 0}</span>`;
      const changed = state === "changed" ? `<span class="chg" title="changed since you reviewed it">changed</span> ` : "";
      return `<li class="${done ? "done" : ""}" data-path="${esc(file.path)}" ${indent(depth)}>` +
        `<span class="tick"${done ? ` aria-label="reviewed"` : ""}>${done ? "✓" : ""}</span>${dot}` +
        `<a href="#${host.anchor(file.path)}" title="${esc(file.path)}">${esc(name)}</a>` +
        `<span class="st">${changed}${counts}</span></li>`;
    });
    for (let sub of dir.dirs.values()) {
      // A folder that holds only one folder is drawn as one row: `a/b/`.
      let name = sub.name;
      while (!sub.files.length && sub.dirs.size === 1) {
        sub = sub.dirs.values().next().value!;
        name += `/${sub.name}`;
      }
      rows.push(`<li class="dir" ${indent(depth)}>${esc(name)}/</li>`, dirHtml(sub, depth + 1));
    }
    return rows.join("");
  }

  function drawFiles(): void {
    const total = files.length;
    const done = files.filter((f) => review[host.target(f.path)] === "reviewed").length;
    const added = files.reduce((n, f) => n + (f.added ?? 0), 0);
    const removed = files.reduce((n, f) => n + (f.removed ?? 0), 0);
    byId("files-n").innerHTML =
      `${done} / ${total} reviewed · <span class="add">+${added}</span> <span class="del">−${removed}</span>`;
    byId("files-progress").style.width = total ? `${(100 * done) / total}%` : "0";
    $tree.innerHTML = total ? dirHtml(tree(), 0) : `<li class="empty-note">No files in this range.</li>`;
    const fresh = opened?.seen?.new;
    $mini.innerHTML = `<span>${done} / ${total}<br>reviewed</span>` +
      (fresh ? `<span class="new">${fresh} new<br>commit${fresh === 1 ? "" : "s"}</span>` : "");
    markHere();
  }

  // The file being read: the first one still on screen under the top bar.
  let hereQueued = false;
  function markHere(): void {
    hereQueued = false;
    const limit = (document.querySelector(".topbar")?.getBoundingClientRect().height ?? 0) + 8;
    const wrappers = [...document.querySelectorAll<HTMLElement>("#diff .dw-file")];
    const current = wrappers.find((w) => w.offsetParent !== null && w.getBoundingClientRect().bottom > limit);
    const path = current?.dataset.path;
    for (const row of $tree.querySelectorAll<HTMLElement>("li[data-path]")) {
      const here = row.dataset.path === path;
      if (here === row.classList.contains("here")) continue;
      row.classList.toggle("here", here);
      // Keep it in sight in a rail that scrolls by itself, without moving the page.
      if (here && $rail.scrollHeight > $rail.clientHeight) {
        const box = row.getBoundingClientRect();
        const rail = $rail.getBoundingClientRect();
        if (box.top < rail.top) $rail.scrollTop -= rail.top - box.top + 8;
        else if (box.bottom > rail.bottom) $rail.scrollTop += box.bottom - rail.bottom + 8;
      }
    }
  }
  window.addEventListener("scroll", () => {
    if (hereQueued) return;
    hereQueued = true;
    requestAnimationFrame(markHere);
  }, { passive: true });

  // --- opening ----------------------------------------------------------------

  function fail(message: string): void {
    const warn = document.createElement("span");
    warn.className = "warn";
    warn.textContent = message;
    $summary.replaceChildren(warn);
  }

  async function open(mode: "cached" | "fresh" | "force"): Promise<Opened | null> {
    let data: Opened;
    try {
      const r = await fetch(`${host.api}?mode=${mode}`);
      data = (await r.json()) as Opened;
      if (!r.ok || !data.pr) {
        // A failed refresh leaves what is on screen alone.
        if (!opened) fail(data.error ?? `opening the pull request failed (${r.status})`);
        return null;
      }
    } catch {
      if (!opened) fail("opening the pull request failed: the diffweb server did not answer");
      return null;
    }
    return data;
  }

  // Show what the server said. True when the commits are not the ones on
  // screen, so the diff has to be drawn again.
  function apply(data: Opened, keep: Range): boolean {
    const moved = !opened || opened.head !== data.head || opened.merge_base !== data.merge_base;
    opened = data;
    drawHeader(data);
    drawFacts(data);
    if (moved) {
      commits = [...data.commits].reverse();
      anchorAt = null;
      fillSelects(keep);
      testStats = null;
      void loadStats().then(loadTests);
    }
    drawCommits();
    // The list is oldest first and scrolls in its box: start at the newest,
    // where the line between seen and new is.
    if (moved) $commits.scrollTop = $commits.scrollHeight;
    return moved;
  }

  async function loadStats(): Promise<void> {
    const head = opened?.head;
    try {
      const r = await fetch(`${host.api}/commit-stats`);
      if (!r.ok || opened?.head !== head) return;
      stats = (await r.json()) as Record<string, [number, number]>;
    } catch { return; }
    for (const span of $commits.querySelectorAll<HTMLElement>(".cstat")) {
      span.innerHTML = statHtml(span.dataset.sha!);
    }
  }

  // Last of the rail's loads: the commits' test lines.
  async function loadTests(): Promise<void> {
    const head = opened?.head;
    try {
      const r = await fetch(`${host.api}/commit-tests`);
      if (!r.ok || opened?.head !== head) return;
      testStats = (await r.json()) as Record<string, [number, number]>;
    } catch { return; }
    for (const span of $commits.querySelectorAll<HTMLElement>(".ctests")) {
      span.innerHTML = testsHtml(commits[Number(span.dataset.i)]!);
    }
  }

  async function refresh(mode: "fresh" | "force"): Promise<void> {
    $refresh.classList.add("spinning");
    const data = await open(mode);
    $refresh.classList.remove("spinning");
    if (!data) return;
    if (apply(data, { start: host.start.value, end: host.end.value })) void host.render();
  }

  async function load(): Promise<boolean> {
    // The first visit to a PR waits for gh and a fetch; later ones do not.
    byId("status").textContent = "opening the pull request…";
    byId("status").classList.add("busy");
    const data = await open("cached");
    byId("status").textContent = "";
    byId("status").classList.remove("busy");
    if (!data) return false;
    apply(data, host.want);
    // Painted from the stored answer: now ask GitHub, behind the page.
    if (data.stale) void refresh("fresh");
    return true;
  }

  // --- wiring ---------------------------------------------------------------

  $commits.addEventListener("click", (e) => {
    const btn = (e.target as Element).closest<HTMLElement>(".commit");
    if (!btn) return;
    const i = Number(btn.dataset.i);
    const sel = selected();
    if (e.shiftKey && anchorAt !== null) {
      setRange(rangeOf(Math.min(anchorAt, i), Math.max(anchorAt, i)));
      return;
    }
    anchorAt = i;
    // A second click on the one commit shown goes back to the whole PR.
    const alone = sel && sel.from === i && sel.to === i && commits.length > 1;
    setRange(alone ? { start: "", end: "" } : rangeOf(i, i));
  });

  $tree.addEventListener("click", (e) => {
    const link = (e.target as Element).closest("a");
    const row = link?.closest<HTMLElement>("li[data-path]");
    if (!row) return;
    e.preventDefault();
    host.jump(row.dataset.path!);
  });

  $refresh.addEventListener("click", () => void refresh("force"));
  setInterval(drawHeadNote, 30_000);
  setInterval(tickCommitAges, 10_000);

  function setRail(open: boolean): void {
    $layout.classList.toggle("rail-collapsed", !open);
    $toggle.setAttribute("aria-expanded", String(open));
  }
  let railOpen = true;
  try { railOpen = localStorage.getItem(RAIL_KEY) !== "0"; } catch { /* private mode */ }
  setRail(railOpen);
  $toggle.addEventListener("click", () => {
    railOpen = !railOpen;
    setRail(railOpen);
    try { localStorage.setItem(RAIL_KEY, railOpen ? "1" : "0"); } catch { /* private mode */ }
  });

  return {
    load,
    syncRange,
    rendered(nextFiles, nextReview) {
      files = nextFiles;
      review = { ...nextReview };
      drawFiles();
    },
    reviewed(path, on) {
      review[path] = on ? "reviewed" : "new";
      drawFiles();
    },
  };
}
