// The HUD page. Everything below the header is drawn here from /api/hud, so
// the first paint, a poll and the refresh button all share one renderer.
// Text from GitHub (titles, logins) only ever goes in through textContent.

import { age } from "../age.ts";

interface Worktree {
  id: string;
  name: string;
}

interface Pr {
  id: string;
  number: number;
  title: string;
  url: string;
  repo: string;
  branch: string;
  author: string | null;
  status: string;
  created_at: number | null;
  updated_at: number | null;
  closed_at: number | null;
  ready_at: number | null;
  // Only in the "reviewed" section: my latest review of it.
  my_review?: { state: string | null; at: number | null };
  worktree?: Worktree | null;
}

interface Section {
  total: number;
  prs: Pr[];
}

interface Overview {
  viewer: string | null;
  cutoff: string;
  sections: { mine: Section; closed: Section; review: Section; reviewed: Section };
}

interface Activity {
  kind: "commit" | "comment" | "review";
  actor: string | null;
  at: number | null;
  state?: string;
}

interface Detail {
  decision: string | null;
  pending: { kind: "user" | "team"; name: string }[];
  // Everyone who has reviewed, with how they last did. Absent in a cache
  // stored before it was added.
  reviewed?: { name: string; state: string; bot: boolean }[];
  last_activity: Activity | null;
  needs_reply: boolean;
}

// Only for my open PRs that are not drafts, and loaded last.
interface Check {
  ci: string | null;
  ready_to_merge: boolean;
}

interface Loaded<T> {
  data: T | null;
  checked_at: number | null;
  stale: boolean;
  error: string | null;
}

// PR node id -> when its mute ends (unix seconds). Sent with every overview.
type Mutes = Record<string, number>;

// Matches forge.REFRESH_AFTER_SECONDS: poll no faster than the server
// considers an answer stale.
const POLL_SECONDS = 120;

const repoOrder: string[] = JSON.parse(document.getElementById("hud-repos")!.textContent || "[]");
const checkedEl = document.getElementById("hud-checked")!;
const errorEl = document.getElementById("hud-error")!;
const refreshButton = document.getElementById("hud-refresh")!;

let overview: Loaded<Overview> | null = null;
let details: Record<string, Detail> = {};
let checks: Record<string, Check> = {};
let muted = new Map<string, number>();
let lastPoll = 0;

function since(at: number | null): string {
  return at === null ? "?" : age(Date.now() / 1000 - at);
}

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className = "",
  text = "",
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

// diffweb's own icon, as the header draws it, for the link to the PR page.
const MARK = document.querySelector<HTMLImageElement>(".brand .mark")?.getAttribute("src") ?? "";

// diffweb's page for a PR: /pr/<owner>/<repo>/<number>.
export const prPage = (pr: Pick<Pr, "repo" | "number">) => `/pr/${pr.repo}/${pr.number}`;

// The catalog's PR chip (to GitHub), diffweb's icon (to its PR page), then the
// title, then a link to the local worktree's diff when one is checked out on
// the PR's branch.
function prCell(pr: Pr, withRepo = false): HTMLTableCellElement {
  const cell = el("td", "hud-pr");
  if (withRepo) cell.append(el("span", "hud-repo", pr.repo.split("/")[1] ?? pr.repo));
  const chip = el("a", `pr-chip pr-${pr.status}`, `#${pr.number}`);
  chip.href = pr.url;
  chip.target = "_blank";
  chip.rel = "noopener";
  chip.title = `${pr.status} on GitHub`;
  const page = el("a", "hud-page");
  page.href = prPage(pr);
  page.title = "Open this PR in diffweb";
  page.setAttribute("aria-label", `#${pr.number} in diffweb`);
  const icon = el("img", "mark");
  icon.src = MARK;
  icon.alt = "";
  icon.width = icon.height = 14;
  page.append(icon);
  cell.append(chip, page, el("span", "hud-title", pr.title));
  if (pr.worktree) {
    const wt = el("a", "hud-wt", pr.worktree.name);
    wt.href = `/w/${pr.worktree.id}`;
    wt.title = "Open the diff of the local worktree on this branch";
    cell.append(wt);
  }
  return cell;
}

