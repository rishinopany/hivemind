"""JSONL records and their writers: `hive learn`, `hive lex`, `hive decision`.

A write locks, validates the changed records, refuses over a hand-edited view, then rewrites the JSONL and its views.
"""

import datetime
import hashlib
import json
import os
import re
import sys
import time

from . import index, output, render, schema
from .common import (UPGRADE_HINT, HiveError, comb_dir, comb_row, combs, is_legacy, read_or_none, short,
                     unknown_comb)
from .lock import hive_lock

MAX_ENTRY = 300
# The width of a short listing line.
SHORT_WIDTH = 72


# ---- scopes: one JSONL file and the views it renders

class Scope:
    """A JSONL file of one kind for one owner (a comb, `workflow`, or the root registry)."""

    def __init__(self, hive_root, kind, owner):
        self.root, self.kind, self.owner = hive_root, kind, owner
        base = "workflow" if owner == "workflow" else os.path.join(comb_dir(hive_root), owner)
        self.rel = {
            "learning": os.path.join(base, "learnings.jsonl"),
            "lexicon": os.path.join(base, "lexicon.jsonl"),
            "decision": os.path.join(base, "decisions", "decisions.jsonl"),
            "registry": "registry.jsonl",
        }[kind]
        self.path = os.path.join(hive_root, self.rel)

    @property
    def exists(self):
        return os.path.isfile(self.path)

    def load(self):
        text = read_or_none(self.path)
        if text is None:
            return []
        out = []
        # Only "\n" ends a record: splitlines() would also split on U+2028 and the like inside a string.
        for n, line in enumerate(text.split("\n"), 1):
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError as e:
                    raise HiveError("%s:%d: not JSON: %s" % (self.rel, n, e), 1,
                                    "python3 -m json.tool --json-lines %s" % self.path)
        return [comb_row(r) for r in out] if self.kind == "registry" else out

    def dump(self, records):
        keys = schema.key_order(self.kind)
        if self.kind == "registry" and is_legacy(self.root):
            # A root not yet upgraded keeps its old key, so an older CLI still reads it.
            keys = ["service" if k == "comb" else k for k in keys]
            records = [dict(r, service=r["comb"]) for r in records]
        lines = [json.dumps({k: r[k] for k in keys if k in r}, ensure_ascii=False) for r in records]
        return "".join(l + "\n" for l in lines)

    def views(self, records):
        """[(relative path, render(current text or None) -> text)] fed by these records."""
        if self.kind == "decision":
            d = os.path.dirname(self.rel)
            return [(self._decision_rel(d, r),
                     (lambda r: lambda cur: render.render_decision(
                         cur if cur is not None else render.decision_template(self.root), r))(r))
                    for r in records]
        if self.kind == "registry":
            from . import registry
            return [("index.md", lambda cur: registry.render_index(self.root, cur, records))]
        return []


    def _decision_rel(self, d, r):
        """The decision's view path; exit 4 when its stored `file` would land outside the decisions dir."""
        name = r.get("file", "")
        real_dir = os.path.realpath(os.path.join(self.root, d))
        if (name in ("", ".", "..") or os.path.basename(name) != name or "\\" in name
                or os.path.dirname(os.path.realpath(os.path.join(real_dir, name))) != real_dir):
            raise HiveError("%s: %s: file %r is not a file name inside %s/" % (self.rel, r.get("id", "?"), name, d), 4,
                            "hive decision list --comb %s --json" % self.owner)
        return os.path.join(d, name)


def view_text(sc, records):
    """The markdown view of learnings or lexicon `records` (what `list --view` prints)."""
    if sc.kind == "learning":
        title = "Workflow" if sc.owner == "workflow" else sc.owner
        return render.render_learnings("# %s — Learnings\n" % title, records, sc.owner == "workflow")
    return render.render_lexicon("# %s — Lexicon\n" % sc.owner, records)


