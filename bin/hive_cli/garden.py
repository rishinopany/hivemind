"""`hive inspect`: the mechanical upkeep checks, each finding naming its fix."""

import datetime
import itertools
import json
import os
import re
import subprocess

from . import caps, output, prime, records, render, specs
from .comb import checkout, default_branch
from .common import comb_path, comb_rel, combs, read, read_or_none, unknown_comb

IDLE_DAYS = specs.IDLE_DAYS
DRIFT_DAYS = 14
MAX_RULE = 160
MAX_ENTRY = 300
DUP_JACCARD = 0.35
STOP = set("a an the and or of to in on for is it its be by as at not no with from that this when then than "
           "into only one any each every before after over your you".split())


def finding(check, path, what, fix, **extra):
    d = {"check": check, "file": path, "finding": what, "fix": fix}
    d.update(extra)
    return d


# Each suspect code's fix. `idle` is left out because the idle finding already reports it, and
# `next-out-of-order` is left to the state-mismatch finding, which reports it once any earlier mismatch is fixed.
SUSPECT_FIX = {
    "all-ticked": "hive spec close %s",
    "close-step-only": "run the close step, then hive spec close %s",
    "worktree-gone": "hive spec set %s Worktree removed <date>",
    "no-progress": "add a ## Progress block with State and a checklist (hive spec progress %s)",
    "next-out-of-order": "tick the earlier item or hive spec next %s <step>",
    "wait-passed": "refresh State and the ← NEXT item (hive spec progress %s)",
    "cr-unrecorded": "hive spec set %s PR(s) ... (own PRs) or Blocked by ... (upstream)",
}


def stale_headers(hive_root, now):
    out = []
    lands = specs.lands_by_comb(hive_root)
    for s in specs.load_specs(hive_root):
        rel = os.path.relpath(s.header_path, hive_root)
        if s.done:
            gone = [n for n, _, ok in s.worktree_presence() if not ok]
            if gone:
                out.append(finding(2, rel, "done spec names worktree(s) no longer listed: %s" % ", ".join(gone),
                                   "hive spec set %s Worktree removed <date>" % s.id, spec=s.id))
        r = s.row(now)
        if not s.done and r["idle_days"] >= IDLE_DAYS:
            out.append(finding(2, rel, "open spec, no file changed in %d days (State: %s)" % (r["idle_days"], r["state"]),
                               "close it, mark it `done (abandoned)`, or name the next step", spec=s.id))
        tasks_rel = os.path.relpath(s.tasks_path, hive_root) if s.tasks_path else rel
        if r["next_ticked"]:
            out.append(finding(2, tasks_rel, "← NEXT marks a ticked item: %s" % r["next"],
                               "hive spec next %s <step>" % s.id, spec=s.id))
        why = s.state_mismatch()
        if why:
            out.append(finding(2, tasks_rel, why, "correct the Progress block (`hive spec progress %s`)" % s.id, spec=s.id))
        if not s.done:
            reasons = [x for x in s.suspect(now, True, lands.get(s.comb, "cr")) if x["code"] in SUSPECT_FIX
                       and not (why and x["code"] == "next-out-of-order")]
            if reasons:
                out.append(finding(2, tasks_rel, "suspect: " + "; ".join("%s (%s)" % (x["code"], x["detail"])
                                                                         for x in reasons),
                                   "; ".join(dict.fromkeys(SUSPECT_FIX[x["code"]] % s.id for x in reasons)),
                                   spec=s.id, codes=[x["code"] for x in reasons]))
    return out


def unpromoted(hive_root):
    learned = specs.all_learnings_text(hive_root)
    return [finding(3, os.path.relpath(s.dir, hive_root), "done, lessons hold %d Takeaway(s), no promotion round"
                    % len(s.takeaways()), "promote them: `hive guide curate`", spec=s.id)
            for s in specs.load_specs(hive_root) if s.unpromoted(learned)]


def load_learnings(hive_root):
    """[(relative learnings.jsonl path, record)] for workflow/ and every comb."""
    out = []
    for owner in ["workflow"] + combs(hive_root):
        sc = records.Scope(hive_root, "learning", owner)
        out += [(sc.rel, r) for r in sc.load()]
    return out


def _words(rec):
    text = (rec["rule"] + " " + rec.get("why", "")).lower()
    return {w for w in re.findall(r"[a-z0-9_]+", text) if len(w) > 2 and w not in STOP}


def _label(rec):
    return ("%s %s" % (rec["id"], rec["rule"][:50])) if rec.get("id") else rec["rule"][:60]