const REVIEW_VERBS: Record<string, string> = {
  APPROVED: "approved",
  CHANGES_REQUESTED: "requested changes",
  COMMENTED: "reviewed",
  DISMISSED: "review dismissed",
};

function activityText(a: Activity, viewer: string | null): string {
  const who = a.actor === null ? "someone" : a.actor === viewer ? "you" : a.actor;
  const verb = a.kind === "commit" ? "committed" : a.kind === "comment" ? "commented"
    : REVIEW_VERBS[a.state ?? ""] ?? "reviewed";
  return `${who} ${verb} · ${since(a.at)}`;
}

// Cells filled from the details request. Until it lands they say so.
function lazyCell(kind: "activity" | "reviews", pr: Pr): HTMLTableCellElement {
  const cell = el("td", `hud-${kind} dim`, "…");
  cell.dataset.lazy = kind;
  cell.dataset.pr = pr.id;
  return cell;
}

function fillActivity(cell: HTMLElement, d: Detail, viewer: string | null, mine: boolean): void {
  cell.replaceChildren();
  if (!d.last_activity) {
    cell.textContent = "—";
    return;
  }
  cell.append(el("span", "", activityText(d.last_activity, viewer)));
  if (mine && d.needs_reply) cell.append(el("span", "hud-reply", "↩ needs your reply"));
}

const DECISIONS: Record<string, [label: string, css: string]> = {
  APPROVED: ["approved", "hud-approved"],
  CHANGES_REQUESTED: ["changes requested", "hud-changes"],
};

// How each person reviewed: a mark, a class for its colour, and a tooltip verb.
const REVIEWED: Record<string, [mark: string, css: string, verb: string]> = {
  APPROVED: ["✓", "hud-rv-approved", "approved"],
  CHANGES_REQUESTED: ["✗", "hud-rv-changes", "requested changes"],
  COMMENTED: ["○", "hud-rv-commented", "commented"],
  DISMISSED: ["–", "hud-rv-dismissed", "had their review dismissed"],
};

// One line of the reviews cell: a dim label, then chips.
function reviewLine(label: string, chips: HTMLElement[]): HTMLElement {
  const line = el("div", "hud-review-line");
  line.append(el("span", "hud-waiting", label), ...chips);
  return line;
}

function fillReviews(cell: HTMLElement, d: Detail, c: Check | undefined): void {
  cell.replaceChildren();
  const decision = d.decision ? DECISIONS[d.decision] : undefined;
  if (decision) cell.append(el("span", `hud-decision ${decision[1]}`, decision[0]));
  if (c?.ready_to_merge) {
    const ready = el("span", "hud-merge", "✓ ready to merge");
    ready.title = "Out of draft, every needed review is in, CI is green, and no conflicts";
    cell.append(ready);
  }
  const reviewed = d.reviewed ?? [];
  if (reviewed.length) {
    cell.append(reviewLine("reviewed", reviewed.map((r) => {
      const [mark, css, verb] = REVIEWED[r.state] ?? ["?", "", r.state.toLowerCase()];
      const chip = el("span", `hud-reviewer ${css}`);
      chip.append(el("span", "hud-rv-mark", mark), `@${r.name}`);
      chip.title = `${r.name} ${verb}`;
      return chip;
    })));
  }
  if (d.pending.length) {
    cell.append(reviewLine("waiting on", d.pending.map((r) => {
      const chip = el("span", `hud-reviewer hud-${r.kind}`, r.kind === "team" ? r.name : `@${r.name}`);
      chip.title = r.kind === "team" ? "team review requested" : "review requested";
      return chip;
    })));
  }
  if (!cell.childNodes.length) cell.textContent = "—";
}

