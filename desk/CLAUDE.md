### desk

Read [README.md](README.md) for what desk does and where its docs are,
[docs/how-its-built.md](docs/how-its-built.md) for how it's layered, and
[ROADMAP.md](ROADMAP.md) for the plan and the decisions behind it.

Push logic to the backend: `papers.py` decides what's on the desk and how each
paper reads, and `web/desk.ts` draws the views the API returns. What the page
decides itself is which view to show: what's held until the update button is
pressed, and which revision a paper is pinned to.

### Names

These are the naming rules of the orchestrator dashboard (the QTools Web UI),
kept to the ones that apply here and with desk's own examples. The sources are
`projects/orchestrator-dashboard/CLAUDE.md` (the "Names" section) and
`projects/orchestrator-dashboard/docs/frontend-code-style.md` in the ionics
repo. Read the second one before writing TypeScript: it also covers letter
case, `min`/`max`, `previous`/`next`, and action verbs (`add`/`remove`,
`set`/`reset`, `build` for a URL and `fetch` for a request).

- **A name must clearly tell the reader what the item is, or what data it
  contains.** Put the key in the name of a map (`html_by_placeholder`). Use
  `count` at the end of a count (`needs_me_count`) and `ids` at the end of a
  list of ids. A path is `..._path`, a URL is `..._url`, and text that's ready
  to show is `..._label` or `..._html` (`ownership_label`, `lead_html`).
- **A boolean name must read as a statement that is true or false**
  (`minimised`, `can_minimise`, `can_put_away`, `mine`). A regular expression
  must have its type in the name (`_TODO_PATTERN`).
- **A number with a unit must have the unit in its name**
  (`stale_after_seconds`, `urgent_after_hours`, `POLL_MS`). desk's convention
  for time: `..._at` and `..._since` are Unix times in seconds; `..._ago` and
  `..._for` are durations in seconds.
- **Use one word for one item.** Do not make a second word for an item that
  has a name. desk's vocabulary:
  - A **paper** is anything on the desk: a pull request, a status update or a
    note. "Tablet" is only the paper's element on the page.
  - A **note** is a paper Peter writes himself. Its **text** is the markdown
    as he typed it. (`note_html`, `wait_note` and `.paper-note` are older than
    notes and aren't about them: they're the one line under a paper's title.)
  - A **status update** is what an agent posts. Its **key** (`StatusKey`) is
    the agent and task that name it.
  - A **placeholder** is the name inside `{{...}}` in a status document. The
    document format and its error messages call it a "key"; the code doesn't,
    because `key` already means the `StatusKey`.
  - A **revision** is one post of a status update, or one save of a note.
    Revisions are numbered from 1 and none is ever changed. The **latest** is
    the newest, and one before it is an **earlier** revision ("old" is only
    Peter's word for it). The page **pins** a paper to an earlier revision
    while it shows that one in place of the latest.
  - **Muted** means off the desk until a time. **Put away** means off the desk
    until the paper changes (a note: until Peter takes it out). **Minimised**
    means contracted to one line (a pull request: to its first two).
  - An **entry** is one thing that a row of diffweb's HUD says about a pull
    request: its repo, its number, its last activity. A pull request's paper
    starts with its entries, on the title's line and on the line under it.
    An entry's **age** is the part of it that tells the time.
  - A paper's **place** is where it is: on the desk, muted or put away.
  - An **action** is something Peter did to one paper that changed it: mute,
    unmute, contract, expand, put away or take out. The **action log** is the
    record of his actions, which undo and redo work through. Saving a note,
    choosing a revision, looking and what an agent's post does to a paper
    aren't actions. (Three names in the page are older than this and looser:
    `act` sends any of the six; the `actions` counter also counts looks, note
    saves, revision choices and desk choices; and `.actions` is a paper's row
    of buttons, which a desk choice's row and a note's form use too.)
  - A **tab** is the herdr tab an agent posted from. Its **tab name** is what
    Peter called it there (herdr's word for that is the tab's "label"). A
    **pane** is the herdr pane an agent's session runs in, inside a tab. The
    browser's tab is always a "browser tab": `tab_title` in the view is the
    browser tab's title.
  - An **agent session** is one run of an agent in a pane, and its **agent
    session id** is herdr's id for it. A pane can hold one session after
    another, so desk keeps the id with each post.
  - A **desk choice** is the small menu an agent puts on a status update. A
    **choice** is one of its options, and its **label** is what its button
    says. Peter **chooses** by pressing one. The choice is **delivered** when
    its **delivery line** has been typed into the agent's pane and entered,
    and herdr saw the agent start on it; the **delivery** is the collaborator
    that does that, through herdr. A **choice attempt** is Peter's latest
    press on one revision, with its **outcome**. A press on an earlier
    revision's choice is kept with the latest revision, as superseded.
    Choosing isn't an action: it can't be undone.
  - **Important** and **urgent** are the two flag levels. "Stale" is only for
    a working agent that hasn't posted in time.
  - A status update's **priority** is what its agent says of how soon Peter
    should look at it: **low priority** (`priority: low`: whenever he has
    time) or **normal**. It's part of the update's content, and it isn't a
    flag: a low-priority update is never flagged. Its **priority label** is
    the small "Low priority" on its paper. (`.priority` in the page is older
    than this: it's the flag's element, and the priority label is drawn in
    its place as `.priority.low`.)
  - The **paper's priority** (`PaperPriority`) is urgent, normal or low: the
    one Peter chose from the paper's **priority list** (`.priority-control`),
    else the agent's. His is one of the paper's prefs, not content, and
    choosing one is an action. Only he can make a paper urgent, and it's then
    flagged like a paper that was ignored.
- **Write each word in full** (`revision`, not `rev`), except known terms and
  unit symbols (`pr`, `html`, `ms`).
- **Don't repeat the object's name in its property**: `paper.title`, not
  `paper.paper_title`.

Before a review, do a blind read of the new names: run `/blind-name-review` on
the change.
