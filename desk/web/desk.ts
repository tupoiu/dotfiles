// The desk page. It draws the view the backend returns and sends Peter's
// actions back. Which papers exist, where they sit, and what they say is all
// decided by the backend (desk/papers.py).

type Flag = { level: "important" | "urgent"; label: string };
type Volatile = { age: string; wait_note: string; freshness: string; freshness_tone: "live" | "stale" | "idle" };
type MuteOption = { id: string; label: string; short_label: string };
type MuteGroup = { label: string; options: MuteOption[]; default_option_id: string };
type EditableNote = { note_id: string; text: string };
type ShownRevision = { number: number; label: string; is_latest: boolean; previous_number: number | null };
type RevisionOption = { number: number; label: string; title: string; age_label: string; is_latest: boolean };
type Paper = {
  id: string;
  kind: "pr" | "status" | "note";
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
  // Missing when the server is older than notes.
  editable_note?: EditableNote | null;
  // Missing when the server is older than revisions, and null on a pull request.
  revision?: ShownRevision | null;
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
const KIND_ICON: Record<Paper["kind"], string> = { pr: "pr-icon", status: "status-icon", note: "note-icon" };
// The section that holds Peter's notes, and so the "Write a note" button.
const NOTES_SECTION_ID = "my_notes";

// The tablets on the page, so a poll rebuilds only the ones whose fingerprint changed.
const built = new Map<string, { fingerprint: string; minimised: boolean; el: HTMLElement }>();
// The collapsible blocks Peter has opened: "paper id\nposition\nblock title".
const openBlocks = new Set<string>();
// The papers Peter has turned back to an earlier revision: paper id -> that revision's number.
// It's this tab's own state. The server isn't told, and a reload shows the latest again.
const pinnedRevisionByPaperId = new Map<string, number>();
// The revision each tablet shows, as last drawn.
const drawnRevisions = new WeakMap<HTMLElement, ShownRevision>();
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

/**
 * The form a note is written in: its markdown in a textarea, with "Save" and "Cancel".
 * Ctrl+Enter (or Cmd+Enter) saves and Escape cancels. `save` answers whether the text was saved.
 * If it wasn't, the form stays as it is, so nothing typed is lost.
 */
function noteEditor(
  text: string,
  label: string,
  save: (text: string) => Promise<boolean>,
  close: () => void,
): HTMLElement {
  const textarea = el("textarea", "note-text");
  textarea.value = text;
  textarea.rows = 6;
  textarea.placeholder = "The first line is the title. Markdown works.";
  textarea.setAttribute("aria-label", label);
  const problem = el("p", "note-problem");
  problem.setAttribute("role", "alert");
  const saveButton = button("Save", () => void submit());
  saveButton.className = "primary";
  const cancelButton = button("Cancel", cancel);
  let saving = false;

  function updateSaveButton(): void {
    saveButton.disabled = saving || !textarea.value.trim();
  }

  async function submit(): Promise<void> {
    if (saveButton.disabled) return;
    saving = true;
    updateSaveButton();
    const saved = await save(textarea.value);
    saving = false;
    updateSaveButton();
    problem.textContent = saved ? "" : (failure?.message ?? "");
  }

  function cancel(): void {
    // Escape is easy to press by habit: ask before throwing away something typed.
    if (textarea.value !== text && !confirm("Discard what you've typed?")) {
      textarea.focus();
      return;
    }
    close();
  }

  textarea.addEventListener("input", updateSaveButton);
  const editor = el("div", "note-editor");
  editor.addEventListener("keydown", (event) => {
    if (event.isComposing) return;
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      void submit();
    } else if (event.key === "Escape") {
      event.preventDefault();
      cancel();
    }
  });
  const buttons = el("div", "actions");
  buttons.append(saveButton, cancelButton, el("span", "note-hint", "Ctrl+Enter saves \u00b7 Esc cancels"));
  editor.append(textarea, problem, buttons);
  updateSaveButton();
  return editor;
}

