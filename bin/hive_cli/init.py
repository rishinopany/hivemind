"""`hive init`: create a HiveMind root as a git repo; `--upgrade` moves a `services/` root to `combs/`."""

import json
import os
import re
import subprocess

from . import index, output, records, registry
from .common import COMBS, LEGACY_COMBS, HiveError, read_or_none, write_atomic
from .lock import LOCK_NAME, hive_lock

GITATTRIBUTES = "*.jsonl merge=union\n"
GITIGNORE = ".cache/\n%s\n" % LOCK_NAME
SKELETON = (COMBS + "/.gitkeep", "workflow/.gitkeep", "registry.jsonl", ".gitattributes", ".gitignore")
UPGRADE_MSG = "hive init --upgrade: move services/ to combs/, registry key service to comb"


def register(sub):
    p = output.noun(sub, "init", "Create the HiveMind root, or upgrade an older one in place.", [
        "hive init",
        "hive init --root ~/notes/hive",
        "hive init --upgrade --dry-run",
    ], "the root: combs/, workflow/, registry.jsonl, .gitattributes, .gitignore, a git repo and a commit; "
       "--upgrade moves services/ to combs/, renames the registry's service key to comb and re-renders the "
       "indexes, then commits", detail=" Rerunning it changes nothing.")
    p.set_defaults(func=main)
    p.add_argument("--root", help="the root to create (default: $HIVEMIND_ROOT, else ~/.hivemind)")
    p.add_argument("--upgrade", action="store_true", help="move services/ to combs/ and rename the registry key")
    output.flags(p, write=True)


def _git(hive_root, *args):
    r = subprocess.run(["git", "-C", hive_root] + list(args), capture_output=True, text=True)
    if r.returncode:
        raise HiveError("git %s failed: %s" % (" ".join(args), r.stderr.strip()), 1, "git -C %s status" % hive_root)
    return r.stdout


def _commit(hive_root, msg, paths=None):
    """Commit `paths` (every change when None); a no-op when nothing is staged."""
    # A path gone from disk and index (a deletion a failed run staged) is only committed: `git add` rejects it.
    add = [p for p in paths or ["."] if os.path.lexists(os.path.join(hive_root, p))
           or _git(hive_root, "ls-files", "--", p).strip()]
    if add:
        _git(hive_root, "add", "-A", "--", *add)
    if not _git(hive_root, "status", "--porcelain", "--", *(paths or ["."])).strip():
        return
    who = [] if subprocess.run(["git", "-C", hive_root, "config", "user.email"], capture_output=True).returncode == 0 \
        else ["-c", "user.name=hive", "-c", "user.email=hive@localhost"]
    _git(hive_root, *who, "commit", "-q", "-m", msg, "--", *(paths or ["."]))


def _missing(hive_root):
    """[(relative path, text)] for each part of the root's skeleton that is missing or incomplete."""
    out = [(d + "/.gitkeep", "") for d in (COMBS, "workflow") if not os.path.isdir(os.path.join(hive_root, d))]
    if not os.path.exists(os.path.join(hive_root, "registry.jsonl")):
        out.append(("registry.jsonl", ""))
    for rel, want in ((".gitattributes", GITATTRIBUTES), (".gitignore", GITIGNORE)):
        cur = read_or_none(os.path.join(hive_root, rel)) or ""
        lacking = [l for l in want.splitlines() if l not in cur.splitlines()]
        if lacking:
            out.append((rel, cur + ("\n" if cur and not cur.endswith("\n") else "") + "".join(l + "\n" for l in lacking)))
    return out


def _in_head(hive_root, rels):
    """The members of `rels` (top-level names or paths) that HEAD holds; none before the first commit."""
    if subprocess.run(["git", "-C", hive_root, "rev-parse", "--verify", "-q", "HEAD"], capture_output=True).returncode:
        return set()
    return {rel for rel in rels if _git(hive_root, "ls-tree", "--name-only", "HEAD", "--", rel).strip()}