def scope_of_id(hive_root, kind, rec_id, comb=None):
    if kind == "decision":
        if not comb:
            raise HiveError("a decision id needs --comb", 2, "hive decision list")
        return Scope(hive_root, kind, _comb(hive_root, comb))
    m = re.match(r"^(.+)-[LT](?:\d{4}|-[0-9a-f]{4,8})$", rec_id)
    if not m:
        raise HiveError("not a record id: %r" % rec_id, 4, "hive %s list" % ("learn" if kind == "learning" else "lex"))
    owner = m.group(1)
    return Scope(hive_root, kind, "workflow" if owner == "workflow" else _comb(hive_root, owner))


def _comb(hive_root, name):
    if name not in combs(hive_root):
        raise unknown_comb(name)
    return name


# ---- ids

ID_LETTER = {"learning": "L", "lexicon": "T", "decision": "D"}


def new_id(kind, owner, content, existing):
    """`<owner>-<L|T|D>-<hex>`: the shortest prefix (6 to 8 hex) of a content+time hash no id in `existing` starts with.

    Two branches rarely pick the same id; when they do, `hive inspect` reports the duplicate after the merge.
    Sequential and 4-hex ids already issued (`demo-L0082`, `D0003`, `demo-L-3f2a`) keep resolving.
    """
    h = hashlib.sha1(("%s\n%d" % (content, time.time_ns())).encode("utf-8")).hexdigest()
    for n in range(6, 9):
        rid = "%s-%s-%s" % (owner, ID_LETTER[kind], h[:n])
        if not any(e.startswith(rid) for e in existing):
            return rid
    raise HiveError("no free id for %s in %s after 8 hex digits; rerun" % (kind, owner), 5, "hive %s add --help" % (
        {"learning": "learn", "lexicon": "lex"}.get(kind, kind)))


# ---- the write path

def validate(kind, records, old, require=()):
    """Exit-4 HiveError naming each failing field and rule of the records not already in `old`.

    `require` names fields a new record (an id not in `old`) must carry beyond the schema's own, so a
    rule the schema relaxes for legacy records still binds every write that adds one.
    """
    known = [json.dumps(r, sort_keys=True) for r in old]
    old_ids = {r.get("id") for r in old}
    s = schema.load(kind)
    problems = []
    for r in records:
        if json.dumps(r, sort_keys=True) in known:
            continue
        for field, rule in schema.errors(r, s):
            problems.append("%s: %s: %s" % (r.get("id", "<new>"), field, rule))
        if r.get("id") not in old_ids:
            problems += ["%s: %s: required on a new record" % (r.get("id", "<new>"), f) for f in require if not r.get(f)]
    ids = [r.get("id") or r.get("comb") for r in records]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        problems.append("duplicate id(s): %s" % ", ".join(dup))
    if problems:
        raise HiveError("invalid record, nothing written:\n  " + "\n  ".join(problems), 4)


def lint(kind, records):
    for r in records:
        if kind == "learning" and len(r["rule"]) + len(r.get("why", "")) > MAX_ENTRY:
            print("hive: warning: %s is %d chars, over the two-line bar of %d" % (
                r["id"], len(r["rule"]) + len(r.get("why", "")), MAX_ENTRY), file=sys.stderr)


REFRESHED_CELL = re.compile(r"^(\| \[`.*) \| [^|\n]* \|$", re.M)


def _owned(rel, text):
    """The part of a view its records own: overview.md stamps feed the frontmatter and Last refreshed.

    index.md's records own only its rows; the stamp, header and prose around them are not theirs.
    """
    body = render.split_frontmatter(text)[1]
    if rel != "index.md":
        return body
    return "\n".join(REFRESHED_CELL.sub(r"\1 |", l) for l in body.split("\n") if l.startswith("| [`"))


def hand_edited(hive_root, rel, before, jsonl_path):
    """The diff when a view differs from its last render and is newer than its JSONL, else None."""
    path = os.path.join(hive_root, rel)
    current = read_or_none(path)
    if current is None:
        return None
    expected = before(current)
    if _owned(rel, expected) == _owned(rel, current):
        return None
    if os.path.isfile(jsonl_path) and os.path.getmtime(path) <= os.path.getmtime(jsonl_path):
        return None
    return render.unified(expected, current, rel)


