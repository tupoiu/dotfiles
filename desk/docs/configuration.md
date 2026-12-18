# Configuration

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
desk choices, kicks and "Explain in chat" (the other, which has no setting, is that the pane still holds
the agent session that posted). A choice, a kick, or a request to explain, is typed into an agent's pane only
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
