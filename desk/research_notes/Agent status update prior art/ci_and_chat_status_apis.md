# CI and chat/notification status APIs as prior art for "desk" (state as of December 2026)

Method note: every finding below comes from a page fetched on 2026-12-09. Pages were read through a summarising fetch tool, so example payloads marked "assembled" were built from the documented fields rather than copied from the page. Payloads marked "verbatim" were copied from the page.

Source key (used throughout):

- [GH-checks] https://docs.github.com/en/rest/checks/runs
- [GH-checks-beta] https://developer.github.com/changes/2018-05-07-new-checks-api-public-beta
- [GH-status] https://docs.github.com/en/rest/commits/statuses
- [GH-wfcmd] https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands
- [GH-details] https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/organizing-information-with-collapsed-sections
- [GH-summ-blog] https://github.blog/news-insights/product-news/supercharging-github-actions-with-job-summaries/
- [BK-cli] https://buildkite.com/docs/agent/v3/cli-annotate
- [BK-ann] https://buildkite.com/docs/pipelines/configure/annotations
- [GL-esc-api] https://docs.gitlab.com/api/status_checks/
- [GL-esc] https://docs.gitlab.com/user/project/merge_requests/status_checks/
- [GL-commits] https://docs.gitlab.com/api/commits/
- [SL-post] https://docs.slack.dev/reference/methods/chat.postMessage
- [SL-update] https://docs.slack.dev/reference/methods/chat.update
- [SL-blocks] https://docs.slack.dev/reference/block-kit/blocks
- [SL-plan] https://docs.slack.dev/reference/block-kit/blocks/plan-block
- [SL-task] https://docs.slack.dev/reference/block-kit/blocks/task-card-block
- [AC-uam] https://learn.microsoft.com/en-us/adaptive-cards/authoring-cards/universal-action-model
- [AC-usv] https://learn.microsoft.com/en-us/microsoftteams/platform/task-modules-and-cards/cards/universal-actions-for-adaptive-cards/user-specific-views
- [AC-actions] https://learn.microsoft.com/en-us/microsoftteams/platform/task-modules-and-cards/cards/cards-actions
- [Teams-conv] https://learn.microsoft.com/en-us/microsoftteams/platform/bots/build-conversational-capability
- [ntfy] https://docs.ntfy.sh/publish/
- [PO-api] https://pushover.net/api
- [PO-receipts] https://pushover.net/api/receipts

## 1. What are the fields of the payload? (short example per system)

### Takeaway
Every system splits the payload into a small machine-readable state (an enum such as `status`/`conclusion`/`state`/`style`/`priority`) and a human-readable body (a short title or description, plus an optional long body). The richer systems (GitHub check runs, Slack plan/task-card blocks, Adaptive Cards) add a third part: a short list of typed actions that the human can trigger.

### Cited Findings

**GitHub Checks API (check runs)**
- Create is `POST /repos/{owner}/{repo}/check-runs`. Fields: `name` (required), `head_sha` (required), `details_url`, `external_id` ("your system's reference for the run"), `status`, `started_at`, `conclusion`, `completed_at`, `output`, `actions` — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- `status` values: `queued` (default), `in_progress`, `completed`, `waiting`, `requested`, `pending`. Only GitHub Actions can set `waiting`, `requested` or `pending` — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- `conclusion` values: `action_required`, `cancelled`, `failure`, `neutral`, `success`, `skipped`, `stale`, `timed_out`. It's required when `status` is `completed` or `completed_at` is set; setting a conclusion sets status to `completed`; only GitHub can set `stale` — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- `output` object: `title` (required), `summary` (required, Markdown, max 65,535 chars), `text` (Markdown, max 65,535 chars), `annotations[]`, `images[]` — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- Annotation fields: `path`, `start_line`, `end_line`, `annotation_level` (`notice` | `warning` | `failure`), `message` (max 64 KB) are required; optional `start_column`, `end_column`, `title` (max 255 chars), `raw_details` (max 64 KB). Max 50 annotations per request — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- Image fields: `alt`, `image_url` (required), `caption` — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- `actions[]`: up to 3 buttons; each needs `label` (max 20 chars), `description` (max 40 chars), `identifier` (max 20 chars) — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- Example (assembled from the documented fields, not verbatim):
  ```json
  {
    "name": "lint",
    "head_sha": "ce587453ced02b1526dfb4cb910479d431683101",
    "status": "completed",
    "conclusion": "action_required",
    "external_id": "run-42",
    "details_url": "https://example.com/runs/42",
    "output": {
      "title": "2 issues need a decision",
      "summary": "Two files failed formatting.",
      "text": "## Details\n...",
      "annotations": [
        {"path": "README.md", "start_line": 2, "end_line": 2,
         "annotation_level": "warning", "message": "Check spelling."}
      ]
    },
    "actions": [
      {"label": "Fix", "description": "Apply the formatter", "identifier": "fix_format"}
    ]
  }
  ```

