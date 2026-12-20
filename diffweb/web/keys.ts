// Keyboard navigation for the diff page.
//
// Reviewing a branch is a linear pass over files, so the whole flow should be
// reachable without the mouse. worktree.ts calls refresh() when it has rebuilt
// the file list.

const KEYS: [key: string, does: string][] = [
  ["j", "next file"],
  ["k", "previous file"],
  ["o / Enter", "collapse or expand the focused file"],
  ["v", "mark the focused file reviewed"],
  ["c", "collapse or expand all"],
  ["s", "toggle side-by-side"],
  ["t", "hide or show test files"],
  ["1 / 2 / 3", "the Diff, Skeleton or Tests tab"],
  ["n", "flip between the diff and the skeleton"],
  ["m", "show or hide the map of where the change is"],
  ["g / G", "first / last file"],
  ...(document.getElementById("rail-toggle") ? [["b", "hide or show the rail"] as [string, string]] : []),
  ["?", "this help"],
];

let files: HTMLElement[] = [];
let cursor = -1;

export function refresh(): void {
  // "hide reviewed" takes files out of the page; navigation must not land on
  // one, so only what is actually on screen counts.
  files = [...document.querySelectorAll<HTMLElement>("#diff .dw-file")].filter(
    (f) => f.offsetParent !== null,
  );
  if (cursor >= files.length) cursor = files.length - 1;
  paint();
}

function paint(): void {
  // Clear across every wrapper, not just the navigable ones: a file that the
  // reviewed filter has just hidden is no longer in `files` and would keep
  // the class forever.
  for (const f of document.querySelectorAll("#diff .dw-file.focused")) {
    f.classList.remove("focused");
  }
  files[cursor]?.classList.add("focused");
}

function focus(index: number): void {
  if (!files.length) return;
  cursor = Math.max(0, Math.min(index, files.length - 1));
  paint();
  const header = files[cursor]!.querySelector(".dw-file-header")!;
  // Sticky toolbar sits on top, so scroll the header clear of it.
  const top = header.getBoundingClientRect().top + window.scrollY - toolbarHeight() - 8;
  window.scrollTo({ top, behavior: "smooth" });
}

function toolbarHeight(): number {
  return document.querySelector(".topbar")?.getBoundingClientRect().height ?? 0;
}

// Without an explicit cursor, "next" should mean the first file actually
// on screen rather than jumping back to the top of a long diff.
function nearestVisible(): number {
  const limit = toolbarHeight() + 8;
  const i = files.findIndex((f) => f.getBoundingClientRect().bottom > limit);
  return i === -1 ? files.length - 1 : i;
}

function act(name: "toggle" | "review"): void {
  if (!files.length) return;
  if (cursor === -1) cursor = nearestVisible();
  const file = files[cursor]!;
  if (name === "toggle") file.querySelector<HTMLElement>(".dw-file-header")!.click();
  if (name === "review") {
    file.querySelector<HTMLElement>(".review-tick input")?.click();
    // The file may have just been filtered away underneath the cursor.
    const wasAt = cursor;
    refresh();
    if (!files.includes(file)) cursor = Math.min(wasAt, files.length - 1);
  }
  paint();
}

function helpOverlay(): void {
  let box = document.getElementById("key-help");
  if (box) {
    box.remove();
    return;
  }
  box = document.createElement("div");
  box.id = "key-help";
  box.innerHTML =
    "<h2>Keyboard</h2><dl>" +
    KEYS.map(([k, d]) => `<dt><kbd>${k}</kbd></dt><dd>${d}</dd>`).join("") +
    "</dl><p class='dim'>Any key to dismiss.</p>";
  document.body.appendChild(box);
}

// Flip a checkbox as if it had been clicked, so its own change handler runs.
function toggleCheckbox(id: string): boolean {
  const box = document.getElementById(id) as HTMLInputElement | null;
  if (!box) return false;
  box.checked = !box.checked;
  box.dispatchEvent(new Event("change"));
  return true;
}

// The tabs belong to worktree.ts, which listens for this.
function view(want: string): void {
  document.dispatchEvent(new CustomEvent("diffweb:view", { detail: want }));
}

document.addEventListener("keydown", (e) => {
  // Never steal keys from the base-ref box or the commit selects.
  const t = e.target as Element;
  if (t.matches("input, select, textarea") || e.metaKey || e.ctrlKey || e.altKey) return;

  const help = document.getElementById("key-help");
  if (help) {
    help.remove();
    if (e.key !== "?") return;
  }

  switch (e.key) {
    case "j": focus(cursor + 1); break;
    case "k": focus(cursor === -1 ? nearestVisible() : cursor - 1); break;
    case "g": focus(0); break;
    case "G": focus(files.length - 1); break;
    case "o":
    case "Enter": act("toggle"); break;
    case "v": act("review"); break;
    case "c": document.getElementById("toggle-all")?.click(); break;
    case "s": toggleCheckbox("sbs"); break;
    case "t": if (!toggleCheckbox("hide-tests")) return; break;
    case "n": view("toggle-skeleton"); break;
    case "1": view("diff"); break;
    case "2": view("skeleton"); break;
    case "3": view("tests"); break;
    case "m": toggleCheckbox("show-map"); break;
    case "b": {
      const rail = document.getElementById("rail-toggle");
      if (!rail) return;
      rail.click();
      break;
    }
    case "?": helpOverlay(); break;
    default: return;
  }
  e.preventDefault();
});

document.getElementById("key-help-btn")?.addEventListener("click", (e) => {
  e.stopPropagation();
  helpOverlay();
});
