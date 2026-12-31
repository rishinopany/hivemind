# Refreshing and closing

> How to bring a comb's docs up to date after work lands, promote lessons, close the task and retire its worktree.

Refresh and close are separate. A refresh updates the docs against merged code, curates, and records the pull request; the spec stays open, so you can refresh mid-task. A close marks one spec done and retires its worktree. Closing needs a spec slug; you close a task, never a comb.

## Is there work?

Compare each package's commit in the brief's `packages:` stamp with a freshly fetched `origin/<default>` (`hive garden --comb <comb> --drift`). No drift and no spec to close: run `hive garden --comb <comb>`; with no finding to act on, report "docs current" and stop.

## Refresh the docs

- Read the log and diff from the stamped commit to `origin/main` per drifted package. Edit the brief or the matching detail file only where the merged change applies, reading by section, each section once.
- **Replace in place; never append.** A stale section is rewritten to the new steady state, and detail the code now makes redundant is deleted. Current state is a snapshot, never a changelog.
- Keep the brief within its caps; detail that pushes it over moves to a detail file with a `> Read when:` line.
- Pointers are a path plus a symbol, never a line number. A changed term goes through `hive lex set`.
- Re-stamp `last-verified` and each package's commit, then run `hive index --comb <comb>`.
- Record this spec's own pull request in `PR(s)` (`hive spec set <comb>/<slug> 'PR(s)' --append <url>`). An upstream one it waited on belongs in `Blocked by`.

## Curate

Promote the lessons and act on the garden findings: `hive guide curate`. That writes without asking; its change list is the record, and git can undo each change. A decision record is the one write that waits for the user's approval.

## Close the task

- Evidence: a pull request, or on a comb that lands on main the commit shas (pushed or named as unpushed). A research spec closes on written Findings and Recommendation; its note names each follow-up spec as `<comb>/<slug>`, or the follow-ups not yet specced. Abandoned or superseded needs no evidence: `--abandoned`, or `--superseded-by <comb>/<slug>`.
- When the spec pivoted (a rollback, a replacement), re-check every pull request it names: the last plan in the handoff is not the outcome.
- A closing keyword in a pull request closes its issue on merge, even with work left. List any issue closed with work outstanding so the user can reopen it.
- Tick each step the work delivered; leave undone ones unticked and say so. Then `hive spec close <comb>/<slug> --note "<evidence>"`. A closed spec can reopen later.

## Retire the worktree

Only on close, only the one the spec header names, and never from a subagent. `hive worktree check <comb>/<slug>` shows the state; `hive worktree retire <comb>/<slug>` applies this gate, removes and stamps:

- **Merged and clean, per repo.** The tree has no uncommitted change, and a merged pull request's head equals the worktree's HEAD (or HEAD is already in `origin/<default>`). A squash merge rewrites commits, so `git branch --contains` never proves it; a commit made after the merge would be lost. If either check fails, report what is uncommitted or unmerged and leave the worktree alone. Losing work is worse than leaving a directory.
- Closing is consent: do not ask. Name the worktree, its path and branches in the report.
- If your own working directory is inside it, stop. Never `--force`, never `rm -rf` the remains, never `git worktree prune` to tidy up. Residue gets reported, not cleaned.
- Then `hive worktree retire --sweep`: every worktree a closed spec still names goes through the same gate; list those it refused.

## Compact old specs

When `hive compact --analyze` lists specs closed long ago, write each a summary (goal, what shipped, decisions, where the code lives) and run `hive compact --apply <comb>/<slug> --body-file F`. It commits; git keeps the originals.

## Report the outcome

One line: the slug, closed or synced, how many entries curated, prime size against its budget, learnings against their cap, any over-cap (`hive garden --status --comb <comb>`). Then one line per item that needs the user: a proposed decision, a worktree the gate refused, an issue closed with work left, a curator that stopped early, a prime above 90% of budget, commits waiting to be pushed. The change list stays out unless asked.
