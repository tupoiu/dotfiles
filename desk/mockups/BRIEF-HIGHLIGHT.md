# Brief: highlighting text in a status update

Claude wrote this brief, for Codex, on 11 December 2026. Peter asked Claude to get Codex's visual advice.

## What Peter asked for

Stage 5 of [../ROADMAP.md](../ROADMAP.md): highlighting in the style of plannotator. In his words:

> when I highlight something, a little thing comes up that says "Explain in chat", "Below my pay grade" (like a segmented button)

So: Peter selects text in an open status update with the mouse (or by touch). A small control appears by the selection. It has two segments:

- **Explain in chat**: the selected text is sent to the agent that posted the status update, with a request to explain it in that agent's own chat (its Claude Code pane in the terminal). The paper doesn't become a conversation: nothing the agent answers is shown on the paper.
- **Below my pay grade**: Peter marks the selected text as something he shouldn't have had to read. He can add a short comment. The marks are recorded, and a retro every week or two reads them to decide whether a rule can stop such text coming in.

## What desk looks like now

The real page, not the older mockups in this folder:

- [../static/desk.css](../static/desk.css): the stylesheet. The colours are on `:root`. A paper is a `.tablet`; an open status update's text is `.status-lead` and its `details` blocks; buttons in a paper are in `.actions`; a desk choice is `.desk-choice`; the priority list is `.priority-control`.
- [../web/desk.ts](../web/desk.ts): how a paper is built, if you need the markup.
- [../docs/how-the-desk-behaves.md](../docs/how-the-desk-behaves.md): what's on a status update today (desk choices, revisions, mute, put away, the priority list).

The look is slim e-paper tablets on pale wood: ivory paper (`--paper`), a dark bezel, Fraunces for titles, DM Sans for text, IBM Plex Mono for small labels, a dark green (`--mine`) for controls.

## What to write

Two files in this folder, and nothing else changed:

1. `highlight-advice.md`: your visual advice. Start it with "Codex wrote this." Cover:
   - Where the control goes relative to the selection (above or below, centred or at the selection's end), and where it goes when the selection is at the paper's edge or spans several lines or paragraphs.
   - Its shape, size, colours and type, so that it reads as part of desk. Say whether the two segments should look the same or differ, given that one asks a question of the agent and the other dismisses text.
   - How the selected text looks while the control is open.
   - What stays on the paper after each choice: how text sent with "Explain in chat" is marked, and how text marked "Below my pay grade" is marked. They need to be told apart at a glance, and from a link and from `.is-changed-since-look`.
   - Where the comment for "Below my pay grade" is typed, and where it's shown afterwards.
   - How Peter knows "Explain in chat" was delivered to the agent, or that it failed.
   - How it works at 390px wide with touch, where the browser shows its own selection menu.
   - How a mark is removed.
   - Anything you'd advise against.
2. `highlight-codex.html`: one standalone page (no build step, no JavaScript needed; fonts from Google Fonts as desk loads them) that shows a status update's tablet at reading width in these four states, one under another, each with a one-line caption:
   1. Text selected, the control open.
   2. After "Explain in chat".
   3. After pressing "Below my pay grade", with the comment being typed.
   4. The paper later, with one mark of each kind on it.

   Use realistic text for the status update (an agent reporting on a pull request, with a lead, a checklist and one open `details` block). Copy what you need from `../static/desk.css` into the page so that it looks like the real desk.

When both are written, write `DONE-HIGHLIGHT.md` with three or four lines on what you made and what you're least sure of.

## Writing rules

- Plain statements; no metaphors. Use contractions where they're natural.
- Don't run or restart any server, and don't touch port 8787.
- No git commands that write.
