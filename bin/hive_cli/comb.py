"""A new comb's directory from the templates, and the package checkouts under a workspace."""

import datetime
import os
import re
import subprocess
import sys

from .common import comb_rel, read

TEMPLATES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "templates")
SUBDIRS = ("specs", "decisions", "artifacts", "overview")


def package_name(entry):
    """`Pkg` from a registry package entry such as "`Pkg` (Python)"; the entry itself when not backticked."""
    m = re.search(r"`([^`]+)`", entry)
    return m.group(1) if m else entry.strip()


def checkout(workspace, pkg):
    """The package's checkout: `<workspace>/<pkg>` when that exists, `<workspace>/src/<pkg>` next, else the workspace."""
    for d in (os.path.join(workspace, pkg), os.path.join(workspace, "src", pkg)):
        if os.path.isdir(d):
            return d
    return workspace


def head_sha(d):
    if not os.path.exists(os.path.join(d, ".git")):
        return None
    r = subprocess.run(["git", "-C", d, "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def discover(workspace):
    """Git checkouts at the workspace, one level under it, and under its src/."""
    out = []
    for base in (workspace, os.path.join(workspace, "src")):
        if not os.path.isdir(base):
            continue
        cands = [base] if base == workspace else []
        cands += [os.path.join(base, n) for n in sorted(os.listdir(base)) if not n.startswith(".")]
        out += [d for d in cands if os.path.isdir(d) and os.path.exists(os.path.join(d, ".git"))]
    return list(dict.fromkeys(out))


def overview(name, workspace, packages, purpose):
    text = read(os.path.join(TEMPLATES, "overview.md"))
    shas = [(package_name(p), head_sha(checkout(workspace, package_name(p)))) for p in packages]
    fm = ["---", "last-verified: %s" % datetime.date.today().isoformat(), "packages:"]
    fm += ["  %s: %s" % (p, sha) for p, sha in shas if sha]
    fm += ["status: live", "---"]
    body = text[text.index("\n---\n", 4) + 5:].replace("<comb>", name)
    if purpose:
        body = re.sub(r"^> One-line:.*$", "> " + purpose, body, count=1, flags=re.M)
    return "\n".join(fm) + "\n" + body


def files(hive_root, name, workspace, packages, purpose):
    """[(relative path, text)] for a new comb: its overview.md and links.md."""
    links = read(os.path.join(TEMPLATES, "links.md")).replace("<comb>", name)
    return [(comb_rel(hive_root, name, "overview.md"), overview(name, workspace, packages, purpose)),
            (comb_rel(hive_root, name, "links.md"), links)]


def default_branch(d):
    """origin's default branch, asked of origin; else local origin/HEAD, else main or master, noted on stderr."""
    if d not in _DEFAULT:
        _DEFAULT[d] = _resolve_default(d)
    return _DEFAULT[d]


_DEFAULT = {}


def _resolve_default(d):
    try:
        r = subprocess.run(["git", "-C", d, "ls-remote", "--symref", "origin", "HEAD"], capture_output=True,
                           text=True, timeout=60)
        m = re.search(r"^ref: refs/heads/(\S+)\tHEAD$", r.stdout, re.M) if r.returncode == 0 else None
        if m:
            return m.group(1)
        why = r.stderr.strip() or "origin names no HEAD"
    except subprocess.TimeoutExpired:
        why = "git ls-remote timed out"
    r = subprocess.run(["git", "-C", d, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"],
                       capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip().startswith("origin/"):
        b, source = r.stdout.strip()[len("origin/"):], "the local origin/HEAD"
    else:
        b = next((b for b in ("main", "master") if subprocess.run(
            ["git", "-C", d, "rev-parse", "-q", "--verify", "refs/remotes/origin/%s^{commit}" % b],
            capture_output=True).returncode == 0), None)
        b, source = (b, "its local origin/%s" % b) if b else ("main", "a guess")
    print("hive: %s: could not ask origin for its default branch (%s); using %s from %s"
          % (d, why.splitlines()[-1], b, source), file=sys.stderr)
    return b