CELL_SPLIT = re.compile(r"(?<!\\) \| ")
WORKSPACE_CELL = re.compile(r"^`([^`]*)`(?: \(root `([^`]*)`\))?(?: \((.*)\))?$")


def _import_table(hive_root):
    """registry.jsonl text holding the rows of the index.md table; exit 5 when a row does not import exactly."""
    text = read_or_none(os.path.join(hive_root, "index.md")) or ""
    rows, bad = [], []
    for line in (l for l in text.split("\n") if l.startswith("| [`")):
        cells = CELL_SPLIT.split(line[2:-2]) if line.endswith(" |") else []
        m = re.match(r"^\[`([^`]+)`\]", cells[0]) if len(cells) == 5 else None
        ws = WORKSPACE_CELL.match(cells[1].replace("\\|", "|")) if m else None
        if not ws:
            bad.append(line)
            continue
        row = {"comb": m.group(1), "workspace": ws.group(1)}
        row.update({k: v for k, v in (("root", ws.group(2)), ("note", ws.group(3))) if v})
        pkgs, purpose = (c.replace("\\|", "|") for c in cells[2:4])
        row.update(packages=pkgs.split(", ") if pkgs else [], purpose=purpose)
        if registry.row_line(hive_root, row, {row["comb"]: cells[4]}) != line:
            bad.append(line)
        rows.append(row)
    if bad:
        raise HiveError("registry.jsonl is missing and these index.md rows do not import exactly; nothing written:\n  "
                        + "\n  ".join(bad), 5, "hive init --upgrade --dry-run  # after writing registry.jsonl by hand, one JSON "
                        "row per comb (schema/registry.schema.json)")
    records.validate("registry", rows, [])
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def _legacy(hive_root):
    return os.path.isdir(os.path.join(hive_root, LEGACY_COMBS))