**GitHub commit statuses**
- `POST /repos/{owner}/{repo}/statuses/{sha}` with `state` (required: `error` | `failure` | `pending` | `success`), `target_url`, `description` ("a short description"), `context` (case-insensitive label, default `default`) — [GH-status](https://docs.github.com/en/rest/commits/statuses)
- Example (field values as given on the page):
  ```json
  {"state": "success",
   "target_url": "https://example.com/build/status",
   "description": "The build succeeded!",
   "context": "continuous-integration/jenkins"}
  ```
  — [GH-status](https://docs.github.com/en/rest/commits/statuses)

**GitHub Actions job summaries**
- There's no JSON payload. A step appends GitHub Flavored Markdown to the file named by `$GITHUB_STEP_SUMMARY`; each step gets its own file, and all step summaries are combined into one job summary on the run page — [GH-wfcmd](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)
- Example (verbatim): `echo "### Hello world! :rocket:" >> $GITHUB_STEP_SUMMARY` — [GH-wfcmd](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)
- Separate annotation commands exist: `::notice`, `::warning`, `::error` with `title`, `file`, `line`, `endLine`, `col`, `endColumn`, e.g. `echo "::warning file=app.js,line=1,col=5,endColumn=7,title=YOUR-TITLE::Missing semicolon"` — [GH-wfcmd](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)

**Buildkite annotations**
- CLI: `buildkite-agent annotate [body] [options]`. Options: `--context` (max 100 chars), `--style` (`success` | `info` | `warning` | `error`; `default` when omitted), `--append`, `--priority` (1 to 10, higher shows first, default 3), `--scope` (`build` default, or `job`), `--job` — [BK-cli](https://buildkite.com/docs/agent/v3/cli-annotate), [BK-ann](https://buildkite.com/docs/pipelines/configure/annotations)
- REST: `POST /v2/organizations/{org}/pipelines/{pipeline}/builds/{number}/annotations` with JSON `body`, `style`, `context`. GraphQL: `buildAnnotate` mutation (`buildID`, `body`, `style`, `context`) and `jobAnnotate` — [BK-ann](https://buildkite.com/docs/pipelines/configure/annotations)
- Examples (verbatim): `buildkite-agent annotate --style "info" --context "my-context" "Message"` and `cat annotation.md | buildkite-agent annotate --style "warning"` — [BK-ann](https://buildkite.com/docs/pipelines/configure/annotations), [BK-cli](https://buildkite.com/docs/agent/v3/cli-annotate)

**GitLab external status checks**
- GitLab sends a merge request webhook payload (`object_kind: "merge_request"`, with `user`, `project`, `object_attributes`, `labels`, `changes`, `repository`, and an `external_approval_rule` of `id`, `name`, `external_url`) to the external service — [GL-esc-api](https://docs.gitlab.com/api/status_checks/)
- The service answers with `POST /projects/:id/merge_requests/:merge_request_iid/status_check_responses` with `sha` (HEAD of the source branch), `external_status_check_id`, and `status` (`pending` | `passed` | `failed`) — [GL-esc-api](https://docs.gitlab.com/api/status_checks/)
- The response payload carries no body text, title or link: it's only the three-value status — [GL-esc-api](https://docs.gitlab.com/api/status_checks/)

**GitLab commit statuses**
- `POST /projects/:id/statuses/:sha` with `state` (required: `pending` | `running` | `success` | `failed` | `canceled` | `skipped`), `name` or `context` (default `default`), `ref`, `target_url` (max 255 chars), `description` (max 255 chars), `coverage` (float), `pipeline_id` — [GL-commits](https://docs.gitlab.com/api/commits/)
- Response attributes: `allow_failure`, `author`, `coverage`, `created_at`, `description`, `finished_at`, `id`, `name`, `ref`, `sha`, `started_at`, `status`, `target_url` — [GL-commits](https://docs.gitlab.com/api/commits/)

**Slack chat.postMessage / chat.update / Block Kit**
- `chat.postMessage` requires `channel`; optional `text` (fallback when `blocks` is used), `blocks`, `attachments`, `markdown_text` (max 12,000 chars; not combinable with `blocks` or `text`), `metadata` (`event_type`, `event_payload`), `thread_ts`, `reply_broadcast`, `username`/`icon_url`/`icon_emoji` (need `chat:write.customize`) — [SL-post](https://docs.slack.dev/reference/methods/chat.postMessage)
- The response has `ok`, `channel`, `ts`, and a `message` object. Verbatim response excerpt: `{"ok": true, "channel": "C123ABC456", "ts": "1503435956.000247", "message": {...}}` — [SL-post](https://docs.slack.dev/reference/methods/chat.postMessage)
- Block types listed in December 2026: actions, alert, auth provider, card, carousel, container, context, context actions, data table, data visualization, divider, file, header, image, input, layout, markdown, plan, rich text, section, table, task card, video. Max 50 blocks per message, 100 in modals and Home tabs — [SL-blocks](https://docs.slack.dev/reference/block-kit/blocks)
- `plan` block: `type: "plan"`, `title` (plain text, required), `tasks` (required, up to 50 task cards with unique `task_id`), `block_id`. Messages only — [SL-plan](https://docs.slack.dev/reference/block-kit/blocks/plan-block)
- `task_card` block: `task_id`, `title`, `status` (`in_progress` | `complete` | `error`), optional `details` (one `rich_text`), `output` (one `rich_text`), `sources` (URL elements), `icon`, `hide_title`, `block_id` — [SL-task](https://docs.slack.dev/reference/block-kit/blocks/task-card-block)
- Example (assembled from documented fields, not verbatim):
  ```json
  {"channel": "C123ABC456",
   "text": "Migration: 1 of 2 tasks done",
   "blocks": [
     {"type": "plan", "title": "Migration",
      "tasks": [
        {"task_id": "t1", "title": "Write schema", "status": "complete"},
        {"task_id": "t2", "title": "Backfill rows", "status": "in_progress"}
      ]}
   ]}
  ```

**Microsoft Adaptive Cards**
- A card is JSON with `$schema`, `type: "AdaptiveCard"`, `version`, `body[]` (elements such as `TextBlock`, `Input.Text`, `ActionSet`), `actions[]`, and optionally `refresh` and `originator` — [AC-uam](https://learn.microsoft.com/en-us/adaptive-cards/authoring-cards/universal-action-model)
- Action types in Teams: `Action.Execute` (sends data to the bot; recommended), `Action.Submit` (labelled legacy; "prefer `Action.Execute` for new projects"), `Action.OpenUrl`, `Action.ShowCard` (shows a nested card), `Action.ToggleVisibility` (shows or hides elements) — [AC-actions](https://learn.microsoft.com/en-us/microsoftteams/platform/task-modules-and-cards/cards/cards-actions)
- `Action.Execute` properties: `verb`, `data`, `title`, `iconUrl`, `style`, `fallback`, `requires`; introduced in schema version 1.4 — [AC-uam](https://learn.microsoft.com/en-us/adaptive-cards/authoring-cards/universal-action-model)
- Example (verbatim):
  ```json
  {
    "type": "AdaptiveCard",
    "version": "1.5",
    "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
    "actions": [
      {"type": "Action.Execute", "title": "Submit Feedback",
       "data": {"action": "submit_feedback"}},
      {"type": "Action.OpenUrl", "url": "https://adaptivecards.microsoft.com",
       "title": "Learn More"}
    ]
  }
  ```
  — [AC-actions](https://learn.microsoft.com/en-us/microsoftteams/platform/task-modules-and-cards/cards/cards-actions)

**ntfy**
- JSON publish fields (POST to the server root): `topic` (required), `message`, `title`, `tags` (string array), `priority` (1 to 5), `actions`, `click`, `attach`, `markdown` (bool), `icon`, `filename`, `delay`, `timezone`, `email`, `call`, `sequence_id` — [ntfy](https://docs.ntfy.sh/publish/)
- Example (assembled from the page's described example and field table, not verbatim):
  ```json
  {"topic": "mytopic",
   "title": "Low disk space alert",
   "message": "Disk space is low at 5.1 GB",
   "tags": ["warning", "cd"],
   "priority": 4,
   "click": "https://example.com/",
   "sequence_id": "disk-alert",
   "actions": [{"action": "view", "label": "Admin panel", "url": "https://example.com/admin"}]}
  ```

**Pushover**
- `POST https://api.pushover.net/1/messages.json` with `token`, `user`, `message` (required); optional `title`, `url`, `url_title`, `priority` (-2 to 2), `sound`, `timestamp`, `html`, `monospace`, `ttl`, `attachment`, `device`; emergency-only `retry`, `expire`, `callback`, `tags` — [PO-api](https://pushover.net/api)
- Limits: message 1024 chars, title 250, URL 512, URL title 100, one attachment of max 5 MB — [PO-api](https://pushover.net/api)
- Example (verbatim body): `token=azGDORePK8gMaC0QOYAMyEEuzJnyUi&user=uQiRzpo4DXghDmr9QzzfQu27cmVRsG&device=droid4&title=Backup+finished+-+SQL1&message=Backup+of+database+%22example%22+finished+in+16+minutes.` — [PO-api](https://pushover.net/api)

### Inferences
- The recurring shape is "state enum + one-line title + medium summary + long detail". GitHub check runs make it explicit with three sized fields (`title`, `summary`, `text`), which maps directly onto desk's "lead with the main point, hide detail".
- Slack's `plan`/`task_card` blocks are the closest existing data shape to desk's "TODO progress": a titled list of tasks with a per-task status enum and optional detail and output.
- None of the payloads has a first-class "author/agent name" field except Slack (`username`, which needs an extra scope) and the implicit app identity in GitHub. For desk, the agent signature has to be an explicit field.

### Gaps
- I didn't fetch per-field limits for Slack section, header and actions blocks, or the button element schema; the blocks index page doesn't list them.
- I didn't fetch the adaptivecards.microsoft.com schema reference, so the `Action.ShowCard` and `Action.ToggleVisibility` property lists (`card`, `targetElements`) aren't confirmed here.
- Backstage (or similar dashboards) wasn't researched; I found no source within the call budget.

## 2. How does create vs update/replace work? What's the idempotency or replace key?

### Takeaway
There are two families. "Server-assigned ID" systems (GitHub check runs, Slack `ts`, Teams activity ID, Buildkite annotation UUID for deletes) return an ID on create that the client must store to update later. "Client-chosen key" systems (GitHub/GitLab commit status `context`, Buildkite `--context`, ntfy `sequence_id`) let the publisher send the same call repeatedly and the latest one wins for that key. Pushover has no update at all.

### Cited Findings

- **GitHub check runs:** update is `PATCH /repos/{owner}/{repo}/check-runs/{check_run_id}`; all body fields are optional and match create, except `head_sha`. Annotations sent on update are appended, not replaced — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- **GitHub check runs:** `external_id` is the publisher's own reference; it's stored on the run but the update endpoint is keyed by `check_run_id` — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- **GitHub check runs:** a check suite can hold up to 1000 check runs with the same name; beyond that GitHub deletes older ones (reported from GitHub docs via search summary) — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- **GitHub commit statuses:** there's no update call. Each POST creates a new status; the combined status uses the latest status per `context`. There's a limit of 1000 statuses per SHA and context — [GH-status](https://docs.github.com/en/rest/commits/statuses)
- **GitHub commit statuses:** the combined state is `failure` if any context reports `error` or `failure`, `pending` if there are no statuses or any context is pending, `success` if the latest status for every context is `success` — [GH-status](https://docs.github.com/en/rest/commits/statuses)
- **GitHub job summaries:** within a step, `>>` appends and `>` overwrites the step's file; deleting the file removes the summary. Once a step completes, its summary is uploaded and later steps can't change it — [GH-wfcmd](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)
- **Buildkite:** running `annotate` again with the same `--context` replaces that annotation's body; `--append` appends to the existing body instead; omitting the body and passing `--style` changes only the style — [BK-cli](https://buildkite.com/docs/agent/v3/cli-annotate)
- **Buildkite:** removal is `buildkite-agent annotation remove --context "<context>"` or REST `DELETE .../annotations/{annotation.uuid}`; GraphQL can't remove — [BK-ann](https://buildkite.com/docs/pipelines/configure/annotations)
- **GitLab external status checks:** the key is the tuple (merge request, `external_status_check_id`, `sha`). A response for a SHA that isn't the current source branch HEAD gets `409 Conflict`. A status can be set at any time without waiting for the webhook — [GL-esc](https://docs.gitlab.com/user/project/merge_requests/status_checks/)
- **GitLab external status checks:** `POST .../status_checks/:external_status_check_id/retry` re-sends the merge request state for a failed check; it returns 422 "External status check must be failed" otherwise — [GL-esc-api](https://docs.gitlab.com/api/status_checks/)
- **GitLab commit statuses:** the status is attached to a pipeline: existing pipelines are searched first, otherwise a new pipeline with source `external` is created. A concurrent update for the same SHA/ref returns 409 — [GL-commits](https://docs.gitlab.com/api/commits/)
- **Slack:** `chat.update` requires `channel` and `ts` (the timestamp returned by `chat.postMessage`). Only the posting user/bot can update its message. Ephemeral messages can't be updated — [SL-update](https://docs.slack.dev/reference/methods/chat.update)
- **Slack partial-update rules:** omitting `blocks` and `text` keeps the previous blocks; sending `text` without `blocks` removes the blocks; an empty `blocks` array removes them; omitting `attachments` or `metadata` keeps them, and an empty array/object removes them; omitting `link_names` or `parse` resets them to defaults — [SL-update](https://docs.slack.dev/reference/methods/chat.update)
- **Slack:** bot messages never show the "(edited)" label, and updates made with `blocks` don't show it either — [SL-update](https://docs.slack.dev/reference/methods/chat.update)
- **Slack:** `chat.postMessage` documents no idempotency key; rate limit is about 1 message per second per channel. `chat.update` is Tier 3 (50+ per minute) — [SL-post](https://docs.slack.dev/reference/methods/chat.postMessage), [SL-update](https://docs.slack.dev/reference/methods/chat.update)
- **Slack plan/task blocks:** `block_id` should be new on each update of a message. During streaming, `task_display_mode: "plan"` on `chat.startStream` shows task updates as a plan, and `plan_update` chunks on `chat.appendStream` change the plan title — [SL-plan](https://docs.slack.dev/reference/block-kit/blocks/plan-block), [SL-task](https://docs.slack.dev/reference/block-kit/blocks/task-card-block)
- **Adaptive Cards (Teams):** three update routes. (1) The bot's response to an `Action.Execute` invoke can be a new card (`statusCode: 200`, `type: "application/vnd.microsoft.card.adaptive"`) that replaces the current one. (2) A `refresh` property holding an `Action.Execute` and `userIds` makes the client fetch a fresh card when it's displayed. (3) A bot message update replaces the base card for everyone — [AC-uam](https://learn.microsoft.com/en-us/adaptive-cards/authoring-cards/universal-action-model), [AC-usv](https://learn.microsoft.com/en-us/microsoftteams/platform/task-modules-and-cards/cards/universal-actions-for-adaptive-cards/user-specific-views)
- **Adaptive Cards (Teams):** the message ID returned on send is what's used to update or delete the message later; if text and an attachment are sent in one activity, Teams splits it and no message ID is returned — [Teams-conv](https://learn.microsoft.com/en-us/microsoftteams/platform/bots/build-conversational-capability)
- **Adaptive Cards refresh limits:** max 60 `userIds`; without `userIds` the user gets a manual Refresh option (Teams auto-refreshes for everyone only in conversations of 60 or fewer members); refresh triggers only if the last card is older than a minute; the client caches the 50 latest user-specific cards per user — [AC-usv](https://learn.microsoft.com/en-us/microsoftteams/platform/task-modules-and-cards/cards/universal-actions-for-adaptive-cards/user-specific-views), [AC-uam](https://learn.microsoft.com/en-us/adaptive-cards/authoring-cards/universal-action-model)
- **Adaptive Cards:** a bot can't return a new card when processing `Action.Submit`, which is why `Action.Submit` as a fallback gives "a degraded experience" — [AC-uam](https://learn.microsoft.com/en-us/adaptive-cards/authoring-cards/universal-action-model)
- **ntfy:** publishing a new message with the same sequence ID makes clients replace the old notification. The server doesn't edit stored messages; it appends a new message, so history is kept. The ID can be the `id` returned by an earlier publish or a client-chosen string, set by URL (`POST /<topic>/<sequence_id>`), `X-Sequence-ID` header (aliases `Sequence-ID`, `SID`), `sequence-id` query parameter, or `sequence_id` JSON field — [ntfy](https://docs.ntfy.sh/publish/)
- **ntfy:** `PUT /<topic>/<sequence_id>/clear` (alias `/read`) emits `message_clear`, marking it read and dismissing it; `DELETE /<topic>/<sequence_id>` emits `message_delete`, removing it from the drawer and the client database. A deleted sequence can be revived by publishing again with the same ID — [ntfy](https://docs.ntfy.sh/publish/)
- **Pushover:** the API page describes no way to update, edit or replace a sent message. The only after-the-fact controls are for emergency messages: poll a `receipt`, cancel retries by receipt, or cancel by `tags` (`cancel_by_tag`); `ttl` auto-deletes a message after N seconds — [PO-api](https://pushover.net/api), [PO-receipts](https://pushover.net/api/receipts)

### Inferences
- For a local single-user tool where agents may crash and restart, the client-chosen key model (Buildkite `--context`, ntfy `sequence_id`, commit-status `context`) is simpler than the server-ID model: the agent doesn't need to persist an ID between calls, and "create" and "update" are the same call.
- ntfy and GitHub commit statuses are both "append a new record, display the latest per key". That gives history for free, which is useful for desk if Peter wants to see how a status changed.
- Slack's partial-update rules (omit keeps, empty removes, some fields reset to defaults) are a source of surprises. Buildkite's rule is easier to state: same context replaces the whole body unless `--append` is given.
- Buildkite's "omit body, pass style" call shows a useful split: state can change without re-sending the content.

### Gaps
- GitLab's docs page doesn't say explicitly whether a repeated commit status POST with the same `name` updates the existing job or creates a new one.
- The Teams page for update/delete of bot messages redirected to the general conversations page, so the exact REST call for updating an activity isn't confirmed here.
- Slack's docs for `task_update` chunks and `chat.stopStream` weren't fetched.

## 3. How is rich content expressed? Are collapsible sections (`<details>`) supported?

### Takeaway
CI systems accept Markdown with a sanitised HTML subset, and `<details>`/`<summary>` works in GitHub Markdown and in Buildkite annotations. Chat and push systems don't accept HTML documents: Slack and Adaptive Cards use typed JSON blocks (with their own show/hide mechanisms), ntfy accepts basic Markdown, and Pushover accepts five inline HTML tags.

### Cited Findings

- **GitHub check runs:** `output.summary` and `output.text` are Markdown, each up to 65,535 chars; images are passed as structured `images[]` and annotations as structured `annotations[]` — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- **GitHub Markdown:** `<details>` with `<summary>` gives a collapsed section; adding `open` shows it expanded by default; Markdown (headings, images, code blocks) works inside it — [GH-details](https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/organizing-information-with-collapsed-sections)
- **GitHub job summaries:** GitHub Flavored Markdown; 1 MiB limit per step (exceeding it fails the upload and creates an error annotation but doesn't change the step's status); max 20 step summaries shown per job; summaries are isolated per step so malformed Markdown in one can't break another; secrets are masked — [GH-wfcmd](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)
- **GitHub job summaries:** the launch blog post is at [GH-summ-blog](https://github.blog/news-insights/product-news/supercharging-github-actions-with-job-summaries/); third-party guides recommend wrapping verbose output in `<details>` in step summaries (search-result summary of a January 2026 tutorial) — [oneuptime](https://oneuptime.com/blog/post/2026-01-30-github-actions-step-summary/view)
- **GitHub Actions logs:** `::group::{title}` ... `::endgroup::` makes an expandable entry in the log — [GH-wfcmd](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)
- **Buildkite:** body is CommonMark with GitHub Flavored Markdown extensions, max 1 MiB. Not supported: syntax highlighting, task lists, user mentions, auto-links to issues/PRs/commits — [BK-ann](https://buildkite.com/docs/pipelines/configure/annotations)
- **Buildkite HTML allowlist:** `span`, `div`, `p`, `a`, `img`, `pre`, `code`, `table`, `details`, `summary`, `h1`-`h6`, list elements. `script`, `style`, `iframe` and other tags are stripped; inline styles are removed; `class` is limited to an allowlist (a Basscss v8 subset: alignment, border, flexbox, margin, padding, typography, colours, buttons) — [BK-ann](https://buildkite.com/docs/pipelines/configure/annotations)
- **Buildkite:** `<details>`/`<summary>` is supported, collapsed by default, `<details open>` starts expanded — [BK-ann](https://buildkite.com/docs/pipelines/configure/annotations)
- **Buildkite:** fenced blocks marked `term` or `terminal` render ANSI colours (max 10 per annotation); images and files from the build are embedded with `artifact://` URLs — [BK-ann](https://buildkite.com/docs/pipelines/configure/annotations)
- **GitLab:** external status check responses carry no content; commit statuses carry a `description` (max 255 chars) and `target_url` only — [GL-esc-api](https://docs.gitlab.com/api/status_checks/), [GL-commits](https://docs.gitlab.com/api/commits/)
- **Slack:** content is `blocks` (typed JSON) or `markdown_text` (max 12,000 chars), with `text` as the notification fallback (recommended max 4,000 chars; over 40,000 is truncated) — [SL-post](https://docs.slack.dev/reference/methods/chat.postMessage), [SL-update](https://docs.slack.dev/reference/methods/chat.update)
- **Slack:** by December 2026 the block list includes `markdown`, `table`, `data table`, `data visualization` (pie, bar, area, line charts), `card`, `carousel`, `container`, `layout`, `alert`, `plan`, `task card` alongside the older section/header/context/actions/image blocks — [SL-blocks](https://docs.slack.dev/reference/block-kit/blocks)
- **Slack:** the blocks index doesn't describe any generic collapsible block. `task_card` has separate `details` and `output` rich-text fields, but the page doesn't say whether they're collapsed — [SL-blocks](https://docs.slack.dev/reference/block-kit/blocks), [SL-task](https://docs.slack.dev/reference/block-kit/blocks/task-card-block)
- **Adaptive Cards:** progressive disclosure is done with actions rather than markup: `Action.ShowCard` "displays a nested card when selected" and `Action.ToggleVisibility` "shows or hides card elements dynamically" — [AC-actions](https://learn.microsoft.com/en-us/microsoftteams/platform/task-modules-and-cards/cards/cards-actions)
- **Teams messages:** pictures up to 1024x1024 px and 1 MB (PNG, JPEG, GIF; no animated GIFs) — [Teams-conv](https://learn.microsoft.com/en-us/microsoftteams/platform/bots/build-conversational-capability)
- **ntfy:** Markdown is opt-in (`X-Markdown: true`, `Content-Type: text/markdown`, or JSON `markdown: true`); supports emphasis, links, images, code blocks, headings, lists, blockquotes, horizontal rules. Tags that match emoji short codes are turned into emojis in front of the title. Attachments: by upload (15 MB max and 3-hour expiry on ntfy.sh) or external URL via `attach`; messages over 4,096 bytes are turned into attachments — [ntfy](https://docs.ntfy.sh/publish/)
- **Pushover:** with `html=1` only `<b>`, `<i>`, `<u>`, `<font color>`, `<a href>` are supported; `monospace=1` is the alternative and can't be combined with `html`. Formatting is stripped from notification previews. One image attachment per message — [PO-api](https://pushover.net/api)

### Inferences
- Buildkite annotations are the closest prior art to desk's content model: an HTML/Markdown body with a tag allowlist, `<details>` for hidden detail, no scripts, no inline styles, and a fixed class allowlist for layout. Desk is single-user and local, so the sanitising matters less for security, but an allowlist still keeps agent output visually consistent.
- GitHub's `title` / `summary` / `text` split enforces "main point first" structurally; Buildkite and job summaries leave it to the author. If desk wants agents to reliably lead with the main point, a separate required short field (like `output.title`) is more dependable than a convention inside one HTML blob.
- Push systems (ntfy, Pushover) keep the body small and plain and rely on `click`/`url` to link to the full report. That suggests a split for desk: the notification carries the headline, and the link opens the full HTML status.

### Gaps
- I found no official GitHub page that lists the exact HTML tags allowed in job summaries or check-run Markdown; `<details>` support in job summaries is from third-party guides and from GitHub's general Markdown docs, not from the job-summary docs themselves.
- Whether Slack `markdown` blocks or `markdown_text` render any collapsible syntax isn't documented on the pages I read.

## 4. How is "needs human action" or urgency signalled?

### Takeaway
Three mechanisms recur: a dedicated state value (GitHub `action_required`, GitLab `pending` blocking a merge), a severity or priority scale (Buildkite `style` + `priority`, ntfy 1-5, Pushover -2..2), and action buttons that call back to the publisher (GitHub `actions`, Slack buttons, `Action.Execute`, ntfy `http` actions). Only Pushover's emergency priority tracks whether the human has acknowledged.

### Cited Findings

- **GitHub check runs:** `conclusion: "action_required"` is a distinct outcome next to `failure`, `neutral`, etc. `actions[]` (max 3 buttons) are shown after the run completes; a click sends a `check_run.requested_action` webhook to the app with the button's `identifier` — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- **GitHub check runs vs statuses:** the 2018 announcement contrasts them: commit statuses "allow for a simple pass or fail state", check runs can conclude as success, failure, neutral, cancelled, timed_out or action_required — [GH-checks-beta](https://developer.github.com/changes/2018-05-07-new-checks-api-public-beta)
- **GitHub commit statuses:** only `error`, `failure`, `pending`, `success`; no action buttons; a `target_url` link is the only route to more — [GH-status](https://docs.github.com/en/rest/commits/statuses)
- **GitHub Actions annotations:** three levels, `notice`, `warning`, `error` — [GH-wfcmd](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)
- **Buildkite:** `--style` (`success`, `info`, `warning`, `error`) sets the visual severity, and `--priority` (1-10, default 3) sets the display order with higher first. There are no callback buttons; the Basscss `btn` classes style links only — [BK-cli](https://buildkite.com/docs/agent/v3/cli-annotate), [BK-ann](https://buildkite.com/docs/pipelines/configure/annotations)
- **GitLab external status checks:** `pending` is the default; a check pending for more than two minutes fails; merges are blocked only if "Status checks must succeed" is enabled; a failed check has a Retry control in the merge request widget, which polls every few seconds while checks are pending — [GL-esc](https://docs.gitlab.com/user/project/merge_requests/status_checks/)
- **Slack:** interactivity comes from an `actions` block holding interactive elements, and `context actions` for feedback and icon buttons; the `alert` block displays alerts, warnings and informational messages. After a click, the app updates the message by its `ts` to reflect the new state — [SL-blocks](https://docs.slack.dev/reference/block-kit/blocks), [SL-update](https://docs.slack.dev/reference/methods/chat.update)
- **Slack task cards:** `status` is `in_progress`, `complete` or `error`; there's no "waiting on human" value — [SL-task](https://docs.slack.dev/reference/block-kit/blocks/task-card-block)
- **Adaptive Cards:** `Action.Execute` sends an `adaptiveCard/action` invoke with `value.action` (`verb`, `data` merged with input values) and `value.trigger` (`automatic` for refresh, `manual` for a click). The typical refresh use case named in the docs is an approval request that should stop prompting once approved — [AC-uam](https://learn.microsoft.com/en-us/adaptive-cards/authoring-cards/universal-action-model)
- **Adaptive Cards:** actions have a `style` (the example uses `positive`), `isEnabled`, and `conditionallyEnabled` (button disabled until a required input is filled) — [AC-actions](https://learn.microsoft.com/en-us/microsoftteams/platform/task-modules-and-cards/cards/cards-actions)
- **ntfy priorities:** 5 max/urgent (long vibration bursts, pop-over), 4 high (long vibration, pop-over), 3 default (short vibration and sound), 2 low (no sound or vibration, hidden until the drawer is pulled down), 1 min (no sound, shown under "Other notifications") — [ntfy](https://docs.ntfy.sh/publish/)
- **ntfy actions:** up to three per notification: `view` (open URL), `broadcast` (Android intent), `http` (send an HTTP request, default POST, with `headers` and `body`), `copy` (copy a value). Each can set `clear` to dismiss the notification after the action — [ntfy](https://docs.ntfy.sh/publish/)
- **Pushover priorities:** -2 no notification (badge only on iOS); -1 no sound or vibration; 0 normal (downgraded to -1 in quiet hours); 1 high, bypasses quiet hours and is shown in red; 2 emergency, repeats every `retry` seconds (min 30) until acknowledged or `expire` (max 10,800 s), capped at 50 retries — [PO-api](https://pushover.net/api)
- **Pushover acknowledgement:** an emergency send returns a `receipt`. `GET /1/receipts/{receipt}.json` returns `acknowledged`, `acknowledged_at`, `acknowledged_by`, `acknowledged_by_device`, `last_delivered_at`, `expired`, `expires_at`, `called_back`, `called_back_at`. An optional `callback` URL is POSTed on acknowledgement. Receipts can be polled for up to a week, at most once every 5 seconds — [PO-receipts](https://pushover.net/api/receipts)

### Inferences
- "Blocked on the human" is best modelled as a state value, separate from severity. GitHub separates `action_required` from `failure`; Buildkite separates `style` from `priority`. Slack's task status enum lacks such a value, which is a gap desk can avoid by having an explicit "needs Peter" state.
- Small caps on actions are consistent across systems (GitHub 3, ntfy 3). A status that needs a decision should offer a few named choices, not a form.
- The callback shape is consistent: the button carries an opaque identifier chosen by the publisher (`identifier`, `verb` + `data`, ntfy `http` body), and the publisher then replaces the status. For desk, an agent could poll or receive the chosen identifier and then post a replacement status.
- Pushover's receipt (acknowledged yes/no, when, by which device) is the only acknowledgement model found. Desk could record "seen/acknowledged" per status so an agent can tell whether Peter has read a blocking update.

### Gaps
- The Slack button element schema (`action_id`, `value`, `style: primary|danger`, `confirm`) and the `block_actions` interaction payload weren't fetched, so they aren't cited here.
- I didn't confirm how GitHub's UI visually presents `action_required` compared with `failure`.

## 5. What's widely regarded as good or bad about the design?

### Takeaway
I found little independent critique within the call budget; most points below are limitations that the official docs state themselves. The documented pain points are: write access restricted to app identities (GitHub checks), states too coarse (commit statuses, GitLab external checks), fragmented action models that forced a redesign (Adaptive Cards), partial-update rules with surprising defaults (Slack), and no update path at all (Pushover).

### Cited Findings

- **GitHub check runs (limitation):** only GitHub Apps can create check runs; OAuth apps and classic personal access tokens can't create or update them. GitHub's docs point non-App tools to commit statuses instead — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- **GitHub check runs (limitation):** annotations are capped at 50 per request and are append-only on update, so a large or corrected set needs many requests; GitHub Actions is limited to 10 warning and 10 failure annotations per step — [GH-checks](https://docs.github.com/en/rest/checks/runs)
- **GitHub check runs (strength, per GitHub):** richer outcomes than pass/fail, line-level annotations, and requested actions were the stated reasons for introducing the Checks API over statuses — [GH-checks-beta](https://developer.github.com/changes/2018-05-07-new-checks-api-public-beta)
- **GitHub commit statuses (limitation):** four states, a short description, one link; history is capped at 1000 statuses per SHA and context, after which creation fails with a validation error — [GH-status](https://docs.github.com/en/rest/commits/statuses)
- **GitHub job summaries (limitation):** a summary is frozen once its step completes, and removing sensitive content afterwards requires deleting the whole workflow run — [GH-wfcmd](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)
- **GitHub job summaries (strength):** per-step isolation means malformed Markdown in one step can't break the others, and exceeding the size limit doesn't fail the job — [GH-wfcmd](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)
- **Buildkite (limitation):** REST deletion needs the annotation UUID, which "isn't shown in the Buildkite interface" and must be found by listing; GraphQL can't remove annotations; task lists and syntax highlighting aren't supported in annotation Markdown — [BK-ann](https://buildkite.com/docs/pipelines/configure/annotations)
- **GitLab external status checks (limitations stated by GitLab):** Ultimate tier only; configured per project; a two-minute pending timeout; the widget is informational; "GitLab cannot guarantee that the external status checks are properly processed by the related external service" — [GL-esc](https://docs.gitlab.com/user/project/merge_requests/status_checks/)
- **Slack (limitation):** `chat.update` resets `link_names` and `parse` to defaults if omitted, and sending `text` alone silently removes existing blocks. `metadata` is visible to anyone in the workspace. Slack may sanitise content so the stored message can differ from what was sent — [SL-update](https://docs.slack.dev/reference/methods/chat.update), [SL-post](https://docs.slack.dev/reference/methods/chat.postMessage)
- **Slack (limitation, vendor claim):** a third-party vendor blog (April 2025) says some Block Kit limits are soft (Slack truncates silently) and some are hard (the API returns an error). This is a vendor's characterisation, not Slack's — [LithoBlocks](https://lithoblocks-site.pages.dev/blog/slack-block-kit-limits)
- **Adaptive Cards (design problem stated by Microsoft):** "different hosts started supporting different action models and this led to fragmentation"; `Action.Execute` was created to replace both `Action.Submit` (bots) and `Action.Http` (Outlook Actionable Messages) — [AC-uam](https://learn.microsoft.com/en-us/adaptive-cards/authoring-cards/universal-action-model)
- **Adaptive Cards (limitation):** auto-refresh is capped at 60 users because unconditional refresh "would result in many concurrent calls to the bot, which would not scale"; older clients need an `Action.Submit` fallback and some only honour `fallback` inside an `ActionSet` — [AC-uam](https://learn.microsoft.com/en-us/adaptive-cards/authoring-cards/universal-action-model)
- **Adaptive Cards (documentation state):** Microsoft labels the Teams card-actions page "legacy" and points to the Adaptive Cards documentation hub at adaptivecards.microsoft.com; `Action.Submit` is labelled a legacy action type — [AC-actions](https://learn.microsoft.com/en-us/microsoftteams/platform/task-modules-and-cards/cards/cards-actions)
- **ntfy (strength):** updates are append-only on the server with replace-on-client, so history stays intact, and the sequence ID can be chosen by the client — [ntfy](https://docs.ntfy.sh/publish/)
- **Pushover (limitation):** no update or replace of a sent message is documented; the message body is capped at 1024 chars — [PO-api](https://pushover.net/api)

### Inferences
- The designs that hold up best for "replace in place" are those where the publisher names the slot (Buildkite `context`, ntfy `sequence_id`, status `context`). The designs that cause friction either need a stored server ID (Slack `ts`, check run ID) or have field-by-field merge rules (Slack `chat.update`).
- Whole-document replace is simpler to reason about than partial update. Slack's rules and GitHub's append-only annotations both make it hard to know what the human currently sees.
- Systems that started with coarse states (commit statuses) were later supplemented with richer ones (check runs). Desk should start with a state enum that includes "in progress", "done", "failed" and "needs human", and keep free-form detail in the body.
- Adaptive Cards' history is a warning against letting each consumer define its own action semantics. For desk, a single callback contract (an identifier posted back to the agent) is enough.

### Gaps
- I found no independent engineering blog posts that critique the GitHub Checks API, Buildkite annotations, or Block Kit; two searches returned only official docs and vendor marketing. The "good or bad" points above are therefore mostly self-documented limitations plus my inferences, not community consensus.
- Backstage and similar dashboards weren't covered.
- No source was found on developer complaints about Slack lacking collapsible sections.
