"""`hive index`: regenerate the spec and decision indexes from the file headers, their source of truth."""

import os
import re
import sys

from . import output
from .common import (DASH, GENERATED, WS, HiveError, read, comb_dir, comb_path, combs, sorted_names, trim,
                     unknown_comb)

MAX_FIELDS = 64


def strip_comments(s):
    return re.sub(r"<!--.*?-->", "", s, flags=re.S)


def field_key_len(body):
    """Length of a `Key:` prefix: a letter, up to 24 of [A-Za-z0-9 ()/], then a colon; else 0."""
    m = re.match(r"[A-Za-z][A-Za-z0-9 ()/]{0,24}:", body)
    return m.end() - 1 if m else 0


def header_fields(text):
    """The leading `> Key: value` block as an ordered dict, wrapped values folded onto their key.

    The block ends at the first blank or non-blockquote line after it starts.
    """
    fields = {}
    last = None
    for line in text.split("\n"):
        s = trim(line)
        if not s or s[0] != ">":
            if fields:
                break
            continue
        body = trim(strip_comments(s.lstrip("> ")))
        if not body:
            continue
        k = field_key_len(body)
        if k:
            key, val = trim(body[:k]), trim(body[k + 1:])
            if len(val) >= 2 and val[0] == "<" and val[-1] == ">":
                val = ""
            if key in fields or len(fields) < MAX_FIELDS:
                fields[key] = val
                last = key
            else:
                last = None
        elif last is not None:
            fields[last] = trim(fields[last] + " " + body)
    return fields


def cell(val):
    if not val:
        return DASH
    return trim(val.replace("|", "\\|").replace("\n", " "))


def is_done(status):
    return status.lstrip(WS)[:4].lower() == "done"


def spec_header_path(spec_dir):
    """Single-file bundles keep their header in spec.md; the triplet in requirements.md; a compacted one in summary.md."""
    for name in ("spec.md", "requirements.md", "summary.md"):
        p = os.path.join(spec_dir, name)
        if os.path.isfile(p):
            return p
    return None


def read_specs(comb_dir_path):
    d = os.path.join(comb_dir_path, "specs")
    if not os.path.isdir(d):
        return []
    out = []
    for slug in _list(d, dirs=True):
        path = spec_header_path(os.path.join(d, slug))
        if not path:
            continue
        f = header_fields(_read(path))
        status = f.get("Status", "")
        out.append({
            "slug": slug,
            # An absent Status is a real gap in the spec, not an empty column; say so.
            "status": status if status else "⚠️ no Status",
            "archetype": f.get("Archetype", ""),
            "issue": f.get("Issue", ""),
            "worktree": f.get("Worktree", ""),
            "crs": f.get("PR(s)", ""),
            "closed": f.get("Closed", ""),
        })
    return out


def first_title(text):
    """The first `# title` line; the whitespace after `#` may run over blank lines."""
    m = re.search(r"^#\s+(.*)$", text, re.M | re.A)
    return trim(m.group(1)) if m else None


HASH_DECISION = re.compile(r"^([a-z0-9][a-z0-9-]*-D-[0-9a-f]{4,8})\s*[—-]\s*(.*)$")


def split_title(title, stem):
    """"D0007 — Use one MWAA env per stage" -> ("D0007", "Use one MWAA env per stage"); also `<comb>-D-<hex>` ids."""
    m = HASH_DECISION.match(title)
    if m:
        return m.group(1), m.group(2)
    m = HASH_DECISION.match(stem)
    if m:
        return m.group(1), title
    m = re.match(r"(D\d+)\s*[—-]\s*(.*)", title, re.A | re.S)
    if m:
        return m.group(1), m.group(2)
    return stem.split("-", 1)[0], title


def read_decisions(comb_dir_path):
    d = os.path.join(comb_dir_path, "decisions")
    if not os.path.isdir(d):
        return []
    out = []
    for name in _list(d, dirs=False):
        text = _read(os.path.join(d, name))
        f = header_fields(text)
        stem = name[:-3]
        title = first_title(text)
        ident, title = split_title(title if title is not None else stem, stem)
        out.append({
            "id": ident, "title": title, "file": name, "date": f.get("Date", ""),
            "status": f.get("Status", ""), "spec": f.get("Spec", ""),
            "crs": f["PR(s)"] if "PR(s)" in f else f.get("PR", ""),
        })
    return out


