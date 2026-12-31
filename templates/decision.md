# D0000 — <decision, stated as the thing chosen>

> Date: <YYYY-MM-DD>
> Status: accepted        <!-- accepted | superseded by <id> | revisited -->
> Spec: <spec slug that raised it, or n/a>
> PR(s): <PR that implemented it, or n/a>

<!--
One decision per file, named by its id (`demo-D-7b0e-one-mwaa-env-per-stage.md`; older roots: `D0007-...`).
These live in the **comb's** `decisions/` log, one id space shared by all its specs — never a
per-spec copy. If the rule dies with the task that raised it, it belongs in that spec, not here.
A grill (`hive guide grill`) writes these as a frontier question settles, so the reasoning survives the conversation
that produced it. Regenerate the index with `hive index` after adding one.

Write it for an agent six months from now who is about to "improve" this and needs to know why not.
Use the comb's lexicon terms (`hive lex list --comb <comb>`), one term per concept. Delete these comments.
-->

## Question
What was actually being decided, in one or two sentences. State it as the open question it was, not as
the answer, so a future reader can tell whether their situation is the same question.

## Options
The alternatives genuinely on the table. If an option was rejected for a reason that still holds, that
reason is the most valuable line in this file.

- **A — <name>:** <what it would mean> · rejected because <reason>
- **B — <name>:** <what it would mean> · **chosen**

## Decision
The option taken, stated plainly and in the present tense, as a rule the comb now follows.

## Why
The constraint that settled it. Prefer the one fact that made the alternatives untenable over a list of
mild preferences.

## Consequences
What this now forces, forbids, or costs — including anything a future agent might otherwise "fix" back
to the rejected option.
- ...