/** Swap an open note's text for the form to edit it in. render() leaves the tablet alone until the form closes. */
function editNote(tablet: HTMLElement, paper: Paper, note: EditableNote): void {
  const focusEditButton = () => built.get(paper.id)?.el.querySelector<HTMLElement>(".edit-note")?.focus();
  const close = () => {
    editor.remove();
    tablet.classList.remove("is-editing");
  };
  const editor = noteEditor(
    note.text,
    `Edit: ${paper.title}`,
    async (text) => {
      const view = await send("PUT", `/api/notes/${encodeURIComponent(note.note_id)}`, { text });
      if (!view) return false;
      close();
      render(view);
      focusEditButton();
      return true;
    },
    () => {
      close();
      focusEditButton();
    },
  );
  tablet.classList.add("is-editing");
  tablet.querySelector(":scope > .paper-body")?.prepend(editor);
  editor.querySelector("textarea")?.focus();
}

/** A new note that isn't stored yet: a tablet that holds only the form. Saving makes it a paper; cancelling discards it. */
function buildNewNote(writeButton: HTMLElement): HTMLElement {
  const tablet = el("article", "tablet new-note is-open is-editing");
  const summary = el("header", "tablet-summary");
  const kind = el("span", "kind");
  kind.append(icon(KIND_ICON.note), el("span", "kind-label", "New note"));
  summary.append(kind, el("span", "chip mine", "By me"));
  const body = el("div", "paper-body");
  body.append(
    noteEditor(
      "",
      "New note",
      async (text) => {
        const view = await send("POST", "/api/notes", { text });
        if (!view) return false;
        tablet.remove();
        render(view);
        writeButton.focus();
        return true;
      },
      () => {
        tablet.remove();
        writeButton.focus();
      },
    ),
  );
  tablet.append(summary, body);
  return tablet;
}

/**
 * Show one of a paper's revisions in its tablet; null is the latest. An earlier revision pins the
 * paper to it: polls and actions leave it showing (fetchPinnedRevisions) until Peter chooses another.
 * `focusClass` names the control in the paper's revision corner that gets the keyboard afterwards.
 */
async function showRevision(paperId: string, revision: number | null, focusClass: string): Promise<void> {
  if (revision === null) pinnedRevisionByPaperId.delete(paperId);
  else pinnedRevisionByPaperId.set(paperId, revision);
  actions += 1; // a poll that began before this must not draw the revision that was showing
  await refresh();
  const tablet = built.get(paperId)?.el;
  if (!tablet) return;
  tablet.classList.remove("arrived"); // Peter asked for it, so it isn't news
  // The tablet was rebuilt: put the keyboard back in its revision corner.
  const control = tablet.querySelector<HTMLElement>(`.${focusClass}`);
  (control && !control.hidden ? control : tablet.querySelector<HTMLElement>(".revision-label"))?.focus();
}

/**
 * Fetch each pinned paper as it read at its pinned revision, which the server builds. The answer
 * is the view with those in place of the latest. A pin ends when its paper has left the desk or
 * the server can't give the revision.
 */
async function fetchPinnedRevisions(view: DeskView): Promise<DeskView> {
  const idsOnDesk = new Set(view.sections.flatMap((section) => section.papers.map((paper) => paper.id)));
  for (const id of [...pinnedRevisionByPaperId.keys()]) if (!idsOnDesk.has(id)) pinnedRevisionByPaperId.delete(id);
  if (!pinnedRevisionByPaperId.size) return view;
  const fetchAtPinnedRevision = async (paper: Paper): Promise<Paper> => {
    const revision = pinnedRevisionByPaperId.get(paper.id);
    if (revision === undefined) return paper;
    const pinnedPaper = await fetchJson<Paper>(buildRevisionUrl("revision", paper.id, revision));
    if (!pinnedPaper) pinnedRevisionByPaperId.delete(paper.id);
    return pinnedPaper ?? paper;
  };
  const sections = view.sections.map(async (section) => ({
    ...section,
    papers: await Promise.all(section.papers.map(fetchAtPinnedRevision)),
  }));
  return { ...view, sections: await Promise.all(sections) };
}

