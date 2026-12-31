# Writing a spec

> How to plan a task: archetype, effort, EARS requirements, design sections, tasks, worktree.

A spec is for a task being planned for implementation. A document to keep goes in the comb's `artifacts/`. Before creating one, check `hive spec list --comb <comb> --open`: extend an open spec that covers the same work. Create with `hive spec new <comb> <slug> --archetype A [--effort E]`.

## Archetype and effort

Pick the archetype, state it, and ask only if ambiguous: `feature`, `infra`, `migration`, `bugfix`, `chore`, or `research` (investigate, compare, evaluate). Effort scales the questioning; `bugfix` and `chore` default to low, the rest to med.

- **low**: ask at most one question, and only when blocked. Fill the rest with defaults marked `(assumed)`. One file, `spec.md`, shaped for implementation: Goal (2 to 3 sentences), **Changes** (a file-by-file table of edits with real paths and symbols, plus what must not change), Verification (real commands, real expected results), Progress, Lessons. No EARS. If it needs an architecture talk, phases or more than one pull request, switch to the full bundle.
- **med**: ask 2 to 4 questions on real ambiguity (scope, interfaces, invariants, edge cases), then write requirements, design, tasks and lessons.
- **high**: grill one question at a time until the user says done (`hive guide grill`).
- **research**: one `research.md` (Question, Sources, Findings, Recommendation). No worktree, no pull request, no build. It closes when Findings and Recommendation are written; follow-up specs go on the Recommendation's `Follow-ups:` line.

## Requirements: not user stories

Most work is not user-facing: no "As a <role>". Every spec has Context (what and why), **Behavior** as EARS clauses (`WHEN/WHILE/IF/WHERE ... THE SYSTEM SHALL ...`, the testable core), **Invariants** (what must stay true: security posture, compatibility, account and region limits) and Non-goals. Keep one archetype add-on and delete the rest:

- feature: Capability and contract; a user story only if truly user-facing.
- infra: Desired resource state, Guardrails (access, region, account, cost), Rollback.
- migration: From and To, Preserved invariants, Cutover and rollback. Its exit is the unchanged end-to-end test plus before and after numbers from identical requests (record each baseline's warm or cold state). Before designing workarounds, list the old system's actions with no direct equivalent and ask which still matter.
- bugfix: Symptom, Root cause, Expected behavior, Regression criterion.
- chore: Change and Verification; Invariants carry the weight.

A grep gate that "must return nothing" is run on main first and scoped to the files the requirements cover. Glossary: only new terms.

## Design: only the sections the archetype needs

Always keep Overview (only what changes; point to the brief for the rest), Components and Interfaces, and Testing Strategy. Delete the rest; no stubs.

| Archetype | Also keep |
|---|---|
| feature | Architecture, Data Models, Error Handling, Phases, Risks |
| infra | Architecture, Phases, Risks |
| migration | Architecture, Data Models (From and To), Phases, Risks |
| bugfix | Error Handling |
| chore | none |

Locate each edit by symbol or content, never by line number. When two docs disagree about what an upstream component emits, design for both. Grep any constant you name, and check a per-stage bound against every stage's config.

## Tasks

Agent-sized steps, dependencies, verification per step, and a Progress block (`hive spec new` puts `← NEXT` on step 1). Run `hive spec check` before handing it off. Order the pull request plan by what lands first: a resource another stack references merges first. A guardrail that rejects existing bad config ships with its cleanup. A one-off data repair is code: tested, its runner named, a task filed to delete it. A pull request that renames a public name is rebased and rebuilt just before merge. On a comb that lands on main, drop the plan; each step ends at a verified commit. An upstream pull request the task waits on goes in `Blocked by`, never `PR(s)`.

## Worktree

Default yes for feature, infra and migration; no for bugfix, chore, research, and any comb that lands on main. `hive worktree add <comb>/<slug> --repo <path>` cuts it from a fresh `origin/<default>` (never the parent checkout's HEAD, which may hold another session's commits), reuses an existing one, and records it in the header. A fresh worktree has no build output: plan a full build first. A deploy check asserts the expected value in the deployed resource, never the deploy's exit code.

## Rules

- Questions stay with the user. Send code reading to a subagent if your agent supports one: say what the design needs, have it read `origin/main`, and take back at most 10 lines of facts.
- The spec holds no decisions of its own. A choice that binds the comb beyond this task is a decision record (`hive guide curate`).
- Specs are living documents; reopen one with `hive spec set <comb>/<slug> Status in-progress`.
- Speccing writes no implementation code and commits nothing.