def _list(d, dirs):
    try:
        names = os.listdir(d)
    except OSError as e:
        raise HiveError("%s: %s" % (d, e.strerror), 1, "ls -ld %s" % d)
    if dirs:
        keep = [n for n in names if os.path.isdir(os.path.join(d, n))]
    else:
        keep = [n for n in names if len(n) >= 3 and n.endswith(".md") and n != "README.md"
                and os.path.isfile(os.path.join(d, n))]
    return sorted_names(keep)


def _read(path):
    try:
        return read(path)
    except OSError as e:
        raise HiveError("%s: %s" % (path, e.strerror), 1, "ls -l %s" % path)


def _row(cells):
    return "".join(" %s |" % c for c in cells) + "\n"


def specs_readme(comb, specs):
    open_ = [s for s in specs if not is_done(s["status"])]
    done = [s for s in specs if is_done(s["status"])]
    b = ["# `%s` specs\n\n%s\n\n" % (comb, GENERATED)]
    b.append("**%d open, %d closed.** Each row's header file is the source of truth; regenerate with "
             "`hive index`.\n\n## Open (%d)\n\n" % (len(open_), len(done), len(open_)))
    if open_:
        b.append("| Spec | Status | Archetype | Worktree | PR(s) | Issue |\n"
                 "|------|--------|-----------|----------|-------|--------|\n")
        for s in open_:
            b.append("| [`%s`](./%s/) |" % (s["slug"], s["slug"]))
            b.append(_row([cell(s["status"]), cell(s["archetype"]), cell(s["worktree"]), cell(s["crs"]),
                           cell(s["issue"])]))
    else:
        b.append("_Nothing open._\n")
    b.append("\n## Closed (%d)\n\n" % len(done))
    if done:
        b.append("| Spec | Archetype | PR(s) | Closed |\n|------|-----------|-------|--------|\n")
        for s in done:
            b.append("| [`%s`](./%s/) |" % (s["slug"], s["slug"]))
            b.append(_row([cell(s["archetype"]), cell(s["crs"]), cell(s["closed"])]))
    else:
        b.append("_Nothing closed yet._\n")
    return "".join(b)


def decisions_readme(comb, decisions):
    b = ["# `%s` decisions\n\n%s\n\n" % (comb, GENERATED)]
    b.append("Durable decisions for this comb: what was decided, why, and what it now forbids. One file "
             "each, newest last. Each is written as a design question settles (`hive guide grill`); read this "
             "table, not the bodies, so priming stays cheap.\n\n")
    if decisions:
        b.append("| ID | Decision | Date | Status | Spec | PR(s) |\n"
                 "|----|----------|------|--------|------|-------|\n")
        for d in decisions:
            b.append("| [%s](./%s) |" % (d["id"], d["file"]))
            b.append(_row([cell(d["title"]), cell(d["date"]), cell(d["status"]), cell(d["spec"]),
                           cell(d["crs"])]))
    else:
        b.append("_No decisions recorded yet. They are added as design questions settle._\n")
    return "".join(b)


def open_work(all_specs, cdir="combs"):
    rows = [(svc, s) for svc, specs in all_specs for s in specs if not is_done(s["status"])]
    n_combs = len({svc for svc, _ in rows})
    b = ["# Open work\n\n%s\n\n" % GENERATED]
    b.append("**%d open spec(s)** across %d comb(s). Per-comb detail lives in each "
             "`%s/<comb>/specs/README.md`.\n\n" % (len(rows), n_combs, cdir))
    if rows:
        b.append("| Comb | Spec | Status | Archetype | Worktree | PR(s) |\n"
                 "|------|------|--------|-----------|----------|-------|\n")
        for svc, s in rows:
            b.append("| `%s` | [`%s`](./%s/%s/specs/%s/) |" % (svc, s["slug"], cdir, svc, s["slug"]))
            b.append(_row([cell(s["status"]), cell(s["archetype"]), cell(s["worktree"]), cell(s["crs"])]))
    else:
        b.append("_Nothing open._\n")
    return "".join(b)


