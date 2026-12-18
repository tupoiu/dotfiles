# How the desk behaves

- **Papers stay still**: the page shows the desk as it was when you last
  looked: when the page loaded, or when you last pressed the update button.
  It still asks the server every 5 seconds, but what comes back is held, so
  no paper changes, arrives, leaves or moves while you read. The button in
  the bottom right corner says how much is held ("Show 3 updates") and how
  many of those papers need you ("1 needs you": a paper that's now in "Needs
  me", or newly flagged). Pressing it draws the desk as it is now. With
  nothing held it reads "Up to date" and can't be pressed. When desk's page,
  stylesheet or script has changed since the page was opened (a merge, a
  rebuild), it reads "Reload: desk has changed" and pressing it reloads the
  page: until then the page draws with its old stylesheet and script, which
  can look wrong. Papers that only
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
- **The reviews module**: "Reviews" is a light sheet in the look of diffweb's
  HUD, with every pull request as a row: the ones that wait for your review,
  and your own open ones. Nothing in it can be muted, contracted or put away.
  - The rows are in the HUD's sections, each with its count beside its
    heading, and a section with no rows isn't drawn:
    - "Waiting for my review": the review requests, longest waiting first.
    - "My open PRs": your own, drafts too, under a heading for each repo, and
      in each repo ordered by when they last changed, newest first.
  - A row's left edge is blue when it's your move: every review request, and
    your own pull requests that are ready to merge, that need your reply
    (drafts too), or that an agent has been autonomerging for 3 days. One that
    an agent is autonomerging isn't your move before those 3 days, whatever
    it waits for. Only your own pull requests can be autonomerged: a review
    request's row doesn't change.
  - The left edge is amber on a row that's new since the look before your
    last one. A row that's both has the top half of its edge blue and the
    bottom half amber. The module's top bar says what the two colours mean.
  - The button in its top right corner, the one diffweb's HUD has, asks
    GitHub again now. The rows it answers with are drawn straight away, not
    held for the update button: you asked for them. Papers are still held.
  - A row reads, left to right:
    - The number, as the chip a pull request's paper has: green for an open
      pull request and grey for a draft. It links to GitHub. Beside it is
      diffweb's icon, which links to diffweb's page for the pull request.
    - The title in full, which links to diffweb's page for the pull request.
      Under it: the repo, on a review request (your own are under their
      repo's heading); "by @jon",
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
    - The reviewers, as the HUD draws them. After "reviewed" is
      everyone who reviewed it, marked ✓ approved, ✗ changes requested,
      ○ commented, or struck through when the review was dismissed. After
      "waiting on", on a line of its own, is everyone still asked, people and teams. You are "you".
    - How long it has waited: "ignored 3d" on a review request that's
      flagged, counted from when your review was last asked for; "ready 3h"
      on one that isn't, counted from when it became ready for review; and on
      a quiet draft, how long since it last changed.
  - "ready to merge" and "needs your reply" are diffweb's rules. It needs your
    reply when someone other than you spoke last and it wasn't an approval;
    bots don't count.
  - A change to a row (other than its ages) is held until you press the
    update button, like a change to a paper, and counts in "Show 3 updates".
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
  written, and it's never stale or flagged. It has no "Mute", "Put away", "Kick" or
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
- **Kick**: on every status update, after "Put away". It's for an update
  that may be out of date: it types a line into the agent's pane that asks it
  to check how things are now, do what it can without you, and post the
  update again. Beside the button the paper says "Kicked 2 minutes ago", or
  why the kick wasn't delivered ("able-crane is busy"), and then you can try
  again. Once a kick is delivered, the button can't be pressed until the agent
  posts again. If the agent posted while your page still showed the revision
  before, nothing is typed, and the paper is drawn as it is now. Like a choice, it's delivered only while the session that
  posted is still the one in the pane, it isn't in the action log, and it
  can't be undone. A status update posted outside herdr can't be kicked.
- **The agent icon**: every button whose press is typed into an agent's pane
  (a desk choice, "Kick", "Explain in chat" and its "Try again") has a small
  square with two dots in its top left corner. It's an outline, and it's
  filled on a choice or a kick that was delivered.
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
    a choice, kicking, marking text, zooming and looking aren't, and neither is what an agent's post does to a paper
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
    whether it was delivered, each kick with whether it was delivered, each save of a note, and the text you mark: each "Explain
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