def commit(hive_root, changes, require=()):
    """Apply [(scope, old records, new records)] atomically per file. Returns the paths written."""
    plans = []
    for sc, old, new in changes:
        if sc.kind == "learning":
            valid = list((render.WORKFLOW_SECTIONS if sc.owner == "workflow" else render.COMB_SECTIONS).values())
            bad = sorted({r["section"] for r in new if r.get("section") not in valid})
            if bad:
                raise HiveError("invalid record, nothing written: section(s) %s are not valid in %s; valid: %s"
                                % (", ".join(map(str, bad)), sc.owner, ", ".join(valid)), 4)
        validate(sc.kind, new, old, require)
        if sc.kind == "lexicon":
            bad = ["%s: the %s table has no column for %s" % (r["id"], r["table"], ", ".join(render.lex_extra(r)))
                   for r in new if r not in old and render.lex_extra(r)]
            if bad:
                raise HiveError("invalid record, nothing written:\n  " + "\n  ".join(bad), 4)
        refuse_hand_edits(hive_root, sc, old, new)
        for rel, fn in sc.views(new):
            cur = read_or_none(os.path.join(hive_root, rel))
            plans.append((rel, fn(cur)))
        plans.insert(0, (sc.rel, sc.dump(new)))
        lint(sc.kind, [r for r in new if r not in old])
    written = [rel for rel, text in plans if output.write_if_changed(hive_root, rel, text)]
    if written and is_legacy(hive_root):
        print("hive: this root still uses services/; %s" % UPGRADE_HINT, file=sys.stderr)
    return written


def refuse_hand_edits(hive_root, sc, old, new):
    """Exit 5 when a view that `new` would re-render was edited by hand since `old` rendered it."""
    before = dict(sc.views(old)) if sc.exists else {}
    for rel, _ in sc.views(new):
        diff = hand_edited(hive_root, rel, before[rel], sc.path) if rel in before else None
        if diff:
            raise HiveError("%s was edited by hand since its last render; fold the edit into the records, then "
                            "rerun. Nothing written.\n%s" % (rel, diff), 5, fold_cmd(rel))


def fold_cmd(rel):
    """The command that folds a hand edit of the view `rel` back into its records."""
    m = re.match(r"^(?:combs|services)/([^/]+)/decisions/(D\d{4}|[a-z0-9-]+-D-[0-9a-f]{4,8})-", rel)
    if m:
        return "hive decision set %s --comb %s <field> <value>" % (m.group(2), m.group(1))
    return "hive comb set <comb> <field> <value>" if rel == "index.md" else "hive index --check"


def reindex(hive_root, comb):
    if not output.DRY_RUN:
        index.apply(hive_root, index.plan(hive_root, comb), False, out=sys.stderr)


def view_plan(hive_root, only=None):
    """Every rendered view with its wanted text, and the hand-edited ones it must not overwrite."""
    owners = combs(hive_root) if only is None else [only]
    scopes = [Scope(hive_root, "learning", "workflow")] if only is None else []
    for o in owners:
        scopes += [Scope(hive_root, k, o) for k in ("learning", "lexicon", "decision")]
    scopes.append(Scope(hive_root, "registry", ""))
    planned, refused = [], []
    for sc in scopes:
        if not sc.exists:
            continue
        recs = sc.load()
        views = sc.views(recs)
        if sc.kind == "decision":
            validate(sc.kind, recs, [])
        for rel, fn in views:
            diff = hand_edited(hive_root, rel, fn, sc.path)
            if diff:
                refused.append((rel, diff))
            else:
                planned.append((rel, fn(read_or_none(os.path.join(hive_root, rel)))))
    return planned, refused


# ---- learn

def _scope_args(p, required=True):
    g = p.add_mutually_exclusive_group(required=required)
    g.add_argument("--comb")
    g.add_argument("--workflow", action="store_true")


def _owner(hive_root, a):
    if getattr(a, "workflow", False):
        return "workflow"
    return _comb(hive_root, a.comb) if a.comb else None


