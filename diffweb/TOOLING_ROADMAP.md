# Tooling roadmap

Feedback on the tools you use to work on diffweb - `poe diffweb-test`,
`poe diffweb`, `poe diffweb-shot`, `poe fetch-diffweb-assets`, the fixtures,
the node render harness.

**If you used them, add an entry before you hand work back.** Say plainly
whether each tool helped, and what would have helped more. A tool nobody
complains about is either perfect or unused, and the second is far more likely.
Negative entries are the valuable ones; "worked fine" is worth writing only when
the tool did something specific for you.

This is about the *tools*, not the app. Product ideas go in `ROADMAP.md`.

Format - one entry per session, newest first:

```markdown
## YYYY-MM-DD - what you were doing
- `tool` - helped / did not help. What happened, concretely.
- **Improve:** the change that would have saved you the time.
```

---

## 2026-11-25 - shot.ts can drive the page (Claude)

- `shot.ts` - gained the flags asked for on 2026-10-14, 11-17 and 11-18:
  `--click`, `--wait`, `--selector`, `--script FILE`, `--width`,
  `--timeout` and `--no-shot`. It now shoots the light scheme only; there
  is no `--theme`. It also prints each page's load time and cuts
  a full-page shot at four screens. One session (flame map, skeleton, base
  picker) wrote about 27 throwaway Playwright scripts, and one
  of those dropped four of five worktrees through a shell-quoting slip; paths
  as arguments and a `--script` that returns JSON replace both.
- The "ran past two minutes" in the 11-18 entry was shot.ts itself: its 4s
  wait for a diff page's chevrons passed `{ timeout }` as the function's
  argument rather than its options, so every catalog shot waited the full 30s
  default for chevrons that never come. Fixed, and the wait only runs on `/w/`.
- Trying it on pj-render-all-config: the page stopped answering for over 30s
  while it drew a 75k-line generated YAML file, so `--timeout` named it and
  moved on. That is the app being slow, not the tool. **Improve:** the diff
  page could hold back drawing a file that large until it is opened.

## 2026-11-18 - catalog load time, catalog profiles (Claude)

- `/profiles` - did not help at first: it only timed the diff path, and the
  slow page was the catalog. What found the cost was a scratch script that
  wrapped `subprocess.run` and summed time per git subcommand. It showed one
  `for-each-ref --merged` (~200ms in a repo with ~7k refs) per worktree on
  every load. That script's per-stage and slowest-worktree view is now the
  "catalog loads" table.
