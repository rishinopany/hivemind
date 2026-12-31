# Changelog

## Unreleased

- `hive compact` is now `hive cap`: it seals old done specs into a summary, and a sealed spec is
  "capped".
- `hive garden` is now `hive inspect`.
- The old names still run as aliases with the same behavior; `hive --help` lists only the new ones.

## 0.1.0 — 2026-12-31

First public release. It replaces an earlier set of private agent skills with one CLI and text that
ships in this repo.

- `hive` is a noun-verb CLI (Python 3.9+, standard library only) and the only writer of structured
  data. Every command takes `--json` and every write `--dry-run`; exit codes are 2 usage, 3 not found,
  4 invalid input, 5 conflict and 1 other, and a failure prints a `next:` hint.
- Projects are combs (`hive comb`), registered in `registry.jsonl` under `combs/<comb>/`.
  `hive init --upgrade` moves an older `services/` root to the new layout.
- `hive init` creates the root as a git repo. `hive setup claude|codex|agents-md` writes a snippet into
  an agent's instructions file. `hive prime` prints the rules, checklist and ready list (`--hook` for a
  SessionStart hook). `hive guide <topic>` holds the procedure for spec, grill, seed, curate, ship and
  close.
- Workflow commands: `hive spec new|brief|check|progress|lesson|next|close`, `hive worktree`,
  `hive links`.
- `hive ready` lists open specs whose dependencies are closed. New records get hash IDs.
  `hive compact` summarizes old closed specs, and git keeps the originals.
- `install.sh` installs the CLI and links `hive`; it edits shell profiles and agent files only when
  asked.