// GitHub's rollup of every check and status on the head commit.
const CI: Record<string, [mark: string, css: string, title: string]> = {
  SUCCESS: ["✓", "hud-ci-pass", "CI passed"],
  FAILURE: ["✗", "hud-ci-fail", "CI failed"],
  ERROR: ["✗", "hud-ci-fail", "CI errored"],
  PENDING: ["●", "hud-ci-wait", "CI is running"],
  EXPECTED: ["●", "hud-ci-wait", "CI is waiting for a check to report"],
};

// The CI cell, filled when the checks land. Only my open PRs that are not
// drafts get a link in it, because only those are checked.
function ciCell(pr: Pr): HTMLTableCellElement {
  const cell = el("td", "hud-ci-cell");
  if (pr.status !== "open") return cell;
  const slot = el("a", "hud-ci");
  slot.dataset.ci = pr.id;
  slot.hidden = true;
  slot.href = `${pr.url}/checks`;
  slot.target = "_blank";
  slot.rel = "noopener";
  cell.append(slot);
  return cell;
}

function fillCi(slot: HTMLElement, c: Check | undefined): void {
  const ci = c?.ci ? CI[c.ci] : undefined;
  slot.textContent = ci?.[0] ?? "";
  slot.className = `hud-ci ${ci?.[1] ?? ""}`;
  slot.title = ci?.[2] ?? "";
  slot.hidden = !ci;
}

function applyDetails(): void {
  for (const slot of document.querySelectorAll<HTMLElement>("[data-ci]")) fillCi(slot, checks[slot.dataset.ci!]);
  const viewer = overview?.data?.viewer ?? null;
  for (const cell of document.querySelectorAll<HTMLElement>("[data-lazy]")) {
    const d = details[cell.dataset.pr!];
    if (!d) continue;
    cell.classList.remove("dim");
    if (cell.dataset.lazy === "activity") fillActivity(cell, d, viewer, cell.closest("#section-mine") !== null);
    else fillReviews(cell, d, checks[cell.dataset.pr!]);
  }
}

const HEADER_CLASSES: Record<string, string> = { "ready for": "num", "back in": "num", ci: "hud-ci-col" };

function table(headers: string[], rows: HTMLTableRowElement[]): HTMLTableElement {
  const t = el("table", "catalog hud-table");
  const head = t.createTHead().insertRow();
  for (const h of headers) head.append(el("th", HEADER_CLASSES[h] ?? "", h));
  t.createTBody().append(...rows);
  return t;
}

function row(...cells: HTMLTableCellElement[]): HTMLTableRowElement {
  const tr = el("tr");
  tr.append(...cells);
  return tr;
}

// Configured order first, then anything GitHub returned that we did not list
// (a renamed repo, say), alphabetically.
function byRepo(prs: Pr[]): [string, Pr[]][] {
  const groups = new Map<string, Pr[]>();
  for (const pr of prs) groups.set(pr.repo, [...(groups.get(pr.repo) ?? []), pr]);
  const rank = (repo: string) => {
    const i = repoOrder.findIndex((r) => r.toLowerCase() === repo.toLowerCase());
    return i < 0 ? repoOrder.length : i;
  };
  return [...groups].sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b));
}

function grouped(target: HTMLElement, prs: Pr[], headers: string[], toRow: (pr: Pr) => HTMLTableRowElement): void {
  if (!prs.length) {
    target.replaceChildren(el("p", "empty", "None."));
    return;
  }
  const out: Node[] = [];
  for (const [repo, group] of byRepo(prs)) {
    out.push(el("h3", "hud-repo-name", repo), table(headers, group.map(toRow)));
  }
  target.replaceChildren(...out);
}

function flat(target: HTMLElement, prs: Pr[], headers: string[], toRow: (pr: Pr) => HTMLTableRowElement): void {
  target.replaceChildren(prs.length ? table(headers, prs.map(toRow)) : el("p", "empty", "None."));
}

function count(id: string, shown: number, total: number): void {
  document.getElementById(id)!.textContent = total > shown ? `${shown} of ${total}` : String(total);
}

