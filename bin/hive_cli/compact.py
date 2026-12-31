"""`hive compact`: replace a long-closed spec bundle with an agent-written summary, committed so git restores it."""

import datetime
import os
import subprocess
import sys

from . import index, output, specs
from .common import HiveError, combs, unknown_comb
from .init import _commit, _git
from .lock import hive_lock

SUMMARY = "summary.md"


def register(sub):
    p = output.noun(sub, "compact", "Summarize closed specs to shrink the root; git keeps the originals.", [
        "hive compact --analyze",
        "hive compact --analyze --comb demo --days 90 --json",
        "hive compact --apply demo/2026-01-01-thing --body-file summary.txt --dry-run",
    ], "--analyze: nothing. --apply: the spec directory, replaced by one summary.md, the comb's indexes, and a "
       "git commit in the root", detail=(
        " A candidate is a spec whose Status is done, closed more than --days days ago, not yet compacted, and with "
        "no unpromoted lesson Takeaways. Learnings are not candidates: nothing records when one is used. "
        "summary.md keeps the header, adds a `Restore:` line naming the git command that prints each original "
        "file, and holds the body you write; the spec stays listed as done."))
    p.set_defaults(func=main)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--analyze", action="store_true", help="list the specs eligible for a summary")
    g.add_argument("--apply", metavar="<comb>/<slug>", help="replace this spec's files with summary.md and commit")
    p.add_argument("--comb", help="--analyze: only this comb")
    p.add_argument("--days", type=int, default=30,
                   help="closed more than DAYS days ago (default 30); --apply refuses a younger spec")
    p.add_argument("--body-file", metavar="PATH|-", help="--apply: the summary body, or stdin with -")
    output.flags(p, write=True)


def compacted(s):
    return os.path.basename(s.header_path) == SUMMARY


def closed_date(s):
    """(the spec's Closed date or None, why there is none)."""
    m = specs.DATE.search(s.fields.get("Closed", ""))
    if not m:
        return None, "no Closed date"
    try:
        return datetime.date.fromisoformat(m.group(1)), ""
    except ValueError:
        return None, "invalid Closed date %s" % m.group(1)


def ineligible(s, learned, days, today):
    """(why the spec may not be compacted, the command that fixes it), or None when it may."""
    if not s.done:
        return "%s is %r, not done" % (s.id, s.status), "hive spec close %s" % s.id
    if s.unpromoted(learned):
        return "%s has lesson Takeaways not yet promoted" % s.id, "hive guide curate"
    closed, why = closed_date(s)
    if not closed:
        return "%s has %s" % (s.id, why), "hive spec set %s Closed <YYYY-MM-DD>" % s.id
    if (today - closed).days <= days:
        return "%s closed %d day(s) ago, not more than --days %d" % (s.id, (today - closed).days, days), \
            "hive compact --analyze  # it is listed after %s" % (closed + datetime.timedelta(days=days)).isoformat()
    return None


def candidates(hive_root, comb, days):
    """(eligible spec rows, skipped rows for done specs whose Closed date is unreadable)."""
    today, learned = datetime.date.today(), specs.all_learnings_text(hive_root)
    out, skipped = [], []
    for s in specs.load_specs(hive_root, comb):
        if compacted(s):
            continue
        no = ineligible(s, learned, days, today)
        if no:
            if s.done and "invalid Closed date" in no[0]:
                skipped.append({"spec": s.id, "why": no[0], "next": no[1]})
            continue
        closed = closed_date(s)[0]
        names = sorted(os.listdir(s.dir))
        size = sum(os.path.getsize(os.path.join(s.dir, n)) for n in names if os.path.isfile(os.path.join(s.dir, n)))
        out.append({"spec": s.id, "closed": closed.isoformat(), "days": (today - closed).days, "files": names,
                    "bytes": size})
    return out, skipped


def head_files(hive_root, rel):
    """{name: blob sha} for the files directly under `rel` in HEAD."""
    out = {}
    for line in _git(hive_root, "ls-tree", "HEAD", "--", rel + "/").splitlines():
        meta, path = line.split("\t", 1)
        if meta.split()[1] == "blob":
            out[os.path.basename(path)] = meta.split()[2]
    return out


def summary_text(s, body, restore, names):
    """The original title and `>` header block plus a Restore line, then the body."""
    lines = s.header_text.split("\n")
    title = next((l for l in lines if l.startswith("# ")), "# %s" % s.slug)
    block = [lines[i] for i, _ in specs.header_lines(s.header_text)]
    block.append("> Restore: %s (files: %s)" % (restore, ", ".join(names)))
    return "%s\n\n%s\n\n%s\n" % (title, "\n".join(block), body.strip())


