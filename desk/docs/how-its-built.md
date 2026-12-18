# How it's built

The backend holds the logic; the page draws what it's given.

| Layer | Files | Job |
| --- | --- | --- |
| API | `app.py`, `cli.py`, `__main__.py`, `config.py` | HTTP routes, `desk post`, `desk history` and `desk autonomerge`, loading config and wiring |
| Business logic | `service.py`, `papers.py`, `history.py`, `marking.py`, `statusdoc.py`, `notedoc.py` | What a post or a saved note does, where each paper sits and how it reads, how the history is counted, where marked text is and drawing it into the HTML, parsing status documents and notes |
| Storage and sources | `store.py`, `prsource.py`, `delivery.py` | One SQLite file; pull requests from diffweb's HUD API; a choice, a kick, or a request to explain marked text, typed into its agent's pane through herdr |
| Shared | `domain.py`, `markdownhtml.py`, `cleanhtml.py` | The things on the desk, as every layer talks about them; the markdown renderer and the HTML cleaner |
| Page | `web/desk.ts`, `static/desk.css`, `templates/desk.html` | Draws the desk at each look (`POST /api/look`), holds what `GET /api/desk` answers every 5 seconds until the update button is pressed, and sends actions |

desk asks diffweb's HTTP API for the pull requests, and imports diffweb's
config to find its address. diffweb doesn't import desk, or know of it.

The pull requests are stored as they were last fetched (`pr_snapshot`), each
with what the HUD said of it: when it became ready, its last activity, whether
it needs a reply, the worktree on its branch, its reviews and CI. So a desk
that's started again draws them before its first fetch.

The database's schema is the list of migration scripts in `store.py`
(`_MIGRATIONS`), and SQLite's `PRAGMA user_version` says how many of them a
database has had. Starting desk runs the ones it hasn't had, each in one
transaction. To change the schema, add a script to the end of the list and
never edit one that's already there: a database that has had it won't run it
again.

The API is in [api.md](api.md).