def _all_owners(hive_root, kind):
    owners = (["workflow"] if kind == "learning" else []) + combs(hive_root)
    return [o for o in owners if Scope(hive_root, kind, o).exists]


def _find(records, rec_id, noun):
    for i, r in enumerate(records):
        if r.get("id") == rec_id:
            return i
    raise HiveError("no record %s" % rec_id, 3, "hive %s list" % noun)


def _today():
    return datetime.date.today().isoformat()


def list_args(p, view=False):
    """The output and text-match flags every `list` shares."""
    p.add_argument("--grep", metavar="PATTERN", help="keep records whose text matches (regex, case-insensitive)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--full", action="store_true", help="one whole record per line, nothing truncated")
    if view:
        g.add_argument("--view", action="store_true", help="the markdown view: sections or tables, one per owner")


def grep(pattern):
    """A record predicate: `pattern` matches one of its string fields (all records when None)."""
    if pattern is None:
        return lambda r: True
    try:
        rx = re.compile(pattern, re.I)
    except re.error as e:
        raise HiveError("bad --grep pattern %r: %s" % (pattern, e), 4)
    return lambda r: any(rx.search(v) for v in r.values() if isinstance(v, str))


def print_rows(rows, a, full, brief):
    """The records under --json, else each as `full(r)` (--full) or `brief(r)` cut to SHORT_WIDTH."""
    return output.emit(rows, lambda: [print(full(r) if a.full else short(brief(r), SHORT_WIDTH)) for r in rows])


def _join_sources(old, new):
    parts = [x for x in old.split("; ") if x]
    return "; ".join(parts + [x for x in new.split("; ") if x and x not in parts])


def register(sub):
    n = output.noun(sub, "learn", "List or change learnings: one-line rules with a why and a source.", [
        "hive learn list --comb demo",
        "hive learn add --comb demo --section gotchas --rule 'Do X before Y' --why 'Y reads X' --source demo/<slug>",
        "hive learn set demo-L-3f2a --why 'clearer reason' --dry-run",
        "hive learn confirm demo-L0001",
        "hive learn mv demo-L-3f2a --to workflow --section agent-workflow",
    ], "list: nothing. add, set, confirm, rm, mv: the owner's learnings.jsonl", detail=(
        "\n\nIds: add gives <comb>-L-<hex> (workflow-L-<hex> for --workflow), 6 to 8 hex digits, longer only on "
        "a clash. Sequential ids from older roots (demo-L0001) work in every verb."))
    vs = output.verbs(n)
    ls = output.verb(vs, "list", cmd_learn, "one `ID rule` line per learning, cut to %d chars; --full for rule "
                     "and why" % SHORT_WIDTH)
    _scope_args(ls, required=False)
    ls.add_argument("--section")
    ls.add_argument("--since", metavar="YYYY-MM-DD", help="only records whose `added` is on or after this date")
    list_args(ls, view=True)
    add = output.verb(vs, "add", cmd_learn, "add a learning; an identical one is left unchanged", write=True)
    _scope_args(add)
    add.add_argument("--section", required=True)
    add.add_argument("--rule", help="required, here or through --body-file")
    add.add_argument("--body-file", metavar="PATH|-", help="read the rule from a file, or stdin with -")
    add.add_argument("--why", default="")
    add.add_argument("--source", default="", help="required: the spec, PR or ticket the rule came from")
    add.add_argument("--added", default=None, help="YYYY-MM-DD, default today")
    ed = output.verb(vs, "set", cmd_learn, "change fields; also stamps `confirmed` with today", write=True)
    ed.add_argument("id")
    for f in ("section", "rule", "why", "added"):
        ed.add_argument("--" + f)
    ed.add_argument("--body-file", metavar="PATH|-", help="read the rule from a file, or stdin with -")
    ed.add_argument("--source", help="appended to the existing source, so an update keeps where the rule "
                    "first came from; '' clears it")
    cf = output.verb(vs, "confirm", cmd_learn, "stamp `confirmed` with today: the rule still holds", write=True)
    cf.add_argument("id", nargs="+")
    rm = output.verb(vs, "rm", cmd_learn, "remove a learning", write=True)
    rm.add_argument("id")
    mv = output.verb(vs, "mv", cmd_learn, "move a learning to another comb, workflow, or out to a skill", write=True)
    mv.add_argument("id")
    mv.add_argument("--to", required=True, help="<comb>, workflow, or skill:<path>")
    mv.add_argument("--section", help="section in the target, when the current one is not valid there")
    register_lex(sub)
    register_decision(sub)


