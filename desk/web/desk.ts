// The desk page. It draws the views the backend returns and sends back what
// Peter does. Which papers exist, where they sit, and what they say is all
// decided by the backend (desk/papers.py). What the page decides is which view
// to show: what's held until the update button is pressed (`shown` and
// `latest`), and which revision a paper is pinned to.

type Flag = { level: "important" | "urgent"; label: string };
// One priority in the list a status update's priority is chosen from. `selected`: it's the paper's now.
type PriorityOption = { id: "urgent" | "normal" | "low"; label: string; short_label: string; selected: boolean };
type Volatile = {
  age: string;
  wait_note: string;
  freshness: string;
  freshness_tone: "live" | "stale" | "idle";
  // Which choice Peter pressed last, and how long ago. Missing when the server is older than desk choices.
  choice_outcome_label?: string;
  // "Kicked 12s ago". "": Peter hasn't kicked this revision. Missing from a server older than kicks.
  kick_outcome_label?: string;
  // The age that follows each entry that has one, by the entry's id. Missing when the server is older than entries.
  entry_age_by_id?: Record<string, string>;
  // What each of the paper's marks is, and when it was made, by the mark's id. Missing when the server is older than marks.
  mark_label_by_id?: Record<string, string>;
};
// Text Peter marked on the revision a paper shows. It's drawn in the paper's HTML as <mark> elements
// with its id in `data-mark-id`; this is what pressing it shows. `status` says what became of
// sending it to the agent ("" on a "pay_grade" mark), and `can_retry` whether it can be sent again.
type MarkView = {
  id: number;
  kind: "explain" | "pay_grade";
  kind_label: string;
  comment: string;
  status: string;
  status_tone: "" | "sent" | "failed";
  can_retry: boolean;
  remove_label: string;
};
// Whether the agent of a status update can be asked to explain text ("" in `explain_problem`: it can).
type MarkControl = { explain_problem: string; sending_label: string };
// One thing diffweb's HUD says about a pull request. The server words it and puts the entries in
// order; the page draws the label, the text and the age (`Volatile.entry_age_by_id`) in that order.
// `icon` names the icon it's drawn as, with `text` as the icon's name ("": it's drawn as text).
type Entry = {
  id: string;
  label: string;
  text: string;
  tooltip: string;
  url: string | null;
  icon: string;
  tone: string;
};
type MuteOption = { id: string; label: string; short_label: string };
type MuteGroup = { label: string; options: MuteOption[]; default_option_id: string };
type EditableNote = { note_id: string; text: string };
type ShownRevision = { number: number; label: string; is_latest: boolean; previous_number: number | null };
type RevisionOption = { number: number; label: string; title: string; age_label: string; is_latest: boolean };
// One choice of a desk choice. `delivery_line` is what pressing it types into the agent's pane (on an
// update with checkboxes, only the last line of that), and `send_text` the end of that line that
// the agent wrote ("": nothing; missing when the server is older).
type Choice = { label: string; delivery_line: string; send_text?: string; is_chosen: boolean };
// A checkbox beside a desk choice. `is_checked` is how the agent set it, or how it was when Peter pressed a choice.
type Checkbox = { label: string; is_checked: boolean };
// A status update's desk choice: the choices its agent offers Peter, and whether one can be pressed.
// `problem` says why none can be, or what went wrong with the last one pressed ("": neither).
type DeskChoice = { caption: string; choices: Choice[]; checkboxes?: Checkbox[]; can_choose: boolean; problem: string };
// The kick button of a status update: it asks the agent whether the update is still how things are.
// `is_delivered`: a kick of the revision shown was delivered.
type KickControl = { label: string; tooltip: string; can_kick: boolean; is_delivered: boolean; last_kick_problem: string };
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
  // A pull request's entries: the ones before its title, on the title's line, and the ones on the
  // line under it. Missing when the server is older than entries, and empty on other papers.
  entries_before_title?: Entry[];
  entries_under_title?: Entry[];
  flag: Flag | null;
  tone: "" | "urgent" | "done" | "failed";
  // The priorities Peter can choose for the paper. Missing when the server is older than this
  // list, and empty on a paper whose priority can't be chosen.
  priority_options?: PriorityOption[];
  minimised: boolean;
  can_minimise: boolean;
  mute_groups: MuteGroup[];
  can_put_away: boolean;
  // Missing when the server is older than notes.
  editable_note?: EditableNote | null;
  // Missing when the server is older than desk choices, and null on a paper that has none.
  desk_choice?: DeskChoice | null;
  // Missing when the server is older than kicks, and null on a paper that can't be kicked.
  kick_control?: KickControl | null;
  // Missing when the server is older than revisions, and null on a pull request.
  revision?: ShownRevision | null;
  // Missing when the server is older than looks.
  changed_since_look?: boolean;
  volatile: Volatile;
  // What a low-priority status update says of its priority ("": it isn't one). Missing when the server is older than priorities.
  priority_label?: string;
  // The marks on the revision shown, and whether text can be marked (null: it can't, as on a pull
  // request or a note). Missing when the server is older than marks.
  marks?: MarkView[];
  mark_control?: MarkControl | null;
  fingerprint: string;
};
type OffDeskPaper = { id: string; title: string; label: string };
type Section = { id: string; title: string; papers: Paper[] };
// An action from the action log, as the undo or the redo button offers it.
type ActionView = { paper_id: string; label: string; done_label: string };
// One reviewer in a row's reviewers column, and the reviewers that one word ("reviewed", "waiting on") covers.
type Reviewer = { label: string; mark: string; tone: string; tooltip: string };
type ReviewerGroup = { label: string; reviewers: Reviewer[] };
type Ci = { mark: string; tone: string; tooltip: string };
// A pull request, as a row of the reviews module. `volatile` is what changes as time passes.
type PrRow = {
  id: string;
  repo: string;
  number_label: string;
  url: string;
  is_draft: boolean;
  title: string;
  author_label: string;
  diffweb_url: string | null;
  ci: Ci | null;
  next_step_label: string;
  next_step_tone: string;
  decision_label: string;
  decision_tone: string;
  reviewer_groups: ReviewerGroup[];
  worktree_name: string;
  worktree_url: string | null;
  changed_since_look: boolean;
  is_my_move: boolean;
  activity_label: string;
  volatile: { activity_age: string; wait_label: string; autonomerging_since_label: string };
  fingerprint: string;
};
// Some of a group's rows under a heading of their own: a repo's. "": the group isn't split by repo.
type PrSublist = { heading: string; rows: PrRow[] };
// `rows` is every row of `sublists`. A server from before sublists sends only `rows`, with no `count`.
type PrGroup = { id: string; title: string; count?: number; sublists?: PrSublist[]; rows?: PrRow[] };

function sublistsOf(group: PrGroup): PrSublist[] {
  return group.sublists ?? [{ heading: "", rows: group.rows ?? [] }];
}

function rowsOf(group: PrGroup): PrRow[] {
  return sublistsOf(group).flatMap((sublist) => sublist.rows);
}
type Reviews = { groups: PrGroup[]; checked_label: string };
type DeskView = {
  sections: Section[];
  // The reviews module. Missing when the server is older than it.
  reviews?: Reviews;
  muted: OffDeskPaper[];
  put_away: OffDeskPaper[];
  notices: string[];
  count_label: string;
  tab_title: string;
  // The action that undo would reverse, and the one that redo would do again. null: there's none.
  // Missing when the server is older than the action log.
  undo?: ActionView | null;
  redo?: ActionView | null;
};

const POLL_MS = 5000;
const SVG_NS = "http://www.w3.org/2000/svg";
const KIND_ICON: Record<Paper["kind"], string> = { pr: "pr-icon", status: "status-icon", note: "note-icon" };
// The section that holds Peter's notes, and so the "Write a note" button.
const NOTES_SECTION_ID = "my_notes";
// The section that holds the papers that wait for Peter.
const NEEDS_ME_SECTION_ID = "needs_me";
// The section that holds the low-priority status updates, across the bottom of the desk.
const LOW_PRIORITY_SECTION_ID = "low_priority";

// The desk as the page shows it: what the server answered at Peter's last look (see look()), with
// what he has done on this page since. null: nothing is drawn yet.
let shown: DeskView | null = null;
// The desk as the server last had it. Where it differs from `shown`, the change is held: it isn't
// drawn until Peter presses the update button.
let latest: DeskView | null = null;
// Whether a look is on its way to the server.
let lookIsInFlight = false;
// Whether the server has POST /api/look. One from before looks doesn't, and outlines nothing.
let serverTakesLooks = true;
// The tablets on the page, so that drawing rebuilds only the ones whose fingerprint changed.
const built = new Map<string, { fingerprint: string; el: HTMLElement }>();
// The collapsible blocks Peter has opened: "paper id\nposition\nblock title".
const openBlocks = new Set<string>();
// The papers Peter has turned back to an earlier revision: paper id -> that revision's number.
// It's this browser tab's own state. The server isn't told, and a reload shows the latest again.
const pinnedRevisionByPaperId = new Map<string, number>();
// The revision each tablet shows, as last drawn.
const drawnRevisions = new WeakMap<HTMLElement, ShownRevision>();
let firstRender = true;
// Goes up with everything Peter does on this page that's sent to the server or changes which view a
// paper shows: an action, a look, a note save, a revision choice, a desk choice, a kick, a mark, an undo or a redo.
// A poll or a look that started before one of those can then tell that its answer is older.
let actions = 0;
// What went wrong with the last action, kept on screen for a while.
let failure: { message: string; until: number } | null = null;
const FAILURE_MS = 10_000;
// How long the confirmation of an action stays, with its "Undo".
const CONFIRMATION_MS = 8_000;
let confirmationTimer: number | undefined;
// The queue of undos and redos that Peter has asked for, as a promise that's settled when the last
// of them is finished. They go to the server one at a time, so that each answer says which action
// it reversed or did again.
let undoOrRedoQueue: Promise<void> = Promise.resolve();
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

