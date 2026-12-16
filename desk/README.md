# desk

Paperwork on a desk in the browser: the pull requests that wait for your review,
your own open pull requests, status updates that your Claude agents post, and
notes you write yourself.

It's a prototype. It's single-user and binds `127.0.0.1`. The plan and the
decisions behind it are in [ROADMAP.md](ROADMAP.md); the first sketch is
transcribed in [design-sketch.md](design-sketch.md).

## Run it

```console
$ uv sync      # installs the server into the project venv
$ poe desk     # builds the page script, then serves http://127.0.0.1:8787
```

You need `bun` (to bundle the page script), and diffweb running with its HUD
on (for the pull requests). `poe desk-dev` is the same with hot reload: the
server restarts when the Python code changes, and the page script is rebuilt
on save. Reload the browser tab to pick up a rebuilt page.

Pull requests come from diffweb's HUD, so desk and the HUD show the same ones
and share one cache: every `pull_requests.refresh_seconds`, desk asks diffweb's
`GET /api/hud`, `/api/hud/details` and `/api/hud/checks` (see "From Claude:
the HUD's JSON, for other programs" in diffweb's README), and diffweb asks
GitHub only if what it has is more than two minutes old. Which repos, and how
many PRs, are the HUD's settings (`hud.repos` and `hud.limit` in
`~/.config/diffweb.yaml`). desk shows the HUD's "Waiting for my review" and
"My open PRs". With each PR comes what the HUD knows of it: its last activity
and whether it needs your reply, its reviews and who it's still waiting on, CI
and whether it's ready to merge (diffweb checks CI only on your own open PRs
that aren't drafts), and the worktree on its branch. When diffweb can't be
reached, or can't get the list of PRs from GitHub, desk keeps the PRs it had
and says why at the top of the page. When only the reviews or CI couldn't be
refreshed, desk takes what diffweb had of them, with no notice, so new PRs
still arrive. Asking diffweb for these doesn't count as looking at a PR in
diffweb.

## Post a status update (for agents)

Write one markdown file and post it:

```console
$ /path/to/dotfiles/desk/bin/desk post status.md
Posted calm-heron/slow-nightly (revision 3): http://127.0.0.1:8787/#status:calm-heron/slow-nightly
```

The file path is relative to the directory you run it from.

Posting again with the same `agent` and `task` replaces the paper. A `working`
update is marked stale when it's more than 2 minutes old, so post whenever
something changes. Only `working` goes stale: a `waiting`, `needs_input`,
`done` or `failed` update shows how long it's been in that state instead. A bad file is rejected with a message that says
what to fix, and nothing on the desk changes.

Run in a herdr pane, `desk post` also sends where the post comes from. There's
nothing for you to do, and a post never fails over any of it:

- The name of the pane's tab, which the paper shows beside your agent name
  ("- calm-heron · tooling"), so Peter can find you.
- The pane's id (`$HERDR_PANE_ID`), which is where desk delivers a choice
  Peter presses, and his "Explain in chat" requests about text he marks.
- The id of your agent session. desk delivers either only while herdr says
  that session is still the one in the pane.

The session's id is `$CLAUDE_CODE_SESSION_ID` when Claude Code has set it, and
otherwise herdr's id for the agent session in the pane. The tab's name comes
from herdr. `desk post` runs up to three herdr commands, and each gets 2
seconds to answer. Outside herdr, or if herdr fails or is too slow, the update
is posted without what herdr didn't say. An update with no pane or no session
shows its choices, and they can't be pressed; nor can "Explain in chat".

herdr keeps one session for each pane: the last that reported from it. If you
run another `claude` under your own session (`claude -p`, say), herdr names
that one until your session reports again, and until then desk refuses your
choices with "another session is in the pane".

### What to write

- **Headline**: the main point, as a statement: "Auth test fixed; #431 is ready to merge", not "Update on the auth test".
- **Lead**: at most two short sentences. What Peter needs to do, or that he needs to do nothing, and the one thing he most needs to know.
  - Not this (24 words): "You don't need to do anything. When it's approved with nothing asking for changes, I'll add it to the merge queue, as you asked."
  - This (8 words): "Nothing needed. I'll queue it once it's approved."
  - "Reviewed" in a title means reviewed by a person, otherwise, write "Claude-reviewed".
- **Detail** goes in `##` sections. Say what's dealt with and what isn't: the checklist is for that, with one item for each thing. In a section, lead each item with its state: "Fixed: ...", "Not done: ...", "Needs you: ...".
- **`state`**:
  - `working`: you're on it now.
  - `needs_input`: you can't go on until Peter does what `needs.what` says.
  - `waiting`: you're waiting on someone who isn't Peter (a reviewer, CI). Name them in `waiting_on`.
  - `done`: finished, with nothing left for you or for Peter.
  - `failed`: you've stopped and can't finish. The lead says why.
- **`priority: low`**: for something Peter can look at whenever he has time: an idea to consider, a nice-to-have. It goes in "Low priority" at the bottom of his desk, as one line, and it's never flagged. Don't use it for something that blocks you. Keep `state` true as well: `priority: low` is what keeps the paper from being flagged, so there's no need to post `done` for that.
- Peter: "Putting a status update on my desk isn't the same as being done, if there's stuff you can do, let me give you a kick with a desk choice". If there's a next step you could take, offer it in `choices` (see the format below), then end your turn: a choice is only delivered while you're waiting for input. When he presses one, a line like this is typed into your session, followed by that choice's `send` text if it has one: `[desk] Peter chose "Merge now" on your status update fix-flaky-auth-test.` Act on it. He can choose once for each post, so post again to offer more.
- **Post again when something changes.** A `working` update is marked stale after 2 minutes.

### The format

