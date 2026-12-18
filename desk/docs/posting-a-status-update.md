# Posting a status update (for agents)

Write one markdown file and post it:

```console
$ /path/to/dotfiles/desk/bin/desk post status.md
Posted calm-heron/slow-nightly (revision 3): http://127.0.0.1:8787/#status:calm-heron/slow-nightly
```

The file path is relative to the directory you run it from.

Posting again with the same `agent` and `task` replaces the paper. A `working`
update is marked stale when it's more than 2 minutes old, so post whenever
something changes. Only `working` goes stale: a `waiting`, `needs_input`,
`done` or `failed` update shows how long it's been in that state instead. A bad file is rejected with a message that says
what to fix, and nothing on the desk changes.

Run in a herdr pane, `desk post` also sends where the post comes from. There's
nothing for you to do, and a post never fails over any of it:

- The name of the pane's tab, which the paper shows beside your agent name
  ("- calm-heron · tooling"), so Peter can find you.
- The pane's id (`$HERDR_PANE_ID`), which is where desk delivers a choice
  Peter presses, his "Explain in chat" requests about text he marks, and his
  kicks: `[desk] Peter kicked your status update fix-auth: he thinks it may
  be out of date. ...`. When you get one, check how things are now, carry on
  with what you can do, and post the update again.
- The id of your agent session. desk delivers any of them only while herdr says
  that session is still the one in the pane.

The session's id is `$CLAUDE_CODE_SESSION_ID` when Claude Code has set it, and
otherwise herdr's id for the agent session in the pane. The tab's name comes
from herdr. `desk post` runs up to three herdr commands, and each gets 2
seconds to answer. Outside herdr, or if herdr fails or is too slow, the update
is posted without what herdr didn't say. An update with no pane or no session
shows its choices, and they can't be pressed; nor can "Explain in chat" or "Kick".

herdr keeps one session for each pane: the last that reported from it. If you
run another `claude` under your own session (`claude -p`, say), herdr names
that one until your session reports again, and until then desk refuses your
choices with "another session is in the pane".

## What to write

- **Headline**: the main point, as a statement: "Auth test fixed; #431 is ready to merge", not "Update on the auth test".
- **Lead**: at most two short sentences. What Peter needs to do, or that he needs to do nothing, and the one thing he most needs to know.
  - Not this (24 words): "You don't need to do anything. When it's approved with nothing asking for changes, I'll add it to the merge queue, as you asked."
  - This (8 words): "Nothing needed. I'll queue it once it's approved."
  - "Reviewed" in a title means reviewed by a person, otherwise, write "Claude-reviewed".
- **Detail** goes in `##` sections. Say what's dealt with and what isn't: the checklist is for that, with one item for each thing. In a section, lead each item with its state: "Fixed: ...", "Not done: ...", "Needs you: ...".
- **`state`**:
  - `working`: you're on it now.
  - `needs_input`: you can't go on until Peter does what `needs.what` says.
  - `waiting`: you're waiting on someone who isn't Peter (a reviewer, CI). Name them in `waiting_on`.
  - `done`: finished, with nothing left for you or for Peter.
  - `failed`: you've stopped and can't finish. The lead says why.
- **`priority: low`**: for something Peter can look at whenever he has time: an idea to consider, a nice-to-have. It goes in "Low priority" at the bottom of his desk, as one line, and it's never flagged. Don't use it for something that blocks you. Keep `state` true as well: `priority: low` is what keeps the paper from being flagged, so there's no need to post `done` for that.
- Peter: "Putting a status update on my desk isn't the same as being done, if there's stuff you can do, let me give you a kick with a desk choice". If there's a next step you could take, offer it in `choices` (see the format below), then end your turn: a choice is only delivered while you're waiting for input. When he presses one, a line like this is typed into your session, followed by that choice's `send` text if it has one: `[desk] Peter chose "Merge now" on your status update fix-flaky-auth-test.` Act on it. He can choose once for each post, so post again to offer more.
- **Post again when something changes.** A `working` update is marked stale after 2 minutes.

## The format

