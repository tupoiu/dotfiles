// The /pr page: the lists under the URL box. The box is server-rendered and
// paints at once; the lists come from /api/pr, which counts reviewed files
// with git, so they are filled in after.
// Text from GitHub (titles, repo names) is always escaped.

import { ago } from "./age.ts";
import { esc } from "./diff/render.ts";

interface Row {
  page: string;      // this PR on diffweb
  number: number;
  title: string;
  repo: string;
  status: string;    // open, draft, merged, closed
  added: number | null;
  removed: number | null;
  reviewed: number | null;
  files: number | null;
  opened_at?: number;
  ready_at?: number | null;
}

interface Landing {
  recent: Row[];
  review: Row[] | null;  // null: the HUD is off, or has never loaded
}

const dash = "&mdash;";

function rowHtml(r: Row, when: number | null | undefined): string {
  const churn = r.added === null || r.removed === null
    ? `<span class="dim">${dash}</span>`
    : `<span class="add">+${r.added}</span> <span class="del">&minus;${r.removed}</span>`;
  const reviewed = r.reviewed && r.files ? `${r.reviewed} / ${r.files}` : dash;
  const page = esc(r.page);
  return `<tr><td class="hud-pr"><a class="pr-chip pr-${esc(r.status)}" href="${page}">#${r.number}</a>` +
    `<a href="${page}">${esc(r.title)}</a></td>` +
    `<td class="dim"><code>${esc(r.repo)}</code></td>` +
    `<td class="num churn">${churn}</td>` +
    `<td class="num dim">${reviewed}</td>` +
    `<td class="dim">${when ? ago(when) : dash}</td></tr>`;
}

function fill(name: string, rows: Row[], whenHead: string, when: (r: Row) => number | null | undefined, empty: string): void {
  const section = document.getElementById(name)!;
  section.hidden = false;
  document.getElementById(`count-${name}`)!.textContent = rows.length ? String(rows.length) : "";
  document.getElementById(`section-${name}`)!.innerHTML = rows.length
    ? `<table class="catalog hud-table"><thead><tr><th>pull request</th><th>repo</th>` +
      `<th class="num">+/&minus;</th><th class="num">reviewed</th><th>${whenHead}</th></tr></thead>` +
      `<tbody>${rows.map((r) => rowHtml(r, when(r))).join("")}</tbody></table>`
    : `<p class="empty">${empty}</p>`;
}

async function load(): Promise<void> {
  const r = await fetch("/api/pr");
  if (!r.ok) return;
  const data = (await r.json()) as Landing;
  fill("recent", data.recent, "opened here", (row) => row.opened_at, "No pull request opened here yet.");
  if (data.review) {
    fill("review", data.review, "ready since", (row) => row.ready_at, "Nothing waits for your review.");
  }
}

void load();
