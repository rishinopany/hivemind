# Workflow rules

> The colony rules every task follows, and the checklist for ending a session.

- Prime before you work: `hive prime <comb>`. Pick new work from `hive ready`; resume a task with `hive prime <comb> --spec <slug>`. Read the detail it lists only when the brief does not answer the question.
- Ground every claim, requirement and design choice in the comb's docs or the code. Never invent context. A comb `hive` does not know gets seeded first (`hive guide seed`).
- HiveMind is private. Carry a spec's substance into pull requests, issues, tickets, wikis and chat, but never its name, its paths or its spec structure. A code comment never names it or any path outside its repo.
- The Progress block is a handoff contract; the next agent trusts it. After each step, before the next: `hive spec next --tick <comb>/<slug> <next step>` (`--done` after the last), then `hive spec progress <comb>/<slug> --state S --build B --note '<one-line result>'`.
- One worktree per task, cut and recorded by `hive worktree add`, retired only at close by `hive worktree retire`.
- Write each correction into the spec's lessons: `hive spec lesson <comb>/<slug> --correction C --takeaway T`. Promotion happens at close.
- A recorded decision that contradicts the plan gets raised at once, with its id and reason. Only the user supersedes it.
- Change learnings, terms, decision headers, spec headers and indexes through `hive`. Never hand-edit a generated file.
- `hive guide <topic>` holds the judgment for each kind of work: spec, grill, seed, curate, ship, close.

## Session-close checklist

- [ ] Progress is true: finished steps ticked, `← NEXT` on the next one, State, Build and Blocked on current.
- [ ] This session's corrections are in the spec's lessons.
- [ ] Each settled choice that passes the decision bar is recorded or proposed (`hive guide curate`).
- [ ] The worktree is named in the spec header, and anything uncommitted there is explained in Handoff notes.
- [ ] Landed work is closed (`hive guide close`).