[examples/status-update.md](examples/status-update.md) is the agreed example
(to post it you'd also need its `timings.html` and `legend.png`):

- **Frontmatter**
  - `agent`: your session name. `task`: a short slug. Each is up to 64 characters of lower case letters, digits, `.`, `_`, `-`, starting with a letter or digit.
  - `state`: `working`, `needs_input`, `waiting`, `done` or `failed`.
  - `needs`: required with `needs_input`. `kind` is `question`, `approval` or `auth`; `what` is what Peter should do:

    ```yaml
    state: needs_input
    needs:
      kind: question
      what: "Merge now, or wait for Jon?"
    ```

  - `priority`: optional, with any `state`. `low`, or `normal`, which is the same as leaving it out. Any other value is rejected.
  - `waiting_on: "..."`: optional with `waiting`. Who or what you're waiting on, when it isn't Peter.
  - `links`: a list of `- Label: https://...`. Local links (127.0.0.1) are fine.
  - `choices`: optional, with any `state`. A desk choice: up to 6 choices, which desk draws as a row of buttons under your lead. Each is a label of up to 60 characters, which is what its button says. Pressing one types a line that names the label into your session; `send` adds up to 500 characters after it, and the paper shows Peter that text under the buttons. Each label and each `send` is one line, and no two choices have the same label. Put `Yes`, `No` and numbers in double quotes.

    ```yaml
    choices:
      - Merge now
      - Wait for Jon
      - label: Something else
        send: "Stop and wait; Peter will come to your pane."
    ```

    A choice can only be delivered to an update that was posted from a herdr pane, by an agent session that herdr knows of, and only while that session is still in the pane.
  - `checkboxes`: optional, and only with `choices`. Up to 30 checkboxes, which desk draws one to a line above the buttons, for Peter to tick before he presses a choice. Each is a label of up to 120 characters on one line, and no two have the same label; `checked: true` makes one start ticked. Put a label that has a `#` in double quotes: YAML reads ` #455` as the start of a comment and drops the rest of the line, and desk refuses a document that would lose text that way.

    ```yaml
    checkboxes:
      - "Codeowners change (PR #10301, ionics)"
      - label: "Deploy kasli reset service (PR #455, it-automation)"
        checked: true
    choices:
      - label: Try and merge these
        send: "Merge the ticked ones if their comments ask for nothing."
      - None of these
    ```

    With checkboxes, a choice arrives as one message of several lines: every checkbox in your order, `[x]` ticked and `[ ]` not, then the choice and its `send` text. He can press a choice with nothing ticked.

    ```
    [desk] Peter responded to your status update merge-prs.
    [ ] Codeowners change (PR #10301, ionics)
    [x] Deploy kasli reset service (PR #455, it-automation)

    Peter chose "Try and merge these". Merge the ticked ones if their comments ask for nothing.
    ```
  - `html: {key: file.html}` and `attach: {key: picture.png}`: files in the markdown file's folder, or below it. A key is letters, digits, `_` and `-`. A picture is a png, jpeg, gif, webp or svg of up to 5 MB; an HTML fragment is up to 500 kB.
  - Any other key is rejected.
  - Put a value in double quotes if it contains `?`, `:`, `,` or `#`, which YAML would otherwise read as syntax.
- **Body**
  - The first line is the `#` heading, the headline: the main point in one line of up to 160 characters. Inline markdown such as `` `code` `` works in it.
  - The whole document is up to 200 kB.
  - A URL written out with its scheme, such as `https://github.com/org/repo/pull/1`, becomes a link. `[text](url)` works too.
  - The text between the heading and the first `##` is shown whenever the paper is open. Say what, if anything, Peter needs to do.
  - A checklist there (`- [x]`, `- [ ]`) becomes the TODO list, shown as a collapsed progress block.
  - Each `##` section becomes a collapsed block, so detail goes there.
  - `{{key}}` in a paragraph of its own (blank lines around it) is replaced by that HTML fragment or picture. There, an unknown key is an error. Anywhere else it's left as written.

All HTML is cleaned before it's shown: scripts, styles, classes and the
sources of remote images are removed. Pictures must be attached, not linked.

## Say which pull requests you're autonomerging (for agents)

When Peter has asked you to get pull requests merged without him (the
autonomerge skill), tell desk which ones, so that their rows in the reviews
module say "autonomerging since 5h":

```bash
/path/to/dotfiles/desk/bin/desk autonomerge start OxIonics/ionics#10250 OxIonics/it-automation#529
/path/to/dotfiles/desk/bin/desk autonomerge stop OxIonics/ionics#10250
/path/to/dotfiles/desk/bin/desk autonomerge list
```

- Each pull request is written `owner/repo#123`; capitals don't matter.
  `start` and `stop` take up to 50, and each prints the whole list
  afterwards. The list says of one that it's "not one of Peter's open pull
  requests" when it has no row to say it on: stop that one, or write it
  correctly. Only Peter's own pull requests can be autonomerged.
- `start` records the time the first time it's said of a pull request, and
  saying it again changes nothing, so you can say it on every check.
- `stop` when you've stopped: it merged or was closed, or it needs Peter and
  you've put that on his desk. desk doesn't stop by itself when a pull request
  merges; the row goes with the pull request, and the entry stays in the list
  until you stop it.
- After 3 days the row says "chase: autonomerging since 3d" in red and moves
  to "Your move": it's taking too long, and Peter should ask you about it.

## How the desk behaves

- **Papers stay still**: the page shows the desk as it was when you last
  looked: when the page loaded, or when you last pressed the update button.
  It still asks the server every 5 seconds, but what comes back is held, so
  no paper changes, arrives, leaves or moves while you read. The button in
  the bottom right corner says how much is held ("Show 3 updates") and how
  many of those papers need you ("1 needs you": a paper that's now in "Needs
  me", or newly flagged). Pressing it draws the desk as it is now. With
  nothing held it reads "Up to date" and can't be pressed. Papers that only
  changed their order within a section aren't counted, and move at the next
  update. Six things keep up without the button: the text that tells the time
  ("updated 40s ago", "back in 52 min", the ages on a pull request's paper
  and on its row in the reviews module) and the revision label ("r5"), both on a paper with no held change, the browser tab's title, the count in the
  heading, the notices, and what the undo and redo buttons would do. What you do
  to a paper yourself (mute, put away, take out, contract, expand, save a
  note, choose a revision, press a choice, mark text, undo, redo) is drawn at once, on that paper only:
  it's drawn as it is now, and whatever else is held stays held.
- **Since you last looked**: a status update that's new, or says something new,
  since the look before your last one has a brass outline in place of the dark
  one. So does the paper of an urgent review request that desk fetched since
  then for the first time, or again after it had left the desk; a new row of
  the reviews module has an amber left edge instead. So after you press the update button,
  what came with that press is outlined, and it stays outlined until your next
  look. A paper you act on while its change is held is drawn as it is now,
  with the outline. Posting the same content again isn't a change, and your
  own notes are never outlined. A desk you've never looked at has nothing
  outlined.
  - There's one time of the last look, kept by the server, and every look
    replaces it. A reload is a look, and so is opening the desk in a second
    window. So what one window outlines isn't outlined when another window
    updates later: by then it's from before the last look.
- **Sections**: "My notes", across the top, holds your notes. "Needs me" holds
  status updates that need input or failed, and the review requests you've
  ignored long enough to be URGENT. "Agents at work" holds the other status
  updates. "Reviews" isn't a section of papers: it's the reviews module, which
  lists every pull request (see "The reviews module"). "Low priority", across the bottom, holds every status
  update that's low priority, whatever its state: none of those is in "Needs
  me" or "Agents at work". A status update that you made urgent is in "Needs
  me", whatever its state.
  - Between the notes and "Low priority" there are two columns, "Needs me"
    and "Agents at work", which is a little wider. "Reviews" is across the
    desk under both. Up to 900px wide it's one column: the notes, "Needs me",
    "Agents at work", "Reviews", "Low priority".
- **Choosing a priority**: an open status update has a list beside its corner
  button that reads its priority: "Urgent", "Normal" or "Low". Choosing
  another changes the paper straight away.
  - "Urgent" flags it URGENT and puts it first in "Needs me", like a paper
    that was ignored for 2 days: it's red, and it can't be contracted. Only
    you can make a status update urgent this way; an agent can't.
  - "Low" makes it a low-priority paper: one line in "Low priority". To choose
    again, expand it: one line has no list.
  - "Normal" puts it back where its state puts it. If it has been asking for
    a while, that time counts: it may be flagged at once.
  - Your priority stands whatever the agent posts afterwards, until you choose
    again. Choosing the priority that the agent posted takes yours off, so the
    paper follows the agent again.
  - Each choice is an action, so it can be undone.
  - Pull requests, notes and earlier revisions have no list.
- **Low priority**: a status update is low priority when its agent posted it
  with `priority: low`, or when you chose "Low" for it. It's one line until you expand
  it, and it stays as you left it. Contracted, it has a small label with a dashed border,
  "Low priority", on its top edge; open, its priority list says it. It's never flagged,
  and it isn't counted in the browser tab's title or in the update button's
  "needs you". The count in the heading is of every paper on the desk, so it
  has them. In the section, the update that last said something new comes
  first.
  Its desk choices, "Put away" and its revisions work as on any status
  update; it has no mute controls. Its priority is part of what the agent
  said, so a post that changes it is a change like any other: the paper is
  outlined, and it comes back if it was put away. A paper that goes from low
  priority to normal moves to the section its state gives it, open.
- **The reviews module**: "Reviews" is a dark screen in the look of diffweb's
  HUD, with every pull request as a row: the ones that wait for your review,
  and your own open ones. Nothing in it can be muted, contracted or put away.
  - Across the top are four counts: "to review", "need your reply", "ready to
    merge" and "CI failing". A count of 0 is grey.
  - The rows are in three groups, and a group with no rows isn't drawn:
    - "Your move": the review requests, longest waiting first; then your pull
      requests that an agent has been autonomerging for 3 days; then the
      ones that are ready to merge; then the ones that need your reply,
      drafts too. One that an agent is autonomerging isn't your move before
      those 3 days, whatever it waits for: it's in "Waiting on others" or
      "Drafts", and isn't in the counts of what's yours. After them it's
      counted again, if it's ready to merge or needs your reply. Only your
      own pull requests can be autonomerged: a review request's row doesn't
      change.
    - "Waiting on others": your other open pull requests.
    - "Drafts": your other drafts.
    - Your own are ordered by when they last changed, newest first.
  - The button in its top right corner, the one diffweb's HUD has, asks
    GitHub again now. The rows it answers with are drawn straight away, not
    held for the update button: you asked for them. Papers are still held.
  - A row reads, left to right:
    - The number, as the chip a pull request's paper has: green for an open
      pull request and grey for a draft. It links to GitHub. Beside it is
      diffweb's icon, which links to diffweb's page for the pull request.
    - The title in full, which links to diffweb's page for the pull request.
      Under it: the repo; "by @jon",
      the author, on a review request; "approved", "changes requested" or
      "✓ ready to merge"; and the worktree on this machine that's on its
      branch, which links to that worktree's diff on diffweb.
    - CI, as the HUD marks it: ✓ passed, ✗ failed, ● running. diffweb checks
      CI only on your own open pull requests that aren't drafts, so the others
      have no mark.
    - What it waits for: "review" (blue when it's yours to do, amber once
      it's IMPORTANT, red once it's URGENT, and grey when it's someone
      else's), "merge" or "↩ reply". A quiet draft has none. On one that
      an agent says it's getting merged without you, it's "autonomerging
      since 5h" in grey, counted from when the agent first said so, and
      after 3 days "chase: autonomerging since 3d" in red.
    - The last activity, by anyone: "amy approved · 2h", "you committed · 5m".
      On a review request, its author is "author" there.
    - The reviewers, in a column of their own with one reviewer to a line.
      Under "reviewed" is
      everyone who reviewed it, marked ✓ approved, ✗ changes requested,
      ○ commented, or struck through when the review was dismissed. Under
      "waiting on" is everyone still asked, people and teams. You are "you".
    - How long it has waited: "ignored 3d" on a review request that's
      flagged, counted from when your review was last asked for; "ready 3h"
      on one that isn't, counted from when it became ready for review; and on
      a quiet draft, how long since it last changed.
  - "ready to merge" and "needs your reply" are diffweb's rules. It needs your
    reply when someone other than you spoke last and it wasn't an approval;
    bots don't count.
  - A change to a row (other than its ages) is held until you press the
    update button, like a change to a paper, and counts in "Show 3 updates". A row that's new
    since the look before your last one has an amber left edge.
  - "checked 40s ago" is how long since desk last got the pull requests from
    diffweb.
- **Pull requests in "Needs me"**: a review request that's URGENT is also a
  paper in "Needs me", so that one you're ignoring can't sit unseen in the
  module. It's red, it can't be contracted or put away, and it can be muted:
  that takes the paper off the desk until the mute ends, and leaves its row.
  Other pull requests have no paper.
  - The paper starts with two lines that say what its row on diffweb's HUD
    says, in the HUD's order. The first is the repo, the number, diffweb's
    icon, then the title in full. The number links to GitHub, and the icon to
    diffweb's page for the pull request.
  - The second is "worktree" when a worktree on this machine is on the pull
    request's branch (it links to its diff on diffweb), the author, "ready
    for 3h" (how long since it became ready for review) and the last
    activity. It wraps between entries where it doesn't fit.
  - Ages are short: "40s", "5m", "3h", "2d". A new last activity is a change
    to the paper, held like any other until you press the update button.
  - "ready for" counts from when the pull request became ready. The flag and
    "Ignored 3 days" count from when your review was last asked for, so the
    two can differ.
  - A worktree made since the last refresh shows up at the next one.
- **Notes**: "Write a note" in "My notes" opens a new note to type in. It's
  markdown: the first line is the title (leading `#`s are taken off) and the
  rest is the body. A URL written out (`https://...`) becomes a link.
  "Save", or Ctrl+Enter (Cmd+Enter), puts it on the desk;
  "Cancel", or Escape, discards it, after asking if you've typed anything.
  "Edit" on an open note brings back the text to change, with the same keys.
  A note that's being edited stays as it is while the page refreshes and when
  you press the update button. Every
  save that changes the text is kept as a revision, and nothing is overwritten
  (see "Revisions" below). A note is up to 20 kB, can't be empty, can be contracted, muted and put
  away, and is never flagged. There's no delete. The newest
  note comes first, and editing a note doesn't move it.
- **Revisions**: every post of a status update, and every save of a note that
  changes its text, is kept as a revision, numbered from 1. An open status update or note says
  which one it's showing in its bottom left corner: "r5". That label opens a
  list of the paper's revisions, newest first, each with its title and how
  long ago it was posted or written; choosing one shows it in place of the
  latest. In the list, the arrow keys move, Enter chooses and Escape closes.
  The small button above the label goes back one revision. An earlier
  revision has a dithered background, its label reads "r2 of 5", and "Latest"
  beside the label goes back to the latest. It says when it was posted or
  written, and it's never stale or flagged. It has no "Mute", "Put away" or
  "Edit": those act on the paper as it is now. Its links and pictures are as
  they were. The paper stays on the revision you chose while the page
  refreshes and when you press the update button, and the count ("of 5")
  keeps up with new posts. Which revision a
  paper shows belongs to the browser tab: the server isn't told, and a reload
  shows the latest. A pull request has no revisions.
- **Desk choices**: a status update can offer you a few choices: a row of
  buttons directly under its lead, inside a green rule, with a caption that
  names the agent ("Send able-crane one of these"). Pressing one types a line
  into the agent's herdr pane and enters it, as if you'd typed it there:
  `[desk] Peter chose "Merge now" on your status update fix-flaky-auth-test.`,
  then the text the agent asked to have sent with that choice, if any. That
  text is the agent's words and arrives as yours, so the paper lists it under
  the buttons: '"Something else" also sends: Stop and wait; Peter will come to
  your pane.' A button's tooltip is the whole line.
  - An update can also have checkboxes, worded by the agent, one to a line
    above the buttons: the caption is then "Tick what you mean, then send
    able-crane one of these". Tick the ones you mean and press a choice. The
    agent gets one message of several lines: each checkbox with `[x]` or
    `[ ]`, then the choice you pressed. You can press with nothing ticked.
    What you've ticked and not sent stays ticked while the page is open, and
    starts as the agent set it after a reload. Once the choice is typed the
    checkboxes show what was ticked and can't be changed; an earlier revision
    shows the same. A button's tooltip is then the choice's own line, the
    last of the message.
  - desk types only while herdr says two things of the pane: that the agent
    session in it is the one that posted the update, and that the agent is
    waiting for input. If another session is in the pane (the one that posted
    has ended and you've started another agent there), if the agent is busy
    or is showing a prompt, if herdr can't see it, or if its pane is closed,
    nothing is typed and the paper says why: "Not delivered: able-crane is
    busy. Try again when it's waiting." or "Not delivered: another session is
    in able-crane's pane now." The buttons stay, so you can try again.
  - **desk can't see the agent's input box.** herdr says that the agent is
    waiting for input, not whether you've left something half typed there. If
    you have, the choice's line is typed after your draft and the two are
    entered as one message. Look at the pane before you press a choice if you
    might have left a draft in it.
  - After a choice is delivered the paper says so, 'You chose "Merge now" ·
    delivered 12s ago', and its buttons can't be pressed: it's one choice for
    each revision, because a paper isn't a conversation. The agent's next post
    offers its choices afresh, even if it says the same.
  - Delivered means the line was typed and entered, and herdr saw the agent
    start on it. If the line was typed and desk can't confirm the rest (the
    agent hasn't started about 10 seconds after the line was typed, Enter
    couldn't be pressed, or herdr stopped answering), the paper says what
    happened and to look at the pane: "Typed into able-crane's pane, but desk
    couldn't confirm able-crane started on it. Look at its pane." The buttons
    can't be pressed then either, until the agent's next post: the line is in
    the pane, or may be, and another press would type it there again.
  - A choice can't be undone, so it isn't an action (see "Undo and redo"). An
    earlier revision doesn't offer its choices, but says which one you chose
    on it. The choices of an update that was posted outside herdr are greyed
    out, with the reason. So are those of an update that came without its
    agent session (one posted before desk kept it, or when herdr didn't
    answer `desk post`): desk can't tell whether that session is still the one
    in the pane. If the agent posted again while the page held the
    paper still, the choice you pressed isn't delivered: the paper is drawn
    as it is now, and says so.
- **Marking text**: select text in an open status update's lead or one of its
  `##` blocks, and a control opens 9px above it with two buttons. Nothing on
  the paper moves.
  - **Explain in chat** marks the text pale green, with a chat icon, and types
    a line into the agent's pane the way a desk choice is typed, with the same
    checks: `[desk] Peter asked you to explain part of your status update
    flame-legend (r3): "the same duration buckets". Explain it in chat. Don't
    post a status update for it.` The control says "Sending to vivid-ibis…",
    then "Sent to vivid-ibis's chat" for 4 seconds, or why it wasn't delivered,
    with "Try again" while nothing was typed. It's greyed out, with the reason
    in its tooltip, on an update posted outside herdr or without its session.
  - **Below my pay grade** marks the text grey, in quieter ink, with a dotted
    line under it, and asks why in one line: Enter saves it, Escape leaves the
    mark with no comment. Nothing is sent to the agent: it's kept for the retro.
  - Pressing a mark (or Enter on it, from the keyboard) says what it is and
    when it was made, "Below my pay grade · r3 · today 14:02", with its
    comment and, on a chat mark, what became of sending it. From there you can
    add or edit the comment and remove the mark. Removing a chat mark whose
    line was typed doesn't take that back, so it's "Remove mark from paper".
  - A mark is shown on the revision it was made on, and on every revision of
    the update that says exactly the same, so a repost of the same content
    keeps it. A revision that says something else shows none of it. Marks on
    an earlier revision show when you go back to it, and you can mark that
    revision too: the line names it, and it goes to the pane of the latest
    revision. If the agent posted again while the page held the paper still,
    the paper stays at the revision you marked, as if you'd gone back to it.
  - The marked text arrives in the agent's pane as yours, in quotes. It's the
    agent's own text, which can include what it copied from elsewhere (a PR's
    description): read what you mark for an explanation.
  - Text that's partly marked already can't be marked again until that mark
    is removed. Text in a picture can't be marked. Marking, commenting and
    removing aren't actions (see "Undo and redo"), and each is kept in the
    history (a chat mark when it's sent).
- **Urgency**: a review request is IMPORTANT 1 workday after your review was
  asked for (or the PR became ready, if that's later) and URGENT after 2. A
  status update that needs input follows the same rule, counted from when it
  first asked; a different question starts again. Only time on Monday to
  Friday counts, in this machine's timezone, so a request made on Friday
  afternoon isn't URGENT on Monday morning. Public holidays count as workdays.
  The "Ignored 3 days" note under a flag counts every day. An urgent paper
  can't be minimised. A review request that's IMPORTANT is amber in the
  reviews module; one that's URGENT is red there, and is a paper in "Needs me"
  as well.
  A low-priority status update is never flagged, however long it has asked.
  If its agent posts it again without `priority: low`, the count starts at
  that post: the time it asked as low priority isn't time you ignored it.
- **Mute**: review requests that are papers in "Needs me", status updates that need input and notes have two mute
  controls, each one button in two parts: "Mute | 1h" and "Mute | 1d". (A
  low-priority status update has none: put it away instead.) "Mute"
  mutes for the duration beside it. The duration opens a list (1h, 2h, 6h,
  12h; or 1d, 2d, 3d, 5d, 7d, 14d), and choosing from it mutes for that long.
  Either way the paper is muted straight away. Muted papers are listed under
  the heading, with "Unmute". A mute on a status update ends early if the
  agent asks for something else or changes state.
- **Put away**: takes a status update off the desk
  until the agent posts something different. Posting the
  same content again doesn't bring it back. Put-away papers are listed under
  the heading too, with "Take out". A note that's put away stays away until
  you take it out.
- **Corner button**: expands or contracts a paper to one line. A contracted
  status update opens again when its agent asks for something else or changes
  state. A low-priority one doesn't: it stays contracted, or open if you
  opened it.
- **Undo and redo**: muting, unmuting, contracting, expanding, putting away,
  taking out and choosing a priority are **actions**, and desk keeps the last 200 of them in its
  action log. The two arrows in the bottom right corner, left of the update
  button, undo your last action and redo the one you undid last. Each says
  what it would do ("Undo: put away 'Flame map legend'"), cut short where the
  window is narrow and whole in its tooltip; an arrow with nothing to do is
  greyed out. Ctrl+Z undoes, and Ctrl+Shift+Z or Ctrl+Y redoes (Cmd+Z and
  Cmd+Shift+Z on a Mac), except in a note's text, where those keys undo and
  redo your typing. After an action, a line above the corner confirms it for
  8 seconds, with an "Undo" of its own: "Put away 'Flame map legend' · Undo".
  - Undo puts back only what the action changed: a paper you contracted and
    then muted comes back contracted. A new action discards what could have
    been redone.
  - The server keeps the log, so it's the same in every window and it's still
    there after a reload or a restart.
  - Only those are actions. Saving a note, choosing a revision, pressing
    a choice, marking text, zooming and looking aren't, and neither is what an agent's post does to a paper
    (ending a mute, opening a contracted paper). Asking for what a paper
    already is isn't one either.
  - When an agent asks for something else or changes state, what you did to
    its paper before then is taken out of the log. So undo and redo can't put
    a mute or a contraction that was for the old request onto the new one.
    The same happens when a post changes the paper's priority. It doesn't
    happen to a paper that stays low priority, which stays as you left it.
    The priority you chose stays on the paper, but the choice can't be undone
    any more.
  - An action names its paper by the title it had then, and while it's in the
    log it can be undone. That may change nothing you can see: a mute that has already run
    out, a put-away paper that has since changed and come back, a pull request
    that has left the desk. Redoing a mute puts back the time it would have
    ended, not a whole duration from now.
- **History**: desk keeps everything you do on it, for good, so that you can
  see what you use it for. `poe desk-history` (or `desk history`) prints it: how
  many times you did each thing and to which kind of paper, the same by day,
  the papers with the most done to them, and the latest 30 as sentences
  (`--latest N` for more).
  - What's kept: each look (the page loading, or the update button), each
    action, each undo and redo, each press of a desk choice with what was ticked and
    whether it was delivered, each save of a note, and the text you mark: each "Explain
    in chat" sent (and each "Try again") with whether it was delivered, each
    "Below my pay grade", each comment on a mark and each mark removed, with
    the text it marks and the revision it's on. Each has its time and its
    paper's title as it was then.
  - It's apart from the action log, which is for undo and keeps only what can
    still be undone: its latest 200 actions, less those on a paper whose agent
    has since asked for something else, less those you undid before doing
    something new. Nothing leaves the history.
  - What changes nothing isn't kept: asking for what a paper already is,
    saving a note with the text it has, an undo with nothing to undo.
  - Not kept, because the server isn't told of them: choosing a revision,
    zooming, opening a link or a block. Reading the desk (`GET /api/desk`)
    isn't a look, so the page's polling isn't kept either.
  - It was first kept on 11 December 2026. It starts with what desk's other
    tables still said you'd done before then: the actions in the action log,
    the last choice pressed on each revision and each save of a note. Looks,
    undos and redos from before aren't in it.
- **Agent's name**: an open status update has its agent's name printed
  sideways down its right edge, and the name stays in the window while you
  scroll through the paper. It's hidden on a contracted paper and in a window
  up to 380px wide, where it doesn't fit. There and in the footer, the name
  of the herdr tab the update was posted from follows the agent's name
  ("vivid-ibis · desk 1"), when `desk post` could find it. The tab name is
  as it was at the last post.
- **Zoom**: the control in the bottom right corner, beside the update button
  (below it in a narrow window, beside undo and redo), makes everything on the
  desk smaller or larger, in steps of 5% from 70% to 130%. Its middle button
  shows the size and goes back to 95%, the default. The browser remembers the
  choice.

## Configuration

`~/.config/desk.yaml` (or `$DESK_CONFIG`). Every key is optional:

```yaml
server: {host: 127.0.0.1, port: 8787}
urgency:
  pr_review: {important_after_hours: 24, urgent_after_hours: 48}
  status_needs_input: {important_after_hours: 24, urgent_after_hours: 48}
stale_after_seconds: 120
pull_requests: {refresh_seconds: 120, timeout_seconds: 60}
db_path: ~/.local/state/desk/desk.db
choice_delivery: {deliverable_agent_statuses: [idle, done], herdr_timeout_seconds: 2}
# diffweb_url: http://127.0.0.1:8765   # where the pull requests and "Open in diffweb" links come from; default is the address in diffweb's own config
```

A key that desk doesn't know is an error at startup. `pull_requests.timeout_seconds`
is how long each of diffweb's three answers gets. It's longer than diffweb
gives GitHub, because one answer can wait on more than one GitHub request.

`choice_delivery.deliverable_agent_statuses` is one of the two safety rules for
desk choices and "Explain in chat" (the other, which has no setting, is that the pane still holds
the agent session that posted). A choice, or a request to explain, is typed into an agent's pane only
while herdr reports one of these statuses for the pane, and what's typed
arrives as if you typed it. herdr's
statuses: `idle` and `done` both mean the agent is ready for input (`done`:
it finished and you haven't looked at its pane since); `working`: it's in a
turn; `blocked`: it's showing an approval or a question; `unknown`: herdr
can't tell, or the pane has no agent in it, such as a shell the agent has
exited to. The default is the two that mean ready. Don't add `blocked` or
`unknown` on a desk you use: a line typed into a prompt answers it, and a
line typed into a shell is run as a command. `herdr_timeout_seconds` is how
long each herdr command gets to answer. desk runs the herdr program named by
`$HERDR_BIN_PATH`, which herdr sets in its panes, else `herdr` on the `PATH`.

`desk post` posts to `--url`, else `$DESK_URL`, else the configured address,
and `desk history` and `desk autonomerge` use the same one.

## How it's built

The backend holds the logic; the page draws what it's given.

| Layer | Files | Job |
| --- | --- | --- |
| API | `app.py`, `cli.py`, `__main__.py`, `config.py` | HTTP routes, `desk post`, `desk history` and `desk autonomerge`, loading config and wiring |
| Business logic | `service.py`, `papers.py`, `history.py`, `marking.py`, `statusdoc.py`, `notedoc.py` | What a post or a saved note does, where each paper sits and how it reads, how the history is counted, where marked text is and drawing it into the HTML, parsing status documents and notes |
| Storage and sources | `store.py`, `prsource.py`, `delivery.py` | One SQLite file; pull requests from diffweb's HUD API; a choice, or a request to explain marked text, typed into its agent's pane through herdr |
| Shared | `domain.py`, `markdownhtml.py`, `cleanhtml.py` | The things on the desk, as every layer talks about them; the markdown renderer and the HTML cleaner |
| Page | `web/desk.ts`, `static/desk.css`, `templates/desk.html` | Draws the desk at each look (`POST /api/look`), holds what `GET /api/desk` answers every 5 seconds until the update button is pressed, and sends actions |

desk asks diffweb's HTTP API for the pull requests, and imports diffweb's
config to find its address. diffweb doesn't import desk, or know of it.

The pull requests are stored as they were last fetched (`pr_snapshot`), each
with what the HUD said of it: when it became ready, its last activity, whether
it needs a reply, the worktree on its branch, its reviews and CI. So a desk
that's started again draws them before its first fetch.

The database's schema is the list of migration scripts in `store.py`
(`_MIGRATIONS`), and SQLite's `PRAGMA user_version` says how many of them a
database has had. Starting desk runs the ones it hasn't had, each in one
transaction. To change the schema, add a script to the end of the list and
never edit one that's already there: a database that has had it won't run it
again.

The API:

- `GET /`: the page. `GET /healthz`: answers `ok` while the server is up.
- A request that changes something (every `POST` and `PUT` below) is refused with a 403 if a page on another site sent it: its `Origin` isn't the address desk was asked at, or its `Sec-Fetch-Site` is `cross-site` or `same-site`. A request with neither header, such as `desk post` or curl, isn't from a page and is taken.
- `GET /api/desk`: the whole desk, ready to draw. Each paper's `changed_since_look` says whether it's new or changed since the last look. Reading the desk isn't a look.
- `POST /api/look`: Peter looks at the desk. It takes no body and answers with the whole desk, as `GET /api/desk` would have at that moment, so `changed_since_look` marks what changed since the look before this one. It then records the time of this look, which the next look replaces, and adds the look to the history. The page calls it when it loads and when the update button is pressed.
- `PUT /api/status/{agent}/{task}`: post or replace a status update. The body is `{"markdown": ...}`, with `"fragments"` and `"attachments"` for the files the document names and, optionally, `"tab_name"`: the herdr tab the post comes from, `"pane_id"`: the herdr pane, and `"agent_session_id"`: herdr's id for the agent session in that pane. A tab name is cut to one line of 64 characters, never refused. A pane id that doesn't look like one (a letter or digit, then up to 63 letters, digits, `:`, `.`, `_` or `-`) is dropped, never refused, and so is a session id that's empty or over 512 characters.
- `POST /api/papers/mute`, `/unmute`, `/minimise`, `/put-away`, `/take-out`: what Peter does to a paper. Each takes `{"paper_id": ...}`; mute adds `"duration"`, one of `"1h"`, `"2h"`, `"6h"`, `"12h"`, `"1d"`, `"2d"`, `"3d"`, `"5d"`, `"7d"`, `"14d"`, and minimise adds `"minimised": true|false`. Asking for what a paper already is (muting a muted paper, taking out one that's on the desk) changes nothing and isn't an error, because the page can be a few seconds behind. An id that no paper has is a 404. What the paper doesn't allow is a 409: minimising an urgent paper, putting away a review request, muting a paper that has no mute controls, and acting on a paper that's off the desk in a way that isn't its way back (minimising one that's muted or put away, putting away one that's muted, muting one that's put away). A duration that isn't in the list is a 422.
- `POST /api/papers/choose`: Peter presses a choice on a status update. The body is `{"paper_id": ..., "revision": 3, "label": "Merge now"}`: the revision he saw the choice on, and the choice's label. On an update with checkboxes it also has `"ticked"`, the labels of the ones that are ticked; without it they're as the agent set them, and a label the update doesn't have is a 409. desk delivers the choice to the pane the revision was posted from and answers with the whole desk, like the paper actions. A choice that isn't delivered is not an HTTP error: the paper's `desk_choice.problem` says what went wrong. That covers a `revision` that's no longer the latest, for which nothing is typed. Once a choice has been typed into the pane on the latest revision, whether or not it was then delivered, another request for that revision changes nothing. That holds only while the revision is the latest: after the agent posts again, a request for the earlier one is answered as any request for a revision that's no longer the latest. A label the revision doesn't offer, a paper that isn't a status update, one with no pane or no agent session and one that's muted or put away are a 409; a revision the paper doesn't have yet and an id that no paper has are a 404. It isn't an action, so it's not in the action log.
- `POST /api/reviews/refresh`: Peter presses the reviews module's refresh button. It takes no body. desk fetches the pull requests with diffweb's `mode=force`, so GitHub is asked now and not only when diffweb's answer is two minutes old, and answers with the whole desk. When the fetch fails it still answers 200: the rows stay as they were and the desk says why, as after a failed background fetch. It isn't an action, so it's not in the action log.
- `GET /api/autonomerging`, `POST /api/autonomerging/start`, `POST /api/autonomerging/stop`: the pull requests an agent is autonomerging, which is what `desk autonomerge` calls. `start` and `stop` take `{"prs": ["owner/repo#123", ...]}`, 1 to 50 of them; one written another way is a 422. `start` keeps the time of the first time it's said of a pull request. All three answer with `{"prs": [...]}`, every one that's being autonomerged, the longest first: each has `pr_ref`, `started_at`, `since_label` ("since 5h"), `is_to_chase`, and `has_row`, which is false when it isn't one of Peter's open pull requests in the reviews module (it merged, or it's written wrongly). The repo's capitals don't matter. In `GET /api/desk`, such a row's `next_step_label` is "autonomerging" (tone `auto`) or "chase: autonomerging" (tone `chase`), and its `volatile.autonomerging_since_label` is "since 5h".
- `POST /api/undo`, `POST /api/redo`: reverse Peter's most recent action that isn't undone, or do again the one he undid most recently. Neither takes a body, and both answer with the whole desk, like the paper actions. With nothing to undo or redo they change nothing and answer the same way, because the page can be behind and a key can be pressed twice. The actions are the paper actions above that changed something; each is kept in the action log with its paper's id and title, the time, and the before and after of each of the paper's settings it changed. The log keeps the 200 most recent. A post that ends a status update's mute and opens it (the agent asks for something else, or changes state) takes that paper's actions out of the log.
- `POST /api/notes`: write a new note. The body is `{"text": ...}`, the note's markdown. desk makes the note's id, and its paper id is `note:<note_id>`.
- `PUT /api/notes/{note_id}`: save a note again, as its next revision. The body is the same. Saving the text it already has adds no revision. A note that's put away can't be saved until it's taken out (409), and an id that no note has is a 404.
- Both answer with the whole desk, like the paper actions. Text that's empty or over 20 kB is refused (422) with `{"error": ...}` saying why. The paper actions work on a note's paper id.
- `GET /api/papers/revisions?paper_id=...`: the revisions of a paper on the desk, newest first, as `{"revisions": [...]}`. Each has its `number`, its `label` ("r2"), its `title`, an `age_label` ("3 hours ago") and `is_latest`. A pull request has none.
- `GET /api/papers/revision?paper_id=...&revision=2`: the paper as it read at that revision, in the form `GET /api/desk` gives a paper. At the latest revision it's the same paper. At an earlier one its `revision.is_latest` is false, and it has no mute groups, can't be put away and can't be edited. Its `marks` are those shown on that revision, and its `mark_control` is the latest revision's.
- Both only read. The paper id is a query parameter because it has `/` and `:` in it. An id that no paper has, or a revision the paper doesn't have, is a 404; a paper that's muted or put away is a 409.
- In `GET /api/desk`, each paper's `revision` says which revision it shows: its `number`, its `label` ("r5", or "r2 of 5" on an earlier one), `is_latest`, and its `previous_number`. It's null on a pull request. Like `volatile` and `changed_since_look`, it isn't part of the paper's `fingerprint`: posting the same content again changes the revision. It changes nothing else, unless a choice had been pressed on the revision before: the new revision offers the choices afresh, which is a change to `desk_choice` and so to the fingerprint.
- In `GET /api/desk`, `reviews` is the reviews module, worded and ordered by the server. It has the `counters` (each a `count`, a `label` and a `tone`), `checked_label` ("checked 40s ago"), and the `groups` that have rows: each has an `id` (`your_move`, `waiting_on_others` or `drafts`), a `title`, a `note` and its `rows`. A row has the pull request's paper id as its `id`, `repo`, `number_label`, `url` (GitHub), `is_draft`, `title`, `author_label` ("@jon" on a review request, "" on your own), `diffweb_url`, `ci` (a `mark`, a `tone` and a `tooltip`, or null), `next_step_label` and `next_step_tone`, `decision_label` and `decision_tone`, `worktree_name` and `worktree_url`, and `reviewer_groups`: each a `label` ("reviewed", "waiting on") and its `reviewers`, each with a `label`, a `mark`, a `tone` and a `tooltip`. Its `activity_label` is the last activity ("amy approved"). Its `volatile` has `activity_age` ("2h"), `wait_label` and `autonomerging_since_label` ("since 5h"; "" when no agent is autonomerging it), the three that tell the time. Its `fingerprint` changes exactly when something other than `volatile` and `changed_since_look` changes. A pull request is in `sections` as a paper too only when it's an urgent review request.
- In `GET /api/desk`, a pull request's `entries_before_title` and `entries_under_title` are its entries: what a row of diffweb's HUD says about it, worded and ordered by the server, for the title's line and for the line under it. Both are empty on a status update and on a note. Each entry has an `id` (`repo`, `number`, `diffweb`, `worktree`, `author`, `ready_for` or `last_activity`), a `label` that's drawn before its text ("ready for"; "" when it needs none), its `text` ("widgets", "#412", "amy approved ·"), a `tooltip`, the `url` it links to (null when it isn't a link), an `icon` ("diffweb" when it's drawn as that icon with `text` as the icon's name, else ""), and a `tone` for its colour ("open" or "draft" on the number, "theirs" on the author, else ""). The age that follows an entry's text is in `volatile.entry_age_by_id` (`{"ready_for": "3h", "last_activity": "2h"}`), so the ages aren't part of the `fingerprint` and everything else about the entries is.
- In `GET /api/desk`, each paper's `desk_choice` is its desk choice, or null when the revision shown offers no choices and none was chosen on it. It has a `caption` ("Send able-crane one of these"); the `choices`, each with its `label`, the `delivery_line` that pressing it types (on an update with checkboxes, the choice's own line, the last of the message), `send_text`, the end of that line that the agent wrote ("" when the line is only the label's), and `is_chosen`; `can_choose`, which is false when the buttons are to be drawn disabled; `checkboxes`, each with its `label` and `is_checked` (as the agent set it, or as it was when Peter pressed a choice); and `problem`, one line that says why no choice can be pressed, or what went wrong with the last one pressed: why nothing was typed, or what to look for in the agent's pane when the line was typed ("" when neither). `volatile.choice_outcome_label` says which choice Peter pressed last on the revision, and how long ago: 'You chose "Merge now" · delivered 12s ago', or 'Tried "Merge now" 12s ago' ("" when none). At an earlier revision, `caption` and `problem` are "", `choices` is empty, `checkboxes` are as they were when the choice was pressed, and `desk_choice` is there only when a choice was delivered on it.
- In `GET /api/desk`, each paper's `section` is `low_priority` for a status update that's low priority: Peter chose "Low" for it, or he chose nothing and its latest revision was posted with `priority: low`. Its `priority_label` is the label the page draws on it ("Low priority"), and it's "" on every other paper. At an earlier revision the label says what that revision was posted as, while `section` is where the paper is now.
- `POST /api/papers/priority`: choose a status update's priority. The body is `{"paper_id": ..., "priority": "urgent" | "normal" | "low"}`. It answers with the whole desk, like the other paper actions. Choosing the priority the paper has changes nothing. A paper that isn't a status update, or one that's muted or put away, is a 409.
- In `GET /api/desk`, each paper's `priority_options` is the list its priority is chosen from: each has an `id`, a `label` ("Low priority"), a `short_label` that the list shows ("Low"), and `selected` on the one that's the paper's priority now. It's empty on a pull request, on a note and at an earlier revision.
- In `GET /api/desk`, `undo` is the action that undo would reverse and `redo` the one that redo would do again; each is null when there's none. Each has a `label` for its button ("Undo: put away 'Flame map legend'"), a `done_label` that says it as done ("Put away 'Flame map legend'"), which the page confirms an action with, and the `paper_id` of the paper it was done to, which is the paper the page draws again after an undo or a redo.
- `GET /api/history?latest=50`: what Peter has done on the desk, counted, with the latest `latest` events listed (50 unless it says, 10,000 at most). `event_count` is how many events the history has and `since_label` the day of the first ("Thu 10 Dec 2026", or "" when there's none). `counts` is one entry for each kind of event that's in it, the most frequent first: its `kind` ("put_away"), its `label` ("Put a paper away"), its `count`, and how many of those were done to a status update, a pull request and a note (`status_count`, `pr_count`, `note_count`; a look is done to none). `days` is one entry for each day that has an event, the latest first, with its `label`, its `event_count` and its own `counts`. `most_used_papers` is up to 10 papers, the one with the most events first: `paper_id`, `kind_label` ("Pull request"), `title` and `event_count`. `latest` is the latest events, newest first: `at_label` ("Fri 11 Dec 17:35"), `text` ("Put away 'Flame map legend'") and `paper_id` (null on a look). Days and times are in the server's time zone. It only reads.
- `POST /api/papers/marks`: Peter marks text he selected on a status update. The body is `{"paper_id": ..., "revision": 3, "kind": "explain" | "pay_grade", "block_index": 0, "start": 19, "quote": "the same duration buckets"}`: the revision he saw, which part the text is in (`block_index` null for the lead), where it starts in that part's text and what it is. A part's text is what the browser's text nodes hold once its HTML is drawn (`marking.text_of`), counted in code points. Space at the ends of `quote` isn't marked. If the text isn't at `start`, the mark goes on its copy nearest to `start`. It answers with the whole desk and the new mark's `mark_id`. An "explain" mark isn't sent yet: that's the next route. Text the part doesn't have, a block it doesn't have, text that overlaps a mark on that part, a paper that isn't a status update, one that's muted or put away, and an "explain" mark on an update with no pane or no agent session are a 409; a revision the paper doesn't have is a 404.
- `POST /api/papers/marks/explain`: ask the agent to explain an "explain" mark's text. The body is `{"mark_id": 12}`. Like a choice, the line goes to the pane of the update's latest revision, and a line that isn't delivered isn't an HTTP error: the mark's `status` says what went wrong. Once its line was typed, whether or not it was then delivered, sending it again changes nothing.
- `POST /api/papers/marks/comment` with `{"mark_id": 12, "comment": "..."}` (up to 2,000 characters, on one line; "" clears it), and `POST /api/papers/marks/remove` with `{"mark_id": 12}`. A mark id that no mark has is a 404. All four mark routes answer with the whole desk.
- In `GET /api/desk`, a status update's `lead_html` and the `html` of its blocks have its marks drawn in, as `<mark class="chat-mark" data-mark-id="12">` or `class="pay-grade-mark"`, one for each element the marked text is in. `marks` lists them: each with its `id`, `kind`, `kind_label` ("Below my pay grade"), `comment`, `status` (what became of sending it: "Sent to vivid-ibis's chat", or what went wrong; before it's sent, "Not sent yet." or why it can't be; "" on a "pay_grade" mark), `status_tone` ("sent", "failed", or "" before it's sent and on a "pay_grade" mark), `can_retry` and `remove_label`. A mark is listed on each revision that says exactly what the one it was made on says. `volatile.mark_label_by_id` says what each is and when it was made ("Below my pay grade · r3 · today 14:02"), so the time isn't part of the `fingerprint`. `mark_control` is null on a pull request and a note; on a status update its `explain_problem` says why "Explain in chat" can't be pressed ("" when it can) and `sending_label` is what the control says while it sends.
- `GET /attachments/{id}`: an attached picture.

## Test it

```console
$ bun install --cwd diffweb   # one-off: the type checker is diffweb's
$ poe desk-test               # builds, type-checks, runs pytest
```

The tests of the page itself (`tests/test_desk_browser.py`) drive Chromium, and
skip without it: `uv run playwright install chromium` installs it.
