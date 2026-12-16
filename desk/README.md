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

## For agents

- [Posting a status update](docs/posting-a-status-update.md): `desk post`,
  what to write and the format.
- [Saying which pull requests you're autonomerging](docs/autonomerging.md):
  `desk autonomerge`.

## More

- [How the desk behaves](docs/how-the-desk-behaves.md): everything on the
  page, from the sections to undo and the history.
- [Configuration](docs/configuration.md): `~/.config/desk.yaml`.
- [How it's built](docs/how-its-built.md): the layers, the database, and
  [the API](docs/api.md).

## Test it

```console
$ bun install --cwd diffweb   # one-off: the type checker is diffweb's
$ poe desk-test               # builds, type-checks, runs pytest
```

The tests of the page itself (`tests/test_desk_browser.py`) drive Chromium, and
skip without it: `uv run playwright install chromium` installs it.