const REVIEW_STATES: Record<string, string> = {
  APPROVED: "approved",
  CHANGES_REQUESTED: "changes requested",
  COMMENTED: "commented",
  DISMISSED: "dismissed",
};

function myReview(pr: Pr): string {
  const r = pr.my_review;
  const what = (r?.state && REVIEW_STATES[r.state]) || "reviewed";
  return r?.at ? `${what} ${since(r.at)} ago` : what;
}

const isMuted = (pr: Pr) => (muted.get(pr.id) ?? 0) > Date.now() / 1000;

function actionCell(...buttons: HTMLButtonElement[]): HTMLTableCellElement {
  const cell = el("td", "hud-actions");
  cell.append(...buttons);
  return cell;
}

// `seconds` 0 unmutes.
function muteButton(pr: Pr, seconds: number, label: string, title: string): HTMLButtonElement {
  const button = el("button", "hud-mute", label);
  button.type = "button";
  button.title = title;
  button.addEventListener("click", async () => {
    button.disabled = true;
    const got = await postJson<{ muted: Mutes }>(`/api/hud/mute?${new URLSearchParams({ pr: pr.id, seconds: String(seconds) })}`);
    if (got) muted = new Map(Object.entries(got.muted));
    render();
  });
  return button;
}

const newestFirst = (key: "updated_at" | "closed_at") => (a: Pr, b: Pr) => (b[key] ?? 0) - (a[key] ?? 0);
const oldestFirst = (key: "ready_at" | "created_at") => (a: Pr, b: Pr) => (a[key] ?? 0) - (b[key] ?? 0);

function render(): void {
  const data = overview?.data;
  if (!data) return;
  const { mine, closed, review, reviewed } = data.sections;

  grouped(
    document.getElementById("section-mine")!,
    [...mine.prs].sort(newestFirst("updated_at")),
    ["pr", "ci", "last activity", "reviews"],
    (pr) => row(prCell(pr), ciCell(pr), lazyCell("activity", pr), lazyCell("reviews", pr)),
  );
  count("count-mine", mine.prs.length, mine.total);

  document.getElementById("hud-cutoff")!.textContent = new Date(`${data.cutoff}T00:00`)
    .toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
  grouped(
    document.getElementById("section-closed")!,
    [...closed.prs].sort(newestFirst("closed_at")),
    ["pr", "closed"],
    (pr) => row(prCell(pr), el("td", "dim", `${pr.status} ${since(pr.closed_at)} ago`)),
  );
  count("count-closed", closed.prs.length, closed.total);

  // Most overdue first: the PR that has waited longest for me is at the top.
  const reviewRow = (pr: Pr) =>
    row(
      prCell(pr, true),
      el("td", "dim", pr.author ?? "?"),
      el("td", "num", pr.status === "draft" ? "draft" : since(pr.ready_at)),
      lazyCell("activity", pr),
    );
  const headers = ["pr", "author", "ready for", "last activity", ""];
  const waiting = review.prs.filter((p) => !isMuted(p));
  const ready = waiting.filter((p) => p.status !== "draft").sort(oldestFirst("ready_at"));
  const drafts = waiting.filter((p) => p.status === "draft").sort(oldestFirst("created_at"));
  const withMute = (pr: Pr) => {
    const tr = reviewRow(pr);
    tr.append(actionCell(muteButton(pr, 3600, "mute 1h", "Mute for 1 hour"), muteButton(pr, 86400, "mute 1d", "Mute for 1 day")));
    return tr;
  };
  flat(document.getElementById("section-review")!, ready, headers, withMute);
  flat(document.getElementById("section-review-drafts")!, drafts, headers, withMute);
  const mutedPrs = review.prs.filter(isMuted).sort((a, b) => muted.get(a.id)! - muted.get(b.id)!);
  // A <details> that stays in the page, so a redraw does not close it.
  document.getElementById("review-muted")!.hidden = !mutedPrs.length;
  // The same columns as above, so the tables line up.
  flat(document.getElementById("section-review-muted")!, mutedPrs, ["pr", "author", "back in", "last activity", ""], (pr) =>
    row(
      prCell(pr, true),
      el("td", "dim", pr.author ?? "?"),
      el("td", "num", age(muted.get(pr.id)! - Date.now() / 1000)),
      lazyCell("activity", pr),
      actionCell(muteButton(pr, 0, "unmute", "Show it in Waiting for my review again")),
    ),
  );
  count("count-muted", mutedPrs.length, mutedPrs.length);
  count("count-review", waiting.length, review.total - mutedPrs.length);

  // The server sends these newest review first.
  flat(
    document.getElementById("section-reviewed")!,
    reviewed.prs,
    ["pr", "author", "my review", "last activity"],
    (pr) =>
      row(
        prCell(pr, true),
        el("td", "dim", pr.author ?? "?"),
        el("td", "dim", myReview(pr)),
        lazyCell("activity", pr),
      ),
  );
  count("count-reviewed", reviewed.prs.length, reviewed.total);

  applyDetails();
}