/**
 * The bottom left corner of a paper that has revisions. The label says which one is showing ("r5",
 * or "r2 of 5") and opens the list of them all, to choose from. Above the label, a button goes
 * back one revision. Beside it, on an earlier revision, is the way to the latest.
 * updateRevisionCorner() makes the corner and fills in which revision is showing.
 */
function revisionCorner(tablet: HTMLElement, paper: Paper): HTMLElement {
  const corner = el("div", "revision-corner");
  const back = button("", () => {
    const previousNumber = drawnRevisions.get(tablet)?.previous_number;
    if (previousNumber != null) void showRevision(paper.id, previousNumber, "revision-back");
  });
  back.className = "revision-back";
  back.title = "Go back one revision";
  back.setAttribute("aria-label", `Go back one revision: ${paper.title}`);
  back.append(icon("back-icon"));

  const label = button("", () => (listIsOpen() ? closeList() : void openList()));
  label.className = "revision-label";
  label.setAttribute("aria-haspopup", "menu");
  label.setAttribute("aria-expanded", "false");
  const latest = button("Latest", () => void showRevision(paper.id, null, "revision-label"));
  latest.className = "revision-latest";
  latest.setAttribute("aria-label", `Show the latest revision: ${paper.title}`);

  const list = el("div", "revision-list");
  list.setAttribute("role", "menu");
  list.setAttribute("aria-label", `Revisions of: ${paper.title}`);

  function listIsOpen(): boolean {
    return label.getAttribute("aria-expanded") === "true";
  }

  async function openList(): Promise<void> {
    const reply = await fetchJson<{ revisions: RevisionOption[] }>(buildRevisionUrl("revisions", paper.id));
    if (!reply) {
      showFailure("Can't get that paper's revisions from desk's server.");
      return;
    }
    const drawnNumber = drawnRevisions.get(tablet)?.number;
    list.replaceChildren(
      ...reply.revisions.map((option) => {
        const choice = button("", () => {
          closeList();
          void showRevision(paper.id, option.is_latest ? null : option.number, "revision-label");
        });
        choice.className = "revision-option";
        choice.setAttribute("role", "menuitemradio");
        choice.setAttribute("aria-checked", String(option.number === drawnNumber));
        choice.tabIndex = -1; // the arrow keys move between the choices
        choice.append(
          el("span", "revision-option-label", option.label),
          el("span", "revision-option-title", option.title),
          el("span", "revision-option-age", option.is_latest ? `latest \u00b7 ${option.age_label}` : option.age_label),
        );
        return choice;
      }),
    );
    corner.append(list);
    label.setAttribute("aria-expanded", "true");
    (list.querySelector<HTMLElement>('[aria-checked="true"]') ?? list.querySelector<HTMLElement>("button"))?.focus();
  }

  function closeList(): void {
    // Taking the list away takes the keyboard out of it, which asks for this again (see "focusout").
    if (!listIsOpen()) return;
    label.setAttribute("aria-expanded", "false");
    list.remove();
  }

  list.addEventListener("keydown", (event) => {
    const choices = [...list.querySelectorAll<HTMLElement>("button")];
    const position = choices.indexOf(document.activeElement as HTMLElement);
    const nextPositionByKey: Record<string, number> = {
      ArrowDown: (position + 1) % choices.length,
      ArrowUp: (position - 1 + choices.length) % choices.length,
      Home: 0,
      End: choices.length - 1,
    };
    const nextPosition = nextPositionByKey[event.key];
    if (event.key === "Escape") {
      closeList();
      label.focus();
    } else if (nextPosition !== undefined) choices[nextPosition]?.focus();
    else return;
    event.preventDefault();
  });
  label.addEventListener("keydown", (event) => {
    if ((event.key !== "ArrowDown" && event.key !== "ArrowUp") || listIsOpen()) return;
    event.preventDefault();
    void openList();
  });
  // A click outside the list, or Tab, takes the keyboard out of the corner: the list closes.
  corner.addEventListener("focusout", (event) => {
    if (!(event.relatedTarget instanceof Node && corner.contains(event.relatedTarget))) closeList();
  });

  const row = el("div", "revision-row");
  row.append(label, latest);
  corner.append(back, row);
  return corner;
}

