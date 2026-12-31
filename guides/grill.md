# Grilling a plan

> How to question the user about a task until you share one understanding of it.

Interview the user until you reach a shared understanding. Map the work as a design tree: each decision branches into the decisions that hang off it. Use it for a high-effort spec, or whenever the user asks to be grilled.

## Ground it first

Run `hive prime <comb>` and read the brief before the first question. The comb's lexicon is the glossary of record (`hive lex list --comb <comb>`). You are testing the user's plan against what the comb already says about itself and what its code does, not interviewing in a vacuum. A comb `hive` does not know gets seeded first.

## Work the tree in rounds

The frontier is every decision whose prerequisites are settled: the questions you can ask now without guessing at answers you have not heard. Ask the whole frontier in one round. Number each question and give your recommended answer:

```
Q1. <title>: <the question, with its options>
Recommended: <your answer and why>
```

Then wait. Each answer moves the frontier outward. A question that depends on another question still open belongs to a later round.

## Find facts yourself

Never ask the user for a fact you can look up in the code, config or data. Send that reading to a subagent if your agent supports one, and take back at most 10 lines of facts (paths, signatures, patterns). Do not block on it: only the questions downstream of a running lookup wait. The decisions belong to the user; put each to them and wait.

## Disciplines, all the time

- **Challenge against the glossary.** When the user's term conflicts with the lexicon or the spec's Glossary, say so at once: "The lexicon defines cancellation as X; you seem to mean Y. Which is it?"
- **Sharpen fuzzy words.** When a term is vague or overloaded, propose one precise term: "Account: the Customer or the User?"
- **Use concrete scenarios.** Invent cases that probe the edges between concepts: at the limit, when two overlap, when one is missing.
- **Check claims against the code.** When the user says how something works, verify it. Surface a contradiction; never let it slide.
- **Write resolutions as they settle.** Put each settled term or relationship into the spec right away (Glossary, Context, Behavior, Invariants, design Overview), never in a batch at the end. A refined canonical term is noted for the lexicon at close.

## Record decisions as they settle

When a question settles, test it against the decision bar (`hive guide curate`). If it passes, write the record now. The question you asked, the options you put and the user's answer become its Question, Options and Decision, and that answer is the approval.

## Done

The grill ends when the frontier is empty: every branch visited, nothing silently assumed, every qualifying fork recorded (`hive decision list --comb <comb>` shows each). Do not act on the result until the user confirms the shared understanding. A grill writes no implementation code and commits nothing.
