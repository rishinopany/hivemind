# Implementation Tasks

## Progress
<!-- THE HANDOFF CONTRACT. A fresh agent picking this task up reads this section first and resumes at
     the step marked ← NEXT in the Checklist. Update it after finishing each step, before starting the
     next: run `hive spec next --tick <comb>/<slug> <next step>` (`hive spec next --done <comb>/<slug>` after
     the last step), then refresh the State block and put the one-line result in Handoff notes. A stale
     Progress section is worse than no tracker, because the next agent will trust it. -->

**State:** not started | in progress | blocked | ready for PR | in review
**Working in:** <branch @ worktree path, or "parent workspace">
**Build:** <last known result, e.g. "build green in <repo>, 2026-09-21">
**Blocked on:** <nothing, or what and who/what would unblock it>

### Handoff notes
What the next agent would otherwise have to rediscover: decisions taken mid-flight and why, dead ends
not worth retrying, a surprise in the code. Append; don't rewrite history here.
- ...

## Checklist
- [ ] Step 1
- [ ] Step 2: Verify PR-1 readiness
- [ ] Step 3: Generate retrospective / promote lessons

## Dependency Graph
| Step | Depends On |
|------|------------|
| 1    | -          |
| 2    | 1          |

## PR Plan
| PR   | Steps | Title | Deployable State |
|------|-------|-------|------------------|
| PR-1 | 1-2   | ...   | ...              |

_(PR links appended here after raised.)_

## Step 1: <Clear Objective>
Implementation guidance (what to build, not how).

**Test Requirements:** ...
**Verification:** working functionality demonstrable after this step.
