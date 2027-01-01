<p align="center"><img src="assets/logo.svg" alt="HiveMind logo: a bee in a honeycomb cell" width="160"></p>

# HiveMind

HiveMind is project memory and task specs for coding agents, kept as plain text in a git repo and
driven through one CLI, `hive`. Each project gets a brief, a lexicon of its terms, the rules learned
the hard way, a decision log and the specs for work in flight. An agent reads them before it works and
writes back what it learned. There is no database and no server, and it works with any agent that can
run a shell command.

## Install

It needs `python3` 3.9 or newer and git. Nothing else.

```bash
git clone https://github.com/rishinopany/hivemind.git
cd hivemind && ./install.sh
```

`install.sh` copies the CLI to `~/.local/share/hivemind` and links `~/.local/bin/hive`. It prints the
next command, and a PATH hint if `~/.local/bin` is not on PATH. It edits no shell profile or agent file
unless you ask: `--shell-rc FILE` appends a PATH export, `--setup HOST` runs `hive setup`. Other flags
are `--prefix DIR`, `--bin-dir DIR` and `--dry-run`; see `./install.sh --help`. Rerunning it changes
nothing unless the source changed. It replaces only a prefix it installed (one holding its
`.hive-install` marker) or an empty one, and refuses any other directory.

## Start

```bash
hive init                              # create the root: ~/.hivemind, or $HIVEMIND_ROOT
hive setup claude --global             # or: codex --global, agents-md --file path/to/AGENTS.md
hive comb add myapp --workspace ~/src/myapp --purpose 'What myapp does'
hive prime                             # what an agent reads at session start
```

`hive setup` writes a short snippet between `<!-- hivemind:begin -->` and `<!-- hivemind:end -->` in
the agent's instructions file. It tells the agent to run `hive prime` first. For Claude Code it also
adds a SessionStart hook that runs `hive prime --hook`. `hive setup <host> --check` reports whether the
snippet is current.

### What to put in AGENTS.md

`hive setup` writes this block for you. To add it by hand, for an agent `hive setup` has no host for,
paste it into that agent's instructions file (`AGENTS.md`, `CLAUDE.md`, or the equivalent):

```markdown
## HiveMind

This machine tracks work with HiveMind: per-project notes, rules, decisions and task specs, kept by the `hive` CLI.

- At session start, run `hive prime` (or `hive prime <comb>` for one project) and follow what it prints.
- `hive --help` and `hive <noun> --help` list the commands; `hive guide` explains how to do a task.
- Record what you learn through `hive` commands. Never edit the files `hive` generates.
```

The block is enough to get an agent started. These optional lines, kept outside the markers, make the
agent use the rest of the workflow:

```markdown
- Plan non-trivial work (three or more steps, or an architectural choice) as a HiveMind spec: pick
  work from `hive ready`, and follow `hive guide spec` and `hive guide close`.
- Record each correction from the user in the spec's lessons with `hive spec lesson`.
- HiveMind is private notes. Never quote its paths, comb names or record IDs in commits, pull
  requests or code comments.
- Leave the text between the `hivemind` markers alone; `hive setup` rewrites it.
```

## The model

- **Root.** The hive: one directory, a git repo of its own (`~/.hivemind` by default). It holds your
  data. The CLI lives in this repo; the root holds no code.
- **Comb.** One project: a workspace path, its packages and a purpose, registered in
  `registry.jsonl`. Each comb has a hand-written `overview.md`, a `links.md` (its waggle: where to
  find things), and the records below under `combs/<comb>/`.
- **Spec.** A task's plan under `combs/<comb>/specs/<date-slug>/`: `spec.md` for small work, or
  requirements, design, tasks and lessons for larger work. A Progress block is the handoff between
  sessions.
- **Learnings.** One-line rules with a why and a source, per comb (`learnings.jsonl`) or for every task
  (`workflow/learnings.jsonl`). They grow when a task closes: its lessons are the nectar, promoted
  into learnings, the honey. The workflow learnings and `hive guide rules` are the
  colony rules every task follows.
- **Lexicon.** Terms an agent cannot infer (`lexicon.jsonl`), so agent and human mean the same thing.
- **Decisions.** One file per real fork: the options, the choice and why, so a rejected option does
  not come back. A reversal supersedes the old decision.
- **Ready.** `hive ready` lists open specs whose `Depends on` specs are all closed: the work you can
  pick up.

Records get hash IDs (`myapp-L-3f2a9c`), so two machines sharing one root (an
apiary) rarely pick the same ID; after a merge, `hive inspect` reports any ID that landed twice. `hive cap`
seals old closed specs into a summary; git keeps the originals.

## Guides

The procedure for each kind of work ships as text the agent prints when it needs it:

```bash
hive guide            # list the topics
hive guide spec       # how to plan a task
```

Topics: `rules`, `spec`, `grill`, `seed`, `curate`, `ship`, `close`. `hive prime` with no comb prints
the rules, the session-close checklist and the ready list.

## Commands

| Command | What it does |
|---------|--------------|
| `hive init` | Create the HiveMind root, or upgrade an older one in place |
| `hive setup` | Point an agent at HiveMind: write the snippet into its instructions file |
| `hive prime` | Print the priming context: the workflow rules, or one comb's |
| `hive guide` | Print how to do one kind of work, or list the topics |
| `hive comb` | List or change the comb registry |
| `hive spec` | Create, read, lint and update specs: header fields, Progress, lessons, closing |
| `hive ready` | List open specs whose dependencies are all closed |
| `hive links` | Add reference links to a comb's `links.md` |
| `hive worktree` | Cut, inspect and retire the git worktree a spec names |
| `hive learn` | List or change learnings |
| `hive lex` | List or change lexicon terms |
| `hive decision` | List, add or change decision headers |
| `hive index` | Regenerate the indexes and rendered views |
| `hive inspect` | Run the upkeep checks: duplicate IDs, missing sources, dangling references and more |
| `hive cap` | Seal closed specs into a summary to shrink the root |

`hive <noun> --help` leads with examples and says which files the command changes.

## Contract

- Structured data (learnings, terms, decision headers, registry rows, spec headers, Progress) changes
  only through `hive`. It validates against `schema/`, writes under a lock and re-renders the markdown
  views in the same call. Prose (overviews, spec bodies, decision bodies) you edit directly.
- `hive` refuses to overwrite a record view (a decision header, the `index.md` table) that was edited by
  hand since its last render, and prints the diff. Indexes (`open-work.md`, each `specs/` and
  `decisions/` README) are regenerated whole from their sources: change the sources, not the index.
- Every command takes `--json`: one `{"schema_version": 1, "data": ...}` object on stdout.
- Every write takes `--dry-run`. Repeating a write reports `unchanged`.
- Exit codes: 0 ok, 1 other error, 2 usage, 3 not found, 4 invalid input, 5 conflict (a held lock or a
  hand-edited view). A failure prints a `next:` line with a command that fixes it.

## Plain text and privacy

Everything in the root is markdown, JSONL or JSON Schema. You can read it, grep it and diff it, and
git holds its history. The root is yours: nothing in this repo publishes it, and the rules tell agents
to carry a spec's substance into pull requests and tickets but never its name, paths or structure.

## Credits

`hive ready`, hash IDs and the session-start prime hook are modeled on
[beads](https://github.com/gastownhall/beads) (MIT).

## License

MIT. See [LICENSE](LICENSE).
