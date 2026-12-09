# Desk mockup D

[desk-d.html](desk-d.html) lays out six papers across Needs me, Reviews, and Agents at work. Calm-heron’s open report sits on the blotter at reading size, with a chart and table showing the four-minute change from Tuesday. Brisk-otter’s update has a taped screenshot placeholder. PR #412 carries the red URGENT sticker, and PR #418 starts as a single-line slip. The paper disclosures use native HTML. [wood.svg](wood.svg) supplies the repeating pale wood grain and plank seams.

## Ownership colours

- **By me** uses dark pine green `#244B40` with warm white lettering. The band groups Peter’s PR and agent updates and echoes the green blotter.
- **From someone else** uses light wheat `#E9D2A7` with dark brown lettering. Its hue and lightness distinguish incoming PRs from Peter’s paperwork, and the band also names the source.

## Decisions for a later pass

- Should the nightly report or the authentication request be the first open paper?
- Which diffweb and GitHub URLs should the sample links point to? They currently point back to their sample papers. Mute buttons are visual controls in this static prototype.

Static checks covered markup structure, resource limits, sample content, SVG tiling parameters, and text colour pairs. Chromium failed to start in the sandbox, so the layout hasn’t been verified in a browser.