function showStatus(): void {
  const parts: string[] = [];
  if (overview?.checked_at) parts.push(`checked ${since(overview.checked_at)} ago`);
  checkedEl.textContent = parts.join(" · ") || (overview ? "never checked" : "loading…");
  const error = overview?.error;
  errorEl.hidden = !error;
  if (error) {
    errorEl.textContent = overview?.data
      ? `Could not refresh: ${error}. Showing what GitHub said ${since(overview.checked_at)} ago.`
      : `Could not ask GitHub: ${error}`;
  }
}

async function getJson<T>(url: string): Promise<T | null> {
  try {
    const r = await fetch(url);
    return r.ok ? ((await r.json()) as T) : null;
  } catch {
    return null;
  }
}

async function postJson<T>(url: string): Promise<T | null> {
  try {
    const r = await fetch(url, { method: "POST" });
    return r.ok ? ((await r.json()) as T) : null;
  } catch {
    return null;
  }
}

async function loadDetails(mode: string): Promise<void> {
  const got = await getJson<Loaded<Record<string, Detail>>>(`/api/hud/details?mode=${mode}`);
  if (!got?.data) return;
  details = got.data;
  applyDetails();
  if (got.stale && mode === "cached") await loadDetails("fresh");
}

async function loadChecks(mode: string): Promise<void> {
  const got = await getJson<Loaded<Record<string, Check>>>(`/api/hud/checks?mode=${mode}`);
  if (!got?.data) return;
  checks = got.data;
  applyDetails();
  if (got.stale && mode === "cached") await loadChecks("fresh");
}

async function load(mode: "cached" | "fresh" | "force"): Promise<void> {
  lastPoll = Date.now();
  const got = await getJson<Loaded<Overview> & { muted?: Mutes }>(`/api/hud?mode=${mode}`);
  if (got) {
    overview = got;
    muted = new Map(Object.entries(got.muted ?? {}));
    render();
    showStatus();
  }
  if (!got?.data) {
    // GitHub answered with an error and nothing is cached: the error says so.
    if (got) for (const p of document.querySelectorAll(".hud-loading")) p.remove();
    return;
  }
  // A stale first paint is followed straight away by a fresh one; the details
  // wait for it, so they are asked for the right set of PRs. The checks are
  // the slowest, so they come last.
  if (got.stale && mode === "cached") return load("fresh");
  await loadDetails(mode);
  await loadChecks(mode);
}

refreshButton.addEventListener("click", async () => {
  refreshButton.classList.add("spinning");
  try {
    await load("force");
  } finally {
    refreshButton.classList.remove("spinning");
  }
});

// Poll only while the tab is visible, and catch up as soon as it is shown.
function maybePoll(): void {
  if (document.visibilityState === "visible" && Date.now() - lastPoll >= POLL_SECONDS * 1000) {
    void load("fresh");
  }
}
document.addEventListener("visibilitychange", maybePoll);
setInterval(() => {
  maybePoll();
  showStatus();
  // A mute that has run out puts its PR back, and the "back in" times move on.
  if (muted.size) render();
}, 15_000);

void load("cached");