[examples/status-update.md](../examples/status-update.md) is the agreed example
(to post it you'd also need its `timings.html` and `legend.png`):

- **Frontmatter**
  - `agent`: your session name. `task`: a short slug. Each is up to 64 characters of lower case letters, digits, `.`, `_`, `-`, starting with a letter or digit.
  - `state`: `working`, `needs_input`, `waiting`, `done` or `failed`.
  - `needs`: required with `needs_input`. `kind` is `question`, `approval` or `auth`; `what` is what Peter should do:

    ```yaml
    state: needs_input
    needs:
      kind: question
      what: "Merge now, or wait for Jon?"
    ```

  - `priority`: optional, with any `state`. `low`, or `normal`, which is the same as leaving it out. Any other value is rejected.
  - `waiting_on: "..."`: optional with `waiting`. Who or what you're waiting on, when it isn't Peter.
  - `links`: a list of `- Label: https://...`. Local links (127.0.0.1) are fine.
  - `choices`: optional, with any `state`. A desk choice: up to 6 choices, which desk draws as a row of buttons under your lead. Each is a label of up to 60 characters, which is what its button says. Pressing one types a line that names the label into your session; `send` adds up to 500 characters after it, and the paper shows Peter that text under the buttons. Each label and each `send` is one line, and no two choices have the same label. Put `Yes`, `No` and numbers in double quotes.

    ```yaml
    choices:
      - Merge now
      - Wait for Jon
      - label: Something else
        send: "Stop and wait; Peter will come to your pane."
    ```

    A choice can only be delivered to an update that was posted from a herdr pane, by an agent session that herdr knows of, and only while that session is still in the pane.
  - `checkboxes`: optional, and only with `choices`. Up to 30 checkboxes, which desk draws one to a line above the buttons, for Peter to tick before he presses a choice. Each is a label of up to 120 characters on one line, and no two have the same label; `checked: true` makes one start ticked. Put a label that has a `#` in double quotes: YAML reads ` #455` as the start of a comment and drops the rest of the line, and desk refuses a document that would lose text that way.

    ```yaml
    checkboxes:
      - "Codeowners change (PR #10301, ionics)"
      - label: "Deploy kasli reset service (PR #455, it-automation)"
        checked: true
    choices:
      - label: Try and merge these
        send: "Merge the ticked ones if their comments ask for nothing."
      - None of these
    ```

    With checkboxes, a choice arrives as one message of several lines: every checkbox in your order, `[x]` ticked and `[ ]` not, then the choice and its `send` text. He can press a choice with nothing ticked.

    ```
    [desk] Peter responded to your status update merge-prs.
    [ ] Codeowners change (PR #10301, ionics)
    [x] Deploy kasli reset service (PR #455, it-automation)

    Peter chose "Try and merge these". Merge the ticked ones if their comments ask for nothing.
    ```
  - `html: {key: file.html}` and `attach: {key: picture.png}`: files in the markdown file's folder, or below it. A key is letters, digits, `_` and `-`. A picture is a png, jpeg, gif, webp or svg of up to 5 MB; an HTML fragment is up to 500 kB.
  - Any other key is rejected.
  - Put a value in double quotes if it contains `?`, `:`, `,` or `#`, which YAML would otherwise read as syntax.
- **Body**
  - The first line is the `#` heading, the headline: the main point in one line of up to 160 characters. Inline markdown such as `` `code` `` works in it.
  - The whole document is up to 200 kB.
  - A URL written out with its scheme, such as `https://github.com/org/repo/pull/1`, becomes a link. `[text](url)` works too.
  - The text between the heading and the first `##` is shown whenever the paper is open. Say what, if anything, Peter needs to do.
  - A checklist there (`- [x]`, `- [ ]`) becomes the TODO list, shown as a collapsed progress block.
  - Each `##` section becomes a collapsed block, so detail goes there.
  - `{{key}}` in a paragraph of its own (blank lines around it) is replaced by that HTML fragment or picture. There, an unknown key is an error. Anywhere else it's left as written.

All HTML is cleaned before it's shown: scripts, styles, classes and the
sources of remote images are removed. Pictures must be attached, not linked.