def cmd_learn(a, hive_root):
    if a.verb == "list":
        owner = _owner(hive_root, a)
        match = grep(a.grep)
        rows, view = [], ""
        for o in [owner] if owner else _all_owners(hive_root, "learning"):
            sc = Scope(hive_root, "learning", o)
            mine = [r for r in sc.load() if (not a.section or r["section"] == a.section)
                    and (not a.since or r.get("added", "") >= a.since) and match(r)]
            if a.view:
                view += ("\n" if rows else "") + view_text(sc, mine)
            rows += mine
        if a.view:
            return output.emit({"view": view, "records": rows}, view)
        return print_rows(rows, a, lambda r: "%s [%s] %s" % (r["id"], r["section"], render.entry_text(r)[2:]),
                          lambda r: "%s %s" % (r["id"], r["rule"]))

    lead, data = None, {}
    with hive_lock(hive_root):
        if a.verb == "add":
            rule = output.body(a, "rule")
            if not rule:
                output.fail(output.INVALID, "a learning needs --rule (or --body-file)", "hive learn add --help")
            sc = Scope(hive_root, "learning", _owner(hive_root, a))
            old = sc.load()
            rec = {"id": new_id("learning", sc.owner, rule, [r["id"] for r in old]), "section": a.section,
                   "rule": rule.strip(), "why": a.why.strip(), "source": a.source.strip(),
                   "added": a.added if a.added is not None else _today(), "confirmed": _today()}
            rec = {k: v for k, v in rec.items() if v != "" or k in ("rule",)}
            same = [r for r in old if all(r.get(k, "") == rec.get(k, "") for k in ("section", "rule", "why", "source"))]
            if same:
                rec, written = same[0], []
            else:
                written = commit(hive_root, [(sc, old, old + [rec])], require=("source",))
            lead, data = rec["id"], {"id": rec["id"]}
        elif a.verb == "set":
            sc = scope_of_id(hive_root, "learning", a.id)
            old = sc.load()
            i = _find(old, a.id, "learn")
            rec = dict(old[i])
            a.rule = output.body(a, "rule")
            for f in ("section", "rule", "why", "source", "added"):
                v = getattr(a, f)
                if v is not None:
                    if v == "" and f != "rule":
                        rec.pop(f, None)
                    elif f == "source":
                        rec[f] = _join_sources(rec.get(f, ""), v.strip())
                    else:
                        rec[f] = v.strip()
            if "sep" in rec and a.why is not None:
                rec.pop("sep")
            rec["confirmed"] = _today()
            new = old[:i] + [rec] + old[i + 1:]
            written = commit(hive_root, [(sc, old, new)])
        elif a.verb == "confirm":
            written = []
            for rec_id in a.id:
                sc = scope_of_id(hive_root, "learning", rec_id)
                old = sc.load()
                i = _find(old, rec_id, "learn")
                written += commit(hive_root, [(sc, old, old[:i] + [dict(old[i], confirmed=_today())] + old[i + 1:])])
        elif a.verb == "rm":
            sc = scope_of_id(hive_root, "learning", a.id)
            old = sc.load()
            i = _find(old, a.id, "learn")
            written = commit(hive_root, [(sc, old, old[:i] + old[i + 1:])])
        else:
            written, lead, data = move_learning(hive_root, a)
    return output.report(written, lead, **data)


