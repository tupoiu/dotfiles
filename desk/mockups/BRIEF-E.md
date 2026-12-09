# Brief: visual prototype E for desk

Peter reviewed `desk-d.html` and left this comment on the "By me" band:

> I want to restructure this top bar - the "by me" thing should be a little chip, this uses too much visual space.
>
> (Less set in stone) And also let's make the papers a little more like futuristic tablets that can expand and contract when you press a button in the corner maybe? The idea I'm trying to get across is that they can be reactive - indeed a status update should never be more than 2m out of date (apart from in exceptional circumstances). Something to try.

Make `desk-e.html` in this folder. Start from a copy of `desk-d.html` and keep everything Peter hasn't asked to change: the pale wood (`wood.svg`), the three desk sections, the icons, the sample content, the chart and table, the taped screenshot, the fonts. Leave `desk-d.html` untouched.

## Changes

1. **Ownership chip, not a band.** Remove the full-width band across the top of each paper. Show "By me" / "From someone else" as a small chip in the paper's top row, beside the PR or status-update icon and label. Keep the two colours (dark pine green for by me, light wheat for from someone else) and keep the text label inside the chip. The top row should take one line.

2. **Papers as thin tablets (an exploration).** Make each paper read as a slim, futuristic e-paper tablet lying on the desk, while keeping the warm paper-coloured face: for example a thin dark bezel, slightly rounded corners, a soft screen sheen, a shadow that suggests a few millimetres of thickness. Don't make it look like a phone or a generic dashboard card. It should still belong on a wooden desk.

3. **A corner button that expands and contracts each tablet.** Every tablet has a button in its top-right corner with an expand/contract glyph (inline stroke SVG). Contracted, a tablet is one line: chip, icon, title, and age. Expanded, it shows everything. There's still no JavaScript, so build this with `<details>`/`<summary>`, with the summary's corner control styled as the button (at least 44px hit area). Show a mix of states: at least two tablets contracted and the rest expanded, with calm-heron's status update expanded at reading size.

4. **Show that tablets are live.** Each status update shows when it was last updated, in its top row or footer, with a small "live" dot: for example "updated 40s ago". All shown ages must be under 2 minutes, because the rule is that a status update is never more than 2 minutes out of date. Add one status update in an exceptional state to show what that looks like: able-crane's reads "no update for 6 min" with a muted warning treatment (not red; red is reserved for urgent).

5. **Two urgency levels for PRs.** A PR to review becomes **important** after 1 day ignored and **urgent** after 2 days. Change PR #418 to "ignored 1 day" and give it an "IMPORTANT" treatment in amber that's clearly weaker than urgent. PR #412 stays "ignored 2 days" with the red URGENT sticker. Amber and red must differ in lightness as well as hue, and each state also has its word.

## Constraints (same as before)

- One self-contained `desk-e.html`: all CSS in one `<style>` block in the `<head>`, no JavaScript, no frameworks, no `data:` URIs. The only external resources are the Google Fonts stylesheet link and `wood.svg`.
- Real `<button>`, `<a href>`, `<details>`. Buttons and the corner control at least 44px tall. Text contrast at least 4.5:1.
- Fluid, designed at 1440px wide, stacks at phone width with no horizontal scroll.
- No gradient washes as decoration, no cards with a coloured left border, no emoji.
- Don't use `{{` or `}}` anywhere in the file.
- Don't touch git, and don't edit anything outside this folder.

## When you're finished

Write `DONE-E.md` in this folder, last, with what you changed and anything you'd like a decision on.
