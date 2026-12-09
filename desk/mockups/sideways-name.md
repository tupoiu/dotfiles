# Agent edge label and desk zoom

## Agent name on status updates

Put the name **inside the right bezel, on the pale face in the existing right padding**. Let it read **top to bottom**, with the word turned clockwise 90°. Start just below the corner button. The right edge leaves the left reading margin clear, and the tablet’s existing padding gives the label its own space without changing the text width.

I’d use lowercase **IBM Plex Mono Medium**, 11px on a 12px line, with **.035em** tracking and **`#6c6b60`** ink. That reads like small printing on the tablet. The warm grey gives about 5.2:1 contrast on the normal face and at least 4.9:1 on the current done and failed faces. Use the bare name, such as `vivid-ibis`. The footer keeps its signed form, `- vivid-ibis`.

Use the vertical label at **390px** as well. The inlay tablet has 15px of right padding at that width and the blotter has 17px, so the 12px label fits with a little clearance. At 380px and below, where the existing padding drops to 10–13px, put the label just outside the bezel in the section’s side margin. For a **contracted** status update, use the agent’s name in the existing green ownership chip, horizontally, and keep the status icon, title, and age. All current status updates use the green “By me” chip already. This gives the sender one slot on the line at either width, with ellipsis for unusually long names.

In [`buildPaper`](../web/desk.ts#L139), add `status-tablet` when `paper.kind === "status"`. Take the bare name from `paper.source_label` by removing its leading `- `. For an open status tablet, append the following as a direct child of the tablet after the body. Set the text via `textContent` as with the footer signature. For a contracted status tablet, give the existing chip the `agent-chip` class and the bare name. Keep its full text in the DOM, with the name as its tooltip for cases where it truncates.

```html
<div class="agent-edge" aria-hidden="true">
  <span class="agent-edge-label">vivid-ibis</span>
</div>
```

```css
.status-tablet.is-open {
  transform: none;
}

.agent-edge {
  position: absolute;
  inset-block: 48px 15px;
  inset-inline-end: max(1px, calc((var(--pad) - 12px) / 2));
  width: 12px;
  pointer-events: none;
}

.agent-edge-label {
  position: sticky;
  top: calc(12px + env(safe-area-inset-top, 0px));
  display: block;
  width: 12px;
  max-height: min(100%, 15rem, 45vh);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  writing-mode: vertical-rl;
  text-orientation: sideways;
  color: #6c6b60;
  font: 500 11px/12px var(--mono);
  letter-spacing: .035em;
}

.tablet:not(.is-open) > .tablet-summary .agent-chip {
  max-width: clamp(76px, 20vw, 102px);
}

@media (max-width: 380px) {
  .agent-edge {
    inset-inline-end: -16px;
  }

  .agent-edge-label {
    color: #565b50;
  }
}
```

The absolutely positioned rail leaves the title and body layout alone. Its sticky child follows the page scroll and leaves with its own tablet. Keep the rail and its ancestors free of scroll-container overflow so the sticky label follows the viewport. The label itself can clip long names as shown above. I’d have open status tablets lie square on the desk so the pinned text sits straight. The duplicate label is hidden from assistive technology because the footer already supplies the signature.

## Zoom control

Make it look like **one small Put away button with three segments**. Use the same warm ivory face, warm grey rim, dark ink, tight radius, and hover fill as the existing actions in [`desk.css`](../static/desk.css). Set the percentage in tabular Plex Mono and use hairline dividers. Give it a faint shadow so it stays readable on the grain. Keep the control at the viewport’s bottom right, outside the zoomed main, with enough bottom padding on the desk to scroll the last line clear of it.

```html
<div class="desk-zoom" role="group" aria-label="Desk zoom">
  <button type="button" aria-label="Zoom out">−</button>
  <button type="button" class="desk-zoom-value"
          aria-label="95%, reset desk zoom to 95%">95%</button>
  <button type="button" aria-label="Zoom in">+</button>
</div>
```

```css
.desk {
  zoom: 95%;
  padding-block-end: calc(5.5rem + env(safe-area-inset-bottom, 0px));
}

.desk[data-zoom="85"] { zoom: 85%; }
.desk[data-zoom="90"] { zoom: 90%; }
.desk[data-zoom="100"] { zoom: 100%; }
.desk[data-zoom="105"] { zoom: 105%; }
.desk[data-zoom="110"] { zoom: 110%; }

.desk-zoom {
  position: fixed;
  right: calc(12px + env(safe-area-inset-right, 0px));
  bottom: calc(12px + env(safe-area-inset-bottom, 0px));
  z-index: 5;
  display: grid;
  grid-template-columns: 44px minmax(52px, auto) 44px;
  border: 1px solid #a59b85;
  border-radius: 3px;
  background: #f6f0e4;
  box-shadow: 0 2px 4px #49341e26;
}

.desk-zoom button {
  min-height: 44px;
  padding: 0 6px;
  border: 0;
  border-radius: 2px;
  background: transparent;
  color: var(--ink);
  font-weight: 600;
}

.desk-zoom button + button {
  border-inline-start: 1px solid var(--rule);
}

.desk-zoom .desk-zoom-value {
  font: 600 .75rem/1 var(--mono);
  font-variant-numeric: tabular-nums;
}

.desk-zoom button:hover:not(:disabled) { background: #ece3d0; }
.desk-zoom button:disabled { cursor: default; color: var(--quiet); }
.desk-zoom button:focus-visible { outline-offset: -4px; }
```

The 85–110% range is a suggestion, with 5-point steps and a reset to 95%. The handlers can set `data-zoom` on `main.desk` and update the centre button’s text and accessible label. Leave browser zoom shortcuts available. On a 390px phone I’d keep the same lower-right placement and all three 44px-tall targets. Check a long update at that width to make sure the name leaves with its tablet and the final Put away button can scroll clear of the zoom control.
