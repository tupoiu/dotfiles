# Brief: visual prototype D for desk

You're helping with the visuals for **desk**, Peter's personal skeuomorphic task management web app. Paperwork sits on a desk in the browser. Read `../design-sketch.md` and `../ROADMAP.md` for background.

Two earlier mockups Peter liked are here for reference (they use a design-canvas format; ignore the `x-dc`/`support.js` wrapper and look at the markup inside):

- A, desk surface: `/tmp/claude-1000/-home-peter-code-dotfiles/f61550b1-5bdf-4543-bd16-453f491bfc87/scratchpad/desk-canvas/project/Main.dc.html`
- C, pile and open sheet: `/tmp/claude-1000/-home-peter-code-dotfiles/f61550b1-5bdf-4543-bd16-453f491bfc87/scratchpad/desk-canvas/project/Pile.dc.html`

## What to make

One static page, `desk-d.html`, plus `wood.svg`, in this folder. It's mockup D: **A expanded to be more like C**. Papers lie on the desk as in A, and one paper can be open at reading size as in C.

Peter's requests for this round, all of which must be visible in the mockup:

1. **Background**: a wood texture blended with white, so the desk reads as pale, washed wood (each wood colour mixed towards white). Put the texture in `wood.svg` as a tileable SVG (for example `feTurbulence` grain plus plank lines) and use it from CSS as `url(wood.svg)`. No raster images.
2. **Sections of the desk**: the desk is divided into named sections. Use these three: "Needs me", "Reviews", "Agents at work". Make the sections look like areas of a desk (for example a desk blotter, inlaid lines, engraved or stamped labels), not like web-app columns with headers.
3. **More visual language**:
   - An icon for PRs (a pull-request glyph) and a different icon for status updates. Inline stroke SVG, no emoji, no icon fonts.
   - One colour that means **"by me"** (Peter's own PRs and his own agents' status updates) and another that means **"from someone else"** (PRs teammates want reviewed). Show it as a band or tab across the top of each paper. The two colours must differ clearly in lightness as well as hue, and each band also carries a short text label so colour isn't the only signal.
   - Urgent state for a PR ignored for more than a day: red, with an "URGENT" sticker.
4. **A status update with real HTML inside it**: one status update must contain richer content than text. Include a small inline SVG chart (for example test durations before and after) and a small table. Another should contain a picture placeholder styled as a taped-on screenshot.
5. **Brunty status updates**: "brunty" is Peter's word. It means the reader gets the brunt of the message first, and less relevant detail is hidden in collapsible blocks. Every status update leads with one headline sentence and one sentence saying what, if anything, Peter needs to do. Everything else goes in `<details>` blocks.
6. **One open paper at reading size** (the C idea): show one status update open large, laid over or beside the smaller papers, with the others still visible on the desk.
7. Keep from the earlier mockups: status updates are signed with an agent name such as "- able-crane"; time-sensitive papers have "Mute 1h" and "Mute 1d" buttons; minimised papers collapse to a single line; PR papers have the PR title, a collapsible description, and "Open in diffweb" and "GitHub PR" links.

Sample content to use (don't invent statistics beyond these):

- PR #412 "Add retry to waveform upload", from a teammate, ignored 2 days, urgent.
- PR #418 "Fix flaky calibration test", from a teammate, 3 hours old.
- PR #431 "diffweb: flame map legend", by me, waiting on reviewers.
- Status update from able-crane: "Tests in progress - need auth for next step". Needs Peter to run `gcloud auth login`. TODO 2 of 4 done.
- Status update from brisk-otter: "Flame map legend is ready for review". 5 of 5 done. This one has the taped-on screenshot placeholder.
- Status update from calm-heron: "Nightly is 4 minutes slower since Tuesday". This one has the chart and table. 1 of 4 done.

## Constraints

- A single self-contained `desk-d.html`: all CSS in one `<style>` block in the `<head>`, no JavaScript at all, no frameworks. `<details>` gives the only interactivity.
- The only external resources allowed are a Google Fonts `css2` stylesheet link and `wood.svg` beside the file. No `data:` URIs anywhere.
- Real elements: `<button>`, `<a href>`, `<details>`. Buttons at least 44px tall. Text contrast at least 4.5:1, including small grey labels.
- Fluid layout, designed at 1440px wide, that stacks sensibly at phone width with no horizontal scroll.
- Avoid generic AI-design habits: no gradient washes, no cards with a coloured left border, no emoji.
- Plain, clear wording in the UI. Use contractions where natural.
- Don't touch git, and don't edit anything outside this folder.

## When you're finished

Write `DONE.md` in this folder with: what you made, the two colours you chose for "by me" and "from someone else" (hex values and why), and anything you'd like a decision on. Create `DONE.md` last, only once `desk-d.html` and `wood.svg` are complete.