def move_learning(hive_root, a):
    src = scope_of_id(hive_root, "learning", a.id)
    old = src.load()
    i = _find(old, a.id, "learn")
    rec = old[i]
    if a.to.startswith("skill:"):
        target = os.path.abspath(os.path.expanduser(a.to[len("skill:"):]))
        text, cur = render.entry_text(rec), read_or_none(target)
        if cur is None:
            raise HiveError("%s: no such file; skill: takes an existing skill or instructions file" % target, 3,
                            "hive learn mv %s --to skill:<existing file>" % a.id)
        # The target gets the entry before the record goes, so a failure leaves two copies, never none.
        written = []
        if text not in cur:
            output.write(target, target, cur, cur + ("\n" if cur and not cur.endswith("\n") else "") + text + "\n")
            written.append(target)
        written += commit(hive_root, [(src, old, old[:i] + old[i + 1:])])
        return written, "%s -> %s" % (a.id, target), {"id": a.id, "skill": target, "text": text}
    dst = Scope(hive_root, "learning", "workflow" if a.to == "workflow" else _comb(hive_root, a.to))
    if dst.path == src.path:
        raise HiveError("%s is already in %s" % (a.id, a.to), 5, "hive learn list --grep %s --full" % a.id)
    target_old = dst.load()
    moved = dict(rec, id=new_id("learning", dst.owner, rec["rule"], [r["id"] for r in target_old]))
    if a.section:
        moved["section"] = a.section
    # A retry after a run that wrote the target but not the source reuses that copy instead of adding another.
    landed = [r for r in target_old if all(r.get(k) == moved.get(k) for k in ("section", "rule", "why", "source"))]
    valid = (render.WORKFLOW_SECTIONS if dst.owner == "workflow" else render.COMB_SECTIONS).values()
    if moved["section"] not in valid:
        raise HiveError("section %s is not valid in %s; pass --section (one of %s)" % (
            moved["section"], a.to, ", ".join(valid)), 4, "hive learn mv %s --to %s --section <section>" % (a.id, a.to))
    if landed:
        moved, written = landed[0], []
    else:
        written = commit(hive_root, [(dst, target_old, target_old + [moved])])
    written += commit(hive_root, [(src, old, old[:i] + old[i + 1:])])
    return written, "%s -> %s" % (a.id, moved["id"]), {"id": a.id, "new_id": moved["id"]}


# ---- lex

LEX_FIELDS = ("table", "term", "meaning", "trap", "aka", "notes")
TABLES = ["disambiguation", "terms"]


def lex_full(r):
    extra = "".join(" | %s: %s" % (k, r[k]) for k in ("trap", "aka", "notes") if r.get(k))
    return "%s [%s] %s: %s%s" % (r["id"], r["table"], r["term"], r["meaning"], extra)


def register_lex(sub):
    n = output.noun(sub, "lex", "List or change lexicon terms: domain terms and disambiguations.", [
        "hive lex list --comb demo --table terms",
        "hive lex add --comb demo --table terms --term Widget --meaning 'a part'",
        "hive lex set demo-T-9c41 --meaning 'a moving part' --dry-run",
        "hive lex rm demo-T0001",
    ], "list: nothing. add, set, rm: the comb's lexicon.jsonl", detail=(
        "\n\nIds: add gives <comb>-T-<hex>, 6 to 8 hex digits; sequential ids (demo-T0001) still work."))
    vs = output.verbs(n)
    ls = output.verb(vs, "list", cmd_lex, "one `ID term: meaning` line per term, cut to %d chars; --full for every "
                     "field" % SHORT_WIDTH)
    ls.add_argument("--comb")
    ls.add_argument("--table", choices=TABLES)
    list_args(ls, view=True)
    add = output.verb(vs, "add", cmd_lex, "add a term; an identical one is left unchanged", write=True)
    add.add_argument("--comb", required=True)
    add.add_argument("--table", required=True, choices=TABLES)
    add.add_argument("--term", required=True)
    add.add_argument("--meaning", help="required, here or through --body-file")
    add.add_argument("--body-file", metavar="PATH|-", help="read the meaning from a file, or stdin with -")
    for f in ("trap", "aka", "notes"):
        add.add_argument("--" + f, default="")
    ed = output.verb(vs, "set", cmd_lex, "change fields of a term", write=True)
    ed.add_argument("id")
    for f in LEX_FIELDS:
        ed.add_argument("--" + f)
    ed.add_argument("--body-file", metavar="PATH|-", help="read the meaning from a file, or stdin with -")
    rm = output.verb(vs, "rm", cmd_lex, "remove a term", write=True)
    rm.add_argument("id")