- `poe diffweb-shot -- --port N / /profiles` - helped once trimmed to the page
  I wanted. With four shots against a ~1s catalog on the real config, it ran
  past two minutes and died on the last one ("Target page, context or browser
  has been closed") rather than reporting which page was slow.
  **Improve:** a per-page timeout that names the page, and print the load time
  of each shot so the tool doubles as a crude timing check.
- Mutation-checking the cache tests by hand (break the key with `sed`, rerun)
  - helped: it showed that a HEAD-less key passed every test until a test
  switched branch without moving a ref. `addopts = "-n 6"` makes
  `-p no:xdist` fail with "unrecognized arguments: -n". Use `-n0` instead.

## 2026-11-17 - flame map (Claude)

- `poe diffweb-test` - helped, twice over: a bun test with real numbers caught
  "3 small entrys" in a hover, and a second showed my first test of the shared
  projects box could not fail (four equal projects are 25% each, so nothing
  would ever have merged). Writing the test to fail without the fix first is
  worth the minute.
- Playwright on a real multi-project branch - this is what found the two real
  problems, neither of which a test would: the levels control was crushed to
  9px by the profiling page's `.seg` class, and on a branch touching 33
  projects 26 of them were two-line manifest bumps, each a full-size box, which
  pushed the diff off the screen. **Improve:** app.css is one global sheet, so
  class names collide silently; prefixing per page (`.prof-seg`) or a lint for
  a class defined twice would catch it.
- Stopping a background `diffweb --port N` with `pkill -f "diffweb --port N"`
  also kills the shell running the command, since its own command line
  matches. **Improve:** `poe diffweb` could write a pid file, or take a
  `--stop`.

## 2026-11-17 - skeleton view (Claude)

- `wt switch -c` - helped: a worktree of my own, so another session's
  uncommitted edits never mixed with mine. A fresh worktree has neither
  `node_modules` nor `static/vendor`, and `poe diffweb-typecheck` then fails
  with "tsc: command not found", which reads like a broken toolchain.
  **Improve:** have `diffweb-typecheck` and `diffweb-build` say "run `bun
  install --cwd diffweb` and `poe fetch-diffweb-assets` first" when they are
  missing.
- `poe diffweb-test` - helped; the extraction rules are pure functions, so nine
  pytest cases and four bun cases ran in under two seconds, and one endpoint
  test over a three-commit repo covered the git side (renames, the index,
  untracked files) for the cost of a second more.
- Playwright - helped, with a hand-written script again: `shot.ts` cannot tick
  a box, click a name or wait for an element, and the full-page shot of a
  43-file branch is too tall to read. The script had to sit inside `diffweb/`
  to find the project's playwright (see the entry below).
  **Improve:** `shot.ts --selector <css> --click <css>`, which would have
  replaced the script.

## 2026-11-17 - stacked-branch base picker (Claude)

- `poe diffweb-test` / `world` fixture - helped, and found a real flaw: three
  unrelated tests failed because the fixture's `other` worktree is a child of
  `feature` that `feature` later moved past, which is exactly the case the new
  heuristic cannot tell from a parent. The fixture now branches `other` off
  master.
- `bun diffweb/shot.ts` - did not help here. On a 1,400-file stacked branch it
  took a full-page shot 147,043px tall, which reads as a coloured stripe. A
  hand-written script that shot only `.controls` and drove the picker (cancel
  a prompt, enter a bad ref) was what showed the clipped select. A script kept
  in the scratchpad also cannot import playwright: bun resolves a different
  cached copy without a browser, so it had to be copied into `diffweb/` to run.
  **Improve:** a `--selector <css>` flag to shoot one element, and cap a
  full-page shot at a few viewports.

## 2026-11-12 - stale lazy loads on live reload; first kept browser test

### From Claude

- The API through `TestClient` - did not help find the bug. Every response was
  correct; the fault was two renders running at once in the page.
- Throwaway Playwright script with `page.route` slowing the per-file loads -
  helped: it showed the duplicates on the first run. Slow loads alone were not
  enough to start a race; it also needed live reload during a load.
- `tests/test_diffweb_browser.py` (new) - holds a response with `page.route` and
  `route.fetch()`, then lets it go, so the race is the same on every run, with
  no wait for the 2s live reload poll. Checked to fail on the old page script.
  **Improve:** each kept check needs the same in-process server and the same
  module-scoped browser. Move them into a `conftest.py` once a second browser
  test file exists.
- `pkill -f "diffweb --port"` killed the shell that ran it again (exit 144), as
  the 2026-10-14 entry says. `kill $(pgrep -f "python -m diffweb --port N")`
  works.

## 2026-10-14 - own diff renderer and expand-context buttons
- A Playwright script in the scratchpad that clicks the expanders, toggles
  side-by-side and appends to a file for live reload - helped most. It found
  the one real bug (expansions gone for a moment after every redraw, because
  the file text was fetched again) and a clipped button in side-by-side.
  `poe diffweb-shot` only loads pages, so it could not see either.
  **Improve:** a `--script FILE` flag on `shot.ts` that runs steps against the
  page before each screenshot, so these scripts live in the repo.
- A second server on port 8799 with its own config, killed by its saved PID -
  helped, and no `pkill` by pattern.
- `bun test` with the vendored UMD bundles `require()`d into `globalThis` -
  helped: the renderer is tested against the same jsdiff and highlight.js the
  page loads, with no DOM. The old `render_order.ts` route through Python is
  slow to write against; the new tests are plain `bun test`.
- A sub-agent porting diff2html's parser tests from a clone, told to write
  expectations from git's format and not from our output - helped. It found two
  diff2html inputs whose hunk counts are wrong.

## 2026-10-12 - packaging diffweb for `uv tool install`
- `uv tool install` into an `env -i HOME=<tmp>` shell - helped most. It is the
  only check that shows what a colleague gets: no bun, no dotfiles venv, a
  different Python (3.11). It found that hatch's `only-include` takes no globs,
  so the first wheel had no `app.py`. **Improve:** a `poe diffweb-wheel-check`
  that builds the wheel from `git ls-files` into a temp dir, installs it like
  this and hits `/healthz`.
- `poe diffweb-shot` - helped against the installed copy. But `--base URL` is
  not a flag, and it went to the default port without a complaint.
  **Improve:** reject flags it does not know.
- `monkeypatch.delenv(raising=False)` on an unset variable records nothing,
  so the env vars that `apply_args` set leaked into later tests (10 failures
  far from the cause). **Improve:** nothing in the tool; the tests now set,
  then delete.

## 2026-10-07 - the HUD (`/hud`)

- `gh api graphql` by hand, before writing any code - helped most. Probing
  the two queries against live data settled the design: three aliased searches
  in one request (~1.3s), details by node id (~2.5s for 20 PRs, so they are
  worth lazy loading), and the fact that re-requested reviewers already sit in
  `reviewRequests`. Pass the body with `--input`; zsh globs `-f ids[]=...`.
- `poe diffweb-test` - helped; a fake `gh` written as a Python script that
  routes on the query text made the GraphQL layer as testable as `gh pr list`.
- `poe diffweb-typecheck` - caught a clash that the bundle never shows: page
  scripts without an import/export share one global scope under `tsc`.
- `poe diffweb-shot` - helped; read the PNGs and the columns of each per-repo
  table did not line up, which no test would catch. But a catalog over ~30 real
  worktrees takes longer than its page timeout, so a run of `/hud /` dies
  half-way. **Improve:** a `--timeout` flag, or shoot only the paths given.
- A second instance for real data - a `pkill -f "python -m diffweb"` to restart
  it also matched the shell that ran it. **Improve:** keep the PID (`$!`) and
  kill that; never kill by pattern while `poe diffweb-dev` may be running.
- `poe diffweb-dev`'s reload - a config change needs a restart, and touching a
  `.py` file to force one hung the server for minutes: the old worker waits
  for every open connection to close, and an open worktree tab's SSE stream
  never closes. The port stays open, so requests hang instead of failing.
  **Improve:** pass `timeout_graceful_shutdown` to uvicorn, or end the SSE
  loop on shutdown.

## 2026-10-07 - page scripts from JavaScript to TypeScript (bun)
- `poe diffweb-shot` - helped, once it ran. Chromium would not start: two
  libraries (`libnss3`, `libnspr4`) were missing, and the script said only
  "could not launch". `ldd` on the binary named them at once. It also took the
  value of `--out` for a page path, because both start with `/`, and so
  screenshotted a 404 - fixed. It runs under bun now, unchanged otherwise.
- `poe diffweb-test` - helped. The six remerge tests that fail on git 2.34 now
  skip with a reason, so a red run here means something.
- No tool drove the page's *behaviour*: shot only takes pictures. I wrote a
  throwaway playwright script to press every shortcut, tick reviews, click the
  scopes and sort the catalog. Two of its "failures" were its own state (focus
  left on a checkbox; a review tick left in the state DB by the previous run).
- **Improve:** `shot.ts` could print the `ldd` "not found" lines when the launch
  fails. A checked-in `interact.ts` (fresh state DB, `localStorage.clear()`,
  blur before each key) would make the behaviour check one command.

## 2026-10-06 - the non-test diff (*hide tests*)
- `poe diffweb-test` - helped, 6s. The same five `remerge` tests still fail
  because this machine's git is 2.34 and `--remerge-diff` arrived in 2.36. I
  ran them on a `git archive` of HEAD to prove that, which a skip would have
  made unnecessary. A test that only asserts "empty" passes trivially on that
  git, so I had to give the new remerge test a positive check first.
  **Improve:** skip on `git --version` < 2.36, as the 2026-09-22 entry asked.
- `poe diffweb-shot` - did not help much. `libnss3`/`libnspr4` were missing
  again; the `apt-get download` + `dpkg -x` + `LD_LIBRARY_PATH` recipe from the
  2026-09-16 entry worked first time. Then `--out` was read as a page again (4
  bogus errors), and the full-page PNGs are 95,000px tall, so they read as a
  thin stripe. With no PIL or ImageMagick on the box, a viewport shot meant a
  throwaway Playwright script in `diffweb/`, which also did the checkbox and
  `t` key checks. **Improve:** a `--viewport` (no `fullPage`) flag, a
  `--check <css>` flag, and the `--out` fix.
- Picking the worktree for a second instance - `curl / | grep /w/ | head -1`
  picked a *different* worktree (a linked one sorts first), and its diff looked
  so wrong that I suspected the new code. The id is
  `sha1(path)[:12]`. **Improve:** let `shot.mjs` take a worktree path and
  work out the id itself.

## 2026-09-16 - images in diffs

- `poe diffweb-test` / `world` fixture - helped. A helper that commits, renames,
  stages and dirties a png on top of `world` gave every end of a range a picture
  to fetch, and the suite ran in six seconds. Five remerge tests fail on this
  machine regardless (git 2.34, no `--remerge-diff`); it took a clean worktree
  at HEAD to prove that was not me.
  **Improve:** skip the remerge tests when `git --version` is below 2.36, with
  the reason in the skip message.
- `poe diffweb-shot` - helped once it ran, and caught the real bug: in
  side-by-side the image pane was squeezed into a third column, which no test
  would ever have seen. Getting it to run cost more than the feature. Chromium
  needed `libnss3`/`libnspr4`, `sudo` wants a password, so the fix was
  `apt-get download libnss3 libnspr4`, `dpkg -x` into the scratchpad and
  `LD_LIBRARY_PATH` - no root needed. Then `--out <dir>` was read as a *page
  path* because it starts with `/`, producing two bogus 404 "page errors".
  **Improve:** skip the values of `--out`/`--port` when collecting paths; print
  the no-sudo library recipe alongside the `--with-deps` one; a `--select`
  flag and a way to set `localStorage` (side-by-side lives there) would have
  saved a throwaway Playwright script, which also had to live *inside*
  `diffweb/` because ESM ignores `NODE_PATH`.
- `poe diffweb` with a throwaway `DIFFWEB_CONFIG` - helped; same boilerplate
  complaint as every previous entry. Also: `pkill -f "python -m diffweb"` kills
  the shell that runs it, because that shell's own command line matches.

## 2026-09-10 - remerge diff for merge commits

- `poe diffweb-test` / the `world` fixture - helped. Building a `merged` fixture
  on top of `world` (a conflicting side branch, `git merge` asserted to fail,
  then a hand-written resolution) took a few lines and gave every gitio and API
  test a real conflict to bite on. Tests were written first and all nine failed
  for the right reason before any implementation existed.
- `tests/render_order.cjs` - helped, unexpectedly. It was built for the
  `-+-+` ordering bug, but "does diff2html swallow git's `remerge CONFLICT`
  header line?" is the same question shape, and answering it without a browser
  was one shell pipe. Now pinned as a test.
- `poe diffweb-shot` - helped; both readings in both themes for free.
  **Improve:** `--out /abs/path` is parsed as a page to screenshot, because
  every argv starting with `/` is a path. It produced two 404 "page errors" and
  a PNG of the 404 page named after my output directory. Consume option values
  before filtering for paths. Also, it cannot tick a checkbox, so the *true
  diff* state had to be put in the URL partly so the tool could reach it - a
  fine outcome, but a `--click <css>` flag would have been the direct route.
- Running a second instance - same boilerplate as last time (temp YAML,
  `DIFFWEB_CONFIG`, background `uv run`, poll `/healthz`, compute the worktree
  id by hand with sha1). `--port`/`--roots` flags and a `--print-ids` are still
  the improvement. Stopping it afterwards was also fiddly: the `uv run` parent
  and the python child need killing separately, and the fish/bash `pkill`
  returned 144 on a pattern that matched itself. Worse: `pkill -f diffweb` also
  took down the real instance on :8765, which nobody noticed until the user
  asked. A throwaway instance should write a pidfile next to its config so
  stopping it is `kill (cat pid)`, never a pattern match.

## 2026-08-28 - range shortcuts (working tree / whole branch / last commit / unpushed / staged)

- `poe diffweb-test` - helped. 2.7s for 109 tests, and it caught a `str`/`Path`
  slip in my own new test within seconds of writing it. The vendored assets were
  already present, so the silent-skip problem from the last entry did not bite.
- `poe diffweb-shot` - helped for "are there console errors", did not help for
  "does the new toolbar row look right". The whole-page PNG of a diffweb
  worktree is 1440x86205, which downscales to an unreadable ribbon: the toolbar
  I had just built was about two pixels of it. I wrote a throwaway Playwright
  script to shoot `.topbar` in both schemes and in each of the three new states,
  which is exactly the `--select` flag the previous session asked for.
  **Improve:** `--select <css>` is now requested twice. Add it. A `--click <css>`
  (or a repeatable `--step`) would have covered the rest, since what I needed to
  see was three *states* of one element, not three pages.
- `poe diffweb-shot -- --out DIR PATH` - actively misled me. `--out` was not
  consumed as a flag, so the directory was treated as a page path and shot as a
  404, and the run exited non-zero reporting "4 page errors" that were entirely
  my own arguments. The real pages in the same run were clean.
  **Improve:** reject an unknown or mis-parsed flag up front instead of
  requesting it as a URL, and never report a made-up path as a page error.
- Ad-hoc Playwright script - the `import { chromium } from 'playwright'` only
  resolves from inside `diffweb/`, so a script in a scratch directory dies with
  `ERR_MODULE_NOT_FOUND` and you copy it into the repo to run it.
  **Improve:** a documented `node --experimental-...`-free way to run a one-off,
  or just say in the README that scratch scripts belong in `diffweb/`.
- Running a second instance - the temp-YAML dance again, plus scraping
  `/w/<id>` out of the catalog HTML and then fetching six pages to find which
  opaque id was the branch I wanted.
  **Improve:** the `--port`/`--roots` flags already asked for, and let the page
  route accept a branch or worktree *name* as well as the hash.

## 2026-08-27 - writing the contributor docs, fixing a State race

- `poe diffweb-test` - helped. ~2s for 106 tests makes it cheap enough to run
  after every edit, which is how the flaky `State` test got noticed at all.
  **Improve:** four tests skip silently when `static/vendor/` is empty, so a
  fresh checkout reports 102 passing and looks complete. The task should either
  depend on `fetch-diffweb-assets` or print a loud line naming what it skipped.
- `poe diffweb-shot` - helped, but it is new and this was its first real use.
  It found the pages clean; the loop it formalises is what previously caught the
  tofu favicon and the alternating diff lines.
  **Improve:** it can only shoot whole pages. Investigating the `build.rs` hunk
  needed a hand-written script to screenshot one `.d2h-file-wrapper`. A
  `--select <css>` flag would have replaced that script, and a `--worktree
  <name>` flag would beat scraping the catalog HTML for an id.
- Playwright setup - the single biggest time sink this session. The VM was
  reprovisioned, the browser's system libraries went with it, and the failure
  surfaced as `libnspr4.so: cannot open shared object file` from deep inside a
  launch trace. Recovery needed `npx playwright install --with-deps chromium`
  and sudo.
  **Improve:** `shot.mjs` now prints that command on a launch failure, which is
  half a fix. A `poe diffweb-doctor` that checks node, playwright, the browser,
  its libraries and the vendored assets in one go, and prints exactly what to
  run, would turn a twenty-minute detour into one line.
- Running a second instance - the temp-YAML-and-`DIFFWEB_CONFIG` dance is
  copy-paste boilerplate, repeated once per feature worktree all session.
  **Improve:** let `python -m diffweb` take `--port` and `--roots` overrides so
  a throwaway instance is one command with no file.
- `poe fetch-diffweb-assets` - helped, and vendoring means the app runs offline.
  **Improve:** it re-downloads every time and verifies nothing. Skip when the
  files are already present at the pinned version, and check a hash - the whole
  UI is those bundles.
- Test fixtures (`world`, `config`) - helped. The temp git world made every
  gitio test honest, and pointing `$DIFFWEB_CONFIG` at `tmp_path` is what keeps
  the suite off real repos.
  **Improve:** isolation is per-path and manual, so each new config option that
  writes somewhere is a fresh chance to leak into `~`. A profile log already did
  exactly that. The fixture could instead force every path-shaped setting under
  `tmp_path`, and a session-scoped check could fail the run if anything appeared
  in the real state dir.

## Structural view through diff2html (2026-09-22)

- `difft --display json` - the enabler. Its `aligned_lines` is exactly the
  side-by-side layout, so synthesising a unified diff was a hundred lines, not
  a parser. Probe it with two scratch files before designing around it: the
  JSON carries no line text, and created/deleted/binary files carry nothing at
  all, which is what pushed the design to "splice into git's patch".
- `poe diffweb-test` - helped; the pure `structural.py` tests needed no difft
  and ran in a second. Five `remerge` tests fail on a pristine checkout of
  this branch too, so they are environment, not regression - but a failing
  baseline costs a detour every time. **Improve:** skip them when the local
  git lacks `--remerge-diff`, or mark them as such.
- Playwright - `libnspr4.so` missing again after a reprovision, and no sudo.
  Workaround that took three tries: run the script inside the local
  `mcr.microsoft.com/playwright:v1.60.0-noble` image with `--network host`,
  mounting `~/.cache/ms-playwright` at `PLAYWRIGHT_BROWSERS_PATH` (the image's
  own browser is a different revision from the installed npm package) and
  `diffweb/node_modules` for the import. **Improve:** `shot.mjs` should fall
  back to exactly that when the launch fails for a missing library; it also
  still cannot tick a checkbox before shooting, so a `--check <css>` flag would
  have replaced the hand-written script.
- The hosted `poe diffweb-dev` instance - helped as the place to see the real
  bug (a worktree whose new role was invisible), but `--reload` restarts on
  every edit to a `.py` file, and mid-restart the reloader holds the port while
  no worker answers, so a request hangs rather than failing. Two requests hung
  that way during this session and looked like a bug in the new code.
  **Improve:** `poe diffweb-dev` could print a line when it restarts, or the
  screenshot script could fail fast on a connect timeout instead of waiting.
- `shot.ts` with `--wait`, `--click` and `--selector` on a PR page (rendering
  its description as markdown) - one command, worked first time, and the
  element shot was exactly what needed checking. No change wanted.