def plan(hive_root, only=None):
    """[(relative path, wanted content)] for every index, in a fixed order."""
    names, cdir = combs(hive_root), comb_dir(hive_root)
    if only is not None and only not in names:
        raise unknown_comb(only)
    out, all_specs = [], []
    for name in names:
        sd = comb_path(hive_root, name)
        specs = read_specs(sd)
        all_specs.append((name, specs))
        if only is not None and name != only:
            continue
        if os.path.isdir(os.path.join(sd, "specs")):
            out.append(("%s/%s/specs/README.md" % (cdir, name), specs_readme(name, specs)))
        if os.path.isdir(os.path.join(sd, "decisions")):
            out.append(("%s/%s/decisions/README.md" % (cdir, name), decisions_readme(name, read_decisions(sd))))
    # --comb scans every comb anyway, so the global roll-up never goes stale.
    out.append(("open-work.md", open_work(all_specs, cdir)))
    return out


def apply(hive_root, planned, check, out=None):
    """Write (or with check, report) each planned file whose content differs. Returns the stale paths."""
    out = out or sys.stdout
    stale = []
    for rel, body in planned:
        path = os.path.join(hive_root, rel)
        now = _read(path) if os.path.isfile(path) else None
        if now == body:
            continue
        stale.append(rel)
        if check:
            print("stale: %s" % rel, file=out)
            continue
        try:
            output.write(path, rel, now, body)
        except OSError as e:
            raise HiveError("%s: %s" % (path, e.strerror), 1, "ls -l %s" % path)
        print("%s %s" % ("would write" if output.DRY_RUN else "wrote", rel), file=out)
    return stale


def register(sub):
    p = output.noun(sub, "index", "Regenerate the indexes from the spec/decision headers and the views from "
                    "their JSONL.", ["hive index", "hive index --comb demo --dry-run", "hive index --check"],
                    "every stale specs/README.md, decisions/README.md, open-work.md and rendered view (decision "
                    "headers, index.md); --check and --dry-run write nothing")
    p.set_defaults(func=main)
    p.add_argument("--comb", help="only this comb's indexes, plus open-work.md and index.md")
    p.add_argument("--check", action="store_true", help="report stale indexes, write nothing; exit 1 if any")
    output.flags(p, write=True)


def main(a, hive_root):
    """`hive index`: rendered views are refused, not overwritten, when hand-edited since their last render."""
    import contextlib
    from .lock import hive_lock
    from .records import fold_cmd, view_plan
    check = a.check
    with (hive_lock(hive_root) if not check else contextlib.nullcontext()):
        # Views first: the decision indexes read the headers they render.
        more, refused = view_plan(hive_root, a.comb)
        stale = apply(hive_root, more, check, out=output.info())
        planned = plan(hive_root, a.comb)
        stale += apply(hive_root, planned, check, out=output.info())
        planned += more
    for rel, diff in refused:
        print("hand-edited: %s (newer than its JSONL; fold the edit into the records)" % rel, file=output.info())
        sys.stderr.write(diff)
    n_stale = len(stale) + len(refused)
    data = {"stale" if check else "written": stale, "refused": [rel for rel, _ in refused],
            "unchanged": not n_stale, "dry_run": output.DRY_RUN, "check": check}
    if check:
        output.emit(data, lambda: print("%d stale, %d current" % (n_stale, len(planned) + len(refused) - n_stale)))
        if n_stale:
            output.fail(output.OTHER, "%d index(es) stale" % n_stale, "hive index")
        return 0
    output.emit(data, lambda: None if stale or refused else print("unchanged: all indexes current"))
    if refused:
        output.fail(output.CONFLICT, "%d view(s) edited by hand; nothing written to them" % len(refused),
                    fold_cmd(refused[0][0]))
    return 0
