# Agent status protocols and APIs: prior art for desk (as of 2026-12-09)

Reading notes:
- Every JSON block is marked either **quoted** (copied from the source page) or **reconstructed** (built from the source's field tables, because the page had no literal sample or the fetch didn't return it verbatim). Don't present reconstructed blocks as vendor samples.
- Two doc sites redirected during this research: `cursor.com/docs/background-agent/api/endpoints` returned a 308 to `docs.grok.com/build/agents-window/cloud-agent/api/endpoints` (page branded "Grok Build", API base still `api.cursor.com`), and `developers.openai.com/codex/cloud` returned a 308 to `learn.chatgpt.com/docs/cloud`. I couldn't confirm the reason for the Cursor/Grok branding; treat it as unverified.

## 1. Payload fields per system (with a short example)

### Takeaway
Every system reduces to the same small core: a stable id, a coarse state enum, an optional human-readable status message, timestamps, and a separate list of outputs (artifacts / activities / plan entries). The plan or TODO list is modelled as a flat array of `{content, status}` in ACP, Linear and Claude Code; A2A, MCP Tasks, Devin, Cursor, Copilot and Jules expose only a state enum plus messages.

### Cited Findings

**A2A (Agent2Agent), spec v1.0.0**
- Latest released version is `1.0.0`; earlier versions listed are `0.3.0`, `0.2.6`, `0.1.0`. The spec page shows no publication date. — [A2A spec](https://a2a-protocol.org/latest/specification/)
- `Task`: `id` (required), `contextId`, `status` (TaskStatus, required), `artifacts[]`, `history[]` (Messages), `metadata`. — [A2A spec](https://a2a-protocol.org/latest/specification/)
- `TaskStatus`: `state` (required), `message` (optional Message), `timestamp` (ISO 8601). — [A2A spec](https://a2a-protocol.org/latest/specification/)
- `TaskState` values: `TASK_STATE_UNSPECIFIED`, `TASK_STATE_SUBMITTED`, `TASK_STATE_WORKING`, `TASK_STATE_COMPLETED`, `TASK_STATE_FAILED`, `TASK_STATE_CANCELED`, `TASK_STATE_REJECTED` (these four are terminal), `TASK_STATE_INPUT_REQUIRED`, `TASK_STATE_AUTH_REQUIRED` (both "interrupted"). — [A2A spec](https://a2a-protocol.org/latest/specification/)
- In v1.0 JSON, enums serialize as their protobuf names (`"TASK_STATE_INPUT_REQUIRED"`, `"ROLE_USER"`), per the ProtoJSON section (5.5); the lowercase `"input-required"` form of earlier versions isn't defined in this version. — [A2A spec](https://a2a-protocol.org/latest/specification/)
- `Message`: `messageId` (required), `contextId`, `taskId`, `role` (`ROLE_USER` / `ROLE_AGENT`), `parts[]` (required), `metadata`, `extensions[]`, `referenceTaskIds[]`. — [A2A spec](https://a2a-protocol.org/latest/specification/)
- `Part`: exactly one of `text`, `raw` (bytes, base64 in JSON), `url`, `data` (any JSON value); plus `mediaType`, `filename`, `metadata`. — [A2A spec](https://a2a-protocol.org/latest/specification/)
- `Artifact`: `artifactId` (required, unique within a task), `name`, `description`, `parts[]` (at least one), `metadata`, `extensions[]`. — [A2A spec](https://a2a-protocol.org/latest/specification/)
- `TaskStatusUpdateEvent`: `taskId`, `contextId`, `status` (all required), `metadata`. `TaskArtifactUpdateEvent`: `taskId`, `contextId`, `artifact` (required), `append`, `lastChunk`, `metadata`. — [A2A spec](https://a2a-protocol.org/latest/specification/)
- Quoted stream event (section 6.2): `data: {"statusUpdate": {"taskId": "task-uuid", "contextId": "context-uuid", "status": {"state": "TASK_STATE_COMPLETED"}}}` — [A2A spec](https://a2a-protocol.org/latest/specification/)

**MCP (Model Context Protocol), spec revision 2026-07-28**
- The current released revision is `2026-07-28`; the previous one was `2025-11-25`. The draft changelog refers to "2026-07-28" as the most recent release. — [MCP 2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog); [MCP draft changelog](https://modelcontextprotocol.io/specification/draft/changelog)
- Progress notification, quoted:
  ```json
  {"jsonrpc":"2.0","method":"notifications/progress","params":{"progressToken":"abc123","progress":50,"total":100,"message":"Reticulating splines..."}}
  ```
  Fields: `progressToken` (string or integer, chosen by the client, sent in the request's `_meta`), `progress` (must increase), optional `total`, optional `message`; values may be floats. — [MCP progress](https://modelcontextprotocol.io/specification/2026-07-28/basic/utilities/progress)
- Tasks moved out of the core protocol into an official extension, `io.modelcontextprotocol/tasks` (SEP-2663). The redesign replaces blocking `tasks/result` with polling via `tasks/get`, adds `tasks/update` for client-to-server input, removes `tasks/list`, and lets servers return task handles without per-request opt-in. — [MCP 2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- A server returns `CreateTaskResult` (`resultType: "task"`) with `taskId`, initial status, `ttlMs`, `pollIntervalMs`. Status values: `working`, `input_required`, `completed`, `failed`, `cancelled` (the last three are terminal), plus optional status messages. On `completed` the task carries `result`; on `failed`, `error`. — [MCP Tasks overview](https://modelcontextprotocol.io/specification/2026-07-28/basic/utilities/tasks)
- All results now carry a required `resultType`: `"complete"` or `"input_required"` (SEP-2322). — [MCP 2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- MCP Apps: a tool's description carries `_meta.ui.resourceUri` pointing at a `ui://` resource; the resource is an HTML page (often bundled with JS/CSS); its `_meta.ui` can carry `csp` and `permissions`. The spec version linked from the overview is `2026-01-26` (`ext-apps/specification/2026-01-26/apps.mdx`). — [MCP Apps overview](https://modelcontextprotocol.io/extensions/apps/overview)

**AG-UI**
- Base event properties: `type`, optional `timestamp`, `rawEvent`, `metadata`; most events accept optional `subagentRunId`. — [AG-UI events](https://docs.ag-ui.com/concepts/events)
- Event families: lifecycle (`RunStarted{threadId, runId, parentRunId?, input?}`, `RunFinished{outcome?, result?}`, `RunError{message, code?}`, `StepStarted/StepFinished{stepName}`); text (`TextMessageStart{messageId, role}`, `TextMessageContent{messageId, delta}`, `TextMessageEnd`, `TextMessageChunk`); tool calls (`ToolCallStart{toolCallId, toolCallName, parentMessageId?}`, `ToolCallArgs{toolCallId, delta}`, `ToolCallEnd`, `ToolCallResult{messageId, toolCallId, content}`); state (`StateSnapshot{snapshot}`, `StateDelta{delta}`); `MessagesSnapshot{messages}`; activity (`ActivitySnapshot{messageId, activityType, content, replace?}`, `ActivityDelta{messageId, activityType, patch}`); reasoning (`Reasoning*`); subagents (`SubagentStarted/Finished/Error`); `Raw{event, source?}`; `Custom{name, value}`. — [AG-UI events](https://docs.ag-ui.com/concepts/events)
- `THINKING_*` events are deprecated in favour of `REASONING_*` and "will be removed in 1.0.0", so the protocol was still pre-1.0 when that page was written. — [AG-UI events](https://docs.ag-ui.com/concepts/events)
- Reconstructed shape (from the field tables, not a page sample): `{"type":"TEXT_MESSAGE_CONTENT","messageId":"m1","delta":"Hello"}`. — [AG-UI events](https://docs.ag-ui.com/concepts/events)

**ACP (Agent Client Protocol, Zed)**
- Plan updates are `session/update` notifications whose `params` hold `sessionId` and `update: {"sessionUpdate": "plan", "entries": [...]}`. Each entry has `content` (required), `priority` (`high` | `medium` | `low`, required), `status` (`pending` | `in_progress` | `completed`, required). — [ACP agent plan](https://agentclientprotocol.com/protocol/agent-plan)
- Newer variants: `plan_update` sends an identified plan (`planId`, type `items` or `markdown`) and agents should use it instead of `plan` when the client advertises `plan` support; `plan_removed` removes a plan by `planId`. — [ACP agent plan](https://agentclientprotocol.com/protocol/agent-plan)
- Reconstructed shape (the page's sample was too long to copy verbatim):
  ```json
  {"jsonrpc":"2.0","method":"session/update","params":{"sessionId":"sess_abc123def456","update":{"sessionUpdate":"plan","entries":[{"content":"Check for syntax errors","priority":"high","status":"pending"}]}}}
  ```
  — [ACP agent plan](https://agentclientprotocol.com/protocol/agent-plan)
- Tool calls: `sessionUpdate: "tool_call"` with `toolCallId` (required), `title` (required), `name`, `kind` (`read`, `edit`, `delete`, `move`, `search`, `execute`, `think`, `fetch`, `switch_mode`, `other`), `status` (`pending`, `in_progress`, `completed`, `failed`), `content`, `locations[{path, line?}]`, `rawInput`, `rawOutput`. Quoted field values from the page's example: `"toolCallId": "call_001"`, `"title": "Reading configuration file"`, `"kind": "read"`, `"status": "pending"`. — [ACP tool calls](https://agentclientprotocol.com/protocol/tool-calls)

**Linear agent API**
- `AgentSession` states: `pending`, `active`, `error`, `awaitingInput`, `complete`, `stale`. The agent doesn't set them; Linear derives them from the last emitted activity. — [Linear agent interaction](https://linear.app/developers/agent-interaction)
- `AgentActivity` content types an agent can emit: `thought {body}`, `elicitation {body}`, `action {action, parameter, result?}`, `response {body}`, `error {body}`. `prompt` is user-generated and agents can't create it. Created with `agentActivityCreate` (`agentSessionId` + `content`). — [Linear agent interaction](https://linear.app/developers/agent-interaction)
- Quoted examples: `"content": { "type": "thought", "body": "..." }`; `{"type": "action", "action": "Searching", "parameter": "San Francisco Weather"}` then the same with `"action": "Searched"` and a `result` string. — [Linear agent interaction](https://linear.app/developers/agent-interaction)
- Agent Plans (technology preview): `agentSession.plan` is an array of `{content, status}` with status `pending` | `inProgress` | `completed` | `canceled`. — [Linear agent interaction](https://linear.app/developers/agent-interaction)
- `externalUrls` on the session: entries `{label, url}`; a PR URL can be added there to show a PR was published. — [Linear agent interaction](https://linear.app/developers/agent-interaction)
- Timing: respond to webhooks within 5 seconds; after a `created` event, send an activity or update the external URL within 10 seconds or the session is marked unresponsive. — [Linear agent interaction](https://linear.app/developers/agent-interaction)

**Devin (v1 API)**
- `GET /v1/sessions/{session_id}` returns `session_id`, `status` (free-form string), `status_enum` (`working`, `blocked`, `expired`, `finished`, `suspend_requested`, `suspend_requested_frontend`, `resume_requested`, `resume_requested_frontend`, `resumed`), `title`, `created_at`, `updated_at`, `snapshot_id`, `playbook_id`, `tags[]`, `pull_request {url}`, `structured_output` (any JSON), `messages[]` (each with `event_id`, `message`, `timestamp`, `type`, optional `origin`, `user_id`, `username`). — [Devin API: session details](https://docs.devin.ai/api-reference/v1/sessions/retrieve-details-about-an-existing-session)

**Cursor cloud agents (Cloud Agents API v1, public beta)**
- Base `https://api.cursor.com`. Endpoints include `POST /v1/agents`, `GET /v1/agents/{id}`, `POST /v1/agents/{id}/runs` (follow-up, or `delivery: "steer"`), `GET /v1/agents/{id}/runs/{runId}/stream` (SSE), `GET /v1/agents/{id}/stream` (SSE across runs, beta), `POST .../cancel`, `GET .../artifacts`, archive/unarchive/delete. — [Cloud Agents API endpoints](https://docs.grok.com/build/agents-window/cloud-agent/api/endpoints)
- Agent status: `ACTIVE`, `IDLE`, `ARCHIVED`. Run status: `CREATING`, `RUNNING`, `WAITING_FOR_BACKGROUND_WORK` (active); `FINISHED`, `ERROR`, `CANCELLED`, `EXPIRED` (ended). Terminal runs carry `result` (final reply text); `git.branches[]` carries `repoUrl`, `branch`, `prUrl`. — [Cloud Agents API endpoints](https://docs.grok.com/build/agents-window/cloud-agent/api/endpoints)
- Quoted (trimmed) agent response: `{"id":"bc-00000000-0000-0000-0000-000000000001","name":"Add README with setup instructions","status":"ACTIVE","latestRunId":"run-00000000-0000-0000-0000-000000000001"}` — [Cloud Agents API endpoints](https://docs.grok.com/build/agents-window/cloud-agent/api/endpoints)

**Google Jules (API v1alpha)**
- `Session`: `name` (`sessions/{session}`), `id`, `prompt`, `sourceContext`, `title`, `requirePlanApproval`, `automationMode`, `createTime`, `updateTime`, `state`, `url`, `outputs[]` (e.g. pull requests). Methods: `create`, `get`, `list`, `approvePlan`, `sendMessage`. — [Jules sessions reference](https://developers.google.com/jules/api/reference/rest/v1alpha/sessions)
- `State`: `QUEUED`, `PLANNING`, `AWAITING_PLAN_APPROVAL`, `AWAITING_USER_FEEDBACK`, `IN_PROGRESS`, `PAUSED`, `FAILED`, `COMPLETED` (plus `STATE_UNSPECIFIED`). — [Jules sessions reference](https://developers.google.com/jules/api/reference/rest/v1alpha/sessions)
- `Activity`: `name`, `id`, `description`, `createTime`, `originator`, `artifacts[]`, and one of `agentMessaged{agentMessage}`, `userMessaged{userMessage}`, `planGenerated{plan}`, `planApproved{planId}`, `progressUpdated{title, description}`, `sessionCompleted{}`, `sessionFailed{reason}`. `Plan` has `id`, `steps[]`, `createTime`; `PlanStep` has `id`, `title`, `description`, `index`. — [Jules activities reference](https://developers.google.com/jules/api/reference/rest/v1alpha/sessions.activities)

**GitHub Copilot coding agent (Agent tasks REST API, public preview, `X-GitHub-Api-Version: 2026-03-10`)**
- Endpoints: `GET/POST /agents/repos/{owner}/{repo}/tasks`, `GET /agents/repos/{owner}/{repo}/tasks/{task_id}`, `GET /agents/tasks`, `GET /agents/tasks/{task_id}`. All marked public preview. — [GitHub agent tasks REST](https://docs.github.com/en/rest/agent-tasks/agent-tasks)
- Task: `id`, `name`, `url`, `html_url`, `state` (`queued`, `in_progress`, `completed`, `failed`, `idle`, `waiting_for_user`, `timed_out`, `cancelled`), `creator`, `creator_type`, `owner`, `repository`, `session_count`, `artifacts[]` (`provider: github`, `type: pull | branch`, `data`), `archived_at`, `created_at`, `updated_at`, `custom_agent`. The get-task endpoints add `sessions[]` with `id`, `name`, `task_id`, `state` (same enum), `created_at`, `updated_at`, `completed_at`, `prompt`, `head_ref`, `base_ref`, `model`, `usage`, `error{message}`. — [GitHub agent tasks REST](https://docs.github.com/en/rest/agent-tasks/agent-tasks)

**OpenAI Codex cloud**
- The Codex cloud overview page describes running tasks in the cloud and reviewing results; it documents no REST API for cloud tasks, no status enum and no JSON shape. It links to sub-pages for the Codex SDK, App Server, non-interactive mode, hooks and notifications. — [Codex cloud docs](https://learn.chatgpt.com/docs/cloud)
- A third-party Rust wrapper crate models `codex cloud list` (with a `--json` option) and `codex cloud status <TASK_ID>` CLI commands, which indicates status is reachable through the CLI; the crate page doesn't list status values. — [unified-agent-api-codex cloud.rs](https://docs.rs/unified-agent-api-codex/0.2.2/src/codex/cli/cloud.rs.html)

### Inferences
- The minimum useful desk record, judged against all of the above: `{agent, task_id, state, headline/status message, body, todos[{content, status}], updated_at, links[]}`. Linear's `externalUrls {label, url}` and Copilot's `artifacts` show that "links to the PR/branch" is a first-class field in the hosted products.
- Jules' `progressUpdated {title, description}` is the closest prior art to desk's "lead with the main point, hide the detail" shape: a short title plus a longer description per update.
- ACP is the only one with a per-entry `priority`; nobody else found it necessary.

### Gaps
- A2A v1.0.0 publication date not found on the spec page.
- Codex cloud: no official documentation of a task status object or enum was found; the `codex cloud` CLI output fields are unverified. I didn't fetch the Codex SDK / app-server pages, so their thread/turn/item event shapes (including any plan or todo item type) aren't covered here.
- Devin: only the v1 endpoint was read; whether a newer API version changes the session object wasn't checked.
- MCP Apps: I didn't confirm the resource MIME type or the `ui/*` method names from the spec text; the overview only says the app/host dialect uses JSON-RPC with `ui/`-prefixed methods such as `ui/initialize`.
- Cursor: the `statusChange` webhook payload wasn't read; the endpoints page says webhooks are "coming soon" for v1.

## 2. How updates are expressed: replace vs append vs delta, and the key

### Takeaway
Three patterns exist. (1) Replace-whole-object keyed by id (ACP plan, Linear plan, AG-UI snapshots, MCP task notifications, all polling REST APIs). (2) Append-only log of immutable events (Linear activities, Jules activities, Devin messages, AG-UI text deltas). (3) Patch deltas (AG-UI JSON Patch; ACP tool-call partial merge). Every TODO/plan list found uses full replacement, never per-item patches.

### Cited Findings
- **ACP plan**: full replacement. "The Agent must send the full list of entries" on each update and the client must replace the current plan entirely; with `plan_update`, replacement is scoped to the matching `planId`; an empty `entries` array empties the plan. Key: `sessionId` (+ `planId`). — [ACP agent plan](https://agentclientprotocol.com/protocol/agent-plan)
- **ACP tool calls**: partial merge keyed by `toolCallId`. In `tool_call_update` every field except `toolCallId` is optional and only changed fields are sent; but `content` replaces the whole array, and omitting or nulling `name` / `rawInput` / `rawOutput` leaves the old value (so they can't be cleared). — [ACP tool calls](https://agentclientprotocol.com/protocol/tool-calls)
- **Linear plan**: full replacement via `agentSessionUpdate`; "You cannot update the status of one item alone". `externalUrls` replaces the whole array, with `addedExternalUrls` / `removedExternalUrls` for incremental changes. — [Linear agent interaction](https://linear.app/developers/agent-interaction)
- **Linear activities**: append; `ephemeral: true` (only on `thought` and `action`) makes an activity display temporarily and be replaced by the agent's next activity. Session state is derived from the last activity. Key: `agentSessionId`. — [Linear agent interaction](https://linear.app/developers/agent-interaction)
- **A2A**: status is replaced by each `TaskStatusUpdateEvent` (keyed by `taskId` + `contextId`); artifacts are keyed by `artifactId`, and `append: true` means "the content of this artifact should be appended to a previously sent artifact with the same ID", `lastChunk: true` marks the final chunk. — [A2A spec](https://a2a-protocol.org/latest/specification/)
- **A2A delivery**: polling (`GetTask`), streaming (`SendStreamingMessage`, `SubscribeToTask`; the first event on subscribe is the current `Task`; multiple concurrent streams per task allowed), or push notifications (HTTP POST of `StreamResponse` payloads to a client webhook configured with `TaskPushNotificationConfig {url, token, authentication, taskId}`). A `StreamResponse` holds exactly one of `task`, `message`, `statusUpdate`, `artifactUpdate`. — [A2A spec](https://a2a-protocol.org/latest/specification/)
- **MCP progress**: a monotonically increasing counter keyed by `progressToken`, sent on the response stream of the request it relates to (not on the `subscriptions/listen` stream). — [MCP progress](https://modelcontextprotocol.io/specification/2026-07-28/basic/utilities/progress); [MCP 2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- **MCP Tasks**: polling `tasks/get` by `taskId` is the default; servers can push `notifications/tasks` through `subscriptions/listen`, and "each notification carries the full task state". Clients should persist task ids so polling resumes after a restart. — [MCP Tasks overview](https://modelcontextprotocol.io/specification/2026-07-28/basic/utilities/tasks)
- **MCP transport (2026-07-28)**: protocol-level sessions and `Mcp-Session-Id` were removed, the `initialize` handshake was removed (stateless; each request carries version and capabilities in `_meta`), and SSE resumability (`Last-Event-ID`) was removed — a broken stream loses the in-flight request and the client must re-issue it. — [MCP 2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- **AG-UI**: append for `TextMessageContent` / `ToolCallArgs` / `ReasoningMessageContent` (concatenate deltas by `messageId` / `toolCallId`); full replace for `StateSnapshot` (frontends should replace, not merge), `MessagesSnapshot`, `ActivitySnapshot` (`replace` defaults to true; with `replace: false` it's ignored if the message already exists); RFC 6902 JSON Patch for `StateDelta` and `ActivityDelta`, with a fresh snapshot requested on divergence. Keys: `threadId`, `runId`, `messageId`, `toolCallId`, `stepName`, `subagentRunId`. — [AG-UI events](https://docs.ag-ui.com/concepts/events)
- **Jules**: activities are exposed only through `get` and `list` (no create/update/delete in the reference); session `state` is read from the session resource. The reference doesn't state immutability. — [Jules activities reference](https://developers.google.com/jules/api/reference/rest/v1alpha/sessions.activities)
- **Cursor**: an agent has many runs; follow-up is a new run (`POST /v1/agents/{id}/runs`), which returns `409 agent_busy` if a run is active unless `delivery: "steer"` is used (returns 202 with `steered` or `queued`). Live output is an SSE stream per run or per agent. — [Cloud Agents API endpoints](https://docs.grok.com/build/agents-window/cloud-agent/api/endpoints)
- **Copilot**: a task has `sessions[]`; state is read by polling the task endpoints. — [GitHub agent tasks REST](https://docs.github.com/en/rest/agent-tasks/agent-tasks)
- **Devin**: poll `GET /v1/sessions/{id}`; `messages[]` is a list of events with `event_id` and `timestamp`. — [Devin API: session details](https://docs.devin.ai/api-reference/v1/sessions/retrieve-details-about-an-existing-session)

### Inferences
- A two-level key is the norm: a long-lived container (A2A `contextId`, AG-UI `threadId`, Cursor agent, Copilot task, Linear session) and a unit of work inside it (A2A task, AG-UI run, Cursor run, Copilot session). Desk's "agent name + task id" matches this.
- For a status card that should always show the current truth, the prior art supports idempotent full replacement (PUT) of the card plus full replacement of the TODO array. Patch deltas appear only where token-level streaming matters (AG-UI), which desk doesn't need.
- Linear's "ephemeral" activity is a cheap way to get "current step" text without growing a history; desk can get the same effect by replacing the headline on each PUT and optionally keeping prior versions server-side.
- MCP 2026-07-28 removing sessions and stream resumption weakens MCP as a channel for pushing a long-lived status feed; the protocol now pushes that state into task handles and polling.

### Gaps
- Whether Jules activities are strictly append-only isn't stated in the reference.
- A2A doesn't state in the text I read what happens to an existing artifact when an update arrives with the same `artifactId` and `append` false/omitted (presumably replacement, but that's not sourced).

## 3. How rich content is expressed (markdown, HTML, UI resources, images)

### Takeaway
Markdown strings are the default everywhere; typed "parts"/"content blocks" carry files and images; HTML appears only in MCP Apps (a sandboxed iframe fed by a `ui://` resource) and through AG-UI/A2A's generic typed payloads. No surveyed protocol has agents post free-form HTML as the status body, so desk's HTML-first body is unusual and needs its own sanitising or sandboxing decision.

### Cited Findings
- **A2A**: content is a list of `Part`s, each exactly one of `text`, `raw`, `url`, `data`, with `mediaType` and `filename` available on all part types; artifacts are named, described lists of parts. — [A2A spec](https://a2a-protocol.org/latest/specification/)
- **MCP Apps**: servers return interactive HTML that the host renders in a sandboxed iframe; the app can't access the parent DOM, cookies or storage; all app-host communication is JSON-RPC over `postMessage`; external origins must be declared in `_meta.ui.csp`; the host can preload the UI resource before the tool is called and push tool results into it. — [MCP Apps overview](https://modelcontextprotocol.io/extensions/apps/overview)
- **MCP Apps client support**: Claude, Claude Desktop, VS Code GitHub Copilot, Microsoft 365 Copilot, Goose, Postman, MCPJam, Archestra.AI. Hosts can render apps with `@mcp-ui/client` (MCP-UI) or the SDK's App Bridge. — [MCP Apps overview](https://modelcontextprotocol.io/extensions/apps/overview)
- **MCP Apps positioning**: the overview says a regular web app "might be simpler" if the use case doesn't benefit from context preservation, bidirectional data flow, host integration and sandboxing; it lists "real-time monitoring" dashboards as a fit. — [MCP Apps overview](https://modelcontextprotocol.io/extensions/apps/overview)
- **MCP tools**: `structuredContent` may now be any JSON value (SEP-2106). — [MCP 2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- **ACP**: tool-call `content` items are `content` (standard content blocks "like text, images, or resources"), `diff` (`path`, `oldText`, `newText`), `terminal` (`terminalId`), or `session` (`sessionId`). `plan_update` supports a `markdown` plan type as well as `items`. — [ACP tool calls](https://agentclientprotocol.com/protocol/tool-calls); [ACP agent plan](https://agentclientprotocol.com/protocol/agent-plan)
- **Linear**: Markdown is supported in activity `body` fields and in action `result`; a plain Linear URL in the Markdown becomes a mention. — [Linear agent interaction](https://linear.app/developers/agent-interaction)
- **AG-UI**: `ActivitySnapshot` carries an `activityType` (e.g. `"PLAN"`, `"SEARCH"`) and a free-form `content` that the frontend renders per type; `Custom{name, value}` is the extension point. — [AG-UI events](https://docs.ag-ui.com/concepts/events)
- **Jules**: activity artifacts are `changeSet` (`gitPatch` with `unidiffPatch`, `baseCommitId`, `suggestedCommitMessage`), `media` (`data` base64, `mimeType`), `bashOutput` (`command`, `output`, `exitCode`). — [Jules activities reference](https://developers.google.com/jules/api/reference/rest/v1alpha/sessions.activities)
- **Devin**: `structured_output` is any JSON value on the session. — [Devin API: session details](https://docs.devin.ai/api-reference/v1/sessions/retrieve-details-about-an-existing-session)
- **Claude Code mods** render a tree of typed elements (`Box`, `Text`, `Button`, `Code`, `Input`, `Select`, `Svg`, `Image`, `Raster`, `Link`) rather than HTML, with limits such as 100,000 characters of text per tree and 131,072 characters per `Svg` source. — [Claude Code mods reference](https://code.claude.com/docs/en/plugins/mods/reference.md)

### Inferences
- The typed-activity approach (AG-UI `activityType`, Jules artifact union, ACP `diff`/`terminal`) exists so the client controls rendering. Desk goes the other way (agent controls rendering via HTML). The MCP Apps security model (sandboxed iframe, CSP allow-list, no parent access) is the relevant precedent for how to display agent-authored HTML safely, even for a single-user local tool, because agent output can include content derived from untrusted web pages or repos.
- An `<details>`-based HTML body gives "main point first, detail collapsed" without any protocol support; a structured alternative is Jules-style `{title, description}` plus Markdown.

### Gaps
- MCP elicitation's current schema (form vs URL mode fields) wasn't read directly; only the changelog's description of the changes was.
- I didn't verify how the OpenAI Apps SDK relates to MCP Apps as of this date.

## 4. How "blocked, needs human" is signalled

### Takeaway
Almost every system has a dedicated non-terminal state for it, separate from failure: `input-required` (A2A, MCP), `awaitingInput` (Linear), `waiting_for_user` (Copilot), `AWAITING_USER_FEEDBACK` / `AWAITING_PLAN_APPROVAL` (Jules), `blocked` (Devin). Several split it by reason (input vs auth vs approval). The question itself travels as a message attached to that state, sometimes with a response schema or a fixed option list.

### Cited Findings
- **A2A**: `TASK_STATE_INPUT_REQUIRED` ("requires additional user input to proceed") and `TASK_STATE_AUTH_REQUIRED` are "interrupted" states; the question is in `status.message`; the client continues by sending a new message with the same `taskId` and `contextId`; a blocking send returns when the task reaches an interrupted state. — [A2A spec](https://a2a-protocol.org/latest/specification/)
- **MCP (2026-07-28)**: server-initiated requests (`elicitation/create`, `sampling/createMessage`, `roots/list`) are replaced by the Multi Round-Trip Requests pattern: the server returns an `InputRequiredResult` (`resultType: "input_required"`) with `inputRequests`, and the client retries the original request with `inputResponses`. `notifications/elicitation/complete` and the URL-mode `elicitationId` were removed; servers correlate via `requestState`. — [MCP 2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- **MCP Tasks**: a task moves to `input_required`, `tasks/get` returns an `inputRequests` map, and the client answers with `tasks/update` (`inputResponses`). — [MCP Tasks overview](https://modelcontextprotocol.io/specification/2026-07-28/basic/utilities/tasks)
- **AG-UI**: no separate event; `RunFinished` carries `outcome: {type: "interrupt", interrupts: [...]}`. An `Interrupt` has `id`, `reason` (core values `tool_call`, `input_required`, `confirmation`), optional `message`, `toolCallId`, `responseSchema` (JSON Schema), `expiresAt`, `metadata`, `subagentRunId`. The client resumes with a new run whose input has a `resume` array of `{interruptId, status: "resolved" | "cancelled", payload?}`; a resume must address every open interrupt. — [AG-UI events](https://docs.ag-ui.com/concepts/events); [AG-UI interrupts](https://docs.ag-ui.com/concepts/interrupts)
- Quoted AG-UI interrupt:
  ```json
  {"id":"int-abc123","reason":"tool_call","message":"Send email to a@b.com with subject 'Hi'?","toolCallId":"tc-001","responseSchema":{"type":"object","properties":{"approved":{"type":"boolean"}},"required":["approved"]}}
  ```
  — [AG-UI interrupts](https://docs.ag-ui.com/concepts/interrupts)
- **ACP**: `session/request_permission` is a request from agent to client with `sessionId`, `toolCall {toolCallId}` and `options[]` (`optionId`, `name`, `kind` in `allow_once`, `allow_always`, `reject_once`, `reject_always`); the response outcome is `selected` (with `optionId`) or `cancelled`. — [ACP tool calls](https://agentclientprotocol.com/protocol/tool-calls)
- **Linear**: an `elicitation` activity asks the user; signals refine it: `auth` (with `signalMetadata {url, userId?, providerName?}`, shows a temporary "Link account" UI) and `select` (`signalMetadata.options[{label, value}]`; the user can still answer in free text). The human-to-agent `stop` signal arrives on a `prompt` activity and the agent must stop and confirm with `response` or `error`. Session state `awaitingInput` exists. — [Linear agent signals](https://linear.app/developers/agent-signals); [Linear agent interaction](https://linear.app/developers/agent-interaction)
- **Jules**: `AWAITING_PLAN_APPROVAL` (resolved with `approvePlan`) and `AWAITING_USER_FEEDBACK` (resolved with `sendMessage`). — [Jules sessions reference](https://developers.google.com/jules/api/reference/rest/v1alpha/sessions)
- **Copilot**: task and session `state` include `waiting_for_user` and `idle`. — [GitHub agent tasks REST](https://docs.github.com/en/rest/agent-tasks/agent-tasks)
- **Devin**: `status_enum` includes `blocked`; the endpoint page doesn't define its meaning. — [Devin API: session details](https://docs.devin.ai/api-reference/v1/sessions/retrieve-details-about-an-existing-session)
- **Cursor**: no needs-input run state is listed; the agent goes `IDLE` ("the last turn finished and follow-ups are accepted"). — [Cloud Agents API endpoints](https://docs.grok.com/build/agents-window/cloud-agent/api/endpoints)
- **Claude Code**: the `Notification` hook fires with `notification_type` values including `permission_prompt`, `idle_prompt`, `elicitation_dialog`, `elicitation_url_dialog`, `agent_needs_input`, `agent_completed`; input has `message`, optional `title`, `notification_type`. Quoted: `{"hook_event_name": "Notification", "message": "Claude needs your permission", "notification_type": "permission_prompt"}`. Notification hooks run even when desktop notifications are off. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- **Claude Code**: `PermissionRequest` fires when Claude Code is about to prompt for permission, with `tool_name`, `tool_input`, optional `permission_suggestions`. `AskUserQuestion` is a built-in tool (so tool hooks can match it), and its questions stay open until answered by default. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md); [Claude Code tools reference](https://code.claude.com/docs/en/tools-reference.md)

### Inferences
- Desk should have an explicit state field with at least `working`, `needs_input`, `done`, `failed`, with `needs_input` distinct from `done` and from `failed`; that's the common denominator of nine systems.
- The reason split that recurs is: question (free text or options), approval of a plan/tool call, and auth. For Claude Code these map to `AskUserQuestion` / `agent_needs_input` / `idle_prompt`, `permission_prompt` / `PermissionRequest`, and `elicitation_*`.
- In desk the answer path is the Claude Code terminal, not desk, so desk only needs to display the blocked state and the question text; it doesn't need A2A/AG-UI style resume payloads.
- Cursor's `IDLE` and Claude Code's `Stop` both conflate "finished" with "waiting for the next instruction"; a hook-only integration can't tell "done" from "asked a question in prose and stopped" unless the agent says so explicitly.

### Gaps
- The exact semantics of Devin's `blocked` weren't found on the page read.
- The exact trigger conditions of Claude Code's `idle_prompt` and `agent_needs_input` notification types weren't in the excerpts I read.

## 5. Strengths and weaknesses for a small single-user tool

### Takeaway
The interoperable protocols (A2A, MCP Tasks, AG-UI, ACP) assume the UI/client starts and drives the agent and holds a connection or polls; desk has the opposite direction (independent agents push to a passive board), which is closest to Linear's agent API and to plain webhooks. Their data shapes are worth copying; their transports and handshakes aren't.

### Cited Findings
- A2A requires agent cards with capability flags (`capabilities.streaming`, `capabilities.pushNotifications`) and defines three delivery mechanisms plus push-notification auth config. — [A2A spec](https://a2a-protocol.org/latest/specification/)
- MCP Tasks requires opt-in from both client and server through extension capabilities, and "host support varies by client". — [MCP Tasks overview](https://modelcontextprotocol.io/specification/2026-07-28/basic/utilities/tasks)
- MCP progress notifications are scoped to one active request and "MUST stop after completion". — [MCP progress](https://modelcontextprotocol.io/specification/2026-07-28/basic/utilities/progress)
- MCP deprecated Roots, Sampling and Logging in 2026-07-28 and moved Tasks to an extension within one revision, with a stated minimum twelve-month deprecation window for future removals. — [MCP 2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- AG-UI is still pre-1.0 (deprecations scheduled "in 1.0.0") and its interrupt model requires the client to start a new run to resume. — [AG-UI events](https://docs.ag-ui.com/concepts/events); [AG-UI interrupts](https://docs.ag-ui.com/concepts/interrupts)
- ACP's plan and tool-call updates are notifications inside a client-owned session (`sessionId`), and permission is an agent-to-client request the client must answer. — [ACP agent plan](https://agentclientprotocol.com/protocol/agent-plan); [ACP tool calls](https://agentclientprotocol.com/protocol/tool-calls)
- Linear's model is agent-push: the agent calls `agentActivityCreate` / `agentSessionUpdate` against a session, and Linear derives state; it also imposes liveness rules (10 seconds to first activity). — [Linear agent interaction](https://linear.app/developers/agent-interaction)
- The hosted coding agents (Jules, Copilot, Cursor, Devin) expose read APIs over state the vendor's own runtime produces; none of the pages read documents a way for a third-party agent to post status into them. — [Jules sessions reference](https://developers.google.com/jules/api/reference/rest/v1alpha/sessions); [GitHub agent tasks REST](https://docs.github.com/en/rest/agent-tasks/agent-tasks); [Cloud Agents API endpoints](https://docs.grok.com/build/agents-window/cloud-agent/api/endpoints); [Devin API: session details](https://docs.devin.ai/api-reference/v1/sessions/retrieve-details-about-an-existing-session)

### Inferences
| System | Worth borrowing for desk | Poor fit for desk |
| --- | --- | --- |
| A2A | State enum with separate input/auth interrupted states; `status.message`; artifacts as named part lists; `contextId`/`taskId` two-level key | Agent cards, three transports, protobuf enum names; designed for agent-to-agent delegation |
| MCP progress/tasks | `progress`/`total`/`message` triple; "notification carries full task state"; `ttlMs` for expiring stale tasks | Tied to a tool call's lifetime; client must poll; extension support varies; spec churn in 2026 |
| MCP Apps | Sandbox + CSP model for agent-authored HTML | Renders inside a chat host, not on an independent board |
| AG-UI | Snapshot-then-delta discipline; `ActivitySnapshot` with `replace`; interrupt `reason` + `responseSchema` | Token-level streaming event vocabulary is far more than a status card needs; pre-1.0 |
| ACP | Plan entry shape `{content, status, priority}` with full-replace rule; tool-call `kind`/`status` | Client-owned JSON-RPC session over stdio; desk isn't the agent's client |
| Linear | Closest overall: agent-push, typed activities, ephemeral activities, replace-whole plan, external links, state derived from last activity, liveness timeout | GraphQL + OAuth app + webhooks |
| Jules / Copilot / Cursor / Devin | Vocabulary for states (`waiting_for_user`, `AWAITING_PLAN_APPROVAL`, `idle`), `progressUpdated {title, description}`, PR/branch artifacts | Read-only views of vendor-run agents |
- Deriving state from the latest post (Linear) plus a staleness timeout (Linear's unresponsive rule, MCP's `ttlMs`, Linear's `stale` state) is a small mechanism that solves "the agent died and the card still says working".

### Gaps
- I found no source describing a local, single-user status board fed by multiple independent coding agents, so there's no direct prior art for desk as a whole; the comparison above is by analogy.

## 6. Claude Code: which hook events and payloads could drive automatic status sync from the todo list, and the limits

### Takeaway
Hooks can observe the task tools: `PostToolUse` with a matcher on `TaskCreate|TaskUpdate|TodoWrite` gives `tool_input` and `tool_response`, and dedicated `TaskCreated` / `TaskCompleted` events exist. The main limits are that the task tools aren't present by default on newer models, per-item events must be reassembled into a list (ids come from `tool_response`, not `tool_input`), there's no dedicated event for `in_progress`, and session names are only in a few inputs. Hooks can't produce the written summary that desk wants to lead with; only the agent can.

### Cited Findings

**Hook events and common input**
- The hooks reference lists 34 events: `SessionStart`, `Setup`, `UserPromptSubmit`, `UserPromptExpansion`, `PreSkillShellCommand`, `PreToolUse`, `PermissionRequest`, `PermissionDenied`, `PostToolUse`, `PostToolUseFailure`, `PostToolBatch`, `Notification`, `MessageDisplay`, `SubagentStart`, `SubagentStop`, `TaskCreated`, `TaskCompleted`, `Stop`, `StopFailure`, `TeammateIdle`, `InstructionsLoaded`, `ConfigChange`, `CwdChanged`, `DirectoryAdded`, `FileChanged`, `WorktreeCreate`, `WorktreeRemove`, `PreCompact`, `PostCompact`, `PreModelSwitch`, `PostModelSwitch`, `Elicitation`, `ElicitationResult`, `SessionEnd`. — [Claude Code hooks](https://code.claude.com/docs/en/hooks)
- Common input fields: `session_id`, `prompt_id`, `transcript_path`, `cwd`, `scratchpad_dir` (v2.1.257+), `permission_mode`, `effort`, `hook_event_name`; in subagents/teammates also `agent_id` and `agent_type`. Command hooks get the JSON on stdin; HTTP hooks get it as the POST body. — [Claude Code hooks](https://code.claude.com/docs/en/hooks)
- Handler types: `command` (shell or exec form with `args`), `http`, `mcp_tool`, `prompt`, `agent` (experimental). Default timeouts: 600s for `command`/`http`/`mcp_tool`, 30s for `prompt`, 60s for `agent`. — [Claude Code hooks](https://code.claude.com/docs/en/hooks)

**Events relevant to status sync**
- `PostToolUse` input adds `tool_name`, `tool_input`, `tool_response` (schema depends on the tool), `tool_use_id`, `duration_ms`. Quoted example:
  ```json
  {"session_id":"abc123","transcript_path":"/Users/.../.claude/projects/.../00893aaf-19fa-41d2-8238-13269b9b3ca0.jsonl","cwd":"/Users/...","permission_mode":"default","hook_event_name":"PostToolUse","tool_name":"Write","tool_input":{"file_path":"/path/to/file.txt","content":"file content"},"tool_response":{"filePath":"/path/to/file.txt","type":"create"},"tool_use_id":"toolu_01ABC123...","duration_ms":12}
  ```
  — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- Tool-event matchers filter on tool name (e.g. `Bash`, `Edit|Write`, `mcp__memory__.*`), and the tools reference says its tool names "are the exact strings you use in ... hook matchers"; that list includes `TaskCreate`, `TaskGet`, `TaskList`, `TaskUpdate`, `TodoWrite`, `AskUserQuestion`. — [Claude Code hooks](https://code.claude.com/docs/en/hooks); [Claude Code tools reference](https://code.claude.com/docs/en/tools-reference.md)
- `PostToolBatch` fires once after a parallel tool batch resolves, with `tool_calls[]` (`tool_name`, `tool_input`, `tool_use_id`, `tool_response` as the serialized result the model sees). No matcher. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- `TaskCreated` fires when the `TaskCreate` tool creates a task; it doesn't fire in sessions without the Task tools. Input: `task_id`, `task_subject`, optional `task_description`, `teammate_name`, `team_name` (deprecated), `agent_id`. No matcher. It can block (exit 2 or `decision: "block"`), in which case Claude Code deletes the task. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- `TaskCompleted` fires when any agent marks a task completed through `TaskUpdate`, or when a teammate ends its turn with in-progress tasks; same input fields; can block. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- `Stop` fires when the main agent finishes responding (not on user interrupt; API errors fire `StopFailure`). Input: `stop_hook_active`, `last_assistant_message`, `background_tasks`, `session_crons`. The docs say hooks should read `last_assistant_message` rather than the transcript for the final text, and that `transcript_path` may lag the in-memory conversation. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- `SubagentStop` input: `stop_hook_active`, `agent_id`, `agent_type`, `agent_transcript_path`, `last_assistant_message`, `background_tasks`, `session_crons`. It also fires for internal agents (prompt suggestions, `/btw`) with `agent_type` set to the session's agent name or `""`. `SubagentStart` input: `agent_id`, `agent_type`. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- `Notification` input: `message`, optional `title`, `notification_type`; matcher values include `permission_prompt`, `idle_prompt`, `elicitation_dialog`, `agent_needs_input`, `agent_completed`, `plugin_notification`. Notification hooks can't block or modify. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- `SessionStart` input: `source` (`startup`, `resume`, `clear`, `compact`, `fork`), optional `model`, `agent_type`, and `session_title` when a custom title is set. `SessionEnd` input has `reason`; its default hook budget is 1.5 seconds. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- `FileChanged` uses a filesystem watcher on a literal filename list (matcher split on `|`), fires for edits from any source, input `file_path` and `event` (`change` | `add` | `unlink`). — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)

**HTTP, MCP-tool and async hooks**
- HTTP hook fields: `url` (required), `headers`, `allowedEnvVars`, `onFailure` (`continue` | `block`, v2.1.295+), `timeout`. Claude Code POSTs the hook's JSON input with `Content-Type: application/json`. 2xx with empty body is success; non-2xx, connection failure, and non-JSON bodies are non-blocking errors. `SessionStart` and `Setup` accept only command hooks (plus `mcp_tool` for SessionStart). — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- `mcp_tool` hook fields: `server`, `tool`, `input` (string values support `${path}` substitution from the hook input, e.g. `"${tool_input.file_path}"`), `onFailure`. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- `async: true` on a command hook runs it in the background; it can't block or control Claude; each execution is a separate process; in `-p` mode async hooks still running at teardown are killed. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- In `-p` / SDK mode Claude Code treats the folder as trusted and runs repository hooks without a prompt. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)

**Task / todo tools**
- `TaskCreate`, `TaskGet`, `TaskList`, `TaskUpdate` are the current task-tracking tools; `TodoWrite` is "disabled by default in favor of" them and is re-enabled with `CLAUDE_CODE_ENABLE_TASKS=0`. `TaskOutput` was removed in v2.1.277; `TaskStop` stops a background task. — [Claude Code tools reference](https://code.claude.com/docs/en/tools-reference.md)
- The task-tracking tools "are available by default only on Opus 4.7, Sonnet 4.6, Haiku 4.5, and earlier models"; on other models Claude Code leaves them out unless you opt in with `CLAUDE_CODE_ENABLE_TODO_TOOLS=1`, `--allowedTools TaskCreate`, or `--tools`. "Without the tools, Claude adds nothing to the task list while it works." In background sessions and cloud sessions the tools are provided on every model. Applies from v2.1.268. — [Claude Code tools reference](https://code.claude.com/docs/en/tools-reference.md)
- A subagent has the task-tracking tools only when the parent session has them. — [Claude Code tools reference](https://code.claude.com/docs/en/tools-reference.md)
- Tool input shapes (from the Agent SDK examples): `TaskCreate` input has `subject` and optional `activeForm`; `TaskUpdate` input has `taskId`, optional `status`, optional `activeForm`; lifecycle `pending` -> `in_progress` -> completed, with `status: "deleted"` to remove. The assigned id isn't in the `TaskCreate` input; it's in the tool's structured output, `{ task: { id, subject } }` (`TaskCreateOutput`). — [Agent SDK: track todos](https://code.claude.com/docs/en/agent-sdk/todo-tracking.md)
- The streamed `tool_use` input is the raw model output; Claude Code repairs `id`/`task_id` to `taskId` and `active_form` to `activeForm` before execution but that repair isn't reflected in the stream, so the docs advise reading those fields defensively. — [Agent SDK: track todos](https://code.claude.com/docs/en/agent-sdk/todo-tracking.md)
- In the Agent SDK, todo activity appears as `tool_use` blocks in assistant messages; the task system messages (`SDKTaskNotificationMessage`) report background tasks such as backgrounded commands and subagents, not todos. — [Agent SDK: track todos](https://code.claude.com/docs/en/agent-sdk/todo-tracking.md)

**Session names and the status line**
- `session_title` is present in `SessionStart` and `UserPromptSubmit` hook input only when a custom title is set (via `--name`, `/rename`, a hook's `sessionTitle` output, or `renameSession()`); a generated title doesn't appear there. Other hook inputs read in this research carry no session name. — [Claude Code hooks](https://code.claude.com/docs/en/hooks.md)
- The status line command receives JSON on stdin including `session_id`, `session_name` (custom name, otherwise the AI-generated title; absent if neither exists), `prompt_id`, `transcript_path`, `cwd`, `model`, `workspace`, `agent.name`, `worktree.*`, `pr {number, url, review_state}`, cost and context-window data. — [Claude Code statusline](https://code.claude.com/docs/en/statusline.md)
- The status line script runs at session start and then on each new assistant message, after `/compact`, on permission-mode change, on vim-mode toggle, and on an optional `refreshInterval` timer (minimum 1 second); updates are debounced at 300ms and an in-flight script is cancelled when a new update triggers. — [Claude Code statusline](https://code.claude.com/docs/en/statusline.md)

**Plugins and mods**
- A plugin can bundle `skills/`, `commands/`, `agents/`, `hooks/hooks.json`, `.mcp.json`, `.lsp.json`, `output-styles/`, `workflows/`, `themes/`, `monitors/monitors.json`, and `bin/`. Files in `bin/` "are on the Bash tool's `PATH` while the plugin is enabled, so Claude runs them as bare commands". — [Claude Code plugin manifest reference](https://code.claude.com/docs/en/plugins-reference.md)
- Plugin hook processes get `CLAUDE_PLUGIN_ROOT`, `CLAUDE_PLUGIN_DATA`, `CLAUDE_PROJECT_DIR` and `CLAUDE_PLUGIN_OPTION_<KEY>`; those variables aren't present in the environment of commands Claude runs through the Bash tool. `userConfig` lets a plugin prompt for values such as an endpoint. — [Claude Code plugin manifest reference](https://code.claude.com/docs/en/plugins-reference.md)
- Monitors (experimental) are persistent background commands started at session start or on first skill invocation; they don't start with `-p`. — [Claude Code plugin manifest reference](https://code.claude.com/docs/en/plugins-reference.md)
- A mod is a plugin whose `hooks/hooks.json` names a hooks module exporting `register(on, options)`. Mods have a `$` API including `$.http.fetch` (4 MiB body limits, 30 seconds per call), `$.process.run`, `$.fs.read/write`, `$.store` (4 MiB JSON), `$.session.messages()` (newest 4,096 entries), `$.ui.toast`, `$.ui.open`; they draw at render sites such as `Pane` and `AbovePrompt` in Terminal, Desktop and VS Code; a hook's own execution time is limited to 10 seconds per event. Events include `tool.call`, `agent.spawn`, `ui.render`, `session.end`, `telemetry.log`. — [Claude Code mods reference](https://code.claude.com/docs/en/plugins/mods/reference.md)
- The first 100,000 characters of the mods type declarations show events `turn.step`, `turn.complete`, `agent.spawn`, `agent.call`, `agent.report`, `process.*`, and `classic.*` (e.g. `classic.PreToolUse`), and no task-list or todo event or `$.tasks` API in that portion. — [claude-code.d.ts](https://raw.githubusercontent.com/anthropics/claude-code/main/mods/types/claude-code.d.ts)

### Inferences
**What a hook-driven sync (candidate d) would look like**
- `PostToolUse` matcher `TaskCreate|TaskUpdate` (HTTP hook straight to desk, or a command hook): desk keeps a per-`session_id` map of tasks; on `TaskCreate` read `tool_response.task.id` + `tool_input.subject`; on `TaskUpdate` read `tool_input.taskId` + `status`. This is the only way to see `in_progress` transitions; `TaskCreated`/`TaskCompleted` cover only the two ends.
- `Notification` (matcher `permission_prompt|idle_prompt|agent_needs_input|elicitation_dialog`) sets the card to needs-input with `message`; the next `PostToolUse` or `UserPromptSubmit` clears it.
- `Stop` gives `last_assistant_message` as a fallback body; `SessionStart`/`UserPromptSubmit` give `session_title` when the user named the session; `SessionEnd` marks the card ended.
- Because HTTP hooks POST the raw hook input with no transformation, desk would need an endpoint that accepts Claude Code's hook JSON directly (keyed by `session_id`), separate from the agent-facing PUT.

**Limits of candidate (d)**
- On models newer than Opus 4.7 / Sonnet 4.6 / Haiku 4.5 the task tools are absent in normal interactive sessions unless `CLAUDE_CODE_ENABLE_TODO_TOOLS=1` is set, so with default settings there's no todo list to sync. Turning the tools on costs context (the docs say the tools' definitions and reminders take up context).
- The key available to hooks is `session_id` (+ `agent_id` for subagents), not an agent name or task id; a human-meaningful name is only available if the session was explicitly named, and only on two events. The status line gets the AI-generated name, but it's a display command that is cancelled and re-run frequently, so it's a poor sync driver (it could at most cache `session_name` by `session_id` for a hook to read).
- Hooks see tool calls and the final message text, not a written summary. The todo list gives progress counts and the current item (`activeForm`), which is the "TODO progress" part of desk but not the "lead with the main point" part.
- Reassembly state lives outside Claude Code: missed events (hook timeout, desk down — HTTP hook failures are non-blocking) leave desk's copy wrong until the next full resync, and there's no hook payload that carries the full task list. A command hook could read the transcript, but the docs warn it may lag.
- `Stop` can't distinguish "finished" from "stopped to ask a question in prose".

**Assessment of the four candidates**
| Candidate | Fit | Main risks |
| --- | --- | --- |
| (a) CLI `desk post` doing HTTP PUT keyed by agent name + task id | Matches the dominant prior-art pattern (idempotent replace of a keyed status object; Linear-style agent push). Works from any agent that has a shell, including subagents and non-Claude agents. A plugin `bin/` directory puts `desk` on the Bash tool's PATH, and a skill can teach the posting convention. HTML body can be passed by file path or stdin. | Relies on the agent remembering to post (same weakness as Linear's model, which is why Linear adds a liveness timeout). Bash permission prompts unless allow-listed. Agent must choose and keep a stable task id. |
| (b) File-drop: agent writes `status.html` with frontmatter to a watched directory | No network client or permissions beyond Write; the file is inspectable and survives desk being down; replace semantics come for free (the file is the current state). Claude Code's own `FileChanged` hook shows the same watcher pattern. | Partial-write races (the mods docs note in-place writes aren't atomic, so a reader can see a partly written file); key must be encoded in path or frontmatter; frontmatter-in-HTML is a home-made format; no immediate error feedback to the agent when the post is malformed; watchers across WSL/Windows filesystem boundaries are a known trouble spot worth testing. |
| (c) MCP server tool `post_status_update` | Typed schema, validation errors returned to the model, tool is discoverable without a skill; can be bundled in a plugin's `.mcp.json`; an `mcp_tool` hook could also call it. | Tool definitions occupy context in every session; large HTML bodies as JSON string arguments are costly and error-prone to escape; subagents need the server available; MCP's own status primitives (progress, tasks) don't apply because desk isn't the MCP client; the spec changed substantially in 2026-07-28. Adds a server process for what is one HTTP call. |
| (d) Hooks syncing automatically from the todo list | Zero agent effort for progress counts, current step, blocked state (via `Notification`), start/end. HTTP hooks can post directly with no script. | Task tools are off by default on newer models; no summary text; keyed by `session_id`; requires reassembly; can't tell done from waiting. |
- The candidates are complementary rather than exclusive: (a) or (b) supplies the agent-authored HTML summary, and (d) supplies liveness, needs-input and progress automatically. The join key is the problem to solve: hooks know `session_id`, agent posts know agent name + task id. A `SessionStart` or `UserPromptSubmit` hook can inject `additionalContext` (the hooks reference shows `additionalContext` output on `SubagentStart` and `Stop`), which is one way to tell the agent its session id so its posts carry it; I didn't verify the exact output fields for those two events.
- A mod is a fifth option not in the brief: it can watch `tool.call`, call `$.http.fetch` to desk, and also draw a pane inside Claude Code. It has the same todo-availability limit as (d).

### Gaps
- `TodoWrite`'s `tool_input` shape (the `todos` array fields) wasn't confirmed in the pages read; only the Task tools' shapes were.
- The full `TaskUpdate` input schema and `TaskUpdate`'s `tool_response` shape as seen by `PostToolUse` weren't read from the SDK type reference; the fields above come from the SDK examples. In particular I didn't confirm that `PostToolUse`'s `tool_response` for `TaskCreate` is the same `{task: {id, subject}}` object as the SDK's `tool_use_result`, though the hooks reference describes `tool_response` as the tool's structured result.
- Where task lists are stored on disk (and whether a file watcher could read them directly) wasn't found in the excerpts read; `CLAUDE_CODE_TASK_LIST_ID` wasn't mentioned in them either.
- Whether a URL allow-list setting restricts HTTP hook targets (e.g. for `http://localhost`) wasn't in the excerpts read.
- The exact hook output fields for injecting context from `SessionStart` / `UserPromptSubmit` weren't read.
- Only the first ~10% of the mods type declarations was read (the file is over 1 MB), so a task/todo event may exist further in; `tool.call` is named in the mods reference but its payload wasn't read.
- Agent SDK session-title APIs beyond the `renameSession()` mention in the hooks reference weren't researched.
