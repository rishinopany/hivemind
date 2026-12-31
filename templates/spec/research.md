# <research question, as a title>

> Status: in-progress  <!-- in-progress → done (set done by `hive spec close <comb>/<slug>`) -->
> Archetype: research
> Issue: <#issue or n/a>
> Worktree: n/a
> PR(s): n/a
> Blocked by: <upstream PR ids this research waits on, or n/a>
> Closed: <date, set on --close>

<!--
ONE file for a research task: a question to answer, not code to ship. There is no worktree, no PR
Plan and no build. The spec closes when Findings and Recommendation are written.

If the answer turns into work, name it under Recommendation as a follow-up spec and spec it
separately; do not grow this file into an implementation plan.

Delete every one of these comments and any section you do not need.
-->

## Question
The one question this research answers, and the decision it feeds. Say what a useful answer looks
like: a choice between named options, a yes/no with evidence, a number with its error bars.

## Sources
Where the evidence comes from: docs, code paths, tickets, people, experiments. One line each, with a
link or path, so a reader can check the finding against the source.
- ...

## Findings
What the evidence says, one finding per bullet, each tied to a source above. Facts first; keep
opinions for the Recommendation.
- ...

## Recommendation
The answer to the Question, and why, in a few sentences. Name what would change it.

Follow-ups: <svc>/<slug> specs to open, or none

## Open questions
What this research could not settle, and what it would take to settle it.
- ...

## Progress
<!-- THE HANDOFF CONTRACT. A fresh agent picking this task up reads this section first and resumes at
     the step marked ← NEXT. Update it after finishing each step, before starting the next: run
     `hive spec next --tick <comb>/<slug> <next step>` (`hive spec next --done <comb>/<slug>` after the last
     step), then refresh the State block and put the one-line result in Handoff notes. -->

**State:** not started | in progress | blocked | done
**Blocked on:** <nothing, or what and who/what would unblock it>

- [ ] 1. Gather the sources
- [ ] 2. Write the Findings
- [ ] 3. Write the Recommendation and Follow-ups

### Handoff notes
What the next agent would otherwise have to rediscover: sources already ruled out, an experiment's
exact command, a person who knows. Append; don't rewrite history here.
- ...

## Lessons
Raw capture during the task. Where an entry carries a durable rule, add a one- or two-line
`- **Takeaway:**` line; leave it out when the entry is task history.
