# Desk roadmap

Claude wrote this file, from Peter's sketch and the decisions he made in conversation.

Desk is a skeuomorphic task management system. Paperwork (PRs to review, status updates from Claude agents, dossiers) sits on a desk in the browser. The source for everything here is [design-sketch.md](design-sketch.md).

Two rules apply to every stage:

- The backend and frontend are split cleanly, and the backend holds as much of the business logic as it can.
- Status updates are brunty: the brunt of the message comes first, and less relevant detail is hidden in collapsible blocks.

- A status update is never more than 2 minutes out of date, apart from in exceptional circumstances. The desk always has the latest state, and the page shows it when Peter asks: papers stay still while he reads, and the update button draws the desk as it is now.

## Stage 0 - Choose the MVP layout (done)

- Three mockups of the MVP are on a design canvas: https://claude.ai/artifact/HJJpdKyf2P8ZXbFAwWdnGF
- Peter comments on the canvas, and each round of comments gets a new mockup.
- Done when one layout is chosen. Peter chose mockup E, the tablets, and the prototype is built from it.

## Stage 1 - MVP

The smallest desk that's useful every day.

- **Backend**: stores paperwork and owns the rules (urgency, muting, collapsing state). Exposes an API the frontend and agents both use.
- **Frontend**: one desk page in the chosen layout, with the paper-and-desk look.
- **PR to review**: PR title, description in a collapsible box, link to diffweb, link to the GitHub PR. Collapses to a single line like a line in the diffweb HUD.
- **Urgency**: depends on the type of paperwork and is configurable. A PR to review becomes important after 1 day ignored and urgent after 2 days. Other paperwork starts with the same thresholds.
- **Mute**: every time-sensitive piece of paperwork has two split buttons, `[ Mute | 1h ]` and `[ Mute | 1d ]`. "Mute" mutes for the duration shown; the duration opens a list (1h, 2h, 6h, 12h; and 1d, 2d, 3d, 5d, 7d, 14d).
- **Status update**: a brunty status update posted by a Claude agent with the `desk` CLI, signed with the agent's name (like "able-crane"), with its TODO progress. Posting again with the same agent name and task replaces it. In the MVP the agent posts and re-posts it itself.
- **Status update fields**: `state` (working, needs_input, waiting, done, failed), `needs` (question, approval or auth, and what to do), `headline`, the body, `todos` (replaced whole), `links`.
- **Cleaning agent HTML**: use a library, and don't spend long on it. This is a prototype.

## Guidelines for writing status updates

- Guidelines for agents on what to put in a status update, where agents will read them. They're written: "What to write" in the [README](README.md)'s section for agents.
- The problem they fix: a status update can be long and say very little. An example from the first day, the lead of a `waiting` update:

  > You don't need to do anything. When it's approved with nothing asking for changes, I'll add it to the merge queue, as you asked.

  It takes 24 words to say that nothing is needed and that the agent will merge on approval.
- Written on 9 December 2026. Nothing in the CLI enforces them.
- So that agents don't have to ask how to post: a `desk-post` skill, at `~/.claude/skills/desk-post/SKILL.md` (outside this repo), written on 10 December 2026 after three sessions asked. It gives a plain example and points at the README.
- They say to make clear what has been dealt with and what hasn't, with a checklist and with "Fixed:", "Not done:" and "Needs you:" at the start of an item. Not built: colour-coding the parts of the text that are dealt with, as the "Review so far" section of proud-quail's update would need.

## Seeing a paper bigger

- A paper can be made bigger, so that it takes up more of the width of the screen. Peter asked for this for memos, so that he can see their pictures.

## "What did I do today"

- A little button that says "what did I do today", and shows the log of what changed.
- Open (Peter): which log. desk keeps two today: the action log (what he did to papers: mute, put away, contract and so on) and every paper's revisions (what agents posted and what he wrote in notes). The button could show either or both, and pull requests he reviewed aren't in either yet.

## Stage 2 - Moving papers, and dossiers

- Status updates (and other papers) can be moved around the desk by drag and drop.
- A dossier is a collection of status update stacks from different agents or tasks.
- Stacking two status updates on top of one another makes an untitled dossier.
- Hovering over the top of an untitled dossier prompts for a title.
- A dossier gives its papers their context, so a headline doesn't have to. Peter couldn't tell what this headline was about: "#6869 is green (incl. HITL) and Yuliya's review is re-requested; sandcastle PR #10250 is a green draft". It belongs in a "Test system standardisation" dossier, and that's what would tell him. (Before this, Peter's first thought was to put the context in the headline: "#6869 (test system standardisation) is green".)

