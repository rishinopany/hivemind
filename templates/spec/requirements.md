# Requirements

> Status: in-progress  <!-- in-progress → done (set done by `hive spec close <comb>/<slug>`) -->
> Issue: <#issue or n/a>
> Archetype: <feature | infra | migration | bugfix | chore>
> Worktree: <name @ path, or n/a; set to "removed <date>" by `hive spec close <comb>/<slug>`>
> PR(s): <appended on close>
> Closed: <date, set on --close>

## Context
What is being built/changed and **why** — the trigger and the intended outcome, in 2–4 sentences.
(No actor scaffolding required; state the problem and the goal directly.)

## Glossary
Do NOT copy definitions from the comb lexicon (`hive lex list --comb <comb>`).
List **only NEW terms this spec introduces**; for existing terms, a
one-line pointer suffices (e.g. "see lexicon: <term>, <term>"). Omit the
section entirely if this spec introduces no new terms.

| New term | Definition |
|----------|------------|
| ... | ... |

## Behavior (acceptance criteria — EARS)
The verifiable core. Use EARS syntax — every line is independently testable:
- **Ubiquitous:** THE <system> SHALL <behavior>.
- **Event:** WHEN <trigger>, THE <system> SHALL <behavior>.
- **State:** WHILE <in state>, THE <system> SHALL <behavior>.
- **Conditional:** IF <condition>, THEN THE <system> SHALL <behavior>.
- **Feature/context:** WHERE <context/feature active>, THE <system> SHALL <behavior>.

1. WHEN <trigger>, THE <system> SHALL <behavior>.
2. WHERE <context>, THE <system> SHALL <behavior>.

## Invariants (what must stay true)
Properties the change must NOT violate — the real risk surface for systems work. Examples: security
posture (least-privilege IAM), backward compatibility, data integrity, region/account constraints,
untouched adjacent behavior.
- ...

## Non-goals (explicitly out of scope)
What this task deliberately does NOT do — prevents scope creep and clarifies the boundary.
- ...

---
<!--
ARCHETYPE ADD-ONS — keep the block matching this spec's Archetype; delete the rest.
The four sections above (Context · Behavior · Invariants · Non-goals) are the universal base
and apply to every archetype.

### feature
## Capability & contract
- New behavior and its interface/API/CLI contract (inputs → outputs).
## User story (ONLY if genuinely user-facing — else delete)
As a <role>, I want <capability>, so that <benefit>.

### infra
## Desired resource state
- What resources should exist and their key configuration after this change.
## Guardrails
- IAM least-privilege scope, region/account/partition constraints, cost/quotas, encryption.
## Rollback
- How to safely revert (e.g. don't register the action; disable the stack; feature-gate).

### migration
## From → To
| Aspect | Before | After |
|--------|--------|-------|
| ... | ... | ... |
## Preserved invariants (backward compatibility)
- What must keep working identically across the migration (consumers, data, access patterns).
## Cutover & rollback plan
- Sequence, parallel-run/validation, and how to revert if it goes wrong.

### bugfix
## Symptom → Root cause → Expected behavior
- **Symptom:** observable failure.
- **Root cause:** the actual defect.
- **Expected:** correct behavior after the fix.
## Regression criterion
- The test/check that proves it's fixed AND stays fixed.

### chore
(Dependency bumps, config/lockfile changes, build hygiene — usually NO behavior change. The
Invariants + Verification sections carry the weight; Behavior may be a single "no functional change" line.)
## Change
- Exactly what changes (dep + version, config key + value, build setting) and why now.
## Verification
- How we prove nothing broke: build passes, tests pass, deploy/smoke checks — the evidence of no regression.
-->