def main(a, hive_root):
    hive_root = os.path.abspath(os.path.expanduser(a.root or hive_root))
    is_git = os.path.exists(os.path.join(hive_root, ".git"))
    if _legacy(hive_root) and not a.upgrade:
        raise HiveError("%s still uses services/; upgrade it instead" % hive_root, 5, "hive init --upgrade --dry-run")
    if a.upgrade and not _legacy(hive_root) and not os.path.isdir(hive_root):
        raise HiveError("no root at %s to upgrade" % hive_root, 3, "hive init --root %s" % hive_root)
    skeleton = _missing(hive_root)
    if a.upgrade and _legacy(hive_root):
        skeleton = [(rel, t) for rel, t in skeleton if not rel.startswith(COMBS + "/")]
        # An older root may keep its registry only as the index.md table: import it, never mask it.
        skeleton = [(rel, _import_table(hive_root) if rel == "registry.jsonl" else t) for rel, t in skeleton]
    # A run whose commit failed left its files on disk: finish by committing them, not by reporting unchanged.
    pending, finish = [], False
    if is_git and not skeleton:
        head = _in_head(hive_root, list(SKELETON) + [LEGACY_COMBS])
        pending = [rel for rel in SKELETON if rel not in head and os.path.exists(os.path.join(hive_root, rel))]
        finish = LEGACY_COMBS in head and not _legacy(hive_root)
    actions = []
    if not os.path.isdir(hive_root):
        actions.append("create %s" % hive_root)
    if not is_git:
        actions.append("git init %s" % hive_root)
    actions += ["write %s" % rel for rel, _ in skeleton]
    actions += ["commit %s, left uncommitted by an earlier run" % rel for rel in pending]
    if finish:
        actions.append("finish the uncommitted services/ to combs/ upgrade: rewrite registry.jsonl, re-render the "
                       "indexes")
    moves = _upgrade_plan(hive_root) if a.upgrade and _legacy(hive_root) else []
    if moves and not is_git:
        actions.append("commit the root as it is before the upgrade")
    actions += moves
    if actions:
        actions.append("commit")
    if output.DRY_RUN or not actions:
        return _done(hive_root, actions)

    os.makedirs(hive_root, exist_ok=True)
    with hive_lock(hive_root):
        if not is_git:
            _git(hive_root, "init", "-q")
        for rel, text in skeleton:
            path = os.path.join(hive_root, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            write_atomic(path, text)
        paths = None if not is_git else [rel for rel, _ in skeleton]
        if moves:
            if not is_git:
                # Its own commit, so the upgrade commit alone can be reverted.
                _commit(hive_root, "hive init: the root before the services/ to combs/ upgrade")
            touched = _upgrade(hive_root)
            if is_git and not _git(hive_root, "ls-files", "--", LEGACY_COMBS).strip():
                touched.remove(LEGACY_COMBS)
            _commit(hive_root, UPGRADE_MSG, None if not is_git else paths + touched)
        elif finish:
            _commit(hive_root, UPGRADE_MSG, [LEGACY_COMBS] + pending + _rewrite(hive_root))
        else:
            _commit(hive_root, "hive init", None if not is_git else paths + pending)
    return _done(hive_root, actions)


def _done(hive_root, actions):
    def human():
        for act in actions:
            print(("would " if output.DRY_RUN else "") + act)
        if not actions:
            print("unchanged: %s is already initialized" % hive_root)
    return output.emit({"root": hive_root, "actions": actions, "unchanged": not actions, "dry_run": output.DRY_RUN},
                       human)


def _upgrade_plan(hive_root):
    combs_dir = os.path.join(hive_root, COMBS)
    if os.path.isdir(combs_dir) and [n for n in os.listdir(combs_dir) if n != ".gitkeep"]:
        raise HiveError("both services/ and a non-empty combs/ exist under %s; merge them by hand" % hive_root, 5,
                        "ls %s %s" % (os.path.join(hive_root, LEGACY_COMBS), combs_dir))
    names = sorted(n for n in os.listdir(os.path.join(hive_root, LEGACY_COMBS))
                   if os.path.isdir(os.path.join(hive_root, LEGACY_COMBS, n)))
    out = ["move %s/%s/ -> %s/%s/" % (LEGACY_COMBS, n, COMBS, n) for n in names]
    rows = records.Scope(hive_root, "registry", "").load()
    raw = read_or_none(os.path.join(hive_root, "registry.jsonl")) or ""
    if '"service"' in raw:
        out.append("rewrite registry.jsonl: key service -> comb in %d row(s)" % len(rows))
    out.append("re-render index.md, open-work.md and each specs/ and decisions/ README.md")
    return out


def _upgrade(hive_root):
    """Move services/ to combs/, write registry.jsonl in the new form, re-render every index; the paths touched."""
    combs_dir = os.path.join(hive_root, COMBS)
    if os.path.isdir(combs_dir):
        for n in os.listdir(combs_dir):
            os.unlink(os.path.join(combs_dir, n))  # only .gitkeep: _upgrade_plan refused anything else
        os.rmdir(combs_dir)
    # Hand edits are judged against the render before the move, so the new link paths do not count as one.
    refused = [rel for rel, _ in records.view_plan(hive_root)[1]]
    os.rename(os.path.join(hive_root, LEGACY_COMBS), combs_dir)
    return [LEGACY_COMBS] + _rewrite(hive_root, refused)


def _rewrite(hive_root, refused=()):
    """Rename the registry key and re-render every index on a moved root; the paths touched besides services/."""
    sc = records.Scope(hive_root, "registry", "")
    if sc.exists:
        # Only the key renames: fields the current schema does not know are kept, not dropped.
        write_atomic(sc.path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in sc.load()))
    more, late = records.view_plan(hive_root)
    refused = set(refused) | {rel for rel, _ in late}
    planned = index.plan(hive_root) + [(rel, t) for rel, t in more if rel not in refused]
    index.apply(hive_root, planned, False, out=output.info())
    for rel in sorted(refused):
        print("hive: %s was edited by hand; left as is (fold the edit in, then run `hive index`)" % rel,
              file=output.info())
    # Every view it owns, written now or by an earlier run whose commit failed.
    return [COMBS, "registry.jsonl"] + [rel for rel, _ in planned if not rel.startswith(COMBS + "/")]
