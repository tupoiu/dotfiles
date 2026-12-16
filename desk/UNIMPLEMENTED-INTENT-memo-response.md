# Intent: what desk does next, from Peter's response to the ideas memo

Claude wrote this file. Text in quote blocks is Peter's, word for word, from 9 December 2026. Everything outside a quote block is Claude's reading of it, and each "Open" line is a question Claude couldn't answer from his words.

The memo he's responding to is the status update `vivid-ibis/ideas-memo` on the desk; Codex's full list is [mockups/IDEAS.md](mockups/IDEAS.md). The plan this feeds is [ROADMAP.md](ROADMAP.md).

## The problem, and how we'll know it's solved

The prototype shows pull requests and agents' status updates. Peter read the memo of ideas from Claude and Codex and said which to take, which to drop and which to leave. This document records that, so the next pieces of work start from his decisions.

> I'll try desk for a week and see if it actually helps. I think ideally I want it to slim down the number of herdr tabs I have, and so if I do that successfully, that'd be good.

So the measure is his: after a week of use, does he have fewer herdr tabs open?

## What desk is for

> Desk is a tool for showing status, it doesn't need to manage pushing agents. Maybe we'll need to add a line "Putting a status update on my desk isn't the same as being done, if there's stuff you can do, let me give you a kick with a desk choice" <- a desk choice is a HTML that let's me feed back to agents.

- desk shows status. It doesn't start, pause or queue agents. Codex's "Pause new starts" switch is out.
- The quoted line belongs in the guidelines for agents (the "Guidelines for writing status updates" item in the roadmap). It's in them now: "What to write" in [docs/posting-a-status-update.md](docs/posting-a-status-update.md).
- "Desk choice" is now a term: a small menu on a status update that lets Peter send something back to the agent that posted it. He described it as HTML. It's built as a list of choices that the agent names and desk draws.

## To build

### 1. Desk choices: answering an agent from its paper

> Letting me answer the agent from the paper makes sense, as long as the paper doesn't become a conversation medium.

> Loop closing: Agents being allowed to make little menus in their HTML that send info back to them seems like a decent feature. We could tightly integrate with herdr for this or ACP or even claude code.

- An agent can put a small menu in its status update. Choosing an item sends that choice back to the agent.
- A paper is not a chat. A desk choice is a choice from what the agent offered, not a thread of messages.
- Constraint: agent HTML is cleaned before it's shown, and forms and scripts are removed. So a desk choice isn't HTML that the agent writes: the agent names its choices, and desk itself draws the buttons.
- The route that carries the choice back to the agent is herdr. Peter hadn't confirmed herdr when it was built: the last he said was that he was heavily considering it (his words are under "Answers to Claude's questions").
- The roadmap's "respond inline like plannotator" item (select text, write a reply) is free text going to the agent. Answered below: that's fine as long as the paper stays dense.
- Built on 9 December 2026, with herdr as the route, behind one delivery function (`delivery.py`) so that the route can change. The agent declares its choices in the status document's frontmatter and desk draws the menu. A choice is typed into the agent's pane only while herdr reports that the pane still holds the agent session that posted and that the agent is waiting for input (idle or done), and it's one choice for each revision. See "Desk choices" in [how-the-desk-behaves.md](docs/how-the-desk-behaves.md).

### 2. Papers are an append-only log, with their revisions on show

