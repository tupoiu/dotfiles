# Saying which pull requests you're autonomerging (for agents)

When Peter has asked you to get pull requests merged without him (the
autonomerge skill), tell desk which ones, so that their rows in the reviews
module say "autonomerging since 5h":

```bash
/path/to/dotfiles/desk/bin/desk autonomerge start OxIonics/ionics#10250 OxIonics/it-automation#529
/path/to/dotfiles/desk/bin/desk autonomerge stop OxIonics/ionics#10250
/path/to/dotfiles/desk/bin/desk autonomerge list
```

- Each pull request is written `owner/repo#123`; capitals don't matter.
  `start` and `stop` take up to 50, and each prints the whole list
  afterwards. The list says of one that it's "not one of Peter's open pull
  requests" when it has no row to say it on: stop that one, or write it
  correctly. Only Peter's own pull requests can be autonomerged.
- `start` records the time the first time it's said of a pull request, and
  saying it again changes nothing, so you can say it on every check.
- `stop` when you've stopped: it merged or was closed, or it needs Peter and
  you've put that on his desk. desk doesn't stop by itself when a pull request
  merges; the row goes with the pull request, and the entry stays in the list
  until you stop it.
- After 3 days the row says "chase: autonomerging since 3d" in red and gets the blue
  left edge of a row that's Peter's move: it's taking too long, and Peter should ask you about it.
