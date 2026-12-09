// The desk page. It draws the view the backend returns and sends Peter's
// actions back. Which papers exist, where they sit, and what they say is all
// decided by the backend (desk/papers.py).

type Flag = { level: "important" | "urgent"; label: string };
type Volatile = { age: string; wait_note: string; freshness: string; freshness_tone: "live" | "stale" | "idle" };
type MuteOption = { id: string; label: string; short_label: string };
type MuteGroup = { label: string; options: MuteOption[]; default_option_id: string };
type Paper = {
  id: string;
  kind: "pr" | "status";
  section: string;
  ownership: "mine" | "theirs";
  ownership_label: string;
  kind_label: string;
  title: string;
  title_html: string;
  note_html: string;
  lead_html: string;
  todos: { html: string; done: boolean }[];
  todo_summary: string;
  blocks: { title: string; html: string }[];
  links: { label: string; url: string }[];
  source_label: string;
  agent_label: string;
  flag: Flag | null;
  tone: "" | "urgent" | "done" | "failed";
  minimised: boolean;
  can_minimise: boolean;
  mute_groups: MuteGroup[];
  can_put_away: boolean;
  volatile: Volatile;
  fingerprint: string;
};
type OffDeskPaper = { id: string; title: string; label: string };
type Section = { id: string; title: string; papers: Paper[] };
type DeskView = {
  sections: Section[];
  muted: OffDeskPaper[];
  put_away: OffDeskPaper[];
  notices: string[];
  count_label: string;
  tab_title: string;
};

const POLL_MS = 5000;
const SVG_NS = "http://www.w3.org/2000/svg";

// The tablets on the page, so a poll rebuilds only the ones whose fingerprint changed.
const built = new Map<string, { fingerprint: string; minimised: boolean; el: HTMLElement }>();
// The collapsible blocks Peter has opened: "paper id\nposition\nblock title".
const openBlocks = new Set<string>();
let firstRender = true;
// Goes up with every action, so a poll that started before one can't redraw the older view over it.
let actions = 0;
// What went wrong with the last action, kept on screen for a while.
let failure: { message: string; until: number } | null = null;
const FAILURE_MS = 10_000;
// Whether this browser says when a select's list is open (the `:open` selector).
const CAN_SEE_OPEN_LIST = CSS.supports("selector(:open)");
// The size of everything on the desk. Peter's choice is kept in this browser.
const DEFAULT_ZOOM_PERCENT = 95;
const MIN_ZOOM_PERCENT = 70;
const MAX_ZOOM_PERCENT = 130;
const ZOOM_STEP_PERCENT = 5;
const ZOOM_STORAGE_KEY = "desk.zoom_percent";

function el<K extends keyof HTMLElementTagNameMap>(tag: K, className = "", text = ""): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function icon(symbol: string, className = "icon"): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", className);
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", `#${symbol}`);
  svg.append(use);
  return svg;
}

/** Text the backend already cleaned (desk/cleanhtml.py). */
function rich(html: string, className = "rich"): HTMLDivElement {
  const node = el("div", className);
  node.innerHTML = html;
  for (const link of node.querySelectorAll("a")) link.target = "_blank";
  return node;
}

function disclosure(paperId: string, position: string, title: string, ...content: Node[]): HTMLDetailsElement {
  const details = el("details", "disclosure");
  // The TODO block's title carries its count, which changes; it's known by its position alone.
  const key = position === "todos" ? `${paperId}\ntodos` : `${paperId}\n${position}\n${title}`;
  details.open = openBlocks.has(key);
  details.addEventListener("toggle", () => {
    if (details.open) openBlocks.add(key);
    else openBlocks.delete(key);
  });
  details.append(el("summary", "", title), ...content);
  return details;
}