> Papers should be an append only log (but we shouldn't worry about old papers needing to stay working), and the bottom left and bottom left of the paper should have a revision e.g. "r2" for the 2nd revision which when you click it opens a dropdown to see the prev revisions (with titles shown in the dropdown), plus a little button right above that to let you go back one revision if you're on the latest revision. Old status updates should have a dithered background to show they aren't latest.

- Every post is kept and never rewritten. (The prototype stored every revision before this was built.)
- The paper shows its revision, such as "r2". Clicking it opens a dropdown of the earlier revisions, each with its title.
- Right above that, a small button goes back one revision when the latest is showing.
- A revision that isn't the latest has a dithered background.
- Old revisions don't have to keep working: a desk choice or a link on an old revision may be dead.
- The revision label goes in the bottom left of the paper (answered below).
- Built on 9 December 2026, for status updates and notes. The button that goes back one works from any revision that has one before it, not only the latest. See "Revisions" in [how-the-desk-behaves.md](docs/how-the-desk-behaves.md).

### 3. Papers stay still while Peter reads them

> papers should also stay still whilst I'm reading them with a update state button in the bottom right of the whole page GUI (independent of scroll) to update to latest.

- A new post doesn't change a paper under him. The page holds what it's showing until he asks.
- One button, fixed in the bottom right of the page whatever the scroll position, brings the desk up to the latest state.
- Before this was built, the page redrew a paper as soon as its agent posted. This replaced that.
- The zoom control already sat in the bottom right, so the two are arranged together.
- Built on 9 December 2026. The button updates the whole desk at once, and says how many papers that would change and how many of them need him. What he does to a paper himself is drawn at once, on that paper only. See "Papers stay still" in [how-the-desk-behaves.md](docs/how-the-desk-behaves.md).

### 4. A new status update looks for a matching dossier

> Having new agents status updates look during their first status update and see if there are matching dossiers makes sense.

- When an agent posts its first status update for a task, desk looks for a dossier it belongs in.
- This depends on dossiers (roadmap stage 2). The memo's suggestion for the match was the branch: an agent's branch and a pull request's branch are the same string.
- Open (Peter): what counts as a match, and does the paper join the dossier by itself or get offered to it?

### 5. A different place for pull requests by me

> We should have a different place for PRs by me, especially ones that don't need action. I'll think about this.

- Peter's own PRs, above all the ones that need nothing from him, shouldn't share the "Reviews" section with requests for his review.
- Open (Peter): where they go. He's thinking about it.

### 6. Be more lenient about what's stale

> Heartbeat seems unnecessary, I think we can just be more lenient with when something is stale.

- No heartbeat from a hook. The staleness threshold goes up from 2 minutes.
- It's one setting, `stale_after_seconds`, so this is a change of default.
- Answered below: the threshold stays at 2 minutes for now, so nothing changes yet.

### 7. Show what changed since he last looked

> Since you last looked seems nice, perhaps just a different outline for the status update? like different colour maybe?

- A status update that changed since Peter last looked gets a different outline, perhaps a different colour.
- Built on 9 December 2026, with Claude's proposal as the definition. A look is the page showing him a state: it loads, or he presses the update button. A paper that changed since the look before his last one is outlined until his next look. See "Since you last looked" in [how-the-desk-behaves.md](docs/how-the-desk-behaves.md).

### 8. One paper Peter writes himself

> One paper I write myself is a good idea, I think. Put it on the roadmap.

- Added to the roadmap. Codex's version was a slip at the top of the desk for "what I'm trying to finish today", with room for a sentence and a link.
- Built on 9 December 2026 as **notes**: papers Peter writes in markdown, in a "My notes" section across the top of the desk. He can have more than one. See "Notes" in [how-the-desk-behaves.md](docs/how-the-desk-behaves.md).

### 9. Slack: attach messages, or make items for the important ones

> Attaching slack messages seems fine, or we can just make items for important stuff (selected by an agent maybe?)

- Either a Slack message is attached to a paper desk already has, or an agent picks out the important ones and makes a paper for each.
- This narrows the roadmap's "surveillance" stage: not every thread Peter touches becomes paperwork.
- Open (Peter): which of the two, or both.

### 10. An action log, for undo and redo

> Drag to stack being error prone is right - let's add an action log (whatever it's called) for undo/redo.

- What Peter does on the desk (moving, stacking, putting away, muting) is recorded, so each action can be undone and redone.
- This comes before or with drag and drop (roadmap stage 2), because a misdrop is the case it protects against.
- Built on 9 December 2026, before drag and drop, for the actions that exist: mute, unmute, contract, expand, put away and take out. The server keeps the log, and the page has an undo and a redo button in its bottom right corner, Ctrl+Z, and a confirmation with "Undo" after each action. See "Undo and redo" in [how-the-desk-behaves.md](docs/how-the-desk-behaves.md).

