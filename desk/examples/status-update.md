---
agent: calm-heron
task: slow-nightly
state: working
links:
  - PR: https://github.com/…/pull/431
html:
  timings: timings.html      # key -> HTML fragment
attach:
  legend: legend.png         # key -> picture
---
# Nightly is 4 minutes slower since Tuesday

You don't need to do anything yet.

- [x] Find the first slow run
- [ ] Bisect the change

## Run times
{{timings}}

## Screenshot
{{legend}}