def cmd_lex(a, hive_root):
    if a.verb == "list":
        owners = [_comb(hive_root, a.comb)] if a.comb else _all_owners(hive_root, "lexicon")
        match = grep(a.grep)
        rows, view = [], ""
        for o in owners:
            sc = Scope(hive_root, "lexicon", o)
            mine = [r for r in sc.load() if (not a.table or r["table"] == a.table) and match(r)]
            if a.view:
                view += ("\n" if rows else "") + view_text(sc, mine)
            rows += mine
        if a.view:
            return output.emit({"view": view, "records": rows}, view)
        return print_rows(rows, a, lex_full, lambda r: "%s %s: %s" % (r["id"], r["term"], r["meaning"]))

    lead, data = None, {}
    with hive_lock(hive_root):
        if a.verb in ("add", "set"):
            a.meaning = output.body(a, "meaning")
        if a.verb == "add":
            if not a.meaning:
                output.fail(output.INVALID, "a term needs --meaning (or --body-file)", "hive lex add --help")
            sc = Scope(hive_root, "lexicon", _comb(hive_root, a.comb))
            old = sc.load()
            rec = {"id": new_id("lexicon", sc.owner, a.term, [r["id"] for r in old])}
            rec.update({f: getattr(a, f).strip() for f in LEX_FIELDS if getattr(a, f).strip() or f == "meaning"})
            same = [r for r in old if all(r.get(f, "") == rec.get(f, "") for f in LEX_FIELDS)]
            if same:
                rec, written = same[0], []
            else:
                written = commit(hive_root, [(sc, old, old + [rec])])
            lead, data = rec["id"], {"id": rec["id"]}
        elif a.verb == "set":
            sc = scope_of_id(hive_root, "lexicon", a.id)
            old = sc.load()
            i = _find(old, a.id, "lex")
            rec = dict(old[i])
            for f in LEX_FIELDS:
                v = getattr(a, f)
                if v is not None:
                    if v.strip() or f == "meaning":
                        rec[f] = v.strip()
                    else:
                        rec.pop(f, None)
            written = commit(hive_root, [(sc, old, old[:i] + [rec] + old[i + 1:])])
        else:
            sc = scope_of_id(hive_root, "lexicon", a.id)
            old = sc.load()
            i = _find(old, a.id, "lex")
            written = commit(hive_root, [(sc, old, old[:i] + old[i + 1:])])
    return output.report(written, lead, **data)


# ---- decision

DECISION_FIELDS = ["title", "date", "status", "spec", "crs", "superseded_by", "supersedes"]


def slugify(title, limit=60):
    words = re.sub(r"[^a-z0-9]+", " ", title.lower()).split()
    out = ""
    for w in words:
        if len(out) + len(w) + 1 > limit:
            break
        out = w if not out else out + "-" + w
    return out or "decision"


def _crs(value):
    return [c.strip() for c in value.split(",") if c.strip() and c.strip().lower() != "n/a"]


def _check_spec(hive_root, comb, ref):
    """Exit 3 unless `ref` (a slug in `comb`, or `<comb>/<slug>`) names a spec bundle."""
    from . import specs
    if ref and ref.lower() != "n/a":
        specs.get_spec(hive_root, ref if "/" in ref else "%s/%s" % (comb, ref))


