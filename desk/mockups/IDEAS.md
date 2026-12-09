# Ideas for Desk

1. **Give every request a way to close the loop.** Able-crane’s paper could say “Run `gcloud auth login` in the terminal for this task, then select ‘I’ve signed in’.” That button could prompt the agent to check again, with the same paper changing to “Checking access” and then “Tests resumed.” I’d build this round trip first because it tests whether Desk can help finish an interruption.

2. **Give each section a clear job.** Put direct requests for Peter in Needs me, review work in Reviews, and progress or external waits in Agents at work. When CI is holding up a task, the collapsed paper can say “Waiting for CI” and stay with the agent. If the next step becomes Peter’s, move the same paper to Needs me when he’s finished reading it.

3. **Keep papers still while they’re being read.** Live updates should preserve the open sheet, its scroll position, expanded details, and keyboard focus. If the agent changes its headline or asks a new question, show “Update available” on the open sheet and let Peter bring in the new version. Closed papers can refresh in place, and a small mark can show which ones changed since he last looked.

4. **Separate freshness from progress.** Track when the source last confirmed its state and when the work last changed. “Checked 40s ago · still waiting for CI” is worth showing after a long wait even if the agent has sent no new prose. Apply the two-minute target to that confirmation and reserve the stale treatment for a source that has stopped checking in.

5. **Make a mute apply to the request on the paper.** Keep the one-hour or one-day mute through routine updates and show when it expires on a narrow slip. Bring the paper forward early if it asks Peter for a materially different action, with a brief reason such as “Back because approval is now needed.” A fresh timestamp or an edited headline shouldn’t break the mute.

6. **Keep D’s materials and borrow E’s controls.** I’d start with D’s pale wood, warm sheets, and blotter, then add E’s ownership chips and a small corner control with a lightly pressed edge. Try the dark bezel only on the sheet currently being read. A quiet dot and a stable update in place can make the papers feel alive with very little hardware styling.

7. **Try a reading spot with a place to put the sheet back.** Opening a paper could lift it onto the blotter and leave a slip where it came from, so closing it returns both the paper and keyboard focus to a predictable spot. On desktop a single reading spot keeps the rest of the desk in view. On a phone, expand the paper in place and let Back restore the same spot in the list.

8. **Join papers by the work they refer to.** Brisk-otter’s update and PR #431 could each link to the other as soon as they share a PR URL, with one click between the screenshot and the diff. Start there and let Peter group loosely related papers by hand when he needs to. I’m wary of making drag-to-stack the first way to build a dossier, since a slight misdrop could change how the desk is organised.

9. **Let age fade into the background when a dependency is known.** An incoming PR can still earn the one-day and two-day marks while it’s waiting for Peter to review. An outgoing PR waiting for another reviewer can show who or what it’s waiting on, and a fresh review request after a substantive revision could start its own clock. The sticker should make it easier to decide what to pick up first.

10. **Give “below my pay grade” a concrete effect.** After marking an item, Peter could choose “collapse details like this by default” or “put these in my recap.” Start with a reversible rule for a single agent and a recognisable kind of update, such as passing test logs. If several marked items suggest the same rule, the recap can put them together for a quick decision.

11. **Dogfood it as a brief handoff before adding more sources.** Try it for a few workdays with real review requests and a couple of agent tasks, and use it to decide what to do after lunch or a long meeting. Note which papers prompted an action, which sent Peter back to a terminal or chat for missing context, and which had already been handled elsewhere. Those are good clues for deciding what Desk should pull in next.

## Second thoughts

1. **Give Peter a brake on new work.** Desk could make it easier to start enough concurrent agent tasks that Peter spends the afternoon answering questions about all of them. Try a “Pause new starts” switch that lets current work continue and holds queued tasks until he’s ready. I’d judge Desk partly by whether it helps him get an uninterrupted hour back.

2. **Treat “Needs me” as a claim the agent has to earn.** Give agents one more thing to say when they raise a request: what they can still do while they wait. If an agent needs a production credential for the final check, it might be able to finish local tests and bring a single request with the results attached. If it can proceed under a safe, reversible assumption, it can state that assumption and keep going.

3. **Give Peter one paper he writes himself.** Try a single slip at the top of the desk for “What I’m trying to finish today,” with room for a sentence and a link. Everything else arrives on someone else’s schedule, including work Peter kicked off yesterday. It would be interesting to see whether that little slip helps him choose which urgent-looking paper can wait.

4. **Keep a record of decisions that outlives the agent session.** When Peter approves a narrower fix or chooses to defer a migration, keep his reason on the paper alongside the proposal he saw. A replacement agent can pick up from that decision, and a later version can show what changed since he made it. This seems more valuable to keep over time than every progress post.

5. **Make Slack a source of context for work Desk already knows about.** I’m sceptical of turning every thread Peter touches into paperwork. Start by attaching the relevant Slack reply to an existing PR or task, with enough of the original wording to check what someone actually asked. A new paper could come from an explicit handoff such as “send to Desk” or a formal review request.