/**
 * Say which revision the tablet shows, in its revision corner, and mark the tablet on an earlier one.
 * The corner is made on first use, in the footer's left corner. It's updated in place from then on:
 * the revision isn't part of the fingerprint, so a new post with the same content doesn't rebuild the tablet.
 */
function updateRevisionCorner(tablet: HTMLElement, paper: Paper): void {
  const revision = paper.revision;
  const footer = tablet.querySelector<HTMLElement>(".status-footer");
  if (!revision || !footer) return;
  if (!footer.querySelector(".revision-corner")) footer.prepend(revisionCorner(tablet, paper));
  drawnRevisions.set(tablet, revision);
  tablet.classList.toggle("is-earlier-revision", !revision.is_latest);
  const label = tablet.querySelector<HTMLElement>(".revision-label");
  if (label) {
    label.textContent = revision.label;
    label.setAttribute("aria-label", `Revision ${revision.label}. Choose a revision of: ${paper.title}`);
  }
  const back = tablet.querySelector<HTMLElement>(".revision-back");
  if (back) back.hidden = revision.previous_number === null;
  const latest = tablet.querySelector<HTMLElement>(".revision-latest");
  if (latest) latest.hidden = revision.is_latest;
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
  kind.append(icon(KIND_ICON[paper.kind]), el("span", "kind-label", paper.kind_label));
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
  const note = paper.editable_note;
  if (paper.mute_groups.length || paper.can_put_away || note) {
    const actions = el("div", "actions");
    if (note) {
      const edit = button("Edit", () => editNote(tablet, paper, note));
      edit.className = "edit-note";
      edit.setAttribute("aria-label", `Edit: ${paper.title}`);
      actions.append(edit);
    }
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
  const footerText = el("div", "footer-text");
  footerText.append(freshness, el("span", "signature", paper.source_label));
  footer.append(footerText);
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

/** Make `nodes` the children of `parent`. A node that's already in place isn't touched, so it keeps its focus and selection. */
function setChildren(parent: HTMLElement, nodes: Node[]): void {
  const wanted = new Set(nodes);
  for (const child of [...parent.childNodes]) if (!wanted.has(child)) child.remove();
  nodes.forEach((node, i) => {
    if (parent.childNodes[i] !== node) parent.insertBefore(node, parent.childNodes[i] ?? null);
  });
}

/** The section's element, made on first use. Its first child is its heading; render() fills in the rest. */
function sectionElement(surface: HTMLElement, section: Section): HTMLElement {
  const existing = surface.querySelector<HTMLElement>(`:scope > [data-section="${section.id}"]`);
  if (existing) return existing;
  // The agents' section is the wide one, drawn as a desk blotter. Notes go across the top of the desk.
  const look = section.id === "agents" ? "blotter" : section.id === NOTES_SECTION_ID ? "inlay notes-area" : "inlay";
  const area = el("section", `area ${look}`);
  area.dataset.section = section.id;
  const title = el("h2", "area-title", section.title);
  if (section.id !== NOTES_SECTION_ID) {
    area.append(title);
    return area;
  }
  const heading = el("header", "area-heading");
  const write = button("Write a note", () => {
    // One new note at a time: asking again goes back to the one that's open.
    const newNote = area.querySelector<HTMLElement>(":scope > .new-note") ?? buildNewNote(write);
    if (!newNote.isConnected) heading.after(newNote);
    newNote.querySelector("textarea")?.focus();
  });
  write.className = "write-note";
  heading.append(title, write);
  area.append(heading);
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
  const areas = view.sections.map((section) => {
    const area = sectionElement(surface, section);
    const wanted = section.papers.map((paper) => {
      seen.add(paper.id);
      let entry = built.get(paper.id);
      // A tablet that's being edited is left as it is until the editing ends, so nothing typed is lost.
      const editing = entry !== undefined && entry.el.classList.contains("is-editing");
      if (!entry || (entry.fingerprint !== paper.fingerprint && !editing)) {
        const tablet = buildPaper(paper);
        // Mark a paper that's new or says something new, but not one Peter just expanded or contracted.
        const toggled = entry !== undefined && entry.minimised !== paper.minimised;
        if (!firstRender && !toggled) tablet.classList.add("arrived");
        entry = { fingerprint: paper.fingerprint, minimised: paper.minimised, el: tablet };
        built.set(paper.id, entry);
      }
      updateVolatile(entry.el, paper.volatile);
      updateRevisionCorner(entry.el, paper);
      return entry.el;
    });
    // The same goes for a tablet being edited that the view doesn't list: a new note that isn't
    // saved yet, or a note that was put away in another window while Peter typed in this one.
    const unlisted = [...area.querySelectorAll<HTMLElement>(":scope > .tablet.is-editing")].filter(
      (tablet) => !wanted.includes(tablet),
    );
    const tablets = [...unlisted, ...wanted];
    // The notes section has its "Write a note" button, so it doesn't say that it's empty.
    const empty =
      section.id === NOTES_SECTION_ID ? [] : [area.querySelector(":scope > .empty") ?? el("p", "empty", "Nothing here.")];
    const heading = area.firstElementChild;
    setChildren(area, [...(heading ? [heading] : []), ...(tablets.length ? tablets : empty)]);
    return area;
  });
  // In the view's order, so a section the server starts sending later takes its place among the others.
  setChildren(surface, areas);
  for (const [id, entry] of built) {
    if (!seen.has(id) && !entry.el.classList.contains("is-editing")) built.delete(id);
  }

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

/** Read from the API. null: the server couldn't be reached, or it refused. */
async function fetchJson<Reply>(url: string): Promise<Reply | null> {
  try {
    const response = await fetch(url);
    return response.ok ? ((await response.json()) as Reply) : null;
  } catch {
    return null;
  }
}

/** The address of "revisions" (the list of a paper's revisions) or "revision" (the paper at one of them). */
function buildRevisionUrl(endpoint: "revisions" | "revision", paperId: string, revision?: number): string {
  const query = new URLSearchParams({ paper_id: paperId });
  if (revision !== undefined) query.set("revision", String(revision));
  return `/api/papers/${endpoint}?${query}`;
}

async function refresh(): Promise<void> {
  const startedAfter = actions;
  const fetched = await fetchJson<DeskView>("/api/desk");
  if (!fetched) {
    byId("notices").replaceChildren(el("p", "notice", "Can't reach desk's server. What's shown may be out of date."));
    return;
  }
  const view = await fetchPinnedRevisions(fetched);
  if (startedAfter === actions) render(view);
}

/** Send something Peter did. The answer is the desk as it is afterwards, or null if it failed: the page then says why. */
async function send(method: "POST" | "PUT", url: string, body: Record<string, unknown>): Promise<DeskView | null> {
  actions += 1;
  let response: Response;
  let reply: DeskView | { error?: string };
  try {
    response = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    reply = (await response.json()) as DeskView | { error?: string };
  } catch {
    showFailure("Can't reach desk's server, so that wasn't saved.");
    return null;
  }
  actions += 1;
  if (!response.ok) {
    showFailure(("error" in reply && reply.error) || `That didn't work (HTTP ${response.status}).`);
    return null;
  }
  failure = null;
  return fetchPinnedRevisions(reply as DeskView);
}

/** Do one of the paper actions (mute, minimise, put away...) and draw the desk as it is afterwards. */
async function act(action: string, body: Record<string, unknown>): Promise<void> {
  const view = await send("POST", `/api/papers/${action}`, body);
  if (view) render(view);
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
