# Desk - first design sketch (transcription)

Source: `C:\Users\PeterJob\OneDrive - Oxford Ionics\Pictures\Desk first design sketch.png` (1544 x 851 px).

This file transcribes the sketch as drawn. Sections 1 to 5 hold only what's on the sketch. My reading of it is kept apart in [Interpretation](#6-interpretation), and anything I couldn't read with confidence is in [Unclear / open questions](#7-unclear--open-questions).

Conventions used below:

- Text in quote blocks is verbatim, including typos and line breaks where they matter. Typos aren't corrected in the quotes.
- "Handwritten" means drawn freehand with a mouse/pen. Everything else is typed text placed on the canvas.
- Positions are given as regions of the canvas (top-left, middle column, and so on), with rough pixel coordinates where it helps.

---

## 1. Overview of the sketch

The sketch is a single canvas, white background, black lines and black text. It has:

- A handwritten title, "Desk", top-left, with a typed subtitle.
- A typed heading, "Types of dossier/paperwork".
- Three freehand drawings of paper-like objects, each with typed text inside:
  1. A **PR** sheet (top-left).
  2. A **Dossier** drawing (top-right of centre).
  3. A **Status update** sheet (bottom-left).
- Typed notes next to each drawing describing how it should behave.
- A typed architecture note at the top right.
- A few free-standing typed notes (mute button, stacking status updates, "below my pay grade", agent signatures).

There are **no arrows** and no connecting lines between any of the elements. Relationships are only shown by placing text next to a drawing.

---

## 2. Spatial layout

### 2.1 ASCII reproduction of the canvas

Approximate, keeping the relative positions of every element. Drawn boxes are shown with `+--+`; wobbly freehand edges are straightened.

```text
 _____________ /
| D e s k     /    a skeumorphic task management system
|____________/
                    Types of dossier/paperwork             Desk should be built with a clean separation of concerns and backend
                                                           frontend split - the backend should as much of the business logic as we can
  +------------------+                                    +--------------------------+
  | PR  to review    |  A PR that I need to review -      | +------+ /\___           |  Dossier
  |                  |  think the diffweb HUD, but        | |      |/     |          |
  | <PR Title>       |  bigger. Should be collapsible     | |  Cooldown   +-------+  |  A collection of different
  | <PR Desc in a    |  down to a thing a bit like a      | |  Warmup             |  |  status update stacks from
  | collapsible box> |  line in the diffweb HUD for a     | |                     |  |  different agents or tasks.
  |                  |  to be reviewed PR. Should         | |  Understanding: Code-  |
  | <Link to diffweb>|  go red or have an urgent        --+-+- tour 1/2 done      |  |  Hovering over the
  |  <GH PR>         |  sticker on it or stop itself      | +---------------------+  |  top of an untitled
  +------------------+  being minimised.                  +--------------------------+  dossier should smth
                                    if I;ve ignored it      |                           that makes want to
                                    for more than a                                     click to title it.
                                    day.

  Every time sensitive
  paperwork should
  have a mute button
  with 1h, and 1d

  +--------------------+  Status update
  |                    |
  | +-------+ +------+ |   Status updates should be made by Claude agents,     Stacking 2 status updates on top of
  | |       | |      | |   and they should be brunty blocks of HTML, which      one another should make a dossier
  | |       | +------+ |   update automatically (some way of syncing with the   without a title
  | +-------+          |   claude todos? or a claude mod for desk?) when the
  |                    |   TODO items are done. This is for stuff like small PRs
  | Tests in progress -|   that I kick off for tooling improvements or debugging   Status updates should be able to have text highlighted with "This is below my pay
  +-need auth for------+   stuff. There should be a "surveillance" process in the  grade" with a comment (a little like plannotator). There should be a separate place
    next step              background that watches non-dm slack threads I          for whole status updates that are below my pay grade. The comment should be
                           interact with and includes quotes and info from          recorded and in the weekly/biweekly retro we should figure out whether there's a
                           them, as well as PR statuses being watched.              rule to stop these things coming in or to improve the format or delegate better

                         Status updates should be signed with an agent name like "able-crane"
```

### 2.2 Regions, top to bottom

| Region | Approx. position | Contents |
| --- | --- | --- |
| Title | top-left (0-245, 0-95) | Handwritten "Desk" inside a curved bracket line |
| Subtitle | top, right of title (263-570, 75) | "a skeumorphic task management system" |
| Section heading | below subtitle (322-533, 115) | "Types of dossier/paperwork" |
| Architecture note | top-right (690-1260, 97-120) | Two lines about backend/frontend split; its second line overlaps the top edge of the Dossier drawing |
| PR drawing | left column (78-283, 135-315) | Freehand sheet with typed placeholder fields |
| PR notes | middle column, right of PR drawing (319-535, 178-360), plus a continuation lower and further right (452-570, 376-421) | Behaviour of a PR to review |
| Dossier drawing | right of centre (675-955, 125-350) | Nested freehand shapes with typed text inside |
| Dossier notes | right of the Dossier drawing (965-1170, 160-410) | Label "Dossier", definition, hover behaviour |
| Mute note | left column, between PR and Status update drawings (57-207, 442-510) | Mute button for time-sensitive paperwork |
| Status update drawing | left column, bottom (88-285, 540-745) | Freehand sheet with two inner boxes and typed text |
| Status update notes | middle column, bottom (341-741, 548-791) | Heading "Status update" and a long paragraph |
| Stacking note | right half, middle-bottom (858-1124, 605-650) | Stacking two status updates makes a dossier |
| "Below my pay grade" note | right half, bottom (868-1492, 717-808) | Highlighting/comment feature and retro |
| Signature note | bottom, spanning the middle (360-888, 835) | Agents sign status updates |

---

## 3. Elements in detail

### 3.1 Title

- Handwritten, large: **"Desk"** (drawn as `DeSK`, mixed-case-looking letter shapes; the "e" is lower case, the rest look upper case).
- A single curved line wraps the title: it comes down from the top edge of the canvas to the right of the word, curves round at the bottom-right, and runs left as an underline beneath the word, ending at the left edge.
- Typed to the right of the curve:

> a skeumorphic task management system

### 3.2 Section heading

Typed, centred over the middle column, just above the PR notes:

> Types of dossier/paperwork

### 3.3 Architecture note (top-right)

Typed, two lines, above the Dossier drawing. The outer box of the Dossier drawing is drawn over the second line.

> Desk should be built with a clean separation of concerns and backend
> frontend split - the backend should as much of the business logic as we can

### 3.4 PR drawing (top-left)

A freehand, slightly wavy rectangle, like a sheet of paper. Inside it:

- Top-left: large handwritten **"PR"**.
- To the right of "PR", typed, small: `to review`.
- Below, typed placeholder fields, one per line:

```text
<PR Title>
<PR Desc in a
collapsible box>

<Link to diffweb> <GH PR>
```

`<Link to diffweb>` and `<GH PR>` are on the same line, side by side, at the bottom of the sheet.

### 3.5 PR notes (to the right of the PR drawing)

Typed, in the middle column:

> A PR that I need to review -
> think the diffweb HUD, but
> bigger. Should be collapsible
> down to a thing a bit like a
> line in the diffweb HUD for a
> to be reviewed PR. Should
> go red or have an urgent
> sticker on it or stop itself
> being minimised.

A separate typed block sits just below and to the right of the last line ("being minimised."), positioned as a continuation of it:

> if I;ve ignored it
> for more than a
> day.

### 3.6 Dossier drawing (right of centre)

Freehand drawing made of:

- An **outer box**, roughly rectangular and wobbly. Its top edge crosses the second line of the architecture note.
- An **inner shape** inside the outer box, also roughly rectangular, slightly smaller, sitting towards the left/top.
  - Its top edge isn't straight: from the top-left it runs right, then drops down, and on the right there's a raised **tab-like section** (a small four-sided shape poking up above the top edge, roughly in the centre-right).
- At the bottom-left corner of the outer box, two lines extend past the box: a horizontal line extends left beyond the box, and a vertical line extends down below it, so the corner looks like a cross (`+`).

Typed text inside the inner shape:

```text
Cooldown
Warmup

Understanding: Code-
tour 1/2 done
```

- "Cooldown" and "Warmup" are on separate lines near the top.
- "Understanding: Code-" / "tour 1/2 done" is near the bottom. The hyphen after "Code" touches the right edge of the inner shape, and the bottom edge of the inner shape runs through "tour 1/2 done".

### 3.7 Dossier notes (right of the Dossier drawing)

Typed label:

> Dossier

Below it:

> A collection of different
> status update stacks from
> different agents or tasks.

Further below, level with the bottom of the drawing:

> Hovering over the
> top of an untitled
> dossier should smth
> that makes want to
> click to title it.

### 3.8 Mute note (left column, middle)

Free-standing typed text between the PR drawing and the Status update drawing:

> Every time sensitive
> paperwork should
> have a mute button
> with 1h, and 1d

### 3.9 Status update drawing (bottom-left)

A freehand sheet, wavy edges, with:

- Two **inner boxes** side by side in the upper half. The left one is a bit larger and taller than the right one. Both are empty. There's a short vertical stroke just inside the left edge of the left box.
- Typed text at the bottom of the sheet:

```text
Tests in progress -
need auth for
next step
```

The bottom edge of the sheet runs through the line "need auth for", and "next step" sits below the sheet's edge.

### 3.10 Status update notes (middle column, bottom)

Typed heading, aligned with the top of the Status update drawing:

> Status update

Paragraph below it:

> Status updates should be made by Claude agents,
> and they should be brunty blocks of HTML, which
> update automatically (some way of syncing with the
> claude todos? or a claude mod for desk?) when the
> TODO items are done. This is for stuff like small PRs
> that I kick off for tooling improvements or debugging
> stuff. There should be a "surveillance" process in the
> background that watches non-dm slack threads I
> interact with and includes quotes and info from
> them, as well as PR statuses being watched.

### 3.11 Stacking note (right half)

Free-standing typed text, level with the top of the Status update paragraph:

> Stacking 2 status updates on top of
> one another should make a dossier
> without a title

### 3.12 "Below my pay grade" note (right half, bottom)

Free-standing typed text:

> Status updates should be able to have text highlighted with "This is below my pay
> grade" with a comment (a little like plannotator). There should be a separate place
> for whole status updates that are below my pay grade. The comment should be
> recorded and in the weekly/biweekly retro we should figure out whether there's a
> rule to stop these things coming in or to improve the format or delegate better

### 3.13 Signature note (bottom)

Typed, along the bottom edge of the canvas, below the Status update paragraph:

> Status updates should be signed with an agent name like "able-crane"

### 3.14 Stray marks

- A couple of small dots near the top-left, around (235, 113) and (205, 135), between the title and the PR drawing. They don't look intentional.
- A dot inside the left inner box of the Status update drawing.

---

## 4. Things named in the sketch

Only terms that appear on the sketch, with where they appear.

| Term | Where | What the sketch says about it |
| --- | --- | --- |
| Desk | title, architecture note, status update notes ("a claude mod for desk") | "a skeumorphic task management system"; should have a clean separation of concerns and a backend/frontend split |
| Dossier / paperwork | section heading | "Types of dossier/paperwork" |
| PR (to review) | PR drawing + notes | Has PR title, collapsible PR description, link to diffweb, GH PR link; collapsible; escalates if ignored for over a day |
| Dossier | Dossier drawing + notes | "A collection of different status update stacks from different agents or tasks"; can be untitled; made by stacking 2 status updates |
| Status update | Status update drawing + notes | Made by Claude agents; blocks of HTML; update automatically when TODO items are done; signed with an agent name |
| Mute button | mute note | On every time-sensitive paperwork; options "1h" and "1d" |
| "surveillance" process | status update notes | Runs in the background; watches non-DM Slack threads Peter interacts with and PR statuses |
| "This is below my pay grade" | pay grade note | Highlight text with a comment; a separate place for whole status updates marked this way; comments reviewed in the weekly/biweekly retro |
| Agent name | signature note | Example: "able-crane" |
| diffweb HUD | PR notes | Reference point for the PR item's look ("but bigger") and collapsed form ("a line in the diffweb HUD") |
| plannotator | pay grade note | Reference point for the highlight-and-comment feature |
| claude todos / claude mod for desk | status update notes | Two options given (with question marks) for how status updates sync |
| Cooldown, Warmup, Understanding: Code-tour 1/2 done | text inside the Dossier drawing | Example contents of a dossier |
| Tests in progress - need auth for next step | text inside the Status update drawing | Example contents of a status update |

---

## 5. Behaviours and interactions written on the sketch

Restated one per line, each traceable to a quote above.

1. A PR to review should be collapsible down to something like a line in the diffweb HUD. (3.5)
2. A PR to review should go red, or have an urgent sticker, or stop itself being minimised, if it's been ignored for more than a day. (3.5)
3. Every time-sensitive piece of paperwork should have a mute button with 1h and 1d options. (3.8)
4. Hovering over the top of an untitled dossier should do something that makes Peter want to click to title it. (3.7)
5. Stacking 2 status updates on top of one another should make a dossier without a title. (3.11)
6. Status updates are made by Claude agents and update automatically when the TODO items are done. (3.10)
7. A background "surveillance" process watches non-DM Slack threads Peter interacts with, and includes quotes and info from them, as well as watched PR statuses. (3.10)
8. Text in a status update can be highlighted with "This is below my pay grade" plus a comment. (3.12)
9. There's a separate place for whole status updates that are below Peter's pay grade. (3.12)
10. The "below my pay grade" comments are recorded and reviewed in the weekly/biweekly retro, to decide whether there's a rule to stop these coming in, to improve the format, or to delegate better. (3.12)
11. Status updates are signed with an agent name, e.g. "able-crane". (3.13)
12. The backend should hold as much of the business logic as possible. (3.3, see open question 1)

---

## 6. Interpretation

Everything in this section is my inference, not something drawn or written on the sketch.

- **Paper metaphor.** "Skeumorphic" (spelled "skeuomorphic" normally), the wavy sheet outlines and the word "paperwork" suggest the UI is meant to look like physical paper items on a desk: sheets for PRs and status updates, folders for dossiers.
- **Three paperwork types.** The heading "Types of dossier/paperwork" sits over the column of drawings, so the three drawings (PR, Dossier, Status update) look like the first list of paperwork types.
- **Dossier drawing as a folder holding a stack.** The inner shape with a raised tab on its top edge looks like a manila folder tab. The outer box may be a second sheet behind it, which would fit "a collection of different status update stacks" and "stacking 2 status updates ... should make a dossier". The cross at the bottom-left corner may be a stray overshoot of the lines rather than a feature.
- **Dossier text as example status updates.** "Cooldown", "Warmup" and "Understanding: Code-tour 1/2 done" look like the titles or summaries of status updates (or tasks) gathered in the dossier. "Code-tour" probably refers to Peter's `code-tour` Claude Code skill, and "1/2 done" to progress through it. "Cooldown" and "Warmup" may be start/end-of-day routines, but nothing on the sketch says so.
- **Status update drawing layout.** The two empty inner boxes probably stand for HTML content blocks (the notes say status updates should be "blocks of HTML"), and the text at the bottom is an example status line: an agent's tests are running and it needs Peter to authenticate before the next step. That makes it a status update that's waiting on Peter.
- **Mute button scope.** "Every time sensitive paperwork" sits between the PR and Status update drawings, and the only time-based behaviour written on the sketch is the PR's "ignored for more than a day" escalation. The mute probably suppresses that kind of escalation for 1 hour or 1 day.
- **"Below my pay grade" purpose.** This reads as a feedback loop for agent output: Peter marks content he shouldn't have had to see, and the retro uses those marks to change agent rules, status update formats, or delegation.
- **plannotator** is likely the existing tool for annotating Claude Code plans by highlighting text and adding comments; the sketch uses it only as a comparison.
- **Agent names** like "able-crane" look like the adjective-noun names that worktrees or agent sessions are given; the sketch doesn't say where the names come from.
- **"a claude mod for desk"** probably means a Claude Code mod/plugin (as in Peter's `plugin-authoring` skill) that pushes TODO progress to Desk.

---

## 7. Unclear / open questions

Each item gives the location on the sketch, the text as it appears, and my best guess.

1. **Missing verb in the architecture note** (top-right, second line): "the backend should as much of the business logic as we can". Best guess: "the backend should **do/hold** as much of the business logic as we can".
2. **"brunty blocks of HTML"** (Status update paragraph, second line). "brunty" isn't a standard word. Best guesses: "chunky", "beefy", or a typo for "brutalist". It could also be intended as written. Worth asking Peter.
3. **Missing word in the hover note** (right of the Dossier drawing): "should smth that makes want to click to title it". Best guess: "should **do** smth that makes **me** want to click to title it". What the "something" is (highlight, placeholder text, cursor change, animation) isn't specified.
4. **"if I;ve ignored it for more than a day."** (below and right of the PR notes). The `;` is a typo for `'` ("I've"). Its placement is offset from the main paragraph; I've read it as the end of the "Should go red ... being minimised" sentence. It's unclear whether the one-day condition applies to all three options (go red / urgent sticker / stop minimising) or only the last one.
5. **"Should go red or have an urgent sticker on it or stop itself being minimised"** (PR notes). Written as alternatives with "or", so it's undecided which one (or which combination) is wanted.
6. **"for a to be reviewed PR"** (PR notes, lines 5-6). Reads as "for a to-be-reviewed PR". Clear enough, noted for completeness.
7. **"Every time sensitive paperwork"** (left column, middle). Could be "every time-sensitive piece of paperwork" (my reading) or "every time, sensitive paperwork ...". The first fits the 1h/1d options better. Also, which paperwork counts as time-sensitive isn't said.
8. **"with 1h, and 1d"** (mute note). The comma suggests the list might have been meant to be longer, or just two options. Best guess: two options, 1 hour and 1 day.
9. **Dossier drawing structure** (right of centre). It's not clear what the outer box, the inner shape, the raised tab, and the cross at the bottom-left corner each represent. My best guess is in the Interpretation section (folder with a tab, sheet behind it, stray line overshoot).
10. **What "Cooldown", "Warmup" and "Understanding: Code-tour 1/2 done" are** (inside the Dossier drawing). They could be status update titles, task names, dossier sections, or categories.
11. **Is "Understanding:" a category prefix?** (inside the Dossier drawing). "Understanding: Code-tour 1/2 done" might be "<category>: <item> <progress>", which could imply a type or tag system, but there's only one example.
12. **Status update drawing's inner boxes** (bottom-left). The two boxes are empty, so their purpose (HTML blocks, images, charts, buttons) isn't shown.
13. **Lines through text.** The inner shape's bottom edge in the Dossier drawing runs through "tour 1/2 done", and the sheet's bottom edge in the Status update drawing runs through "need auth for". Both look like the text overflowed the drawn shape rather than deliberate strikethroughs, but I can't be certain.
14. **Sync mechanism for status updates** (Status update paragraph): "(some way of syncing with the claude todos? or a claude mod for desk?)". Both options have question marks, so this is undecided.
15. **"surveillance" scope** (Status update paragraph). It's unclear whether the surveillance process produces status updates itself, adds content to agent status updates, or feeds something else. "as well as PR statuses being watched" could mean it also watches PR statuses, or that it includes the statuses of PRs that are already being watched elsewhere.
16. **"a separate place for whole status updates that are below my pay grade"** (pay grade note). Not shown on the sketch: no drawing or position for this place.
17. **"weekly/biweekly retro"** (pay grade note). The cadence is undecided, and "biweekly" can mean twice a week or every two weeks. Best guess: every two weeks.
18. **Title letter case** (top-left). The handwritten title looks like "DeSK" because of the letter shapes; the typed text everywhere else says "Desk". Best guess: the name is "Desk" (and the software is `desk`).
19. **Relationship between "dossier" and "paperwork"** (section heading "Types of dossier/paperwork"). The slash could mean they're synonyms, or that a dossier is one kind of paperwork. The notes describe a Dossier as a collection of status update stacks, which suggests a dossier is a container rather than a peer of PRs and status updates.
