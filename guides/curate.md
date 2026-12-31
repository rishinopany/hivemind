# Curating lessons and decisions

> How to turn a task's lessons (nectar) and inspect findings into learnings (honey), terms, links and decision records.

Curate at close, or when `hive inspect --comb <comb>` reports findings. Candidates: each Takeaway in the spec's lessons, review entries, feedback your agent keeps in its own memory for this workspace (read only), and links in the spec and `artifacts/`. A Takeaway says a rule exists; it does not say where it belongs or whether it clears the bar.

## Route each candidate (first match wins)

- **lexicon**: a term that is ambiguous or used everywhere in this comb.
- **learning**: binds this comb: its conventions, gotchas, corrected assumptions.
- **skill**: changes how one skill, agent or instruction file you maintain runs a step. Edit that file; `hive learn mv <id> --to skill:<path>` moves an existing learning there.
- **workflow**: binds any task on any comb and no one file owns it (the agent's habits, git, this machine). `hive learn add --workflow`.
- **links**: a link of one of `links.md`'s kinds (`hive links add`).
- **decision**: passes the decision bar below. Propose it; never write one without approval.
- **noop**: none of these, or it fails the bar. It stays in the lessons as task history.

Wrong scope never drops a lesson. A durable rule not about this comb goes to skill, else workflow. A Takeaway that hedges about scope ("arguably global") is a lesson routed with nowhere to file it.

## The bar for a learning

Most lessons stay task history.
- **Forward-looking**: it stops a fresh agent repeating a mistake on a future task. Learnings are not a changelog.
- **Not recoverable from the code.** If reading the merged code leads a fresh agent to the right thing, it is noop. Keep it anyway when it guards against an agent "fixing" working code back into the mistake.
- **High-level**: the rule, not the mechanics.
- **Concise**: one imperative line; two at most. A paragraph stays in the lessons and only its rule is promoted.
- **Re-test the Takeaway** against the merged code; it was written before the merge.

## Apply it

1. Find the nearest entries: `hive learn list --comb <comb> --grep '<terms>' --full` (`--workflow` for workflow; `hive lex list --grep` for a term).
2. Classify: **add** (nothing covers it), **update** (one stale or weaker entry; rewrite it), **merge** (several say one thing; keep one, rewrite, remove the rest), **delete-existing** (an entry is wrong or obsolete), **noop**.
3. Inspect findings are leads, not orders. A dangling reference: grep the token and its likely new names; update a moved pointer; delete only when the guarded thing is gone. An external name (a cloud API, a flag, a library symbol) is never grounds to delete. An unconfirmed or sourceless entry still true gets `hive learn confirm <id>`, and `--source` when you can name its origin.
4. Enforce the caps in `caps.py`. Over a cap, merge or delete oldest-unconfirmed, then lowest-value entries. Make the write that pushed it over; never skip one to stay under.
5. Write through `hive learn add|set|rm|confirm` and `hive lex add|set|rm`, one call per change. A rule over 160 characters fails validation.

Report one line per change (added, updated, merged, deleted with reason, confirmed, proposed decision, kept as history). Leave the lessons file intact.

## The decision bar

A question earns a decision record when its answer **closes off a real alternative** and the rule **binds the comb beyond the task** that raised it. Both, or it stays in the spec. Test: would an agent on an unrelated task here in six months be wrong to ignore it? A rule about how the work is done (the agent's workflow, the build and pull request path, this machine) is a workflow learning instead.

**Approval.** The user approves every record before it exists. In a grill, their answer is the approval. Elsewhere, draft the Question, Options and Decision, say which half of the bar each clause meets, and wait for yes. A remark in passing is a candidate, never approval.

**Writing.** `hive decision add --comb <comb> --title "<the rule>" --spec <slug>` numbers it and prints its path. Fill the body: Question as asked, Options with the reason each loser lost, Decision as a present-tense rule, Why, and Consequences (what it now forbids). Use the lexicon's terms. Change header fields with `hive decision set`.

**Superseding.** Never edit an old decision. Add the new one with `--supersedes D<NNNN>`; the old body stays readable.
