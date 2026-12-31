# Shipping a task

> How to drive a specced task to a draft pull request without stopping, and when to stop anyway.

The user specs a task, says ship, and gets back a draft pull request. Once a spec exists, the run ends in exactly one of two states:

- **Landed**: the draft pull request is open, or, on a comb that lands on main, the verified commits are on `main`.
- **Hard stop**: a condition from the list below fired. Report which, its evidence, and how to resume.

Between those the run is autonomous. Post a one-line note after each step and go on. The user said ship, so "shall I continue?" is already answered, and the spec is the plan they approved. A problem that is not a hard stop gets fixed.

## Steps

1. **Find the spec**: `hive spec list --comb <comb> --open`, by slug or by goal. More than one match is a hard stop. None: write one (`hive guide spec`), relay its questions and wait; that is the only waiting a ship run does. A research spec is not shipped. When resuming, check the worktree first (`git status`, the last build): a restarted session loses background work, and a half-finished dependency install is suspect.
2. **Implement** in the worktree the spec header names. A subagent, if your agent supports one, gets a brief that is its whole context: the output of `hive spec brief <comb>/<slug> --unticked` (Progress, each unticked step, the requirements and design sections they name), and the learnings and brief facts that bear on them. Tell it to read no spec file or brief in full, to grep for the anchor a step names before trusting a line number, to update Progress after each step (`hive spec next`, `hive spec progress`), to log corrections with `hive spec lesson`, and to stop at a green build. Without a worktree, work inline with the same discipline.
3. **Verify the claim.** An implementer's report is a claim. The evidence is `hive spec progress` (every step ticked, nothing blocking) and a green build of every changed package that you ran or read. When the change is a command the user runs by hand, run it once the way they do, through its installed path in a plain shell, and quote the output: a test harness's environment is not theirs. A planned dev deploy runs after the green build; check the expected value in the deployed resource, never the exit code.
4. **When it comes back red**, send one triage pass with the same brief, the failing output and the report. It finds the root cause, fixes it within the spec's scope, rebuilds and updates Progress. Verify it the same way. Red again, or a cause that needs a design decision, is a hard stop. One triage round per run.
5. **Review**, in each changed repo:
   - **Range**: fetch, then `git log origin/main..HEAD`. Every commit must be this task's. Rebase when behind; resolve a conflict only when every conflicting hunk is in a file the spec changes. Foreign commits, or a deletion-heavy diff on an additive change, are a hard stop: that is someone else's work.
   - **Pre-review**: run your code-review tool over the branch diff. Fix mechanical findings and rebuild. Hold until no medium-or-higher finding is open, fixed or refuted from the code. A finding that needs a design decision, or one open after three rounds, is a hard stop. Carry low findings into the report.
   - **Open**: commit with a subject of at most 72 characters, push the branch, open a draft pull request whose description comes from the spec's goal and verification evidence, never its location.
   On a comb that lands on main, skip the gates: one commit per step on `main`, explicit paths only, never another session's edits, no push.
6. **Report**: the pull request (or commit shas), worktree and branch, spec, carried findings, and that closing the task after merge refreshes the docs, promotes the lessons and retires the worktree (`hive guide close`).

## Hard stops (a closed list)

- The comb is not seeded.
- More than one open spec matches the task.
- The spec contradicts a recorded decision. Only the user supersedes one.
- The triage round came back red, or its cause needs a design decision.
- A review gate above marked hard stop.
- A deploy target looks like production.
- Git, hosting or cloud credentials expired.

At a hard stop, report the stop, its evidence, the worktree and branch, and the Progress state; shipping again resumes at `← NEXT`.

## Rules

- **Landed means draft.** Never mark the pull request ready or merge it unless the user asks in the same breath.
- Carry the spec's substance into the pull request and strip every trace of HiveMind.
- The spec cuts the worktree and close retires it; shipping only points work at it. Name it in every report so an abandoned run stays visible.
- Delegate only to agents that report back to you, so you can verify them. Commit only in the review step.