/**
 * An arrow key on a closed list chooses the next item, which would act at once with no way to
 * reach the others. This opens the list instead.
 */
function openListOnArrowKey(select: HTMLSelectElement): void {
  select.addEventListener("keydown", (event) => {
    const arrow = event.key === "ArrowDown" || event.key === "ArrowUp";
    if (!arrow || !CAN_SEE_OPEN_LIST || select.matches(":open")) return;
    event.preventDefault();
    select.showPicker();
  });
}

function button(label: string, onClick: () => void): HTMLButtonElement {
  const node = el("button", "", label);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

/**
 * Mark `node` as a button whose press is typed into an agent's pane: the icon in its top left
 * corner. It's an outline, and filled once the press was delivered (`.is-delivered`, or a choice's
 * `aria-pressed`).
 */
function markAsSentToAgent<Button extends HTMLButtonElement>(node: Button): Button {
  node.classList.add("to-agent");
  node.append(icon("to-agent-icon", "to-agent-icon"));
  return node;
}

/**
 * The kick button, and beside it when Peter last kicked and what went wrong, if anything did.
 * updateKickControl() says whether it can be pressed, because that changes without the paper
 * saying anything else.
 */
function kickControl(tablet: HTMLElement, paper: Paper): HTMLElement[] {
  const kickButton = button("", async () => {
    // A delivery can take a few seconds, and a second press mustn't start another. Not `disabled`
    // while it waits: that would take the keyboard focus off it.
    if (kickButton.classList.contains("is-sending")) return;
    kickButton.classList.add("is-sending");
    const view = await send("POST", "/api/papers/kick", {
      paper_id: paper.id,
      // The revision the paper shows now, as for a choice.
      revision: drawnRevisions.get(tablet)?.number,
    });
    kickButton.classList.remove("is-sending");
    if (!view) return;
    drawWhatPeterDid(view, [paper.id]);
    // A kick that was delivered can't be pressed again, so the keyboard goes to what it says.
    const drawn = built.get(paper.id)?.el;
    const drawnButton = drawn?.querySelector<HTMLButtonElement>(".kick-button");
    (drawnButton && !drawnButton.disabled ? drawnButton : drawn?.querySelector<HTMLElement>(".kick-status"))?.focus();
  });
  kickButton.className = "kick-button";
  kickButton.append(el("span", "kick-label"));
  markAsSentToAgent(kickButton);
  const kickStatus = el("span", "kick-status");
  kickStatus.tabIndex = -1;
  kickStatus.append(el("span", "kick-outcome"), el("span", "kick-problem"));
  return [kickButton, kickStatus];
}

/** Write what `paper` says of its kick button now: whether it can be pressed, and what went wrong with the last kick. */
function updateKickControl(tablet: HTMLElement, paper: Paper): void {
  const kickButton = tablet.querySelector<HTMLButtonElement>(".kick-button");
  const kick = paper.kick_control;
  if (!kickButton || !kick) return;
  const label = kickButton.querySelector(".kick-label");
  if (label && label.textContent !== kick.label) label.textContent = kick.label;
  kickButton.disabled = !kick.can_kick;
  kickButton.classList.toggle("is-delivered", kick.is_delivered);
  kickButton.title = kick.tooltip;
  kickButton.setAttribute("aria-label", `${kick.label} ${paper.agent_label}: ${paper.title}`);
  const problem = tablet.querySelector<HTMLElement>(".kick-problem");
  if (problem && problem.textContent !== kick.last_kick_problem) problem.textContent = kick.last_kick_problem;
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
  openListOnArrowKey(select);
  // The wrapper carries the caret (desk.css), which a select can't draw itself.
  const dropdown = el("span", "dropdown");
  dropdown.append(select);
  const control = el("span", "mute-control");
  control.append(mute, dropdown);
  return control;
}

/**
 * The list a status update's priority is chosen from. Closed, it reads the paper's priority now.
 * Choosing another changes the paper straight away, which can move it to another part of the desk.
 */
function priorityControl(paper: Paper, options: PriorityOption[]): HTMLElement {
  const select = el("select");
  select.setAttribute("aria-label", `Priority: ${paper.title}`);
  for (const option of options) {
    const choice = new Option(option.short_label, option.id, option.selected, option.selected);
    choice.setAttribute("aria-label", option.label);
    select.append(choice);
  }
  const selectedId = select.value;
  select.addEventListener("change", async () => {
    await act("priority", { paper_id: paper.id, priority: select.value });
    // The tablet was rebuilt: put the keyboard back on its list, or on its corner button if it's
    // now one line, which has no list.
    const rebuilt = built.get(paper.id)?.el;
    (rebuilt?.querySelector<HTMLElement>(".priority-control select") ?? rebuilt?.querySelector<HTMLElement>(".tablet-control"))?.focus();
    // If the change failed the tablet is still this one: show the priority it has.
    select.value = selectedId;
  });
  openListOnArrowKey(select);
  const dropdown = el("span", "dropdown priority-control");
  dropdown.append(select);
  return dropdown;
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

/** Swap an open note's text for the form to edit it in. render() leaves the tablet as it is until the form closes. */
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
      drawWhatPeterDid(view, [paper.id]);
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
        drawWhatPeterDid(view, unknownNoteIds(view));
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
 * paper to it: polls, looks and actions leave it showing (fetchPinnedRevisions) until Peter chooses
 * another. `focusClass` names the control in the paper's revision corner that gets the keyboard afterwards.
 */
async function showRevision(paperId: string, revision: number | null, focusClass: string): Promise<void> {
  if (revision === null) pinnedRevisionByPaperId.delete(paperId);
  else pinnedRevisionByPaperId.set(paperId, revision);
  actions += 1; // a poll that began before this has the revision that was showing
  const fetched = await fetchJson<DeskView>("/api/desk");
  if (!fetched) {
    showServerUnreachable();
    return;
  }
  drawWhatPeterDid(await fetchPinnedRevisions(fetched), [paperId]);
  const tablet = built.get(paperId)?.el;
  if (!tablet) return;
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
    // Whether the paper is marked as changed is `view`'s to say: a look's view marks what changed
    // before the look, and the server builds the revision after it.
    return pinnedPaper ? { ...pinnedPaper, changed_since_look: paper.changed_since_look } : paper;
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
 * Say which revision the tablet shows, in its revision corner, and tell the tablet when it's an earlier one.
 * The corner is made on first use, in the footer's left corner. It's updated in place from then on:
 * the revision isn't part of the fingerprint, so a new post with the same content doesn't rebuild the tablet
 * (unless the revision before had a choice pressed on it).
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

/** What Peter has ticked on a paper's desk choice and not sent yet, by paper id: the labels, and the
 *  checkboxes they were ticked on. A reload starts them afresh. */
const unsentTicks = new Map<string, { checkboxesAsGiven: string; labels: Set<string> }>();

/**
 * A status update's desk choice: the choices its agent offers, as a row of buttons under a caption
 * that says who they go to. Pressing one sends it to the server, which types it into the agent's
 * pane. Below the buttons the paper says what each choice sends after its label, if the agent asked
 * for more than the label; why no choice can be pressed, or what went wrong with the last one
 * pressed; and which one Peter pressed last (updateVolatile() fills that in, because it tells the time).
 */
function deskChoiceMenu(tablet: HTMLElement, paper: Paper, deskChoice: DeskChoice): HTMLElement {
  const menu = el("div", "desk-choice");
  menu.tabIndex = -1; // so that the keyboard can be put back here after a choice
  const checkboxes = deskChoice.checkboxes ?? [];
  // What Peter has ticked and not sent yet is kept for the paper, so that it's still ticked when the
  // tablet is rebuilt. It's only for these checkboxes as the server gives them: with other labels,
  // or set another way by the agent, they start afresh. So do ones that can't be sent any more.
  const checkboxesAsGiven = JSON.stringify(checkboxes);
  if (!deskChoice.can_choose || unsentTicks.get(paper.id)?.checkboxesAsGiven !== checkboxesAsGiven) unsentTicks.delete(paper.id);
  const unsent = unsentTicks.get(paper.id)?.labels;
  const boxes = checkboxes.map((checkbox) => {
    const box = el("input");
    box.type = "checkbox";
    box.checked = unsent ? unsent.has(checkbox.label) : checkbox.is_checked;
    box.disabled = !deskChoice.can_choose;
    box.addEventListener("change", () => unsentTicks.set(paper.id, { checkboxesAsGiven, labels: new Set(tickedLabels()) }));
    const line = el("label", "choice-checkbox");
    line.append(box, el("span", "", checkbox.label));
    return { label: checkbox.label, box, line };
  });
  const tickedLabels = (): string[] => boxes.filter(({ box }) => box.checked).map(({ label }) => label);
  const buttons = deskChoice.choices.map((choice) => {
    const node = button(choice.label, () => void choose(choice));
    // What pressing it types, for Peter to check: the agent may have asked for more than the label.
    // With checkboxes it's the choice's own line of that.
    node.title = choice.delivery_line;
    node.disabled = !deskChoice.can_choose;
    if (choice.is_chosen) node.setAttribute("aria-pressed", "true");
    return markAsSentToAgent(node);
  });

  async function choose(choice: Choice): Promise<void> {
    // A delivery can take a few seconds, and a second press mustn't start another.
    for (const node of buttons) node.disabled = true;
    for (const { box } of boxes) box.disabled = true;
    menu.classList.add("is-sending");
    const view = await send("POST", "/api/papers/choose", {
      paper_id: paper.id,
      // The revision the paper shows now, which isn't always the one it was built with: a post of
      // the same content moves the revision on and leaves the tablet, with these buttons, as it is.
      revision: drawnRevisions.get(tablet)?.number,
      label: choice.label,
      ...(boxes.length ? { ticked: tickedLabels() } : {}),
    });
    menu.classList.remove("is-sending");
    for (const node of buttons) node.disabled = !deskChoice.can_choose;
    for (const { box } of boxes) box.disabled = !deskChoice.can_choose;
    if (!view) return;
    // The server answered, so the paper is drawn as it has it: with what was ticked, or, when the
    // agent had posted again, with the new revision's checkboxes.
    unsentTicks.delete(paper.id);
    drawWhatPeterDid(view, [paper.id]);
    // The tablet was rebuilt if the choice changed anything: put the keyboard back on the button
    // if it can be pressed again, and on the menu if it can't.
    const drawnMenu = built.get(paper.id)?.el.querySelector<HTMLElement>(".desk-choice");
    const drawnButton = [...(drawnMenu?.querySelectorAll("button") ?? [])].find(
      (node) => node.textContent === choice.label && !node.disabled,
    );
    (drawnButton ?? drawnMenu)?.focus();
  }

  const checkboxList = el("div", "choice-checkboxes");
  checkboxList.append(...boxes.map(({ line }) => line));
  if (buttons.length) {
    menu.setAttribute("role", "group");
    menu.setAttribute("aria-label", `${deskChoice.caption}: ${paper.title}`);
    const row = el("div", "actions choices");
    row.append(...buttons);
    menu.append(el("p", "choice-caption", deskChoice.caption));
    if (boxes.length) menu.append(checkboxList);
    menu.append(row);
    // The agent's own words, which arrive in its pane as if Peter had typed them: he reads them here
    // before he presses, not only in a tooltip.
    const sends = deskChoice.choices.flatMap((choice) => {
      if (!choice.send_text) return [];
      const item = el("li");
      item.append(el("span", "", `"${choice.label}" also sends: `), el("span", "choice-send-text", choice.send_text));
      return [item];
    });
    if (sends.length) {
      const list = el("ul", "choice-sends");
      list.append(...sends);
      menu.append(list);
    }
  }
  // An earlier revision on which a choice was delivered offers no buttons, and says what was ticked.
  else if (boxes.length) menu.append(checkboxList);
  menu.append(el("p", "choice-problem", deskChoice.problem), el("p", "choice-outcome"));
  return menu;
}

/**
 * One entry of a pull request's paper, worded by the server: its label, its text, and its age if
 * `ageByEntryId` has one for it. updateVolatile() fills the age in, because it tells the time.
 */
function entryElement(entry: Entry, ageByEntryId: Record<string, string>): HTMLElement {
  const node = entry.url ? el("a") : el("span");
  node.className = `entry entry-${entry.id}`;
  if (entry.tone) node.classList.add(`entry-tone-${entry.tone}`);
  if (entry.tooltip) node.title = entry.tooltip;
  if (node instanceof HTMLAnchorElement && entry.url) {
    node.href = entry.url;
    node.target = "_blank";
    node.rel = "noopener noreferrer";
  }
  if (entry.icon) {
    node.setAttribute("aria-label", entry.text);
    node.append(icon(`${entry.icon}-icon`, "entry-icon"));
    return node;
  }
  const parts: HTMLElement[] = [];
  if (entry.label) parts.push(el("span", "entry-label", entry.label));
  if (entry.text) parts.push(el("span", "entry-text", entry.text));
  if (entry.id in ageByEntryId) {
    const age = el("span", "entry-age");
    age.dataset.entryId = entry.id;
    parts.push(age);
  }
  // Spaces between the parts, so that the entry reads as words when it's copied or read out.
  node.append(...parts.flatMap((part, i) => (i ? [" ", part] : [part])));
  return node;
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
  // What the outline says, for a screen reader. updateChangedMark() shows and hides it.
  summary.append(el("span", "changed-text visually-hidden", "New or changed since you last looked."));
  const entriesBeforeTitle = paper.entries_before_title ?? [];
  const entriesUnderTitle = paper.entries_under_title ?? [];
  const hasEntries = entriesBeforeTitle.length + entriesUnderTitle.length > 0;
  if (hasEntries) {
    // A pull request: its first line is the entries before the title and then the title, in full.
    // Its second, added below, is the rest of the entries.
    tablet.classList.add("has-entries");
    const ageByEntryId = paper.volatile.entry_age_by_id ?? {};
    const titleLine = el("div", "title-line");
    titleLine.append(
      kind,
      " ",
      ...entriesBeforeTitle.flatMap((entry) => [entryElement(entry, ageByEntryId), " "]),
      rich(paper.title_html, "tablet-title"),
    );
    const entryLine = el("div", "entry-line");
    // The spaces aren't drawn (desk.css spaces the entries): they're for when the line is copied or read out.
    entryLine.append(...entriesUnderTitle.flatMap((entry, i) => [...(i ? [" "] : []), entryElement(entry, ageByEntryId)]));
    summary.append(titleLine, entryLine);
  } else {
    summary.append(
      kind,
      el("span", `chip ${paper.ownership}`, paper.ownership_label),
      rich(paper.title_html, "tablet-title"),
      el("span", "compact-age"),
    );
  }
  if (paper.flag) summary.append(el("span", `priority ${paper.flag.level}`, paper.flag.label));
  // In the flag's place, which a low-priority paper never has.
  if (paper.priority_label) summary.append(el("span", "priority low", paper.priority_label));
  // Beside the corner button, on an open paper. One line has no room for it. Where it's drawn it
  // says the paper's priority, so the low-priority label isn't shown as well (desk.css).
  const priorityOptions = paper.priority_options ?? [];
  if (open && priorityOptions.length) summary.append(priorityControl(paper, priorityOptions));
  summary.append(control);

  const body = el("div", "paper-body");
  if (paper.note_html) body.append(rich(paper.note_html, "paper-note"));
  body.append(el("p", "wait-note"));
  if (paper.lead_html) body.append(tagMarkablePart(rich(paper.lead_html, "rich status-lead"), paper, "lead"));
  if (paper.desk_choice) body.append(deskChoiceMenu(tablet, paper, paper.desk_choice));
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
  paper.blocks.forEach((block, i) =>
    body.append(disclosure(paper.id, String(i), block.title, tagMarkablePart(rich(block.html), paper, String(i)))),
  );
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
  const kick = paper.kick_control;
  if (paper.mute_groups.length || paper.can_put_away || note || kick) {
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
    if (kick) actions.append(...kickControl(tablet, paper));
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
  decorateMarks(tablet, paper);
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
  const choiceOutcome = tablet.querySelector<HTMLElement>(".choice-outcome");
  if (choiceOutcome) choiceOutcome.textContent = volatile.choice_outcome_label ?? "";
  const kickOutcome = tablet.querySelector<HTMLElement>(".kick-outcome");
  if (kickOutcome) kickOutcome.textContent = volatile.kick_outcome_label ?? "";
  for (const age of tablet.querySelectorAll<HTMLElement>(".entry-age")) {
    age.textContent = volatile.entry_age_by_id?.[age.dataset.entryId ?? ""] ?? "";
  }
}

/**
 * Outline the tablet of a paper that's new or changed since Peter's look before the last one: a
 * different outline (desk.css), and the same in words. Like the revision, the outline isn't part of
 * the fingerprint, so it comes and goes without the tablet being rebuilt.
 */
function updateChangedMark(tablet: HTMLElement, paper: Paper): void {
  const changed = paper.changed_since_look === true;
  tablet.classList.toggle("is-changed-since-look", changed);
  const text = tablet.querySelector<HTMLElement>(":scope > .tablet-summary > .changed-text");
  if (text) text.hidden = !changed;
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
  // Notes go across the top of the desk, and the low-priority status updates across the bottom.
  // Between them, "Needs me" is beside the agents' section, which is drawn as a desk blotter,
  // and the reviews module (reviewsArea()) is across the desk under both.
  const lookBySectionId: Record<string, string> = {
    agents: "blotter",
    [NEEDS_ME_SECTION_ID]: "inlay needs-me-area",
    [NOTES_SECTION_ID]: "inlay notes-area",
    [LOW_PRIORITY_SECTION_ID]: "inlay low-priority-area",
  };
  const look = lookBySectionId[section.id] ?? "inlay";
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

// --- the reviews module ----------------------------------------------------------
//
// Every pull request, as rows on a light sheet in the look of diffweb's HUD: the server's `reviews` says what each row reads.
// It's drawn again only when something other than its time text changes, so a link in it keeps its
// focus between polls. The time text ("checked 40s ago", a row's ages) is updated in place.

function newTabLink(className: string, text: string, url: string, tooltip = ""): HTMLAnchorElement {
  const node = el("a", className, text);
  node.href = url;
  node.target = "_blank";
  node.rel = "noreferrer";
  if (tooltip) node.title = tooltip;
  return node;
}

/** The reviewers column of a row: after each word, its reviewers. */
function reviewersColumn(groups: ReviewerGroup[]): HTMLElement {
  const column = el("div", "review-reviewers");
  for (const group of groups) {
    const groupNode = el("div", "reviewer-group");
    groupNode.append(el("span", "reviewer-group-label", group.label));
    for (const reviewer of group.reviewers) {
      const chip = el("span", `reviewer ${reviewer.tone}`.trim());
      if (reviewer.mark) chip.append(el("span", "reviewer-mark", reviewer.mark));
      chip.append(reviewer.label);
      chip.title = reviewer.tooltip;
      groupNode.append(chip);
    }
    column.append(groupNode);
  }
  return column;
}

/** `underRepoHeading`: its repo is the heading above it, so the row doesn't say it again. */
function reviewRow(row: PrRow, underRepoHeading: boolean): HTMLElement {
  const node = el("div", "review-row");
  node.dataset.reviewRow = row.id;
  // Its left edge: blue when it's my move, amber when it's new, half of each when it's both.
  node.classList.toggle("is-changed-since-look", row.changed_since_look);
  node.classList.toggle("is-my-move", row.is_my_move);
  const number = newTabLink(`review-number ${row.is_draft ? "is-draft" : ""}`.trim(), row.number_label, row.url);
  number.title = `${row.repo} ${row.number_label}, ${row.is_draft ? "draft" : "open"} on GitHub`;
  // As on a pull request's paper: the number's chip, then diffweb's icon, which opens diffweb's page for it.
  const pr = el("div", "review-pr");
  pr.append(number);
  if (row.diffweb_url) {
    const diffweb = newTabLink("review-diffweb", "", row.diffweb_url, "Open this PR in diffweb");
    diffweb.setAttribute("aria-label", `${row.number_label} in diffweb`);
    diffweb.append(icon("diffweb-icon", "entry-icon"));
    pr.append(diffweb);
  }

  const about = el("div", "review-about");
  about.append(
    row.diffweb_url
      ? newTabLink("review-title", row.title, row.diffweb_url, "Open this PR in diffweb")
      : el("span", "review-title", row.title),
  );
  const under = el("div", "review-under-title");
  if (!underRepoHeading) under.append(el("span", "review-repo", row.repo));
  if (row.author_label) {
    const author = el("span", "review-author", `by ${row.author_label}`);
    author.title = "Author";
    under.append(author);
  }
  if (row.decision_label) under.append(el("span", `review-decision ${row.decision_tone}`.trim(), row.decision_label));
  if (row.worktree_name) {
    const tooltip = `Open the diff of ${row.worktree_name}, the local worktree on this branch`;
    under.append(
      row.worktree_url
        ? newTabLink("review-worktree", row.worktree_name, row.worktree_url, tooltip)
        : el("span", "review-worktree", row.worktree_name),
    );
  }
  about.append(under);

  const ci = el("span", `review-ci ${row.ci?.tone ?? ""}`.trim(), row.ci?.mark ?? "");
  if (row.ci) {
    ci.title = row.ci.tooltip;
    ci.setAttribute("role", "img");
    ci.setAttribute("aria-label", row.ci.tooltip);
  }
  const nextStep = el("span", `review-next-step ${row.next_step_tone}`.trim());
  // The space is for the cell's text ("autonomerging since 5h"); the two are drawn on separate lines.
  nextStep.append(el("span", "", row.next_step_label), " ", el("span", "review-since"));
  node.append(
    pr,
    about,
    ci,
    nextStep,
    el("span", "review-activity"),
    reviewersColumn(row.reviewer_groups),
    el("span", `review-wait ${row.next_step_tone}`.trim()),
  );
  updateRowTimeText(node, row);
  return node;
}

/** Write the cells of a row that have time text: the last activity with its age, the wait, and the
 *  next step with how long an agent has been autonomerging it. */
function updateRowTimeText(node: HTMLElement, row: PrRow): void {
  // The dot is the HUD's, between what happened and how long ago.
  const activity = row.activity_label ? `${row.activity_label} · ${row.volatile.activity_age}` : "";
  const parts = [
    [".review-activity", activity],
    [".review-wait", row.volatile.wait_label],
    // "since 5h", on its own line under "autonomerging".
    [".review-next-step > .review-since", row.volatile.autonomerging_since_label],
  ] as const;
  for (const [selector, text] of parts) {
    const part = node.querySelector<HTMLElement>(`:scope > ${selector}`);
    if (part && part.textContent !== text) part.textContent = text;
  }
}

const REFRESH_ICON =
  '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.5" ' +
  'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
  '<path d="M21 12a9 9 0 1 1-2.6-6.4"/><path d="M21 3v6h-6"/></svg>';

/** The button in the corner of the reviews module, as on diffweb's HUD: it asks GitHub again now.
 *  There's one, moved into each screen that's built, so it keeps spinning and keeps the focus. */
const reviewsRefreshButton = button("", () => void refreshReviews());
reviewsRefreshButton.className = "reviews-refresh";
reviewsRefreshButton.innerHTML = REFRESH_ICON;
reviewsRefreshButton.title = "Ask GitHub again";
reviewsRefreshButton.setAttribute("aria-label", "Ask GitHub again");

/** Ask GitHub for the pull requests now, and draw the module as it answers. Peter asked for the
 *  rows, so they aren't held for the update button; papers still are. */
async function refreshReviews(): Promise<void> {
  // Not `disabled` while it waits: that would take the keyboard focus off it.
  if (reviewsRefreshButton.classList.contains("is-spinning")) return;
  reviewsRefreshButton.classList.add("is-spinning");
  try {
    const view = await send("POST", "/api/reviews/refresh", {});
    if (!view) return;
    const hadFocus = document.activeElement === reviewsRefreshButton;
    shown = { ...withLatestTimeText(shown ?? view, view), reviews: view.reviews };
    latest = view;
    draw();
    if (hadFocus) reviewsRefreshButton.focus();
  } finally {
    reviewsRefreshButton.classList.remove("is-spinning");
  }
}

/** What the colours of a row's left edge mean. */
function reviewsEdgeLegend(): HTMLElement {
  const legend = el("span", "reviews-edge-legend");
  legend.append(el("span", "edge-legend-entry my-move", "your move"), el("span", "edge-legend-entry new", "new since you looked"));
  return legend;
}

function reviewsScreen(reviews: Reviews): HTMLElement {
  const screen = el("div", "reviews-screen");
  const bar = el("div", "reviews-bar");
  bar.append(
    el("span", "reviews-live"),
    el("b", "", "Pull requests"),
    reviewsEdgeLegend(),
    el("span", "reviews-checked", reviews.checked_label),
    reviewsRefreshButton,
  );
  screen.append(bar);
  if (!reviews.groups.length) screen.append(el("p", "reviews-empty", "No pull requests."));
  const head = el("div", "review-row review-head");
  for (const name of ["pr", "title", "ci", "next", "last activity", "reviewers", "waiting"]) head.append(el("span", "", name));
  reviews.groups.forEach((group, groupIndex) => {
    const heading = el("h3", "review-group-title");
    heading.append(group.title, " ", el("span", "review-group-count", String(group.count ?? rowsOf(group).length)));
    const rows = el("div", "review-rows");
    rows.dataset.reviewGroup = group.id;
    // The columns are named once, above the module's first rows.
    if (groupIndex === 0) rows.append(head);
    for (const sublist of sublistsOf(group)) {
      if (sublist.heading) rows.append(el("h4", "review-repo-heading", sublist.heading));
      rows.append(...sublist.rows.map((row) => reviewRow(row, sublist.heading !== "")));
    }
    screen.append(heading, rows);
  });
  return screen;
}

// What the module on the page was drawn from, as JSON, without its time text.
let drawnReviewsJson = "";

/** `reviews` as JSON, without the text that changes as time passes. */
function reviewsJsonWithoutTimeText(reviews: Reviews): string {
  return JSON.stringify(reviews, (key, value) => (key === "volatile" || key === "checked_label" ? undefined : value));
}

/** The reviews module's area, made on first use, and drawn again if `reviews` says something else than it shows. */
function reviewsArea(surface: HTMLElement, reviews: Reviews): HTMLElement {
  let area = surface.querySelector<HTMLElement>(":scope > .reviews-area");
  if (!area) {
    area = el("section", "area inlay reviews-area");
    area.append(el("h2", "area-title", "Reviews"));
    drawnReviewsJson = "";
  }
  const reviewsJson = reviewsJsonWithoutTimeText(reviews);
  if (reviewsJson !== drawnReviewsJson) {
    drawnReviewsJson = reviewsJson;
    const heading = area.firstElementChild;
    setChildren(area, [...(heading ? [heading] : []), reviewsScreen(reviews)]);
    return area;
  }
  const checked = area.querySelector<HTMLElement>(".reviews-checked");
  if (checked && checked.textContent !== reviews.checked_label) checked.textContent = reviews.checked_label;
  for (const row of reviews.groups.flatMap(rowsOf)) {
    const node = area.querySelector<HTMLElement>(`[data-review-row="${CSS.escape(row.id)}"]`);
    if (node) updateRowTimeText(node, row);
  }
  return area;
}

/** Draw `view`: the tablets in their sections, the reviews module, and the muted and put-away papers under the heading. */
function render(view: DeskView): void {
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
        entry = { fingerprint: paper.fingerprint, el: buildPaper(paper) };
        built.set(paper.id, entry);
      }
      updateVolatile(entry.el, paper.volatile);
      updateKickControl(entry.el, paper);
      updateRevisionCorner(entry.el, paper);
      updateChangedMark(entry.el, paper);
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
  // In the view's order, so a section the server starts sending later takes its place among the
  // others. The reviews module goes before the low-priority section, which is across the bottom.
  if (view.reviews) {
    const lowPriorityAreaIndex = areas.findIndex((area) => area.dataset.section === LOW_PRIORITY_SECTION_ID);
    areas.splice(lowPriorityAreaIndex < 0 ? areas.length : lowPriorityAreaIndex, 0, reviewsArea(surface, view.reviews));
  }
  setChildren(surface, areas);
  for (const [id, entry] of built) {
    if (!seen.has(id) && !entry.el.classList.contains("is-editing")) built.delete(id);
  }

  if (firstRender) {
    firstRender = false;
    showLinkedPaper();
  }
}

/** A link from `desk post` ends in #<paper id>: bring that paper into view, and point it out for a moment. */
function showLinkedPaper(): void {
  const id = decodeURIComponent(location.hash.slice(1));
  const tablet = id ? built.get(id)?.el : undefined;
  if (!tablet) return;
  tablet.scrollIntoView({ block: "center" });
  tablet.classList.add("linked");
}

// --- marks: text Peter highlights on a status update -------------------------------
//
// Peter selects text in a status update's lead or one of its blocks, and a control opens over it:
// "Explain in chat" asks the agent, in its pane, to explain it, and "Below my pay grade" keeps, for
// the retro, that it wasn't worth his time. The server keeps the marks and draws them into the
// paper's HTML. Where a mark is, it counts in characters (code points) of the part's text nodes.

const MARK_ICON: Record<MarkView["kind"], string> = { explain: "chat-icon", pay_grade: "dotted-icon" };
// How long "Sent to ...'s chat" stays.
const SENT_RECEIPT_MS = 4_000;
// The control sits this far from the text it points at, and at least this far inside the window.
const FLOAT_GAP_PX = 9;
const FLOAT_MARGIN_PX = 12;
// How far from its ends the control's arrow can be.
const FLOAT_ARROW_INSET_PX = 14;

// What the control is showing: the buttons for selected text, what became of "Explain in chat",
// the comment on a mark, or what a mark holds.
type FloatState = "toolbar" | "receipt" | "comment" | "detail";
// What the control points at: the text Peter selected, or a mark (its first <mark> element).
type FloatAnchor = { range: Range } | { paperId: string; markId: number };
// The selected text, where it can be marked.
type MarkableSelection = { range: Range; tablet: HTMLElement; paper: Paper; part: HTMLElement };

// One control for the page, beside <main> (see the page's corner), so the desk's zoom doesn't size it.
const markFloat = el("div", "float");
markFloat.hidden = true;
let floatState: FloatState | null = null;
let floatAnchor: FloatAnchor | null = null;
let floatTimer: number | undefined;
// Whether a button or a finger is down: the control waits for a selection to be finished.
let pointerIsDown = false;

/** Let text in `node`, a part of a status update, be marked: tag it with its part, "lead" or a block's position. */
function tagMarkablePart(node: HTMLElement, paper: Paper, part: string): HTMLElement {
  if (paper.mark_control) node.dataset.markPart = part;
  return node;
}

/** Give each mark of `paper` its icon, at its end, and make it pressable from the keyboard at its start. */
function decorateMarks(tablet: HTMLElement, paper: Paper): void {
  for (const mark of paper.marks ?? []) {
    const segments = tablet.querySelectorAll<HTMLElement>(`mark[data-mark-id="${mark.id}"]`);
    const first = segments[0];
    const last = segments[segments.length - 1];
    if (!first || !last) continue;
    last.append(icon(MARK_ICON[mark.kind], "icon mark-icon"));
    first.tabIndex = 0;
    first.setAttribute("role", "button");
    first.setAttribute("aria-haspopup", "dialog");
    first.setAttribute("aria-description", mark.kind_label);
  }
}

function shownPaper(paperId: string): Paper | undefined {
  return shown ? papersOnDesk(shown).find((paper) => paper.id === paperId) : undefined;
}

function shownMark(paperId: string, markId: number): MarkView | undefined {
  return shownPaper(paperId)?.marks?.find((mark) => mark.id === markId);
}

/** The text Peter has selected, if it's all in one part of an open status update whose text can be marked. */
function markableSelection(): MarkableSelection | null {
  const selection = document.getSelection();
  if (!selection || selection.isCollapsed || selection.rangeCount !== 1) return null;
  const range = selection.getRangeAt(0);
  const elementOf = (node: Node): Element | null => (node instanceof Element ? node : node.parentElement);
  const part = elementOf(range.startContainer)?.closest<HTMLElement>("[data-mark-part]");
  if (!part || part !== elementOf(range.endContainer)?.closest("[data-mark-part]")) return null;
  // A picture's text isn't marked.
  if (elementOf(range.startContainer)?.closest("svg") || elementOf(range.endContainer)?.closest("svg")) return null;
  const tablet = part.closest<HTMLElement>(".tablet.is-open");
  const paper = tablet?.dataset.paperId ? shownPaper(tablet.dataset.paperId) : undefined;
  if (!tablet || !paper?.mark_control || !range.toString().trim()) return null;
  return { range, tablet, paper, part };
}

/** How many characters (code points, as the server counts them) `text` has. */
function codePointCount(text: string): number {
  let count = 0;
  for (const _ of text) count += 1;
  return count;
}

function floatButton(symbol: string, label: string, onClick: () => void): HTMLButtonElement {
  const node = button("", onClick);
  if (symbol) node.append(icon(symbol));
  node.append(label);
  return node;
}

/** The parts of a receipt: a lamp of the tone's colour, and what it says. */
function receipt(tone: "sending" | "sent" | "failed", text: string): Node[] {
  const lamp = el("span", tone === "sent" ? "lamp" : `lamp is-${tone}`);
  return [lamp, el("span", "float-receipt-text", text)];
}

function showFloat(state: FloatState, classes: string, children: Node[], anchor: FloatAnchor, label: string): void {
  window.clearTimeout(floatTimer);
  floatState = state;
  floatAnchor = anchor;
  markFloat.className = `float ${classes}`.trim();
  markFloat.setAttribute("role", state === "receipt" ? "status" : state === "toolbar" ? "group" : "dialog");
  if (label) markFloat.setAttribute("aria-label", label);
  else markFloat.removeAttribute("aria-label");
  markFloat.replaceChildren(...children);
  markFloat.hidden = false;
  positionFloat();
}

function hideFloat(): void {
  window.clearTimeout(floatTimer);
  floatState = null;
  floatAnchor = null;
  markFloat.hidden = true;
  markFloat.replaceChildren();
}

/** The first <mark> element of a mark on the page. */
function markElement(paperId: string, markId: number): HTMLElement | null {
  return built.get(paperId)?.el.querySelector<HTMLElement>(`mark[data-mark-id="${markId}"]`) ?? null;
}

/** The lines of what the control points at, in the window's coordinates. Empty: it's no longer on the page. */
function anchorLines(anchor: FloatAnchor): DOMRect[] {
  let rects: DOMRect[];
  if ("range" in anchor) {
    if (!anchor.range.startContainer.isConnected) return [];
    rects = [...anchor.range.getClientRects()];
  } else {
    const segments = built.get(anchor.paperId)?.el.querySelectorAll(`mark[data-mark-id="${anchor.markId}"]`) ?? [];
    rects = [...segments].flatMap((segment) => [...segment.getClientRects()]);
  }
  return rects.filter((rect) => rect.width > 0 && rect.height > 0);
}

/**
 * Put the control 9px above the first line of what it points at, centred on that line, at least 12px
 * inside the window; or below its last line if there's no room above.
 */
function positionFloat(): void {
  if (markFloat.hidden || !floatAnchor) return;
  const lines = anchorLines(floatAnchor);
  const first = lines[0];
  const last = lines[lines.length - 1];
  if (!first || !last) {
    hideFloat();
    return;
  }
  const width = markFloat.offsetWidth;
  const height = markFloat.offsetHeight;
  const below = first.top - FLOAT_GAP_PX - height < FLOAT_MARGIN_PX;
  const line = below ? last : first;
  const anchorX = line.left + line.width / 2;
  const viewportWidth = document.documentElement.clientWidth;
  const left = Math.min(Math.max(anchorX - width / 2, FLOAT_MARGIN_PX), viewportWidth - FLOAT_MARGIN_PX - width);
  const arrowX = Math.min(Math.max(anchorX - left, FLOAT_ARROW_INSET_PX), width - FLOAT_ARROW_INSET_PX);
  markFloat.classList.toggle("below", below);
  markFloat.style.left = `${left + window.scrollX}px`;
  markFloat.style.top = `${(below ? line.bottom + FLOAT_GAP_PX : line.top - FLOAT_GAP_PX - height) + window.scrollY}px`;
  markFloat.style.setProperty("--arrow-x", `${arrowX}px`);
}

/** Open the control over the text Peter selected: "Explain in chat" and "Below my pay grade". */
function showToolbar(selection: MarkableSelection): void {
  const anchor = { range: selection.range.cloneRange() };
  const marks = [...selection.part.querySelectorAll("mark[data-mark-id]")];
  if (marks.some((mark) => selection.range.intersectsNode(mark))) {
    showFloat("toolbar", "is-receipt is-failed", receipt("failed", "Part of that is already marked"), anchor, "");
    return;
  }
  const control = selection.paper.mark_control;
  const explain = markAsSentToAgent(floatButton("chat-icon", "Explain in chat", () => void markSelection(selection, "explain")));
  if (control?.explain_problem) {
    explain.disabled = true;
    explain.title = control.explain_problem;
  }
  const payGrade = floatButton("dotted-icon", "Below my pay grade", () => void markSelection(selection, "pay_grade"));
  showFloat("toolbar", "", [explain, payGrade], anchor, "Selected text");
}

/** Show or take away the control for what's selected now. Only the buttons for selected text follow the selection. */
function updateToolbar(): void {
  const selection = markableSelection();
  if (selection) showToolbar(selection);
  else if (floatState === "toolbar") hideFloat();
}

/** Mark the selected text. "Explain in chat" then sends it to the agent; "Below my pay grade" asks for a comment. */
async function markSelection(selection: MarkableSelection, kind: MarkView["kind"]): Promise<void> {
  const { range, tablet, paper, part } = selection;
  const before = document.createRange();
  before.setStart(part, 0);
  before.setEnd(range.startContainer, range.startOffset);
  const body = {
    paper_id: paper.id,
    // The revision the paper shows now: see deskChoiceMenu().
    revision: drawnRevisions.get(tablet)?.number,
    kind,
    block_index: part.dataset.markPart === "lead" ? null : Number(part.dataset.markPart),
    start: codePointCount(before.toString()),
    quote: range.toString(),
  };
  hideFloat();
  document.getSelection()?.removeAllRanges();
  let view = (await send("POST", "/api/papers/marks", body)) as (DeskView & { mark_id?: number }) | null;
  if (!view) return;
  // The page may have held the paper at the revision Peter marked while the agent posted again.
  // Drawn as the server has it now, the paper would lose the mark he just made, so it stays at
  // the revision he marked: pinned, as if he'd gone back to it.
  const nowShowing = papersOnDesk(view).find((onDesk) => onDesk.id === paper.id)?.revision?.number;
  if (body.revision !== undefined && nowShowing !== undefined && nowShowing !== body.revision) {
    pinnedRevisionByPaperId.set(paper.id, body.revision);
    view = { ...(await fetchPinnedRevisions(view)), mark_id: view.mark_id };
  }
  drawWhatPeterDid(view, [paper.id]);
  if (view.mark_id === undefined) return;
  if (kind === "explain") await askToExplain(paper.id, view.mark_id);
  else showCommentField(paper.id, view.mark_id);
}

/** Ask the agent to explain a mark's text, and say what became of that. */
async function askToExplain(paperId: string, markId: number): Promise<void> {
  const anchor = { paperId, markId };
  const sending = shownPaper(paperId)?.mark_control?.sending_label ?? "Sending…";
  showFloat("receipt", "is-receipt", receipt("sending", sending), anchor, "");
  const view = await send("POST", "/api/papers/marks/explain", { mark_id: markId });
  if (!view) {
    hideFloat();
    return;
  }
  drawWhatPeterDid(view, [paperId]);
  const mark = shownMark(paperId, markId);
  if (!mark) {
    hideFloat();
    return;
  }
  if (mark.status_tone === "sent") {
    showFloat("receipt", "is-receipt is-sent", receipt("sent", mark.status), anchor, "");
    // There's nothing on it to press, so it goes even from under the pointer.
    floatTimer = window.setTimeout(hideFloat, SENT_RECEIPT_MS);
    return;
  }
  const retry = mark.can_retry ? [markAsSentToAgent(button("Try again", () => void askToExplain(paperId, markId)))] : [];
  showFloat("receipt", "is-receipt is-failed", [...receipt("failed", mark.status), ...retry], anchor, "");
  retry[0]?.focus({ preventScroll: true });
}

/** The one-line comment on a mark, in the control's place. Enter saves it; Escape closes it and leaves the mark as it is. */
function showCommentField(paperId: string, markId: number): void {
  const mark = shownMark(paperId, markId);
  if (!mark) return;
  const input = el("input");
  input.type = "text";
  input.value = mark.comment;
  input.setAttribute("aria-label", "Why (optional)");
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.isComposing) return;
    event.preventDefault();
    void saveComment(paperId, markId, input.value);
  });
  showFloat(
    "comment",
    "is-comment",
    [el("span", "float-label", mark.kind_label), input, el("span", "float-hint", "Enter saves · Esc closes · kept for the retro")],
    { paperId, markId },
    `Comment: ${mark.kind_label}`,
  );
  input.focus({ preventScroll: true });
}

async function saveComment(paperId: string, markId: number, comment: string): Promise<void> {
  const view = await send("POST", "/api/papers/marks/comment", { mark_id: markId, comment });
  if (!view) return;
  hideFloat();
  drawWhatPeterDid(view, [paperId]);
  markElement(paperId, markId)?.focus({ preventScroll: true });
}

/** What a mark holds, when it's pressed: what it is and when it was made, its comment, and what became of sending it. */
function showMarkDetail(paperId: string, markId: number, byKeyboard: boolean): void {
  const paper = shownPaper(paperId);
  const mark = shownMark(paperId, markId);
  if (!paper || !mark) return;
  const label = paper.volatile.mark_label_by_id?.[String(markId)] ?? mark.kind_label;
  const parts: Node[] = [el("span", "float-label", label)];
  if (mark.comment) parts.push(el("span", "float-text", mark.comment));
  if (mark.status) parts.push(el("span", `float-status ${mark.status_tone}`, mark.status));
  const row = el("span", "float-row");
  row.append(button(mark.comment ? "Edit comment" : "Add comment", () => showCommentField(paperId, markId)));
  if (mark.can_retry) row.append(markAsSentToAgent(button("Try again", () => void askToExplain(paperId, markId))));
  row.append(button(mark.remove_label, () => void removeMark(paperId, markId)));
  parts.push(row);
  showFloat("detail", "is-mark-detail", parts, { paperId, markId }, label);
  if (byKeyboard) row.querySelector("button")?.focus({ preventScroll: true });
}

async function removeMark(paperId: string, markId: number): Promise<void> {
  const view = await send("POST", "/api/papers/marks/remove", { mark_id: markId });
  if (!view) return;
  hideFloat();
  drawWhatPeterDid(view, [paperId]);
}

/** The mark that `target` is in, and its paper. */
function markAt(target: EventTarget | null): { paperId: string; markId: number } | null {
  const mark = target instanceof Element ? target.closest<HTMLElement>("mark[data-mark-id]") : null;
  const paperId = mark?.closest<HTMLElement>(".tablet")?.dataset.paperId;
  return mark && paperId ? { paperId, markId: Number(mark.dataset.markId) } : null;
}

function listenForMarks(): void {
  document.body.append(markFloat);
  // Pressing the control's buttons mustn't take the selection away before they act on it.
  markFloat.addEventListener("mousedown", (event) => {
    if (floatState === "toolbar" && !(event.target instanceof HTMLInputElement)) event.preventDefault();
  });
  document.addEventListener("pointerdown", (event) => {
    pointerIsDown = true;
    // A press anywhere else closes the control.
    if (!(event.target instanceof Node && markFloat.contains(event.target))) hideFloat();
  });
  document.addEventListener("pointerup", (event) => {
    pointerIsDown = false;
    if (event.target instanceof Node && markFloat.contains(event.target)) return;
    // Once the selection is finished: the browser may still change it on this event.
    window.setTimeout(updateToolbar, 0);
  });
  // A selection made from the keyboard.
  document.addEventListener("selectionchange", () => {
    if (!pointerIsDown && floatState !== "comment") updateToolbar();
  });
  document.addEventListener("click", (event) => {
    const found = markAt(event.target);
    // A click that ends a selection isn't a press of the mark.
    if (!found || !document.getSelection()?.isCollapsed) return;
    showMarkDetail(found.paperId, found.markId, false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && floatState) {
      const anchor = floatAnchor;
      const hadKeyboard = markFloat.contains(document.activeElement);
      hideFloat();
      if (hadKeyboard && anchor && "markId" in anchor) markElement(anchor.paperId, anchor.markId)?.focus();
      return;
    }
    const found = (event.key === "Enter" || event.key === " ") && markAt(event.target);
    if (!found) return;
    event.preventDefault();
    showMarkDetail(found.paperId, found.markId, true);
  });
  window.addEventListener("resize", positionFloat);
}

// --- a picture shown bigger --------------------------------------------------
//
// Pressing a picture in a paper shows it as big as the window allows. A press anywhere, or
// Escape, closes it again.

const pictureViewer = el("dialog", "picture-viewer");
pictureViewer.setAttribute("aria-label", "Picture");
const pictureViewerImage = el("img");
pictureViewer.append(pictureViewerImage);
pictureViewer.addEventListener("click", () => pictureViewer.close());
pictureViewer.addEventListener("close", () => pictureViewerImage.removeAttribute("src"));

/** Room left around a picture shown bigger, and taken by its frame. */
const PICTURE_VIEWER_MARGIN_PX = 64;

function showPicture(picture: HTMLImageElement): void {
  pictureViewerImage.src = picture.currentSrc || picture.src;
  pictureViewerImage.alt = picture.alt;
  // Scaled up as well as down, so that a small picture is bigger too. An SVG without a size of
  // its own has no natural width: the stylesheet's limits are all it gets.
  const { naturalWidth, naturalHeight } = picture;
  if (naturalWidth && naturalHeight) {
    const scale = Math.min(
      (window.innerWidth - PICTURE_VIEWER_MARGIN_PX) / naturalWidth,
      (window.innerHeight - PICTURE_VIEWER_MARGIN_PX) / naturalHeight,
    );
    pictureViewerImage.style.width = `${Math.floor(naturalWidth * scale)}px`;
  } else {
    pictureViewerImage.style.removeProperty("width");
  }
  pictureViewer.showModal();
}

function listenForPictures(): void {
  document.body.append(pictureViewer);
  document.addEventListener("click", (event) => {
    const picture = event.target instanceof Element ? event.target.closest<HTMLImageElement>(".rich img") : null;
    // A click that ends a selection isn't a press of the picture.
    if (!picture || !document.getSelection()?.isCollapsed) return;
    showPicture(picture);
  });
}

// --- what's shown and what's held ---------------------------------------------
//
// The page shows the desk as it was at Peter's last look, so that nothing changes under him
// while he reads. It still asks the server every 5 seconds. What comes back is `latest`, and
// what differs from `shown` waits for the update button.

function papersOnDesk(view: DeskView): Paper[] {
  return view.sections.flatMap((section) => section.papers);
}

/**
 * How each paper of `view` appears on the page, as text that's the same in two views when the paper
 * would be drawn the same: its fingerprint for a paper on the desk, and the list it's in for one that's off it.
 * A pull request's row in the reviews module is part of it, whether or not it has a paper.
 */
function appearanceByPaperId(view: DeskView): Map<string, string> {
  const appearanceById = new Map([
    ...view.muted.map((paper): [string, string] => [paper.id, "muted"]),
    ...view.put_away.map((paper): [string, string] => [paper.id, "put away"]),
    ...papersOnDesk(view).map((paper): [string, string] => [paper.id, `on the desk: ${paper.fingerprint}`]),
  ]);
  // A pull request's row in the reviews module is part of how it appears, with the group it's in.
  // One that also has a paper is still one pull request.
  for (const group of view.reviews?.groups ?? []) {
    for (const row of rowsOf(group)) {
      appearanceById.set(row.id, `${appearanceById.get(row.id) ?? ""} in ${group.id}: ${row.fingerprint}`);
    }
  }
  return appearanceById;
}

type HeldUpdates = { count: number; needsMeCount: number };

/**
 * How much the update button would change: the papers and the rows of the reviews module that
 * `latest` has differently from `shown`
 * (new, gone, moved to another section, or saying something else), and how many of those need Peter.
 * One needs him if it's now in "Needs me", or it has a flag whose level isn't the one shown (so a
 * flag that went from urgent to important counts too). Papers that only changed their order in a
 * section aren't counted.
 */
function countHeldUpdates(shown: DeskView, latest: DeskView): HeldUpdates {
  const shownAppearanceByPaperId = appearanceByPaperId(shown);
  const latestAppearanceByPaperId = appearanceByPaperId(latest);
  const changedIds = new Set(
    [...shownAppearanceByPaperId.keys(), ...latestAppearanceByPaperId.keys()].filter(
      (id) => shownAppearanceByPaperId.get(id) !== latestAppearanceByPaperId.get(id),
    ),
  );
  const shownPaperById = new Map(papersOnDesk(shown).map((paper) => [paper.id, paper]));
  const paperNeedsMe = (paper: Paper): boolean =>
    paper.section === NEEDS_ME_SECTION_ID ||
    (paper.flag !== null && paper.flag.level !== shownPaperById.get(paper.id)?.flag?.level);
  return {
    count: changedIds.size,
    needsMeCount: papersOnDesk(latest).filter((paper) => changedIds.has(paper.id) && paperNeedsMe(paper)).length,
  };
}

/**
 * `shown` with the text that changes as time passes as `latest` has it: a paper's `volatile`, its
 * revision and its kick button, and the label of a muted or put-away paper. A paper with a held change keeps its
 * own, because `latest`'s is about what the paper says now.
 */
function withLatestTimeText(shown: DeskView, latest: DeskView): DeskView {
  const latestPaperById = new Map(papersOnDesk(latest).map((paper) => [paper.id, paper]));
  const withTimeText = (paper: Paper): Paper => {
    const latestPaper = latestPaperById.get(paper.id);
    if (!latestPaper || latestPaper.fingerprint !== paper.fingerprint) return paper;
    return { ...paper, volatile: latestPaper.volatile, revision: latestPaper.revision, kick_control: latestPaper.kick_control };
  };
  const withLatestLabel = (latestPapers: OffDeskPaper[]) => (paper: OffDeskPaper) =>
    latestPapers.find((latestPaper) => latestPaper.id === paper.id) ?? paper;
  const latestRowById = new Map((latest.reviews?.groups ?? []).flatMap(rowsOf).map((row) => [row.id, row]));
  const withRowTimeText = (row: PrRow): PrRow => {
    const latestRow = latestRowById.get(row.id);
    return latestRow && latestRow.fingerprint === row.fingerprint ? { ...row, volatile: latestRow.volatile } : row;
  };
  return {
    ...shown,
    reviews: shown.reviews && {
        ...shown.reviews,
        checked_label: latest.reviews?.checked_label ?? shown.reviews.checked_label,
        groups: shown.reviews.groups.map((group) => ({
          ...group,
          sublists: sublistsOf(group).map((sublist) => ({ ...sublist, rows: sublist.rows.map(withRowTimeText) })),
          rows: undefined,
        })),
      },
    sections: shown.sections.map((section) => ({ ...section, papers: section.papers.map(withTimeText) })),
    muted: shown.muted.map(withLatestLabel(latest.muted)),
    put_away: shown.put_away.map(withLatestLabel(latest.put_away)),
  };
}

/**
 * `shownItems` with the one whose id is `id` as `latestItems` has it. If it's in both, it's replaced
 * where it is. If only `latestItems` has it, it goes in after the nearest item that comes before it there.
 */
function withItemAtLatest<Item extends { id: string }>(shownItems: Item[], latestItems: Item[], id: string): Item[] {
  const latestPosition = latestItems.findIndex((item) => item.id === id);
  const latestItem = latestItems[latestPosition];
  if (!latestItem) return shownItems.filter((item) => item.id !== id);
  if (shownItems.some((item) => item.id === id)) return shownItems.map((item) => (item.id === id ? latestItem : item));
  const idsBefore = new Set(latestItems.slice(0, latestPosition).map((item) => item.id));
  const position = shownItems.findLastIndex((item) => idsBefore.has(item.id)) + 1;
  return [...shownItems.slice(0, position), latestItem, ...shownItems.slice(position)];
}

/** `shown` with one paper as `latest` has it: what it says, and where it is. The other papers stay as `shown` has them. */
function withPaperAtLatest(shown: DeskView, latest: DeskView, paperId: string): DeskView {
  // A paper keeps its outline until Peter's next look, whatever he does to it.
  const wasMarkedChanged = papersOnDesk(shown).some((paper) => paper.id === paperId && paper.changed_since_look);
  const withChangedMark = (paper: Paper): Paper =>
    wasMarkedChanged && paper.id === paperId ? { ...paper, changed_since_look: true } : paper;
  return {
    ...latest,
    // What Peter does to a paper changes no row, so the module's held changes stay held.
    reviews: shown.reviews ?? latest.reviews,
    sections: latest.sections.map((latestSection) => {
      const shownPapers = shown.sections.find((section) => section.id === latestSection.id)?.papers ?? [];
      return { ...latestSection, papers: withItemAtLatest(shownPapers, latestSection.papers, paperId).map(withChangedMark) };
    }),
    muted: withItemAtLatest(shown.muted, latest.muted, paperId),
    put_away: withItemAtLatest(shown.put_away, latest.put_away, paperId),
  };
}

/** The notes on the desk in `view` that the page hasn't been told of. When Peter has just written a note, that's the one. */
function unknownNoteIds(view: DeskView): string[] {
  const knownIds = new Set([shown, latest].flatMap((known) => (known ? [...appearanceByPaperId(known).keys()] : [])));
  return papersOnDesk(view)
    .filter((paper) => paper.kind === "note" && !knownIds.has(paper.id))
    .map((paper) => paper.id);
}

// True once the server's page, stylesheet or script isn't the one this page was opened with. This
// page then draws the server's views with an old script and stylesheet, which can look wrong (a
// column too narrow for a new label), until it's reloaded.
let pageIsOutdated = false;

/** `serversPageBuild`: the X-Desk-Page-Build header of GET /api/desk. null from a server older than it. */
function notePageBuild(serversPageBuild: string | null): void {
  const mine = document.documentElement.dataset.pageBuild;
  if (!mine || !serversPageBuild || serversPageBuild === mine) return;
  pageIsOutdated = true;
  // Said now, not at the next draw: an old page may not be able to draw what the server sends today.
  offerReload();
}

/**
 * The update button, for the page's bottom right corner. Pressing it is a look: the desk is drawn
 * as it is now. setUpdateButtonLabel() says on it how much that would change. Once the page is
 * outdated, pressing it reloads the page, which looks as it loads.
 */
const updateButton = button("", () => (pageIsOutdated ? location.reload() : void look()));
updateButton.className = "update-desk";

function offerReload(): void {
  updateButton.disabled = false;
  updateButton.setAttribute("aria-label", "Reload: desk has changed");
  updateButton.replaceChildren(el("span", "", "Reload: desk has changed"));
}

function setUpdateButtonLabel(held: HeldUpdates): void {
  if (pageIsOutdated) return offerReload();
  const label = held.count ? `Show ${held.count} update${held.count === 1 ? "" : "s"}` : "Up to date";
  const needsYouLabel = held.needsMeCount ? `${held.needsMeCount} need${held.needsMeCount === 1 ? "s" : ""} you` : "";
  // With nothing held there's nothing to press it for.
  updateButton.disabled = held.count === 0;
  updateButton.setAttribute("aria-label", needsYouLabel ? `${label}, ${needsYouLabel}` : label);
  updateButton.replaceChildren(el("span", "", label), ...(needsYouLabel ? [el("span", "needs-me", needsYouLabel)] : []));
}

/**
 * Draw `shown`, and from `latest` the parts that keep up with the server without moving a paper:
 * the browser tab's title, the count in the heading, the notices, what undo and redo would do, and
 * how much is held.
 */
function draw(): void {
  if (!shown || !latest) return;
  document.title = latest.tab_title;
  byId("desk-count").textContent = latest.count_label;
  if (failure && Date.now() > failure.until) failure = null;
  const notices = failure ? [failure.message, ...latest.notices] : latest.notices;
  byId("notices").replaceChildren(...notices.map((notice) => el("p", "notice", notice)));
  render(shown);
  setUndoControl(latest);
  setUpdateButtonLabel(countHeldUpdates(shown, latest));
  positionFloat(); // the text it points at may have moved, or been redrawn
}

/**
 * Draw what Peter just did to the papers `paperIds`: an action, a note save, a revision choice,
 * a desk choice or a mark. `view` is the desk as the server has it now: those papers are drawn as it has
 * them, and whatever else it has differently stays held.
 */
function drawWhatPeterDid(view: DeskView, paperIds: string[]): void {
  shown = paperIds.reduce((merged, paperId) => withPaperAtLatest(merged, view, paperId), shown ?? view);
  latest = view;
  draw();
}

// --- undo and redo -------------------------------------------------------------
//
// The server keeps the action log and says in each view what undo and redo would do. The page
// shows that on two buttons, and sends "undo" or "redo".

/** One of the undo control's two buttons: an arrow, and beside it what the button would do, when there's something. */
function undoControlButton(className: string, onClick: () => void): HTMLButtonElement {
  const node = button("", onClick);
  node.className = className;
  node.append(icon("back-icon"), el("span", "undo-label"));
  return node;
}

const undoButton = undoControlButton("undo", () => void undoOrRedo("undo"));
const redoButton = undoControlButton("redo", () => void undoOrRedo("redo"));
const undoControl = el("div", "undo-control");
undoControl.setAttribute("role", "group");
undoControl.setAttribute("aria-label", "Undo and redo");
undoControl.append(undoButton, redoButton);
undoControl.hidden = true; // until a view says the server has an action log

/** Say on the undo and redo buttons what `view` has for each to do. A server from before the action log has neither button. */
function setUndoControl(view: DeskView): void {
  undoControl.hidden = view.undo === undefined;
  const setButton = (node: HTMLButtonElement, action: ActionView | null | undefined, nothingLabel: string): void => {
    const label = action?.label ?? "";
    node.disabled = !action;
    node.title = label || nothingLabel;
    node.setAttribute("aria-label", label || nothingLabel);
    const text = node.querySelector(".undo-label");
    if (text) text.textContent = label;
  };
  setButton(undoButton, view.undo, "Nothing to undo");
  setButton(redoButton, view.redo, "Nothing to redo");
}

/**
 * Undo Peter's last action, or redo the one he undid last. Like his other actions it's drawn at
 * once, on the one paper it changed, and whatever else is held stays held.
 */
function undoOrRedo(direction: "undo" | "redo"): Promise<void> {
  undoOrRedoQueue = undoOrRedoQueue.then(async () => {
    if (!latest?.[direction]) return; // nothing to undo or redo, as the disabled button says
    const view = await send("POST", `/api/${direction}`, {});
    if (!view) return;
    hideConfirmation();
    // The action that was undone is now the one that redo would do, and the other way round.
    const action = direction === "undo" ? view.redo : view.undo;
    drawWhatPeterDid(view, action ? [action.paper_id] : []);
  });
  return undoOrRedoQueue;
}

/**
 * The confirmation that an action was done, with an "Undo" beside it: most often, Peter wants to
 * undo something the moment he's done it. It sits above the page's corner, in view wherever the
 * page is scrolled, and goes away by itself.
 */
const confirmation = el("div", "confirmation");
confirmation.setAttribute("role", "status");

function showConfirmation(action: ActionView): void {
  const undo = button("Undo", () => void undoOrRedo("undo"));
  undo.setAttribute("aria-label", action.label);
  confirmation.replaceChildren(el("span", "confirmation-text", action.done_label), undo);
  window.clearTimeout(confirmationTimer);
  confirmationTimer = window.setTimeout(hideConfirmationWhenUnused, CONFIRMATION_MS);
}

function hideConfirmation(): void {
  window.clearTimeout(confirmationTimer);
  confirmation.replaceChildren();
}

/** Take the confirmation away, unless Peter is on it: it's not taken from under the pointer or the keyboard. */
function hideConfirmationWhenUnused(): void {
  if (confirmation.matches(":hover, :focus-within")) {
    confirmationTimer = window.setTimeout(hideConfirmationWhenUnused, CONFIRMATION_MS);
  } else hideConfirmation();
}

/**
 * Ctrl+Z undoes and Ctrl+Shift+Z or Ctrl+Y redoes (Cmd+Z and Cmd+Shift+Z on a Mac). In a text box
 * the keys are left alone: there they undo and redo what was typed.
 */
function handleUndoKeys(event: KeyboardEvent): void {
  if (event.isComposing || event.altKey || !(event.ctrlKey || event.metaKey)) return;
  const key = event.key.toLowerCase();
  const isRedo = (key === "z" && event.shiftKey) || (key === "y" && event.ctrlKey && !event.shiftKey);
  if (!isRedo && key !== "z") return;
  if (event.target instanceof Element && event.target.closest("textarea, input, [contenteditable]")) return;
  // A server from before the action log has nothing to undo: the keys keep whatever the browser does with them.
  if (latest?.undo === undefined) return;
  event.preventDefault();
  void undoOrRedo(isRedo ? "redo" : "undo");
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

/** The zoom control, which shares the page's bottom right corner with the update button. It also applies the zoom that was kept. */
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

function showServerUnreachable(): void {
  byId("notices").replaceChildren(el("p", "notice", "Can't reach desk's server. What's shown may be out of date."));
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

/**
 * Tell the server that Peter is looking at the desk. The answer is the desk to show him, with the
 * papers marked that changed since his look before this one. null: the server couldn't be reached.
 */
async function sendLook(): Promise<DeskView | null> {
  if (serverTakesLooks) {
    try {
      const response = await fetch("/api/look", { method: "POST" });
      if (response.ok) return (await response.json()) as DeskView;
      if (response.status !== 404 && response.status !== 405) return null;
    } catch {
      return null;
    }
    serverTakesLooks = false;
  }
  return fetchJson<DeskView>("/api/desk");
}

/**
 * A look: show Peter the desk as it is now. The page does it when it loads, and when he presses the
 * update button. The papers that changed since his look before this one are outlined until the next.
 */
async function look(): Promise<void> {
  // A second look straight after the first would find nothing changed, and take the outlines away.
  if (lookIsInFlight) return;
  lookIsInFlight = true;
  try {
    actions += 1; // a poll that began before the look is older than it
    let actionsAtFetch = actions;
    const looked = await sendLook();
    let view = looked && (await fetchPinnedRevisions(looked));
    // If Peter did something while the answer was on its way, the answer is older than what the
    // page has drawn of that, and drawing it would undo it on the page (a paper he put away would
    // come back). So the page asks for the desk as it is after what he did. Which papers to
    // outline is still the look's to say.
    while (looked && view && actionsAtFetch !== actions) {
      actionsAtFetch = actions;
      const fetched = await fetchJson<DeskView>("/api/desk");
      view = fetched && withChangedMarksOf(await fetchPinnedRevisions(fetched), looked);
    }
    if (!view) {
      showServerUnreachable();
      return;
    }
    actions += 1;
    shown = latest = view;
    draw();
  } finally {
    lookIsInFlight = false;
  }
}

/** `view` with the papers marked as changed that `looked`, a look's answer, has marked. */
function withChangedMarksOf(view: DeskView, looked: DeskView): DeskView {
  const markedIds = new Set(
    papersOnDesk(looked)
      .filter((paper) => paper.changed_since_look)
      .map((paper) => paper.id),
  );
  const withMark = (paper: Paper): Paper => (markedIds.has(paper.id) ? { ...paper, changed_since_look: true } : paper);
  return { ...view, sections: view.sections.map((section) => ({ ...section, papers: section.papers.map(withMark) })) };
}

/** Ask the server for the desk, as the page does every 5 seconds. What it answers is held, not drawn (draw()). */
async function refresh(): Promise<void> {
  if (!shown) return look(); // nothing is drawn yet, so the page's first look hasn't worked
  const startedAfter = actions;
  let fetched: DeskView | null = null;
  try {
    const response = await fetch("/api/desk");
    if (response.ok) {
      fetched = (await response.json()) as DeskView;
      notePageBuild(response.headers.get("X-Desk-Page-Build"));
    }
  } catch {
    // Unreachable: said below.
  }
  if (!fetched) {
    showServerUnreachable();
    return;
  }
  const view = await fetchPinnedRevisions(fetched);
  if (startedAfter !== actions || !shown) return;
  latest = view;
  shown = withLatestTimeText(shown, view);
  draw();
}

/** Send something Peter did. The answer is the desk as the server has it afterwards, or null if it failed: the page then says why. */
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

/** Do one of the paper actions (mute, minimise, put away...), draw what it did to that paper, and confirm it. */
async function act(action: string, body: { paper_id: string } & Record<string, unknown>): Promise<void> {
  const view = await send("POST", `/api/papers/${action}`, body);
  if (!view) return;
  drawWhatPeterDid(view, [body.paper_id]);
  // The action that undo would now reverse is this one, unless the paper already was as asked.
  if (view.undo?.paper_id === body.paper_id) showConfirmation(view.undo);
}

// The page's bottom right corner: the undo control, the update button, then the zoom control, with
// the confirmation of an action above them. It sits beside <main>, not in it, so it keeps its own
// size while the desk's changes.
const desk = document.querySelector<HTMLElement>("main");
if (!desk) throw new Error("desk.html has no <main>");
const corner = el("div", "desk-corner");
corner.append(confirmation, undoControl, updateButton, zoomControl(desk));
desk.after(corner);
document.addEventListener("keydown", handleUndoKeys);
listenForMarks();
listenForPictures();
void look();
setInterval(() => void refresh(), POLL_MS);
window.addEventListener("hashchange", showLinkedPaper);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) void refresh();
});