### 11. The herdr tab's name beside the agent's name

> include herdr tab names as part of the by "bold-crane" bit of the updates. We may want to decouple this later but I'm not worried too much abt it now.

- Wherever a status update says which agent posted it, it also names the herdr tab the agent posted from.
- Built on 9 December 2026. See "Agent's name" in [how-the-desk-behaves.md](docs/how-the-desk-behaves.md).

## Not doing

- **A paper as a conversation.** "as long as the paper doesn't become a conversation medium."
- **A heartbeat.** "Heartbeat seems unnecessary".
- **A way to decline a review request on desk.**

  > The PR thing just means I should unassign myself from the PR, always showing it if I haven't done that is a feature.

  A review request stays on the desk, flagged, until he unassigns himself on GitHub.
- **Enforcing brunty in the CLI.**

  > I don't want to enforce brunty in the CLI.

  `desk post` won't reject a long lead. The guidelines carry it.
- **Keeping decisions past the agent session.**

  > Decisions past the session is scope creep.
- **Managing agents.** "Desk is a tool for showing status, it doesn't need to manage pushing agents."

## Maybe later

> Weekly recap reading the desk is scope creep for now. But put it as a maybe in the roadmap.

- Added to the roadmap's weekly recap stage as a maybe.

### Answers to Claude's questions

Peter's answers to the first four open questions, 9 December 2026, in his words.

- **Is the revision label in one bottom corner or both?**

  > bottom left of the paper

- **What's the new staleness threshold?**

  > Whatever let's keep it for now.

  It stays at 2 minutes.

- **Does "not a conversation medium" rule out a free-text inline reply, or limit it to one?**

  > Okay cool, I think it's not a conversation medium as long as the thing is dense enough. I think me being able to put stuff on my own desk will make a big difference here.

  A free-text inline reply is allowed, as long as what's on the paper stays dense. Peter expects putting things on his own desk (item 8) to matter a lot here.

- **Which route carries a desk choice back to the agent: herdr, ACP or Claude Code?**

  > Is ACP really easy? does claude code host ACP

  Peter hadn't decided when desk choices were built. What Claude found, from the Claude Code and ACP docs on 9 December 2026:

  - **ACP doesn't fit.** The Claude Code CLI has no documented ACP mode; ACP reaches it through Zed's adapter. An ACP client starts the agent as its own subprocess and owns the session, so it can't attach to a session already running in a herdr pane.
  - **herdr** can type into a pane (`herdr pane send-text`), for any agent. Each agent session has `$HERDR_PANE_ID`, so `desk post` can record the pane the way it records the tab. What's typed counts as Peter's own input.
  - **Claude Code's session inbox socket** is the documented way into a running Claude session. Each session has `$CLAUDE_CODE_MESSAGING_SOCKET` and `$CLAUDE_CODE_MESSAGING_TOKEN`. A message sent this way arrives as a message from another session, never as Peter's consent, and a session that bypasses permission prompts holds it for approval. The docs show the authentication line but not the format of the message after it, so that needs testing first. The token is a credential desk would have to keep.
  - Channels must be chosen when a session is launched, Remote Control is for claude.ai, and resuming an open session from another process can lose messages.

  Claude's proposal: use herdr for the trial week, behind one "deliver this to the agent" function in the backend, so the inbox socket can replace it later without touching the rest. That's what was built (`delivery.py`).

  Peter's reply, after hearing that Claude sessions see each other through built-in tools and an inbox socket, not ACP:

  > I'm heavily considering herdr as the communication layer for this

  That's the last he said on it. He was leaning towards herdr and hadn't confirmed it when desk choices were built with herdr, on 9 December 2026. Two things the design allows for: a choice is delivered only while herdr reports the agent as idle or done, and a desk choice on a paper whose pane has closed has nowhere to go, which the paper says.

## Open questions, in one place

| Question | Who answers |
| --- | --- |
| What makes a status update match a dossier, and does it join by itself? | Peter |
| Where do his own PRs go? | Peter (thinking about it) |
| Slack: attach to existing papers, agent-selected new papers, or both? | Peter |