def hygiene(hive_root):
    out = []
    recs = load_learnings(hive_root)
    for rel, r in recs:
        n = len(r["rule"]) + len(r.get("why", ""))
        if len(r["rule"]) > MAX_RULE or n > MAX_ENTRY:
            out.append(finding(4, rel, "entry over two lines (%d chars, rule %d): %s" % (n, len(r["rule"]), _label(r)),
                               "tighten to rule <= %d and rule + why <= %d chars" % (MAX_RULE, MAX_ENTRY),
                               id=r.get("id")))
    words = [(rel, r, _words(r)) for rel, r in recs]
    for (ra, a, wa), (rb, b, wb) in itertools.combinations(words, 2):
        if ra != rb and not (ra.startswith("workflow/") or rb.startswith("workflow/")):
            continue
        if wa and wb:
            j = len(wa & wb) / len(wa | wb)
            if j >= DUP_JACCARD:
                out.append(finding(4, ra if ra == rb else "%s, %s" % (ra, rb),
                                   "possible duplicate (overlap %.2f): %s | %s" % (j, _label(a), _label(b)),
                                   "keep one and merge the wording", ids=[a.get("id"), b.get("id")]))
    return out


def _git(*args):
    try:
        r = subprocess.run(["git"] + list(args), capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return 124, ""
    return r.returncode, r.stdout


def drift(hive_root, today):
    out = []
    rows = {r["comb"]: r for r in specs.registry_rows(hive_root)}
    for svc in combs(hive_root):
        ov = comb_path(hive_root, svc, "overview.md")
        if not os.path.isfile(ov):
            continue
        fm = render.frontmatter_fields(read(ov))
        try:
            stamp = datetime.date.fromisoformat(fm.get("last-verified", ""))
        except ValueError:
            out.append(finding(5, os.path.relpath(ov, hive_root), "no valid last-verified stamp", "refresh the brief and its stamp: `hive guide close`"))
            continue
        age = (today - stamp).days
        if age <= DRIFT_DAYS or svc not in rows:
            continue
        ws = workspace(rows[svc])
        for pkg, sha in fm["packages"].items():
            src = checkout(ws, pkg)
            if not os.path.exists(os.path.join(src, ".git")):
                out.append(finding(5, os.path.relpath(ov, hive_root), "%s: no checkout at %s; drift unchecked"
                                   % (pkg, src), "check it out, or check the package by hand", package=pkg))
                continue
            if not output.DRY_RUN and _git("-C", src, "fetch", "-q", "origin")[0] != 0:
                out.append(finding(5, os.path.relpath(ov, hive_root), "%s: git fetch failed" % pkg, "check access"))
                continue
            code, log = _git("-C", src, "log", "--oneline", "%s..origin/%s" % (sha, default_branch(src)))
            if code == 0 and log.strip():
                out.append(finding(5, os.path.relpath(ov, hive_root), "%s moved %d commit(s) past %s; stamp %d days old"
                                   % (pkg, len(log.strip().splitlines()), sha, age), "refresh the brief and its stamp: `hive guide close`",
                                   package=pkg))
    return out


def no_source(hive_root, owners):
    out = []
    for o in owners:
        sc = records.Scope(hive_root, "learning", o)
        out += [finding("no-source", sc.rel, "no source: %s" % _label(r),
                        "add the spec, PR or ticket it came from (hive learn set %s --source ...), or drop it"
                        % r["id"], id=r["id"]) for r in sc.load() if not r.get("source")]
    return out


def unconfirmed(hive_root, owners, today):
    out = []
    for o in owners:
        sc = records.Scope(hive_root, "learning", o)
        for r in sc.load():
            stamp = r.get("confirmed") or r.get("added")
            try:
                age = (today - datetime.date.fromisoformat(stamp)).days if stamp else None
            except ValueError:
                age = None
            if age is None or age > caps.CONFIRM_DAYS:
                what = "never confirmed" if age is None else "last confirmed %d days ago" % age
                out.append(finding("unconfirmed", sc.rel, "%s: %s" % (what, _label(r)),
                                   "check it still holds: hive learn confirm %s, else set or rm it" % r["id"],
                                   id=r["id"]))
    return out


def over_cap(hive_root, owners):
    out = []

    def over(rel, what, value, cap, fix):
        if value > cap:
            out.append(finding("over-cap", rel, "%s %d, cap %d" % (what, value, cap), fix, value=value, cap=cap))

    for o in owners:
        sc = records.Scope(hive_root, "learning", o)
        recs = sc.load()
        if o == "workflow":
            over(sc.rel, "workflow learnings", len(recs), caps.WORKFLOW_LEARNINGS_MAX, "merge or drop entries")
            continue
        over(sc.rel, "comb learnings", len(recs), caps.COMB_LEARNINGS_MAX, "merge or drop entries")
        over(sc.rel, "comb learnings rendered bytes", len(records.view_text(sc, recs).encode("utf-8")),
             caps.COMB_LEARNINGS_BYTES, "merge, shorten or drop entries")
        lex = records.Scope(hive_root, "lexicon", o)
        over(lex.rel, "disambiguation bytes", len("\n".join(prime.disambiguation_block(hive_root, o)).encode("utf-8")),
             caps.DISAMBIGUATION_MAX_BYTES, "merge, shorten or drop disambiguation rows")
        rel = comb_rel(hive_root, o, "overview.md")
        text = read_or_none(os.path.join(hive_root, rel))
        if text is not None:
            over(rel, "overview bytes", len(text.encode("utf-8")), caps.OVERVIEW_MAX_BYTES,
                 "trim to the brief; move detail to overview/<topic>.md")
            over(rel, "overview lines", text.count("\n"), caps.OVERVIEW_MAX_LINES,
                 "trim to the brief; move detail to overview/<topic>.md")
    return out


# ---- dangling-ref: backticked code pointers that no longer exist in the comb's packages

BACKTICK = re.compile(r"`([^`\n]+)`")
SOURCE_EXT = set("py pyi ts tsx js jsx mjs cjs java kt kts scala go rs rb sh bash c h cc cpp hpp cs smithy json "
                 "yaml yml toml cfg ini md txt xml html css sql gradle properties tf ipynb lock mk".split())
IDENT = re.compile(r"^[A-Za-z_]\w*$")
PARTS = re.compile(r"::|[./#]")


def _has_ext(tok):
    base = tok.rsplit("/", 1)[-1]
    return "." in base and base.rsplit(".", 1)[1] in SOURCE_EXT


def _code_shaped(part):
    """CamelCase (a lower letter then an upper one) or snake_case; `url`, `vi` and `USER_ID` are not."""
    return bool(IDENT.match(part)) and not part.isupper() and bool(re.search(r"[a-z][A-Z]|[A-Za-z0-9]_[A-Za-z0-9]",
                                                                             part))


def checkable(tok):
    """A repo path (has `/` or a source-file extension) or a CamelCase or snake_case identifier, maybe dotted.

    Everything else (AWS-style config keys like `url.insteadOf`, CLI words, prose) is skipped, since a miss in
    the packages says nothing about drift."""
    if len(tok) < 3 or any(c in tok for c in " <>*{}[]$=,'\"|…()") or "://" in tok or "..." in tok:
        return False
    if tok.startswith(("-", "~", "@", "/")):
        return False
    if "/" in tok or _has_ext(tok):
        return True
    parts = PARTS.split(tok)
    return all(IDENT.match(x) for x in parts if x) and _code_shaped(parts[0])


def code_refs(text):
    """(checkable refs, count of other backticked spans), refs normalized and in first-seen order."""
    refs, skipped = [], 0
    for tok in BACKTICK.findall(text):
        tok = tok.strip()
        tok = tok[:-2] if tok.endswith("()") else tok
        tok = tok.rstrip("/")
        if checkable(tok):
            refs.append(tok)
        else:
            skipped += 1
    return list(dict.fromkeys(refs)), skipped


def ref_parts(ref):
    """The identifier parts a ref is checked by when it is not found whole: `A.b/c` gives A, b, c (3+ chars).

    A ref naming a file (source-file extension) has no parts; only the file itself proves it."""
    if _has_ext(ref):
        return []
    return [x for x in PARTS.split(ref) if IDENT.match(x) and len(x) >= 3]


def package_names(row):
    """`Pkg`(+`Tests`) and `Model`+`ClientConfig` name Pkg, PkgTests, Model, ModelClientConfig."""
    out = []
    for entry in row.get("packages", []):
        names = re.findall(r"`([^`]+)`", entry)
        if names:
            out += [names[0]] + [names[0] + n for n in names[1:]]
    return out


def workspace(row):
    """The registry row's workspace path, with its root subdirectory."""
    ws = os.path.expanduser(row["workspace"])
    return os.path.join(ws, row["root"]) if row.get("root") else ws


def package_dirs(row):
    """[(package checkout, its path from the workspace)]: `<workspace>/<pkg>` (or `src/<pkg>`) when that exists,
    else the workspace itself, which is then the one checkout."""
    ws = workspace(row)
    dirs = [checkout(ws, n) for n in package_names(row)] or [ws]
    return [(d, os.path.relpath(d, ws)) for d in dict.fromkeys(dirs)]


def main_rev(d, fetched):
    """`origin/<default branch>` after one fetch per checkout per run (none under --dry-run; failures ignored),
    else HEAD."""
    if d not in fetched and not output.DRY_RUN:
        fetched.add(d)
        _git("-C", d, "fetch", "-q", "origin")
    rev = "origin/" + default_branch(d)
    ok = subprocess.run(["git", "-C", d, "rev-parse", "-q", "--verify", rev + "^{commit}"],
                        capture_output=True).returncode == 0
    return rev if ok else "HEAD"


def _grep_hits(d, rev, needles):
    """The needles (case-insensitive, fixed strings) that occur in any text file at `rev`."""
    if not needles:
        return set()
    r = subprocess.run(["git", "-C", d, "grep", "-I", "-h", "-o", "-i", "-F", "-f", "-", rev],
                       input="\n".join(needles) + "\n", capture_output=True, text=True, timeout=180)
    seen = {x.lower() for x in r.stdout.splitlines()}
    found = {n for n in needles if n.lower() in seen}
    # One pass prints every match; a needle hidden by an overlapping match is confirmed on its own.
    for n in [x for x in needles if x not in found]:
        if subprocess.run(["git", "-C", d, "grep", "-q", "-I", "-i", "-F", "-e", n, rev], capture_output=True,
                          timeout=180).returncode == 0:
            found.add(n)
    return found


def _present(dirs, refs, fetched):
    """The refs present on main or local HEAD of any package: whole (in a path or the text), or by every part."""
    whole, parts = set(), set()
    wanted = set(p for r in refs for p in ref_parts(r))
    for d, prefix in dirs:
        # Local HEAD counts too: a pointer written for unpushed work is not dangling.
        for rev in dict.fromkeys([main_rev(d, fetched), "HEAD"]):
            r = subprocess.run(["git", "-C", d, "ls-tree", "-r", "--name-only", rev], capture_output=True,
                               text=True, timeout=180)
            files = ["%s/%s" % (prefix, f) if prefix != "." else f for f in r.stdout.splitlines()]
            in_path = lambda x: any(x in f for f in files)
            whole |= {x for x in refs if x not in whole and ("/" in x or "." in x) and in_path(x)}
            parts |= {x for x in wanted - parts if in_path("/" + x)}
            whole |= _grep_hits(d, rev, [x for x in refs if x not in whole])
            parts |= _grep_hits(d, rev, sorted(wanted - parts))
    return {r for r in refs if r in whole or (ref_parts(r) and all(p in parts for p in ref_parts(r)))}


def dangling_refs(hive_root, svcs):
    out = []
    fetched = set()
    rows = {r["comb"]: r for r in specs.registry_rows(hive_root)}
    for svc in svcs:
        if svc not in rows:
            continue
        dirs = [(d, rel) for d, rel in package_dirs(rows[svc]) if os.path.exists(os.path.join(d, ".git"))]
        if not dirs:
            out.append(finding("dangling-ref-skipped", comb_rel(hive_root, svc), "no git checkout at %s; "
                               "dangling-ref not checked" % ", ".join(d for d, _ in package_dirs(rows[svc])),
                               "check the packages out"))
            continue
        sources = []
        sc = records.Scope(hive_root, "learning", svc)
        sources += [(sc.rel, r["id"], code_refs(r["rule"] + " " + r.get("why", ""))) for r in sc.load()]
        detail = comb_path(hive_root, svc, "overview")
        docs = [comb_rel(hive_root, svc, "overview.md")] + ([comb_rel(hive_root, svc, "overview", n) for n in
                                                     sorted(os.listdir(detail)) if n.endswith(".md")]
                                                    if os.path.isdir(detail) else [])
        sources += [(rel, None, code_refs(read(os.path.join(hive_root, rel)))) for rel in docs
                    if os.path.isfile(os.path.join(hive_root, rel))]
        found = _present(dirs, list(dict.fromkeys(t for _, _, (refs, _) in sources for t in refs)), fetched)
        names = ", ".join(os.path.basename(d) for d, _ in dirs)
        for rel, rid, (refs, _) in sources:
            for ref in refs:
                if ref not in found:
                    out.append(finding("dangling-ref", rel, "%s`%s` not found on main of %s" % (
                        "%s names " % rid if rid else "", ref, names),
                        "verify: grep the package; repoint a renamed symbol; drop only if what it guards is gone",
                        ref=ref, **({"id": rid} if rid else {})))
        skipped = sum(n for _, _, (_, n) in sources)
        if skipped:
            out.append(finding("dangling-ref-unchecked-spans", comb_rel(hive_root, svc), "%d backticked span(s) not checked: not "
                               "a path or a CamelCase or snake_case identifier" % skipped, "none", count=skipped))
    return out


RECORD_KINDS = ("learning", "lexicon", "decision")


NOUN = {"learning": "learn", "lexicon": "lex"}


def duplicate_ids(hive_root, owners):
    """An id on more than one line of a JSONL store, as a union merge of two branches leaves it.

    `dup-id` lines are identical copies that --dedupe collapses; `dup-id-conflict` lines are two versions of one
    record, which only a person can reconcile."""
    out = []
    for o in owners:
        for kind in RECORD_KINDS:
            sc = records.Scope(hive_root, kind, o)
            recs = sc.load()
            ids = [r.get("id") for r in recs]
            for i in sorted({i for i in ids if ids.count(i) > 1}):
                versions = [r for n, r in enumerate(recs) if r.get("id") == i and r not in recs[:n]]
                if len(versions) == 1:
                    out.append(finding("dup-id", sc.rel, "id %s is on %d identical lines (a merge kept both sides)"
                                       % (i, ids.count(i)), "hive inspect --dedupe", id=i))
                    continue
                fix = ("hive %s rm %s drops the first version; then hive %s set %s ... to fold in what it had"
                       % (NOUN[kind], i, NOUN[kind], i)) if kind in NOUN else \
                    "edit %s to keep one line for %s, merging the versions, then hive index" % (sc.rel, i)
                out.append(finding("dup-id-conflict", sc.rel, "id %s has %d differing versions (a merge kept both "
                                   "edits): %s" % (i, len(versions), " | ".join(json.dumps(v, ensure_ascii=False)
                                                                              for v in versions)),
                                   fix, id=i, versions=versions))
    return out


def duplicate_combs(hive_root):
    """A comb key on more than one registry.jsonl line, as a union merge leaves it."""
    path = os.path.join(hive_root, "registry.jsonl")
    if not os.path.isfile(path):
        return []
    keys = [r.get("comb") for r in specs.registry_rows(hive_root)]
    return [finding("dup-comb", "registry.jsonl", "comb %s is on %d lines (a merge kept both sides)"
                    % (c, keys.count(c)),
                    "edit registry.jsonl to keep one line for %s, merging the versions, then hive index" % c, comb=c)
            for c in sorted({c for c in keys if keys.count(c) > 1})]


def dedupe(hive_root, owners):
    """Drop repeated identical lines; differing records that share an id are left for a person."""
    from .lock import hive_lock
    written = []
    with hive_lock(hive_root):
        for o in owners:
            for kind in RECORD_KINDS:
                sc = records.Scope(hive_root, kind, o)
                old = sc.load()
                kept = [r for n, r in enumerate(old) if r not in old[:n]]
                ids = [r.get("id") for r in kept]
                if kept != old and len(ids) == len(set(ids)):
                    written += records.commit(hive_root, [(sc, old, kept)])
                    if kind == "decision":
                        records.reindex(hive_root, o)
                elif kept != old:
                    # records.commit refuses a store that still repeats an id, so write the JSONL alone; its
                    # views catch up on the next write or `hive index`.
                    written += [sc.rel] if output.write_if_changed(hive_root, sc.rel, sc.dump(kept)) else []
    conflicts = [f for f in duplicate_ids(hive_root, owners) if f["check"] == "dup-id-conflict"]
    lead = "\n".join("%s: %s\n    next: %s" % (f["file"], f["finding"], f["fix"]) for f in conflicts) or None
    return output.report(written, lead, conflicts=conflicts)


def run_checks(hive_root, with_drift, now=None, comb=None, with_refs=True):
    now = now or datetime.datetime.now()
    svcs = [comb] if comb else combs(hive_root)
    owners = svcs if comb else ["workflow"] + svcs
    out = stale_headers(hive_root, now.timestamp()) + unpromoted(hive_root) + hygiene(hive_root)
    if with_drift:
        out += drift(hive_root, now.date())
    if comb:
        out = [f for f in out if comb_rel(hive_root, comb) + "/" in f["file"] + "/"]
    out += duplicate_ids(hive_root, owners) + (duplicate_combs(hive_root) if not comb else [])
    out += no_source(hive_root, owners) + unconfirmed(hive_root, owners, now.date()) + over_cap(hive_root, owners)
    if with_refs:
        out += dangling_refs(hive_root, svcs)
    return out


def status(hive_root, svcs):
    """[{comb, what, value, cap}] for the prime size and each capped part, per comb, plus the workflow learnings."""
    out = [{"comb": "workflow", "what": "workflow learnings", "value": len(records.Scope(hive_root, "learning",
                                                                                         "workflow").load()),
            "cap": caps.WORKFLOW_LEARNINGS_MAX}]
    for o in svcs:
        sc = records.Scope(hive_root, "learning", o)
        recs = sc.load()
        ov = read_or_none(comb_path(hive_root, o, "overview.md")) or ""
        rows = [("prime bytes", len(prime.prime_text(hive_root, o).encode("utf-8")), caps.PRIME_BUDGET),
                ("learnings", len(recs), caps.COMB_LEARNINGS_MAX),
                ("learnings rendered bytes", len(records.view_text(sc, recs).encode("utf-8")), caps.COMB_LEARNINGS_BYTES),
                ("lexicon terms", len(records.Scope(hive_root, "lexicon", o).load()), None),
                ("disambiguation bytes", len("\n".join(prime.disambiguation_block(hive_root, o)).encode("utf-8")),
                 caps.DISAMBIGUATION_MAX_BYTES),
                ("overview bytes", len(ov.encode("utf-8")), caps.OVERVIEW_MAX_BYTES),
                ("overview lines", ov.count("\n"), caps.OVERVIEW_MAX_LINES)]
        out += [{"comb": o, "what": w, "value": v, "cap": c} for w, v, c in rows]
    return out


def register(sub):
    p = output.noun(sub, "inspect", "Upkeep checks 2 to 5, dup-id, dup-comb, no-source, unconfirmed, over-cap and "
                    "dangling-ref.",
                    ["hive inspect", "hive inspect --comb demo --no-refs --json", "hive inspect --comb demo --drift",
                     "hive inspect --status --comb demo", "hive inspect --dedupe --dry-run"],
                    "nothing; --dedupe: the JSONL stores holding identical repeated lines", detail=(
                        " Code pointers resolve against each package's checkout: <workspace>/<package> (or "
                        "<workspace>/src/<package>) when it exists, else the registry workspace. --status prints "
                        "the prime size against its budget and each part against its cap instead of the checks. "
                        "--dry-run fetches nothing: drift and dangling-ref use the refs already fetched."))
    p.set_defaults(func=main)
    p.add_argument("--comb", help="only this comb's findings (no workflow ones)")
    p.add_argument("--drift", action="store_true", help="also fetch each package and compare its overview stamp "
                   "with origin/<default> (check 5)")
    p.add_argument("--no-refs", action="store_true", help="skip dangling-ref (it greps every comb's packages)")
    p.add_argument("--status", action="store_true", help="sizes against budget and caps; no checks")
    p.add_argument("--dedupe", action="store_true", help="fix dup-id findings: drop repeated identical lines; "
                   "report differing versions of one id (dup-id-conflict) for you to reconcile")
    output.flags(p, write=True)


def main(a, hive_root):
    if a.comb and a.comb not in combs(hive_root):
        raise unknown_comb(a.comb)
    if a.status:
        rows = status(hive_root, [a.comb] if a.comb else combs(hive_root))
        return output.emit(rows, lambda: [print("%-10s %-26s %6d%s%s" % (
            r["comb"], r["what"], r["value"], " / %d" % r["cap"] if r["cap"] else "",
            "  OVER" if r["cap"] and r["value"] > r["cap"] else "")) for r in rows])
    if a.dedupe:
        return dedupe(hive_root, [a.comb] if a.comb else ["workflow"] + combs(hive_root))
    found = run_checks(hive_root, a.drift, comb=a.comb, with_refs=not a.no_refs)

    def human():
        if output.DRY_RUN:
            print("dry run: no fetch; drift and dangling-ref use the refs already fetched")
        for f in found:
            print("[%s] %s: %s\n    fix: %s" % (f["check"], f["file"], f["finding"], f["fix"]))
        print("%d finding(s)" % len(found))
    return output.emit(found, human)