def apply(hive_root, a):
    if not a.body_file:
        output.fail(output.USAGE, "--apply needs --body-file", "hive compact --apply %s --body-file <path>" % a.apply)
    a.body = None
    body = output.body(a, "body")
    if not body:
        output.fail(output.INVALID, "the summary body is empty", "hive compact --apply %s --body-file <path>" % a.apply)
    with hive_lock(hive_root):
        s = specs.get_spec(hive_root, a.apply)
        rel = os.path.relpath(s.dir, hive_root)
        git_root = not subprocess.run(["git", "-C", hive_root, "rev-parse", "--git-dir"], capture_output=True).returncode
        if compacted(s):
            if git_root and set(head_files(hive_root, rel)) - {SUMMARY}:
                return finish(hive_root, s, rel)
            return output.report([], "%s: already compacted" % s.id, spec=s.id)
        no = ineligible(s, specs.all_learnings_text(hive_root), a.days, datetime.date.today())
        if no:
            raise HiveError(no[0], 5, no[1])
        if not git_root:
            raise HiveError("%s is not a git repo, so nothing could restore the originals" % hive_root, 5, "hive init")
        stored = head_files(hive_root, rel)
        # Only files git holds at HEAD byte for byte may go; a summary.md left by an interrupted run is ours.
        on_disk = sorted(n for n in os.listdir(s.dir) if os.path.isfile(os.path.join(s.dir, n))
                         and not (n == SUMMARY and n not in stored))
        for n in on_disk:
            if n not in stored:
                raise HiveError("%s/%s is not in git's HEAD, so nothing could restore it" % (rel, n), 5,
                                "git -C %s add %s/%s && git -C %s commit" % (hive_root, rel, n, hive_root))
        sha = dict(zip(on_disk, _git(hive_root, "hash-object", "--", *[os.path.join(s.dir, n) for n in on_disk])
                       .split())) if on_disk else {}
        for n in on_disk:
            if sha[n] != stored[n]:
                raise HiveError("%s/%s has uncommitted changes; commit them first so git keeps them" % (rel, n), 5,
                                "git -C %s status -- %s" % (hive_root, rel))
        head = _git(hive_root, "rev-parse", "--short", "HEAD").strip()
        names = sorted(stored)
        restore = "git -C %s show %s:%s/<file>" % (hive_root, head, rel)
        summary = os.path.join(s.dir, SUMMARY)
        output.write(summary, os.path.join(rel, SUMMARY), None, summary_text(s, body, restore, names))
        # The header goes last, so until the summary is the header a retry still sees the original spec.
        header = os.path.basename(s.header_path)
        for n in sorted((n for n in on_disk if n != SUMMARY), key=lambda n: n == header):
            if output.DRY_RUN:
                print("would remove %s/%s" % (rel, n), file=output.info())
            else:
                os.remove(os.path.join(s.dir, n))
        if output.DRY_RUN:
            written = [os.path.join(rel, n) for n in on_disk if n != SUMMARY] + [os.path.join(rel, SUMMARY)]
            return output.report(written, "would commit: hive compact %s" % s.id, spec=s.id, restore=restore)
        return finish(hive_root, specs.get_spec(hive_root, s.id), rel)


def finish(hive_root, s, rel):
    """Rebuild the comb's indexes and commit the compaction already on disk."""
    restore = next((l[len("> Restore: "):] for l in s.header_text.split("\n") if l.startswith("> Restore: ")), "")
    if output.DRY_RUN:
        return output.report([rel], "would commit the unfinished compaction of %s" % s.id, spec=s.id, restore=restore)
    planned = index.plan(hive_root, s.comb)
    index.apply(hive_root, planned, False, out=sys.stderr)
    paths = [rel] + [r for r, _ in planned]
    written = sorted(l[3:] for l in _git(hive_root, "status", "--porcelain", "--untracked-files=all", "--", *paths)
                     .splitlines())
    _commit(hive_root, "hive compact %s\n\nOriginals: %s" % (s.id, restore), paths)
    return output.report(written, "%s compacted; restore with: %s" % (s.id, restore.split(" (files:")[0]),
                         spec=s.id, restore=restore.split(" (files:")[0],
                         commit=_git(hive_root, "rev-parse", "--short", "HEAD").strip())


def main(a, hive_root):
    if a.apply:
        return apply(hive_root, a)
    if a.comb and a.comb not in combs(hive_root):
        raise unknown_comb(a.comb)
    rows, skipped = candidates(hive_root, a.comb, a.days)
    note = "learnings: skipped; nothing records when a learning is used, so none can be judged stale"

    def human():
        for r in rows:
            print("%s\tclosed %s (%dd)\t%d files, %d B" % (r["spec"], r["closed"], r["days"], len(r["files"]),
                                                           r["bytes"]))
        for r in skipped:
            print("skipped %s: %s; next: %s" % (r["spec"], r["why"], r["next"]))
        print("%d spec(s) eligible; summarize one with `hive compact --apply <comb>/<slug> --body-file F`" % len(rows))
        print(note)
    return output.emit({"specs": rows, "skipped": skipped, "learnings": [], "note": note}, human)