def register_decision(sub):
    n = output.noun(sub, "decision", "List, add or change decision headers (the bodies stay hand-written).", [
        "hive decision list --comb demo",
        "hive decision add --comb demo --title 'Use one queue' --status accepted --spec <slug>",
        "hive decision set demo-D-7b0e --comb demo status revisited --dry-run",
    ], "list: nothing. add, set: the comb's decisions.jsonl, its <id>-*.md header and decisions/README.md", detail=(
        "\n\nIds: add gives <comb>-D-<hex> and the file <comb>-D-<hex>-<slug>.md; sequential ids and their "
        "files (D0001-<slug>.md) still work."))
    vs = output.verbs(n)
    ls = output.verb(vs, "list", cmd_decision, "one `comb/ID date [status] title` line per decision")
    ls.add_argument("--comb")
    add = output.verb(vs, "add", cmd_decision, "add a decision; an identical one is left unchanged", write=True)
    add.add_argument("--comb", required=True)
    add.add_argument("--title", required=True)
    add.add_argument("--date", default=None, help="YYYY-MM-DD, default today")
    add.add_argument("--status", default="accepted", choices=schema.load("decision")["properties"]["status"]["enum"])
    add.add_argument("--spec", default="", help="a spec slug in this comb, or <comb>/<slug>")
    add.add_argument("--cr", action="append", default=[], help="repeatable")
    add.add_argument("--supersedes", help="id of the decision this one replaces; marks it superseded")
    st = output.verb(vs, "set", cmd_decision, "change one header field", write=True)
    st.add_argument("id")
    st.add_argument("--comb", required=True)
    st.add_argument("field", choices=DECISION_FIELDS)
    st.add_argument("value", nargs="*")


def cmd_decision(a, hive_root):
    if a.verb == "list":
        owners = [_comb(hive_root, a.comb)] if a.comb else _all_owners(hive_root, "decision")
        rows = [dict(r, comb=o) for o in owners for r in Scope(hive_root, "decision", o).load()]
        return output.emit(rows, lambda: [print("%s/%s %s [%s] %s" % (r["comb"], r["id"], r["date"], r["status"],
                                                                       r["title"])) for r in rows])

    lead, data = None, {}
    with hive_lock(hive_root):
        sc = Scope(hive_root, "decision", _comb(hive_root, a.comb))
        old = sc.load()
        new = [dict(r) for r in old]
        if a.verb == "add":
            _check_spec(hive_root, sc.owner, a.spec)
            rid = new_id("decision", sc.owner, a.title, [r["id"] for r in old])
            rec = {"id": rid, "file": "%s-%s.md" % (rid, slugify(a.title)), "title": a.title.strip(),
                   "date": a.date or _today(), "status": a.status, "crs": [c for v in a.cr for c in _crs(v)]}
            if a.spec and a.spec.lower() != "n/a":
                rec["spec"] = a.spec
            if a.supersedes:
                rec["supersedes"] = a.supersedes
            keys = ("title", "status", "spec", "crs", "supersedes") + (("date",) if a.date else ())
            same = [r for r in old if all(r.get(k) == rec.get(k) for k in keys)]
            if same:
                rec, written = same[0], []
            else:
                if a.supersedes:
                    j = _find(new, a.supersedes, "decision")
                    new[j]["status"], new[j]["superseded_by"] = "superseded", rid
                new.append(rec)
                written = commit(hive_root, [(sc, old, new)])
            lead = "%s %s" % (rec["id"], os.path.join(os.path.dirname(sc.rel), rec["file"]))
            data = {"id": rec["id"], "file": os.path.join(os.path.dirname(sc.rel), rec["file"])}
        else:
            j = _find(new, a.id, "decision")
            value = " ".join(a.value).strip()
            if a.field == "spec":
                _check_spec(hive_root, sc.owner, value)
            if a.field == "crs":
                new[j]["crs"] = _crs(value)
            elif a.field == "status" and value.startswith("superseded by "):
                new[j]["status"], new[j]["superseded_by"] = "superseded", value.split()[-1]
            elif value == "" and a.field not in ("title", "date", "status"):
                new[j].pop(a.field, None)
            else:
                new[j][a.field] = value
            written = commit(hive_root, [(sc, old, new)])
        reindex(hive_root, sc.owner)
    return output.report(written, lead, **data)