function button(label: string, onClick: () => void): HTMLButtonElement {
  const node = el("button", "", label);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

/**
 * One mute control, in two parts. "Mute" mutes for the group's default duration. The part beside
 * it shows that duration and opens the list of the group's durations; choosing one mutes for it.
 * Either way the paper is muted straight away.
 */
function muteControl(paper: Paper, group: MuteGroup): HTMLElement | null {
  const defaultOption = group.options.find((option) => option.id === group.default_option_id);
  if (!defaultOption) return null;
  const mute = button("Mute", () => act("mute", { paper_id: paper.id, duration: defaultOption.id }));
  mute.setAttribute("aria-label", `Mute for ${defaultOption.label}: ${paper.title}`);

  const select = el("select");
  select.setAttribute("aria-label", `${group.label}: ${paper.title}`);
  // What the closed list reads: the default duration. It's a heading, not one of the choices,
  // so choosing the default from the list is still a change.
  const heading = new Option(defaultOption.short_label, "", true, true);
  heading.disabled = true;
  heading.hidden = true;
  select.append(heading);
  for (const option of group.options) {
    const choice = new Option(option.short_label, option.id);
    choice.setAttribute("aria-label", option.label);
    select.append(choice);
  }
  select.addEventListener("change", async () => {
    await act("mute", { paper_id: paper.id, duration: select.value });
    // If the mute failed the paper is still here: show the heading again.
    select.selectedIndex = 0;
  });
  select.addEventListener("keydown", (event) => {
    // An arrow key on a closed list chooses the next duration, which would mute at once
    // with no way to reach the others. Open the list instead.
    const arrow = event.key === "ArrowDown" || event.key === "ArrowUp";
    if (!arrow || !CAN_SEE_OPEN_LIST || select.matches(":open")) return;
    event.preventDefault();
    select.showPicker();
  });
  // The wrapper carries the caret (desk.css), which a select can't draw itself.
  const dropdown = el("span", "dropdown");
  dropdown.append(select);
  const control = el("span", "mute-control");
  control.append(mute, dropdown);
  return control;
}

function tiltClass(id: string): string {
  let sum = 0;
  for (const char of id) sum = (sum * 31 + char.charCodeAt(0)) % 997;
  return `tilt-${sum % 5}`; // tilt-4 has no rule: that paper lies straight
}

function buildPaper(paper: Paper): HTMLElement {
  const open = !paper.minimised;
  const tablet = el("article", `tablet ${tiltClass(paper.id)}`);
  tablet.dataset.paperId = paper.id;
  tablet.classList.toggle("is-open", open);
  if (paper.tone) tablet.classList.add(`tone-${paper.tone}`);

  const summary = el("header", "tablet-summary");
  const kind = el("span", "kind");
  kind.append(icon(paper.kind === "pr" ? "pr-icon" : "status-icon"), el("span", "kind-label", paper.kind_label));
  const control = el("button", "tablet-control");
  control.type = "button";
  control.setAttribute("aria-label", open ? `Contract: ${paper.title}` : `Expand: ${paper.title}`);
  control.append(icon("expand-icon", "icon expand-icon"), icon("contract-icon", "icon contract-icon"));
  if (open && !paper.can_minimise) {
    control.disabled = true;
    control.title = "Urgent papers can't be minimised";
  }
  control.setAttribute("aria-expanded", String(open));
  control.addEventListener("click", async () => {
    await act("minimise", { paper_id: paper.id, minimised: open });
    // The tablet was rebuilt: put the keyboard back on its corner button.
    built.get(paper.id)?.el.querySelector<HTMLElement>(".tablet-control")?.focus();
  });
  summary.append(
    kind,
    el("span", `chip ${paper.ownership}`, paper.ownership_label),
    rich(paper.title_html, "tablet-title"),
    el("span", "compact-age"),
  );
  if (paper.flag) summary.append(el("span", `priority ${paper.flag.level}`, paper.flag.label));
  summary.append(control);

  const body = el("div", "paper-body");
  if (paper.note_html) body.append(rich(paper.note_html, "paper-note"));
  body.append(el("p", "wait-note"));
  if (paper.lead_html) body.append(rich(paper.lead_html, "rich status-lead"));
  if (paper.todos.length) {
    const progress = el("progress", "todo-progress");
    progress.max = paper.todos.length;
    progress.value = paper.todos.filter((todo) => todo.done).length;
    progress.setAttribute("aria-label", paper.todo_summary);
    const list = el("ul", "todos");
    for (const todo of paper.todos) {
      const item = el("li", todo.done ? "done" : "");
      item.append(rich(todo.html, ""));
      list.append(item);
    }
    body.append(disclosure(paper.id, "todos", paper.todo_summary, progress, list));
  }
  paper.blocks.forEach((block, i) => body.append(disclosure(paper.id, String(i), block.title, rich(block.html))));
  if (paper.links.length) {
    const links = el("div", "links");
    for (const link of paper.links) {
      const anchor = el("a", "", link.label);
      anchor.href = link.url;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      links.append(anchor);
    }
    body.append(links);
  }
  if (paper.mute_groups.length || paper.can_put_away) {
    const actions = el("div", "actions");
    for (const group of paper.mute_groups) {
      const control = muteControl(paper, group);
      if (control) actions.append(control);
    }
    if (paper.can_put_away) actions.append(button("Put away", () => act("put-away", { paper_id: paper.id })));
    body.append(actions);
  }
  const footer = el("footer", "status-footer");
  const freshness = el("span", "freshness");
  freshness.append(el("span", "live-dot"), el("span", "freshness-text"));
  footer.append(freshness, el("span", "signature", paper.source_label));
  body.append(footer);

  tablet.append(summary, body);
  if (paper.agent_label) {
    // Who posted it, sideways along the edge, in view however far the paper is scrolled (desk.css).
    // The footer already says it, so it's hidden from screen readers.
    const edge = el("div", "agent-edge");
    edge.setAttribute("aria-hidden", "true");
    edge.append(el("span", "agent-edge-label", paper.agent_label));
    tablet.append(edge);
  }
  return tablet;
}

/** The parts that change as time passes: update them in place. */
function updateVolatile(tablet: HTMLElement, volatile: Volatile): void {
  const stale = volatile.freshness_tone === "stale";
  const age = tablet.querySelector<HTMLElement>(".compact-age");
  if (age) {
    age.textContent = volatile.age;
    age.classList.toggle("stale", stale);
  }
  const wait = tablet.querySelector<HTMLElement>(".wait-note");
  if (wait) wait.textContent = volatile.wait_note;
  const freshness = tablet.querySelector<HTMLElement>(".freshness");
  if (freshness) {
    freshness.hidden = !volatile.freshness;
    freshness.className = `freshness ${volatile.freshness_tone}`;
    const text = freshness.querySelector(".freshness-text");
    if (text) text.textContent = volatile.freshness;
  }
}

/** A muted or put-away paper, as a slip under the heading with the way back. */
function offDeskPaper(paper: OffDeskPaper, way: string, action: string): HTMLElement {
  const node = el("span", "muted-paper");
  node.append(
    el("span", "muted-title", paper.title),
    el("span", "", paper.label),
    button(way, () => act(action, { paper_id: paper.id })),
  );
  return node;
}

function sectionElement(surface: HTMLElement, section: Section): HTMLElement {
  const existing = surface.querySelector<HTMLElement>(`[data-section="${section.id}"]`);
  if (existing) return existing;
  // The agents' section is the wide one, drawn as a desk blotter.
  const area = el("section", section.id === "agents" ? "area blotter" : "area inlay");
  area.dataset.section = section.id;
  area.append(el("h2", "area-title", section.title));
  surface.append(area);
  return area;
}

function render(view: DeskView): void {
  document.title = view.tab_title;
  byId("desk-count").textContent = view.count_label;
  if (failure && Date.now() > failure.until) failure = null;
  const notices = failure ? [failure.message, ...view.notices] : view.notices;
  byId("notices").replaceChildren(...notices.map((notice) => el("p", "notice", notice)));
  byId("muted").replaceChildren(
    ...view.muted.map((paper) => offDeskPaper(paper, "Unmute", "unmute")),
    ...view.put_away.map((paper) => offDeskPaper(paper, "Take out", "take-out")),
  );

  const surface = byId("surface");
  const seen = new Set<string>();
  for (const section of view.sections) {
    const area = sectionElement(surface, section);
    const wanted = section.papers.map((paper) => {
      seen.add(paper.id);
      let entry = built.get(paper.id);
      if (!entry || entry.fingerprint !== paper.fingerprint) {
        const tablet = buildPaper(paper);
        // Mark a paper that's new or says something new, but not one Peter just expanded or contracted.
        const toggled = entry !== undefined && entry.minimised !== paper.minimised;
        if (!firstRender && !toggled) tablet.classList.add("arrived");
        entry = { fingerprint: paper.fingerprint, minimised: paper.minimised, el: tablet };
        built.set(paper.id, entry);
      }
      updateVolatile(entry.el, paper.volatile);
      return entry.el;
    });
    const shown = [...area.querySelectorAll<HTMLElement>(":scope > .tablet")];
    const unchanged = shown.length === wanted.length && shown.every((node, i) => node === wanted[i]);
    // Re-inserting a node drops any text selection inside it, so only do it on a real change.
    if (!unchanged || !area.querySelector(":scope > .tablet, :scope > .empty")) {
      const title = area.querySelector(":scope > .area-title");
      area.replaceChildren(...(title ? [title] : []), ...(wanted.length ? wanted : [el("p", "empty", "Nothing here.")]));
    }
  }
  for (const id of built.keys()) if (!seen.has(id)) built.delete(id);

  if (firstRender) {
    firstRender = false;
    showLinkedPaper();
  }
}

/** A link from `desk post` ends in #<paper id>: bring that paper into view. */
function showLinkedPaper(): void {
  const id = decodeURIComponent(location.hash.slice(1));
  const tablet = id ? built.get(id)?.el : undefined;
  if (!tablet) return;
  tablet.scrollIntoView({ block: "center" });
  tablet.classList.add("arrived");
}

function storedZoomPercent(): number {
  try {
    const stored = Number(localStorage.getItem(ZOOM_STORAGE_KEY));
    const inSteps = Number.isInteger(stored) && stored % ZOOM_STEP_PERCENT === 0;
    if (inSteps && stored >= MIN_ZOOM_PERCENT && stored <= MAX_ZOOM_PERCENT) return stored;
  } catch {
    // This browser blocks storage: the default will do.
  }
  return DEFAULT_ZOOM_PERCENT;
}

/** The zoom control for the page's bottom right corner. It also applies the zoom that was kept. */
function zoomControl(desk: HTMLElement): HTMLElement {
  let percent = storedZoomPercent();
  const zoomOut = button("\u2212", () => setZoom(percent - ZOOM_STEP_PERCENT));
  const reset = button("", () => setZoom(DEFAULT_ZOOM_PERCENT));
  const zoomIn = button("+", () => setZoom(percent + ZOOM_STEP_PERCENT));
  zoomOut.setAttribute("aria-label", "Zoom out");
  zoomIn.setAttribute("aria-label", "Zoom in");
  reset.className = "zoom-percent";

  function setZoom(next: number): void {
    percent = Math.min(MAX_ZOOM_PERCENT, Math.max(MIN_ZOOM_PERCENT, next));
    desk.style.zoom = String(percent / 100);
    reset.textContent = `${percent}%`;
    reset.setAttribute("aria-label", `Zoom is ${percent}%. Reset to ${DEFAULT_ZOOM_PERCENT}%`);
    zoomOut.disabled = percent === MIN_ZOOM_PERCENT;
    zoomIn.disabled = percent === MAX_ZOOM_PERCENT;
    try {
      localStorage.setItem(ZOOM_STORAGE_KEY, String(percent));
    } catch {
      // Not kept for the next visit, and nothing else is lost.
    }
  }

  setZoom(percent);
  const control = el("div", "zoom-control");
  control.setAttribute("role", "group");
  control.setAttribute("aria-label", "Zoom");
  control.append(zoomOut, reset, zoomIn);
  return control;
}

function byId(id: string): HTMLElement {
  const node = document.getElementById(id);
  if (!node) throw new Error(`desk.html has no #${id}`);
  return node;
}

function showFailure(message: string): void {
  failure = { message, until: Date.now() + FAILURE_MS };
  byId("notices").replaceChildren(el("p", "notice", message));
}

async function refresh(): Promise<void> {
  const startedAfter = actions;
  let view: DeskView;
  try {
    const response = await fetch("/api/desk");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    view = (await response.json()) as DeskView;
  } catch {
    byId("notices").replaceChildren(el("p", "notice", "Can't reach desk's server. What's shown may be out of date."));
    return;
  }
  if (startedAfter === actions) render(view);
}

async function act(action: string, body: Record<string, unknown>): Promise<void> {
  actions += 1;
  let response: Response;
  let reply: DeskView | { error?: string };
  try {
    response = await fetch(`/api/papers/${action}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    reply = (await response.json()) as DeskView | { error?: string };
  } catch {
    showFailure("Can't reach desk's server, so that wasn't saved.");
    return;
  }
  actions += 1;
  if (!response.ok) {
    showFailure(("error" in reply && reply.error) || `That didn't work (HTTP ${response.status}).`);
    return;
  }
  failure = null;
  render(reply as DeskView);
}

// The control sits beside <main>, not in it, so it keeps its own size while the desk's changes.
const desk = document.querySelector<HTMLElement>("main");
if (!desk) throw new Error("desk.html has no <main>");
desk.after(zoomControl(desk));
void refresh();
setInterval(() => void refresh(), POLL_MS);
window.addEventListener("hashchange", showLinkedPaper);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) void refresh();
});
