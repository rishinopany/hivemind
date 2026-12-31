# Seeding a comb

> How to write a new comb's brief, detail files, links and lexicon from its docs and code.

A comb is one project HiveMind knows: a brief `hive prime` inlines, detail files it lists for reading on demand, a `links.md`, and its learnings and lexicon. Seed only a comb that does not exist; refresh an existing one instead (`hive guide close`).

## Before writing

- Find the workspace and its packages (the git repos under its `src/`). When the name-to-workspace mapping is not obvious, confirm it with the user.
- Ask once for design-doc and threat-model links. They are the most valuable sources and you cannot guess them.
- Reading the sources is heavy and the output is a few KB. Hand the reading and writing to a subagent if your agent supports one, with this page as its contract; take back a short report: files written, each file's size against its cap, sources used, anything ambiguous. Never echo source back.
- Read in this order, as needed: each package's README and development notes, any planning folder, key config and constants files (a constants file is the best lexicon source), then the external docs. Note each package's current commit and build type.

## What to write

Lean and high signal per byte: cut anything the code shows or another file already says. `hive inspect --status --comb <comb>` prints each file's size against its cap.

- **The brief** (`overview.md`): `hive prime` inlines it on every prime, so it holds what every task needs and nothing else, within `OVERVIEW_MAX_BYTES` and `OVERVIEW_MAX_LINES`. Stamp `last-verified` with today and each package's commit. Lead with an At a glance table (packages, stages and accounts, triggers, canonical doc links). Then Purpose, capabilities, a short Architecture (at most one ASCII diagram; link a design doc's diagram rather than redraw it), Packages (role, entry points, key paths; 3 to 6 bullets each, no class internals or signatures), a Security summary that links the threat model as canonical, and a Current state snapshot, never a changelog. Gotchas a fresh agent would trip on stay in the brief.
- **Detail files** (`overview/<topic>.md`): depth some tasks need and others do not (a deploy flow, a subsystem, the auth model), one topic each. Line 1 is `> Read when: <the question it answers that the brief does not>`; `hive prime` prints it. Write one only when the sources hold that depth; none is fine.
- **Code pointers**, in both: a repo path plus a symbol or grep-able string, `` `<path>` -> `<symbol>` ``, never a line number. `hive inspect` greps each on main.
- **Links** (`links.md`): keep its six sections and fill them from the docs and tickets you read, one `hive links add <comb> --section S --title T --url U --when W` each. An empty section stays an empty heading. A page family goes in once, as its root page. Runbooks and dashboards stay out.
- **Create** the comb with `hive comb add <comb> --workspace <path>`, one `--package` per package (`--discover-packages` lists them). It writes the skeleton from the templates and registers it.
- **Learnings stay empty.** Do not pre-seed them from docs; they come from tasks. Rules that bind every comb live in the workflow learnings, which a new comb neither creates nor copies.
- **Lexicon**: the comb's ubiquitous language, one `hive lex add` per term. Lead with disambiguations, terms that mean something non-obvious here (`--table disambiguation --term ... --meaning ... --trap ...`); other terms go in `--table terms`. Skip one-off names the code makes plain.

## Done

`hive lex list --comb <comb>` prints the terms, `hive index --check` exits 0, and `hive inspect --comb <comb>` shows no over-cap and no dangling reference you can fix. Summarize and link design and threat content; do not inline it. Then prime the comb in a fresh session to check it reads well.
