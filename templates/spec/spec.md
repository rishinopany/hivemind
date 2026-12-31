# <task title>

> Status: in-progress  <!-- in-progress → done (set done by `hive spec close <comb>/<slug>`) -->
> Archetype: <bugfix | chore>
> Issue: <#issue or n/a>
> Worktree: <name @ path, or n/a; set to "removed <date>" by `hive spec close <comb>/<slug>`>
> PR(s): <appended on close>
> Closed: <date, set on --close>

<!--
ONE file for the whole task. At `low` effort (the default for `bugfix` and `chore`) this replaces the
requirements/design/tasks/lessons bundle entirely — do not also create those.

This template is deliberately implementation-shaped, not requirements-shaped: the useful content for
small work is *what changes, in which file*, not EARS clauses restating the obvious. If the task turns
out to need an architecture discussion, phasing, or more than one PR, stop and scaffold the full
triplet rather than stretching this file.

Delete every one of these comments and any section you do not need.
-->

## Goal
Two or three sentences. What changes and why. For a **bugfix**: symptom, then root cause, then the
behavior you expect after the fix. For a **chore**: the change and what prompted it.

## Changes
**The core of this spec.** One row per file, saying concretely what happens in it. Fill this from the
code, not from imagination: real paths, real symbols. A fresh agent should be able to start editing
from this table alone.

| File | Change |
|------|--------|
| `<repo path>` | <the specific edit: function/class/config key and what it becomes> |

**Must not change:** the blast radius you are holding still. Public interfaces, IAM posture, on-disk or
wire formats, adjacent behavior, region/account scope. One line each; delete if genuinely nothing.
- ...

## Verification
How you will know it actually worked, in the order you will do it. Name the real command and the real
expected result, not "run the tests".
- ...

## Progress
<!-- THE HANDOFF CONTRACT. A fresh agent picking this task up reads this section first and resumes at
     the step marked ← NEXT. Update it after finishing each step, before starting the next: run
     `hive spec next --tick <comb>/<slug> <next step>` (`hive spec next --done <comb>/<slug>` after the last
     step), then refresh the State block and put the one-line result in Handoff notes. A stale Progress
     section is worse than no tracker, because the next agent will trust it. -->

**State:** not started | in progress | blocked | ready for PR | in review
**Working in:** <branch @ worktree path, or "parent workspace">
**Build:** <last known result, e.g. "build green in <repo>, 2026-09-21">
**Blocked on:** <nothing, or what and who/what would unblock it>

- [ ] 1. <step>
- [ ] 2. <step>

### Handoff notes
What the next agent would otherwise have to rediscover. Decisions taken mid-flight and why, dead ends
not worth retrying, the exact command that reproduces the bug, a surprise in the code. Append; don't
rewrite history here.
- ...

## Lessons
Corrections worth keeping. Where an entry carries a durable rule, state it in one or two lines as a
`Takeaway`; where it doesn't, leave it as task history, which is what most entries are. Closing the task
(`hive guide close`) routes the takeaways against the merged code and brings the user a shortlist, so pick no
destination here.
- **Correction:** ...
- **Takeaway:** ...