## Stage 3 - Status updates that update themselves

- Status updates change automatically when TODO items are done.
- The agent's own TODO list is synced with the checklist inside its status update, so the two never disagree and the agent doesn't have to re-post to tick an item.
- Decide the sync mechanism: read the Claude todos, or write a Claude mod for desk.

## Stage 4 - Surveillance process

- A background process watches the non-DM Slack threads Peter interacts with, and watched PR statuses.
- It includes quotes and info from them in status updates.

## Stage 5 - Responding inline, and "This is below my pay grade"

- Respond to a paper inline, like plannotator: select some text in a status update, write a reply beside it, and the reply goes to the agent that posted it.
- Highlight text in a status update with "This is below my pay grade" and a comment (a little like plannotator).
- A separate place for whole status updates that are below Peter's pay grade.
- The comments are recorded. The weekly/biweekly retro uses them to decide whether a rule can stop these coming in, whether to improve the format, or whether to delegate better.

## Checkbox selections on a status update

Asked for by Peter on 16 Dec 2026. Not built yet.

- An agent can put a list of checkboxes on a status update, with its own wording for each, beside its desk choices. Each checkbox can start ticked or not.
- Peter ticks the ones he means, then presses one of the agent's choice buttons, such as "Try and merge these", "Watch these and make a status update" or "None of these are worth merging". The agent decides what the buttons say and what each one sends.
- The agent gets one message that lists every checkbox with whether it was ticked, then says which button Peter pressed and that button's `send` text. Peter's sketch of it:

  ```
  [desk] The user responded to status update {update num}
  [ ] Codeowners change (PR #{}, ionics)
  [x] Deploy kasli reset service (PR #{}, it-automation)

  User selected: Try and merge the selected PRs if they don't have meaningful changes in the PR comments
  ```

- The paper keeps what he ticked, and shows it once the choice is delivered, as it shows which choice he pressed.
- To settle when it's built:
  - A choice is typed into the agent's pane as one line today, because a line end in a terminal enters the text early. The sketch has several lines, so either the message is worded on one line, or delivery learns to paste several lines safely.
  - Whether a button can be pressed with nothing ticked.
  - Whether ticks that haven't been sent yet are kept when the page is reloaded.

## Stage 6 - IonQ reskin

- An alternative skin using IonQ's design system ("IonQ Modern DS"), alongside the paper-and-desk look.

## Stage 7 - Weekly recap on the desk

- Every Friday at 4pm, the `/nineteen84` weekly recap artifact is put on the desk as a piece of paperwork.
- Maybe: the recap reads the desk's own history of status updates. Peter called this scope creep for now.

## Stage 8 - Sweeper agent

- Once a day, on a timer, a sweeper agent reads the Claude Code transcripts of every agent.
- It finds anything important that isn't on the desk, and posts it with `desk post`.
- The point is to catch what an agent said in its session but never posted, or what fell off the desk.
- A put-away paper counts as on the desk: Peter put it away because he decided it wasn't relevant then. The sweeper only posts about it if something important happened after it was put away.
- It posts one roundup status update a day, with a section for each thing it found. Each section has the full detail, collapsed by default.
- Each thing in the roundup has two buttons: "Split into a status update", which makes it a paper of its own, and "Mark as ignored", which tells the sweeper not to bring it up again.

### Answers to Claude's questions

Answered 11 Dec 2026.

- **Does the sweeper treat a put-away paper as missing, or as on the desk?** As on the desk: it exists, and it was deemed not relevant at the time it was put away.
- **One status update per thing found, or one a day that lists them all?** One roundup that can be split into several. Each item gets a button to split it into a status update, and one to mark it as ignored. Don't shy away from detail, but collapse it by default.

## After the ideas memo

Peter's response to the memo of ideas from Claude and Codex is recorded, in his words, in [UNIMPLEMENTED-INTENT-memo-response.md](UNIMPLEMENTED-INTENT-memo-response.md). What it adds to this roadmap:

- **One paper Peter writes himself.** A slip at the top of the desk for what he's trying to finish today. Built as notes: see "Notes" in the [README](README.md).
- **Desk choices.** A status update lets Peter send a choice back to the agent, without the paper becoming a conversation. Built as a `choices` list in the status document's frontmatter, which desk draws as buttons; it isn't HTML that the agent writes. See "Desk choices" in the [README](README.md).
- **Papers as an append-only log.** A status update or a note shows its revision ("r2"), with a dropdown of earlier revisions and a button to go back one. A revision that isn't the latest has a dithered background. A pull request has no revisions. Built: see "Revisions" in the [README](README.md).
- **Papers stay still while Peter reads.** One button fixed in the bottom right of the page brings the desk up to the latest state. Built: see "Papers stay still" in the [README](README.md).
- **An action log for undo and redo**, before or with drag and drop. Built, before drag and drop, for the actions that exist: see "Undo and redo" in the [README](README.md).
- **A new status update looks for a matching dossier** when it's first posted.
- **A different place for Peter's own PRs**, above all the ones that need nothing from him.
- **A more lenient staleness threshold**, in place of a heartbeat.
- **A different outline for a status update that changed since Peter last looked.** Built: see "Since you last looked" in the [README](README.md).
- **Slack**: attach messages to papers desk already has, or have an agent pick the important ones (this narrows stage 4).
- **Trial**: Peter uses desk for a week. The measure is whether he ends up with fewer herdr tabs.

### Answers to Claude's questions

Asked after the round-2 canvas and the prior-art research (`reports/Agent status update prior art.md`), answered 9 Dec 2026.

- **Which way should agents post: `desk post` plus hooks, hooks only, or an MCP tool?** Skip the MCP tool. Use a desk CLI.
- **When does ignored paperwork become urgent?** It depends on what was ignored. A PR review is important after 1 day and urgent after 2 days. Other paperwork can use the same thresholds to start with, but it must be configurable.
- **Are the six status update fields right?** Yes. Open idea from Peter: the agent writes a `.md` file and puts keys in it that refer to HTML.
- **Is the markdown format Claude suggested what you meant?** Yes. The agreed example is [examples/status-update.md](examples/status-update.md), and `desk post status.md` sends it:
  - The `#` heading is the headline.
  - The text between the heading and the first `##` is the brunt, and is always visible.
  - Each `##` section becomes a collapsed block.
  - The markdown checklist is the TODO list.
  - `state`, `needs` and `links` are in the frontmatter.
  - `{{key}}` in the body is replaced by the HTML fragment or picture that the frontmatter's `html` or `attach` maps that key to. A key with no matching file is an error the CLI reports to the agent.
- **How should agent HTML be cleaned?** Use a library and don't worry about it too much. It's a prototype, and it can be fixed once it's clear what's wanted.
- **Should a mute end early when the paper changes?** Not answered by Peter. Built for status updates: a mute ends when the agent asks for something else or changes state. Still open for pull requests.
- **Which mockup is the prototype built from?** E, the tablets. The dark bezel stays for now; it's easy to change later.
- **Should there be a state for "waiting on someone who isn't Peter"?** Yes: `waiting`, with an optional note of who or what.
- **Should the backend stamp each post with its arrival time?** Yes.
- **Are local links (127.0.0.1) welcome in `links`?** Yes.

### To come back to

- The "by me" / "from someone else" chip. Peter wants to revisit how ownership is shown.

## Open questions

- Should a mute on a pull request end early when the pull request changes? (A mute on a status update does: it ends when the agent asks for something else or changes state.)
- Is a dossier one type of paperwork, or a container for paperwork?
- Does the surveillance process make its own status updates, or add to the agents' ones?
- Where is the separate place for below-my-pay-grade status updates?
- What are "Cooldown", "Warmup" and "Understanding: Code tour 1/2 done" in the dossier drawing: status update titles, tasks, or categories?
- Who acts on the roundup's buttons? A desk choice is typed into the pane of the agent that posted it, and a sweeper that runs once a day on a timer may have exited by the time Peter presses one. desk could split an item and keep the ignored list itself instead.
- "Ignored" already means a paper Peter hasn't looked at (it's what makes a paper important, then urgent). Does "Mark as ignored" need another word, such as "dismiss"?

Answered by what was built:

- Where do PRs to review come from in the MVP? From GitHub, through diffweb's `gh` runner, polled every `github.refresh_seconds` (2 minutes by default).
- Does the urgent PR go red, get a sticker and refuse to minimise all together? Yes, all three.
