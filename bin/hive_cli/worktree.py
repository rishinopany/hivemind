"""`hive worktree add|check|retire`: a spec's git worktree, cut from origin's default branch and removed only
when its tree is clean and its branch merged. Removal never forces: a refused worktree stays on disk."""

import datetime
import json
import os
import shutil
import subprocess

from . import output, specs
from .comb import default_branch
from .common import HiveError, read
from .lock import hive_lock


def git(d, *args):
    try:
        r = subprocess.run(["git", "-C", d] + list(args), capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        return 124, "", "git %s timed out" % args[0]
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def not_worktree(path, branch):
    """Why `path` is not a git worktree with `branch` checked out, or None when it is."""
    code, top, _ = git(path, "rev-parse", "--show-toplevel")
    if code or os.path.realpath(top) != os.path.realpath(path):
        return "it is not the top of a git worktree"
    _, head, _ = git(path, "rev-parse", "--abbrev-ref", "HEAD")
    return None if head == branch else "it has %s checked out, not %s" % (head or "nothing", branch)


def _stamp(hive_root, s, value):
    """Set the spec's Worktree header under the lock; the paths written."""
    with hive_lock(hive_root):
        s = specs.get_spec(hive_root, s.id)
        text = read(s.header_path)
        new = specs.set_header(text, os.path.basename(s.header_path), "Worktree", value)
        return specs._write(hive_root, {s.header_path: text}, {s.header_path: new})


# ---- add

def cmd_add(a, hive_root):
    s = specs.get_spec(hive_root, a.spec)
    have = [(n, p) for n, p in s.worktrees() if p and os.path.isdir(p)]
    if have:
        name, path = have[0]
        why = not_worktree(path, name)
        if why:
            output.fail(output.CONFLICT, "%s's Worktree header names %s, but %s" % (s.id, path, why),
                        "hive worktree check %s" % s.id)
        return output.report([], "%s: reusing %s @ %s" % (s.id, name, path), spec=s.id, path=path, branch=name)
    repo = os.path.abspath(os.path.expanduser(a.repo))
    if git(repo, "rev-parse", "--git-dir")[0] != 0:
        output.fail(output.NOT_FOUND, "%s is not a git repository" % repo, "ls %s" % repo)
    path = os.path.abspath(os.path.expanduser(a.path)) if a.path else os.path.join(
        os.path.dirname(repo), "worktrees", "%s-%s" % (os.path.basename(repo), s.slug))
    # A worktree left by an add whose stamp failed is this spec's: stamp it rather than refuse.
    found = os.path.exists(path)
    why = found and not_worktree(path, s.slug)
    if why:
        output.fail(output.CONFLICT, "%s exists and is not this spec's worktree: %s" % (path, why),
                    "hive worktree add %s --repo %s --path <other path>" % (s.id, a.repo))
    if not output.DRY_RUN and not found:
        code, _, err = git(repo, "fetch", "-q", "origin")
        if code:
            output.fail(output.OTHER, "git fetch origin failed in %s: %s" % (repo, err), "git -C %s fetch origin" % repo)
        base = default_branch(repo)
        if git(repo, "rev-parse", "-q", "--verify", "refs/heads/" + s.slug)[0] == 0:
            code, _, err = git(repo, "worktree", "add", path, s.slug)
        else:
            code, _, err = git(repo, "worktree", "add", "-b", s.slug, path, "origin/" + base)
        if code:
            output.fail(output.OTHER, "git worktree add failed: %s" % err, "git -C %s worktree list" % repo)
    written = _stamp(hive_root, s, "%s @ %s" % (s.slug, path))
    return output.report(written, "%s: worktree %s @ %s" % (s.id, s.slug, path), spec=s.id, path=path,
                         branch=s.slug)


# ---- check

def inspect(path, fetch=True):
    """The facts the retire gate and `check` need about one worktree."""
    info = {"path": path, "present": os.path.isdir(path)}
    if not info["present"]:
        return info
    code, top, err = git(path, "rev-parse", "--show-toplevel")
    if code:
        info["error"] = err or "not a git worktree"
        return info
    base = default_branch(path)
    if fetch:
        code, _, err = git(path, "fetch", "-q", "origin")
        if code:
            info["fetch_error"] = err or "git fetch origin failed"
    upstream = "origin/" + base
    has_up = git(path, "rev-parse", "-q", "--verify", upstream + "^{commit}")[0] == 0
    _, head, _ = git(path, "rev-parse", "HEAD")
    _, branch, _ = git(path, "rev-parse", "--abbrev-ref", "HEAD")
    code, status, err = git(path, "status", "--porcelain")
    if code:
        info["error"] = "git status failed: %s" % (err or "exit %d" % code)
        return info
    info.update(branch=branch, head=head, default=upstream, dirty=status.splitlines())
    if has_up:
        _, log, _ = git(path, "log", "--format=%h %s", "%s..HEAD" % upstream)
        _, behind, _ = git(path, "rev-list", "--count", "HEAD..%s" % upstream)
        _, stat, _ = git(path, "diff", "--numstat", "%s...HEAD" % upstream)
        ins = dels = 0
        for line in stat.splitlines():
            parts = line.split("\t")
            if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
                ins, dels = ins + int(parts[0]), dels + int(parts[1])
        info.update(commits=log.splitlines(), behind=int(behind or 0), insertions=ins, deletions=dels,
                    deletion_ratio=round(dels / (ins + dels), 2) if ins + dels else 0.0)
    return info


def merged(info):
    """(merged, why): the PR for the branch merged at this HEAD (gh), else HEAD already in origin's default."""
    path, why = info["path"], ""
    if shutil.which("gh"):
        r = subprocess.run(["gh", "pr", "view", info["branch"], "--json", "state,headRefOid"], cwd=path,
                           capture_output=True, text=True, timeout=120)
        if r.returncode == 0:
            pr = json.loads(r.stdout)
            if pr.get("state") == "MERGED" and pr.get("headRefOid") == info["head"]:
                return True, "its pull request merged at HEAD"
            why = "its pull request is %s%s; " % (pr.get("state", "?").lower(),
                                                  " at another commit" if pr.get("state") == "MERGED" else "")
    if info.get("fetch_error"):
        return False, why + "git fetch failed (%s), so %s may be stale" % (info["fetch_error"], info["default"])
    if git(path, "merge-base", "--is-ancestor", "HEAD", info["default"])[0] == 0:
        return True, why + "HEAD is in %s" % info["default"]
    return False, why + "HEAD is not in %s" % info["default"]


def refusal(info):
    """Why the gate refuses this worktree, or None when it may go."""
    if not info["present"]:
        return None
    if "error" in info:
        return info["error"]
    cwd = os.path.realpath(os.getcwd())
    if cwd == os.path.realpath(info["path"]) or cwd.startswith(os.path.realpath(info["path"]) + os.sep):
        return "your working directory is inside it"
    if info["dirty"]:
        return "uncommitted change(s): %s" % "; ".join(info["dirty"][:5])
    ok, why = merged(info)
    return None if ok else "branch %s not merged: %s" % (info["branch"], why)


def cmd_check(a, hive_root):
    s = specs.get_spec(hive_root, a.spec)
    rows = [dict(inspect(p), name=n) for n, p in s.worktrees() if p]
    if not rows:
        output.fail(output.NOT_FOUND, "%s names no worktree path" % s.id, "hive worktree add %s --repo <path>" % s.id)

    def human():
        for r in rows:
            if not r["present"] or "error" in r:
                print("%s: %s" % (r["path"], r.get("error", "gone")))
                continue
            print("%s @ %s: %d ahead of %s, %d behind, %d dirty, +%d -%d (deletion ratio %.2f)" % (
                r["branch"], r["path"], len(r.get("commits", [])), r["default"], r.get("behind", 0), len(r["dirty"]),
                r.get("insertions", 0), r.get("deletions", 0), r.get("deletion_ratio", 0)))
            for c in r.get("commits", []):
                print("  " + c)
    return output.emit({"spec": s.id, "worktrees": rows}, human)


# ---- retire

def retire(hive_root, s):
    """(removed, refusals, written, kept): remove every worktree the spec names, or none if any is refused.

    A path absent on this host may be another machine's worktree, so the header keeps it. Each removal is
    stamped even when a later one fails."""
    named = s.worktrees()
    infos = [inspect(p, fetch=not output.DRY_RUN) for _, p in named if p]
    if not infos and named:
        return [], ["%s: the Worktree header names no path" % s.id], [], []
    refused = ["%s: %s" % (i["path"], why) for i, why in ((i, refusal(i)) for i in infos) if why]
    if refused:
        return [], refused, [], []
    removed, failure = [], None
    for i in infos:
        if not i["present"]:
            continue
        if not output.DRY_RUN:
            _, common, _ = git(i["path"], "rev-parse", "--path-format=absolute", "--git-common-dir")
            code, _, err = git(os.path.dirname(common), "worktree", "remove", i["path"])
            if code:
                failure = "git worktree remove %s failed: %s" % (i["path"], err)
                break
        removed.append(i["path"])
    rest = [(n, p) for n, p in named if p not in removed]
    written = []
    if removed:
        value = "; ".join("%s @ %s" % (n, p) if p else n for n, p in rest) or \
            "removed %s" % datetime.date.today().isoformat()
        written = _stamp(hive_root, s, value)
    if failure:
        done = "; removed %s first (header updated)" % ", ".join(removed) if removed else ""
        raise HiveError(failure + done, output.OTHER, "git worktree list")
    return removed, [], written, [p for _, p in rest if p]


def cmd_retire(a, hive_root):
    if bool(a.spec) == a.sweep:
        output.fail(output.USAGE, "name one spec, or pass --sweep", "hive worktree retire --help")
    targets = [specs.get_spec(hive_root, a.spec)] if a.spec else [
        s for s in specs.load_specs(hive_root) if s.done and any(p and os.path.isdir(p) for _, p in s.worktrees())]
    removed, refused, written, kept = [], [], [], []
    for s in targets:
        r, why, w, k = retire(hive_root, s)
        removed += r
        refused += why
        written += w
        kept += k
    verb = "would remove" if output.DRY_RUN else "removed"
    lead = "\n".join(["%s %s" % (verb, p) for p in removed] + ["refused %s" % x for x in refused] +
                     ["kept %s: not on this host, so the header keeps it" % p for p in kept] +
                     (["dry run: no fetch; the merge check used cached refs"] if output.DRY_RUN else [])) or None
    if refused and not a.sweep:
        raise HiveError("refused, nothing removed:\n  " + "\n  ".join(refused), output.CONFLICT,
                        "hive worktree check %s" % a.spec)
    output.report(written, lead, removed=removed, refused=refused, kept=kept)
    if refused:
        raise HiveError("%d worktree(s) refused; they stay on disk" % len(refused), output.CONFLICT,
                        "hive worktree check <comb>/<slug>")
    return 0


def register(sub):
    n = output.noun(sub, "worktree", "Cut, inspect and retire the git worktree a spec's header names.", [
        "hive worktree add demo/2026-01-01-thing --repo ~/src/demo",
        "hive worktree check demo/2026-01-01-thing --json",
        "hive worktree retire demo/2026-01-01-thing --dry-run",
        "hive worktree retire --sweep",
    ], "add: a git worktree and branch, and the spec's Worktree header. check: nothing. retire: removes the worktree "
       "(git worktree remove, never forced) and stamps Worktree `removed <date>`")
    vs = output.verbs(n)
    p = output.verb(vs, "add", cmd_add, "cut the spec's worktree from a fresh origin/<default>, or reuse the one "
                    "its header names", write=True)
    p.add_argument("spec", metavar="<comb>/<slug>")
    p.add_argument("--repo", required=True, help="the checkout to cut it from")
    p.add_argument("--path", help="default <repo parent>/worktrees/<repo name>-<slug>")
    c = output.verb(vs, "check", cmd_check, "commits ahead of origin/<default>, behind count, dirty files, "
                    "deletion ratio")
    c.add_argument("spec", metavar="<comb>/<slug>")
    r = output.verb(vs, "retire", cmd_retire, "remove the worktree if its tree is clean and its branch merged",
                    write=True)
    r.add_argument("spec", nargs="?", metavar="<comb>/<slug>")
    r.add_argument("--sweep", action="store_true", help="every worktree a closed spec still names")
