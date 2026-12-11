Codex wrote this.

# Text actions on status updates

## Selection and placement

On desktop, put the control **8px above the first visible selected line**, centred on that line’s selected text. For a selection that crosses lines or paragraphs, use the individual selection rectangles. The first visible rectangle sets the position, and the other rectangles still show the selection. This keeps the control near selected words even when a long selection fills the screen.

Keep the control at least 12px inside the viewport and within the tablet’s inner edges when there’s room. If it would cross the top edge of the tablet or viewport, put it 8px below the last visible selected line, provided that leaves the selection clear. For a selection that fills the visible reading area, use the separate edge placement described below for touch. Reposition on scroll or resize and dismiss when the whole selection is out of view.

Use one small ivory rectangle, a 4px radius, a warm border and a subdued shadow. Give both segments the same 44px height and DM Sans semibold labels at 13px. Use the existing warm action colours, a thin divider, and dark green text for both. A small chat outline and a dotted-line icon distinguish the choices. Both start a deliberate action, so they can have equal weight. Use the filled green button for **Save mark** in the comment form.

Keep the selected words in their usual dark ink on pale blue (`#cddfed`). Apply the same colour to the saved selection preview while the menu or comment field has focus. On a wrapped selection, highlight each line of text and leave the gaps between paragraphs clear.

## Explain in chat

Once pressed, show **Sending to vivid-ibis…** beside the selection and disable repeat sends while the attempt is pending. Use the existing desk-choice delivery wording and checks. After confirmed delivery, show **Sent to vivid-ibis’s chat** by the quote and announce the receipt politely to assistive technology. The continued mark is a pale green fill (`#e3eee4`) with a small outlined chat icon. Its labelled detail can say when it was sent and name the recipient. The agent’s answer stays in its own chat.

On a confirmed failure, keep the selected quote and show a reason beside it, for example **Not delivered. Vivid-ibis is busy.** Offer **Try again** when the service knows it sent nothing. If it typed the request and couldn’t confirm delivery, say **Typed into vivid-ibis’s pane. Check the pane before retrying.** Keep the delivery state visible with the quote. Use a confirmed receipt for the green sent mark.

## Below my pay grade

Open a small inline form immediately after the paragraph containing the end of the selection. Keep the full quote visibly selected while Peter types. Use **Comment (optional)** above a two-line field with **Save mark** and **Cancel** beneath it. A short line can say **For the retro.** Cancel closes the form and leaves the passage as it was.

After saving, use a pale warm-grey fill (`#ecebe5`) with a darker dotted underline. Give the marked passage a nearby control labelled **Below my pay grade**, with the comment count when there’s one. Open the saved comment there, directly under the paragraph. The default can be collapsed. The green chat icon and the grey dotted line keep the two kinds recognisable even without colour. Keep links continuously underlined in the usual green. Leave `.is-changed-since-look` on the outer brass bezel, independent of both marks.

## Touch, keyboard and removal

At 390px, let the browser show its native selection menu and handles. Put the same two segments in a separate strip above the desk’s bottom-right controls, clear of the viewport safe area. When the selected line is low enough to collide with that strip, use the top edge of the visible viewport. Keep the controls still while Peter adjusts the handles and update the captured range once he stops. For comment entry, scroll the inline field into view above the keyboard. The static mockup shows the compact strip in flow so all four examples can be read on one page.

Keep both segments keyboard-focusable and support Escape to dismiss the actions or cancel the draft. Capture the quote and the displayed revision before moving focus. Apply a mark to that revision and show it on a later one only if Desk can locate the same passage unambiguously.

A labelled control beside each marked passage opens its details, including **Remove mark**. Removing a pay-grade mark also removes its comment from the retro. Offer Undo for that local removal. For a chat mark, say **Remove mark from paper** and keep the sent request in chat. Keep this distinct from undoing a desk action.

I’d avoid a floating comment editor, coloured flags around marked paragraphs, and any inline agent reply. I’d also keep the selection toolbar out of quoted links, inputs, and code blocks unless Peter selects ordinary prose alongside them.
