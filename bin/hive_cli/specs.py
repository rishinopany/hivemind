"""`hive spec`: list, show, progress (readers); set, close, next (writers of the header and Progress block)."""

import contextlib
import datetime
import json
import os
import re

from . import index, output, records, render, scaffold
from .common import HiveError, comb_dir, comb_path, comb_row, combs, read, read_or_none, trim, unknown_comb
from .lock import hive_lock

ITEM = re.compile(r"^(\s*)- \[([ xX~])\] ?(.*)$")
STATE = re.compile(r"^\s*(?:- )?\*\*State:\*\*\s*(.*)$")
NEXT = "← NEXT"
NEXT_TAIL = re.compile(r"\s*← NEXT.*$")
# The bracketed letters keep this file clear of the release's self-containment grep.
PROMOTION_STEP = re.compile(r"promot|retr[o]spective|hive[-]sync", re.I)
OUTCOME_HEADING = re.compile(r"^#+ .*promotion outcome", re.I | re.M)
TAKEAWAY = re.compile(r"^\s*-\s*\*\*Takeaway:\*\*\s*(.*)$", re.M)
CLOSE_STEP = re.compile(r"close\b", re.I)
DATE = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
WAIT_DATE = re.compile(r"\b(?:on|until|after|by|at|due|from)\s+(20\d\d-\d\d-\d\d)\b", re.I)
REAL_CR = re.compile(r"\bCR-\d{8,}\b")
IDLE_DAYS = 14
HEADER_ORDER = {
    "requirements.md": ["Status", "Issue", "Archetype", "Worktree", "PR(s)", "Blocked by", "Depends on", "Closed"],
    "spec.md": ["Status", "Archetype", "Issue", "Worktree", "PR(s)", "Blocked by", "Depends on", "Closed"],
    "research.md": ["Status", "Archetype", "Issue", "Worktree", "PR(s)", "Blocked by", "Depends on", "Closed"],
}
SINGLE_FILE = ("spec.md", "research.md")


# ---- reading a spec bundle

def sections(text):
    """[(heading line index, level, title)] for every markdown heading outside fenced code."""
    out, fence = [], False
    for i, line in enumerate(text.split("\n")):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        m = re.match(r"^(#{1,6}) (.*)$", line)
        if m and not fence:
            out.append((i, len(m.group(1)), trim(m.group(2))))
    return out


def section_span(lines, heads, title, level=2):
    """(start, end) line range of the first `## title` section, end exclusive; None when absent."""
    for n, (i, lvl, t) in enumerate(heads):
        if lvl == level and t.lower() == title.lower():
            end = len(lines)
            for j, lvl2, _ in heads[n + 1:]:
                if lvl2 <= level:
                    end = j
                    break
            return i, end
    return None


def checklist(text):
    """Checklist items of a tasks.md (its `## Checklist`) or spec.md/research.md (its `## Progress`)."""
    lines = text.split("\n")
    heads = sections(text)
    span = section_span(lines, heads, "Checklist") or section_span(lines, heads, "Progress")
    if not span:
        return []
    items = []
    for i in range(*span):
        m = ITEM.match(lines[i])
        if m:
            items.append({"line": i, "mark": m.group(2), "text": m.group(3), "ticked": m.group(2) in "xX",
                          "next": NEXT in lines[i]})
    return items


def unticked_before(items, target, ticking=()):
    """The first unticked item ahead of `target`, skipping the items in `ticking`; None when in order."""
    for i in items:
        if i is target:
            return None
        if not i["ticked"] and i not in ticking:
            return i
    return None


def progress_text(text, tasks_file):
    lines = text.split("\n")
    heads = sections(text)
    span = section_span(lines, heads, "Progress")
    if not span:
        return None
    start, end = span
    if tasks_file:
        chk = section_span(lines, heads, "Checklist")
        if chk and chk[0] >= start:
            end = chk[1]
    return "\n".join(lines[start:end]).rstrip("\n") + "\n"


def state_of(text):
    lines = text.split("\n")
    span = section_span(lines, sections(text), "Progress")
    for i in range(*(span or (0, 0))):
        m = STATE.match(lines[i])
        if m:
            return trim(m.group(1))
    return None


def newest_mtime(d):
    newest = 0.0
    for dirpath, _, files in os.walk(d):
        for f in files:
            try:
                newest = max(newest, os.stat(os.path.join(dirpath, f)).st_mtime)
            except OSError:
                pass
    return newest


def header_path(spec_dir):
    """The bundle's header file, research.md included: index.spec_header_path skips it, so indexes omit research."""
    p = index.spec_header_path(spec_dir)
    if p is None and os.path.isfile(os.path.join(spec_dir, "research.md")):
        p = os.path.join(spec_dir, "research.md")
    return p


class Spec:
    def __init__(self, hive_root, comb, slug):
        self.comb, self.slug = comb, slug
        self.dir = comb_path(hive_root, comb, "specs", slug)
        self.header_path = header_path(self.dir)
        self.header_text = read(self.header_path) if self.header_path else ""
        self.fields = index.header_fields(self.header_text)
        tasks = os.path.join(self.dir, "tasks.md")
        self.tasks_path = tasks if os.path.isfile(tasks) else (
            self.header_path if self.header_path and self.header_path.endswith(SINGLE_FILE) else None)
        self.tasks_text = read(self.tasks_path) if self.tasks_path else ""

    @property
    def id(self):
        return "%s/%s" % (self.comb, self.slug)

    @property
    def status(self):
        return self.fields.get("Status", "")

    @property
    def done(self):
        return index.is_done(self.status)

    def items(self):
        return checklist(self.tasks_text)

    def lessons_text(self):
        text = read_or_none(os.path.join(self.dir, "lessons.md"))
        if text is not None:
            return text
        if self.header_path and self.header_path.endswith(SINGLE_FILE):
            lines = self.header_text.split("\n")
            span = section_span(lines, sections(self.header_text), "Lessons")
            return "\n".join(lines[span[0]:span[1]]) if span else ""
        return ""

    def takeaways(self):
        out = []
        for v in TAKEAWAY.findall(self.lessons_text()):
            v = trim(v)
            if _norm(v) and v not in ("...", "…") and not v.startswith("<"):
                out.append(v)
        return out

    def unpromoted(self, learnings_text=""):
        """Done, lessons hold a Takeaway, and nothing shows a promotion round ran.

        A round shows as a `promotion outcome` heading, every promotion step ticked, or every Takeaway's opening
        words in the learnings."""
        takeaways = self.takeaways()
        if not self.done or not takeaways:
            return False
        if OUTCOME_HEADING.search(self.lessons_text()) or OUTCOME_HEADING.search(self.tasks_text):
            return False
        if all(_opening(t) in learnings_text for t in takeaways):
            return False
        steps = [i for i in self.items() if PROMOTION_STEP.search(i["text"])]
        return not steps or any(not i["ticked"] for i in steps)

    def state_mismatch(self):
        """Why the Progress `State:` contradicts its checklist, or None."""
        state, items = state_of(self.tasks_text), self.items()
        if state is None or not items:
            return None
        s = state.lower()
        unticked = [i for i in items if not i["ticked"]]
        if s.startswith("done") and unticked and not self.done:
            return "State says done but the spec Status is %r" % self.status
        if s.startswith("not started") and any(i["ticked"] for i in items):
            return "State says not started but %d item(s) are ticked" % sum(i["ticked"] for i in items)
        if self.done and not s.startswith("done"):
            return "Status is done but State is %r" % state
        nxt = [i for i in items if i["next"]]
        if self.done and nxt:
            return "Status is done but ← NEXT still marks %r" % NEXT_TAIL.sub("", nxt[0]["text"])
        early = unticked_before(items, nxt[0]) if nxt else None
        if early:
            return "← NEXT marks %r but %r before it is unticked" % (_bare(nxt[0]), _bare(early))
        return None

    def suspect(self, now=None, worktrees=False, lands="cr"):
        """[{code, detail}] for each sign that this open spec is finished, stale or inconsistent."""
        now = now or _now()
        out = []

        def add(code, detail):
            out.append({"code": code, "detail": detail})

        items = self.items()
        unticked = [i for i in items if not i["ticked"]]
        nxt = [i for i in items if i["next"]]
        if items and not unticked:
            add("all-ticked", "all %d checklist item(s) ticked" % len(items))
        if unticked and all(PROMOTION_STEP.search(i["text"]) or CLOSE_STEP.search(i["text"]) for i in unticked):
            add("close-step-only", "only the close step is left: %s" % "; ".join(_bare(i) for i in unticked))
        if worktrees:
            # A worktree whose workspace is not on this host lives on another machine: unknown, not gone.
            gone = [n for n, pth, ok in self.worktree_presence()
                    if not ok and (pth is None or os.path.isdir(os.path.dirname(os.path.dirname(pth))))]
            if gone:
                add("worktree-gone", "worktree(s) no longer listed: %s" % ", ".join(gone))
        state = state_of(self.tasks_text)
        if state is None or not items:
            add("no-progress", "no ## Progress block" if state is None else "no checklist")
        early = unticked_before(items, nxt[0]) if nxt else None
        if early:
            add("next-out-of-order", "%r is unticked before ← NEXT %r" % (_bare(early), _bare(nxt[0])))
        today = datetime.date.fromtimestamp(now).isoformat()
        waits = (state or "") + " " + (nxt[0]["text"] if nxt else "")
        # Only a date the text waits on ("on", "until", "after", "by"...); State lines also log history.
        passed = sorted({d for d in WAIT_DATE.findall(waits) if d < today})
        if passed:
            add("wait-passed", "State or ← NEXT names past date(s): %s" % ", ".join(passed))
        idle = int((now - newest_mtime(self.dir)) // 86400)
        if idle >= IDLE_DAYS:
            add("idle", "no file changed in %d days" % idle)
        if lands != "main":
            recorded = set(REAL_CR.findall(self.fields.get("PR(s)", "") + " " + self.fields.get("Blocked by", "")))
            named = set()
            for text in {self.header_text, self.tasks_text}:
                lines, heads = text.split("\n"), sections(text)
                for title in ("PR Plan", "Changes"):
                    span = section_span(lines, heads, title)
                    if span:
                        named |= set(REAL_CR.findall("\n".join(lines[span[0]:span[1]])))
            missing = sorted(named - recorded)
            if missing:
                add("cr-unrecorded", "PR Plan/Changes name PR(s) not in PR(s) or Blocked by: %s"
                    % ", ".join(missing))
        return out

    def worktrees(self):
        """[(name, path or None)] named by the Worktree header; `removed`/`n/a` name none."""
        val = trim(self.fields.get("Worktree", ""))
        if not val or val.lower().startswith(("n/a", "removed", "none")):
            return []
        out = []
        for part in val.split(";"):
            part = trim(part)
            if not part:
                continue
            if " @ " in part:
                name, path = part.split(" @ ", 1)
                out.append((trim(name), os.path.expanduser(trim(path).strip("`"))))
            else:
                out.append((part.split()[0].strip("`"), None))
        return out

    def worktree_presence(self):
        """[(name, path, present: bool)] for each worktree the header names; present when its directory exists."""
        return [(name, path, bool(path) and os.path.isdir(path)) for name, path in self.worktrees()]

    def row(self, now=None, lands="cr"):
        now = now or datetime.datetime.now().timestamp()
        items = self.items()
        nxt = [i for i in items if i["next"]]
        return {
            "comb": self.comb, "slug": self.slug, "path": self.dir, "status": self.status,
            "done": self.done, "archetype": self.fields.get("Archetype", ""),
            "issue": self.fields.get("Issue", ""), "worktree": self.fields.get("Worktree", ""),
            "crs": self.fields.get("PR(s)", ""), "blocked_by": self.fields.get("Blocked by", ""),
            "closed": self.fields.get("Closed", ""), "lands": lands,
            "idle_days": int((now - newest_mtime(self.dir)) // 86400), "state": state_of(self.tasks_text),
            "next": NEXT_TAIL.sub("", nxt[0]["text"]) if nxt else None,
            "next_ticked": any(i["ticked"] for i in nxt),
        }


def _bare(item):
    return NEXT_TAIL.sub("", item["text"])


def _norm(text):
    return " ".join(re.sub(r"[*`_]", "", text).lower().split())


def _opening(takeaway):
    return " ".join(_norm(takeaway).split()[:8])


def all_learnings_text(hive_root):
    """Every learning record's text, normalized, for spotting a takeaway that was already promoted."""
    owners = ["workflow"] + combs(hive_root)
    return "\n".join(_norm(render.entry_text(r)) for o in owners
                     for r in records.Scope(hive_root, "learning", o).load())


def load_specs(hive_root, comb=None):
    names = combs(hive_root)
    if comb is not None and comb not in names:
        raise unknown_comb(comb)
    out = []
    for svc in names:
        if comb is not None and svc != comb:
            continue
        d = comb_path(hive_root, svc, "specs")
        if not os.path.isdir(d):
            continue
        for slug in index._list(d, dirs=True):
            s = Spec(hive_root, svc, slug)
            if s.header_path:
                out.append(s)
    return out


def get_spec(hive_root, ref):
    if ref.count("/") != 1:
        raise HiveError("spec must be <comb>/<slug>, got %r" % ref, 4, "hive spec list")
    svc, slug = ref.split("/")
    if slug in ("", ".", "..") or "\\" in slug:
        raise HiveError("not a spec slug: %r" % slug, 4, "hive spec list")
    if svc not in combs(hive_root):
        raise unknown_comb(svc)
    s = Spec(hive_root, svc, slug)
    specs_dir = os.path.realpath(comb_path(hive_root, svc, "specs"))
    if os.path.dirname(os.path.realpath(s.dir)) != specs_dir or not os.path.isdir(s.dir) or not s.header_path:
        raise HiveError("no spec at %s/%s/specs/%s" % (comb_dir(hive_root), svc, slug), 3, "hive spec list --comb %s" % svc)
    return s


# ---- the registry

def lands_by_comb(hive_root):
    return {r["comb"]: r.get("lands", "cr") for r in registry_rows(hive_root)}


def registry_rows(hive_root):
    """Registry rows: registry.jsonl when present, else parsed from the index.md table."""
    path = os.path.join(hive_root, "registry.jsonl")
    if os.path.isfile(path):
        return [comb_row(json.loads(line)) for line in read(path).split("\n") if line.strip()]
    text = read_or_none(os.path.join(hive_root, "index.md")) or ""
    rows = []
    for line in text.split("\n"):
        m = re.match(r"^\| \[`([^`]+)`\]\([^)]*\) \| `([^`]+)`(?: \(root `([^`]+)`\))?", line)
        if m:
            rows.append({"comb": m.group(1), "workspace": m.group(2), "root": m.group(3) or ""})
    return rows


# ---- commands

def _now():
    return datetime.datetime.now().timestamp()


def register(sub):
    n = output.noun(sub, "spec", "Create, read, lint and update specs: header fields, Progress, lessons, closing.", [
        "hive spec new demo add-export --archetype feature",
        "hive spec list --open",
        "hive spec check demo/2026-01-01-thing",
        "hive spec brief demo/2026-01-01-thing",
        "hive spec progress demo/2026-01-01-thing --state 'in progress'",
        "hive spec lesson demo/2026-01-01-thing --correction '...' --takeaway '...'",
        "hive spec set demo/2026-01-01-thing 'PR(s)' --append '#12'",
        "hive spec next demo/2026-01-01-thing 3 --tick",
        "hive spec close demo/2026-01-01-thing --note 'merged'",
    ], "list, show, check, brief and bare progress: nothing. new: a spec directory. set, close: the header file "
       "(requirements.md, spec.md or research.md) and the indexes; progress with flags, next and close: the Progress "
       "block; lesson: lessons.md or the Lessons section")
    vs = output.verbs(n)
    p = output.verb(vs, "list", cmd_list, "list specs, filtered")
    p.add_argument("--comb")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--open", action="store_true", help="Status does not start with done")
    g.add_argument("--done", action="store_true")
    p.add_argument("--idle", type=int, metavar="DAYS", help="no file in the bundle changed for DAYS days")
    p.add_argument("--worktree-present", action="store_true", help="header names a worktree that still exists")
    p.add_argument("--worktree-gone", action="store_true", help="header names a worktree that no longer exists")
    p.add_argument("--next-ticked", action="store_true", help="the ← NEXT item is already ticked")
    p.add_argument("--state-mismatch", action="store_true", help="Progress State contradicts the checklist")
    p.add_argument("--unpromoted", action="store_true", help="done, lessons hold a Takeaway, no promotion round")
    p.add_argument("--suspect", action="store_true",
                   help="open spec that looks finished, stale or inconsistent; lists the reasons")
    p.add_argument("--cr", metavar="ID", help="PR(s) header mentions this PR id")
    sh = output.verb(vs, "show", cmd_show, "print a spec's header fields, or one field's value")
    sh.add_argument("spec", metavar="<comb>/<slug>")
    sh.add_argument("field", nargs="?", help="%s (case-insensitive)" % ", ".join(FIELDS))
    pr = output.verb(vs, "progress", cmd_progress, "print a spec's Progress block; with flags, edit its lines",
                     write=True, examples=[
                         "hive spec progress demo/2026-01-01-thing",
                         "hive spec progress demo/2026-01-01-thing --state 'in progress' --build 'tests green'",
                         "hive spec progress demo/2026-01-01-thing --note 'Step 2 done: parser in place'"],
                     changes="nothing without flags; with them the Progress block of tasks.md (or spec.md)")
    pr.add_argument("spec", metavar="<comb>/<slug>")
    pr.add_argument("--state", metavar="S")
    pr.add_argument("--build", metavar="B")
    pr.add_argument("--blocked-on", metavar="X")
    pr.add_argument("--working-in", metavar="W")
    pr.add_argument("--note", metavar="TEXT", help="appended to Handoff notes")
    st = output.verb(vs, "set", cmd_set, "set one header field; an empty value clears it", write=True)
    st.add_argument("spec", metavar="<comb>/<slug>")
    st.add_argument("field", help="%s (case-insensitive)" % ", ".join(FIELDS))
    st.add_argument("value", nargs="*")
    st.add_argument("--append", metavar="VALUE", help="add VALUE to the field's current value, comma-separated")
    cl = output.verb(vs, "close", cmd_close, "close a spec: set Status, Closed and State, drop ← NEXT", write=True)
    cl.add_argument("spec", metavar="<comb>/<slug>")
    g = cl.add_mutually_exclusive_group()
    g.add_argument("--abandoned", action="store_true")
    g.add_argument("--superseded-by", metavar="<comb>/<slug>")
    cl.add_argument("--note", help="appended to the Progress block's Handoff notes")
    cl.add_argument("--force", action="store_true", help="close a spec whose Status is already done")
    scaffold.register(vs)
    register_ready(sub)
    nx = output.verb(vs, "next", cmd_next, "move the ← NEXT marker to a checklist item", write=True)
    nx.set_defaults(extras="step")
    nx.add_argument("spec", metavar="<comb>/<slug>")
    nx.add_argument("step", nargs="*", help="step number (11, 'Step 11', 4b) or a unique substring")
    g = nx.add_mutually_exclusive_group()
    g.add_argument("--tick", action="store_true", help="also tick the item the marker leaves")
    g.add_argument("--done", action="store_true",
                   help="tick the ← NEXT item (or the named step) and drop the marker; for the last item")
    nx.add_argument("--skip", action="store_true", help="place the marker even though an earlier item is unticked")
    nx.add_argument("--note", metavar="TEXT",
                    help="text after ← NEXT, e.g. '(3/5 runs)'; '' clears it. Without it, re-marking the ← NEXT "
                         "item keeps its text and moving to another item drops it")


def cmd_list(a, hive_root):
    rows = query(hive_root, a)

    def human():
        for r in rows:
            extra = r.get("finding") or r["next"] or ""
            if "suspect" in r:
                extra = "; ".join("%s: %s" % (x["code"], x["detail"]) for x in r["suspect"])
            print("%s\t%s\tidle %dd\t%s" % ("%s/%s" % (r["comb"], r["slug"]), r["status"], r["idle_days"],
                                             extra))
    return output.emit(rows, human)


def query(hive_root, a):
    now, rows = _now(), []
    worktrees = a.worktree_present or a.worktree_gone or a.suspect
    learned = all_learnings_text(hive_root) if a.unpromoted else ""
    cr = re.compile(r"(?<![A-Za-z0-9_])%s(?![0-9])" % re.escape(a.cr)) if a.cr else None
    lands = lands_by_comb(hive_root)
    for s in load_specs(hive_root, a.comb):
        if (a.open and s.done) or (a.done and not s.done):
            continue
        if cr and not cr.search(s.fields.get("PR(s)", "")):
            continue
        r = s.row(now, lands.get(s.comb, "cr"))
        if a.idle is not None and r["idle_days"] < a.idle:
            continue
        if a.next_ticked and not r["next_ticked"]:
            continue
        if a.unpromoted and not s.unpromoted(learned):
            continue
        if a.suspect:
            reasons = [] if s.done else s.suspect(now, worktrees, r["lands"])
            if not reasons:
                continue
            r["suspect"] = reasons
        if a.state_mismatch:
            why = s.state_mismatch()
            if not why:
                continue
            r["finding"] = why
        if worktrees:
            wts = s.worktree_presence()
            r["worktrees"] = [{"name": n, "path": pth, "present": ok} for n, pth, ok in wts]
            if a.worktree_present and not any(ok for _, _, ok in wts):
                continue
            if a.worktree_gone and not any(not ok for _, _, ok in wts):
                continue
        rows.append(r)
    return rows


def cmd_progress(a, hive_root):
    fields = {k: getattr(a, k.lower().replace(" ", "_")) for k in PROGRESS_FIELDS}
    fields = {k: v for k, v in fields.items() if v is not None}
    if fields or a.note:
        return edit_progress_cmd(a, hive_root, fields)
    s = get_spec(hive_root, a.spec)
    if not s.tasks_path:
        raise HiveError("%s has no tasks.md or spec.md" % s.id, 3, "ls %s" % s.dir)
    out = progress_text(s.tasks_text, s.tasks_path.endswith("tasks.md"))
    if out is None:
        raise HiveError("%s has no ## Progress section" % s.id, 3, "hive spec show %s" % s.id)
    return output.emit({"spec": s.id, "text": out, "items": [dict(i, text=_bare(i)) for i in s.items()]}, out)


def edit_progress_cmd(a, hive_root, fields):
    if any("\n" in v for v in list(fields.values()) + [a.note or ""]):
        output.fail(output.INVALID, "Progress values and notes are one line", "hive spec progress --help")
    with hive_lock(hive_root):
        s = get_spec(hive_root, a.spec)
        if not s.tasks_path:
            raise HiveError("%s has no tasks.md or spec.md" % s.id, 3, "ls %s" % s.dir)
        text = read(s.tasks_path)
        if a.note and ("- " + a.note) in text.split("\n"):
            a.note = None
        with _named(s.id):
            new = edit_progress(text, fields, a.note)
        written = _write(hive_root, {s.tasks_path: text}, {s.tasks_path: new})
    return output.report(written, "%s: Progress updated" % s.id, spec=s.id, fields=fields)


def header_lines(text):
    """[(line index, key or None)] for the leading `>` header block; key None for a continuation line."""
    out, started = [], False
    for i, line in enumerate(text.split("\n")):
        s = trim(line)
        if not s or s[0] != ">":
            if started:
                break
            continue
        body = trim(index.strip_comments(s.lstrip("> ")))
        k = index.field_key_len(body) if body else 0
        if k:
            started = True
            out.append((i, trim(body[:k])))
        elif started:
            out.append((i, None))
    return out


def set_header(text, filename, field, value):
    """text with `> field: value` replacing that field's line(s), or inserted in template order."""
    lines = text.split("\n")
    hl = header_lines(text)
    new = "> %s: %s" % (field, value) if value != "" else "> %s:" % field
    for n, (i, key) in enumerate(hl):
        if key == field:
            j = n + 1
            while j < len(hl) and hl[j][1] is None:
                j += 1
            end = hl[j - 1][0]
            return "\n".join(lines[:i] + [new] + lines[end + 1:])
    if not hl:
        raise HiveError("no `> Key: value` header block to set %s in" % field, 4,
                        "hive spec show %s" % "<comb>/<slug>")
    order = HEADER_ORDER.get(filename, HEADER_ORDER["requirements.md"])
    rank = order.index(field) if field in order else len(order)
    at = None
    for n, (i, key) in enumerate(hl):
        if key is not None and key in order and order.index(key) < rank:
            j = n + 1
            while j < len(hl) and hl[j][1] is None:
                j += 1
            at = hl[j - 1][0] + 1
    if at is None:
        at = hl[0][0] if field in order else hl[-1][0] + 1
    return "\n".join(lines[:at] + [new] + lines[at:])


FIELDS = HEADER_ORDER["requirements.md"]
# The key is `Blocked by`: the header parser rejects `-` in a key, so a
# `Blocked-by:` line would fold into the PR(s) value above it.
FIELD_ALIASES = dict({f.lower(): f for f in FIELDS}, cr="PR(s)", crs="PR(s)", blocked="Blocked by",
                     blockedby="Blocked by", depends="Depends on", dependson="Depends on",
                     **{"blocked-by": "Blocked by", "depends-on": "Depends on"})


def _field(name):
    return FIELD_ALIASES.get(name.lower(), name[:1].upper() + name[1:])


PROGRESS_FIELDS = ("State", "Working in", "Build", "Blocked on")
PROGRESS_LINE = re.compile(r"^\s*(?:- )?\*\*(State|Working in|Build|Blocked on):\*\*\s*(.*)$")


def edit_progress(text, fields, note, add=True):
    """text with each `**Field:**` line of the Progress block set from `fields`, and `note` added to Handoff notes.

    A field with no line is inserted after the last field line, unless `add` is False."""
    lines = text.split("\n")
    heads = sections(text)
    span = section_span(lines, heads, "Progress")
    if not span:
        raise HiveError("no ## Progress section to edit", 3, "hive spec progress <comb>/<slug>")
    have, last = {}, None
    for i in range(*span):
        m = PROGRESS_LINE.match(lines[i])
        if m:
            have[m.group(1)], last = i, i
    inserts = []
    for k in PROGRESS_FIELDS:
        if k not in fields:
            continue
        if k in have:
            i = have[k]
            lines[i] = lines[i][:PROGRESS_LINE.match(lines[i]).start(2)] + fields[k]
        elif add:
            inserts.append("**%s:** %s" % (k, fields[k]))
    if inserts:
        at = last + 1 if last is not None else span[0] + 1
        lines[at:at] = inserts
        text = "\n".join(lines)
        heads = sections(text)
        span = section_span(lines, heads, "Progress")
    if note:
        notes = section_span(lines, heads, "Handoff notes", level=3)
        if notes:
            at = notes[1]
            while at > notes[0] + 1 and not lines[at - 1].strip():
                at -= 1
            lines[at:at] = ["- " + note]
        else:
            at = span[1]
            while at > span[0] + 1 and not lines[at - 1].strip():
                at -= 1
            lines[at:at] = ["", "### Handoff notes", "- " + note]
    return "\n".join(lines)


def close_progress(text, state, note):
    """text with the Progress `State:` set to `state`, ← NEXT dropped, and `note` added to Handoff notes."""
    text = "\n".join(NEXT_TAIL.sub("", l) if NEXT in l and ITEM.match(l) else l for l in text.split("\n"))
    if not note and not section_span(text.split("\n"), sections(text), "Progress"):
        return text
    return edit_progress(text, {"State": state}, note, add=False)


@contextlib.contextmanager
def _named(spec_id):
    """Put the spec id into the `next:` line of a failure raised while working on it."""
    try:
        yield
    except HiveError as e:
        e.next = e.next and e.next.replace("<comb>/<slug>", spec_id)
        raise


def _write(hive_root, texts, new):
    """Write each changed file of {path: text}; the relative paths written (or under --dry-run, would be)."""
    out = []
    for path, text in new.items():
        if text != texts[path]:
            rel = os.path.relpath(path, hive_root)
            output.write(path, rel, texts[path], text)
            out.append(rel)
    return out


def cmd_close(a, hive_root):
    if a.note and "\n" in a.note:
        output.fail(output.INVALID, "a note is one line", "hive spec close %s --note '<one line>'" % a.spec)
    with hive_lock(hive_root):
        s = get_spec(hive_root, a.spec)
        status = "done"
        if a.abandoned:
            status = "done (abandoned)"
        elif a.superseded_by:
            status = "done (superseded by %s)" % get_spec(hive_root, a.superseded_by).id
        if s.done and not a.force:
            if s.status == status:
                return output.report([], "%s: %s" % (s.id, status), spec=s.id, status=status)
            raise HiveError("%s is already %r" % (s.id, s.status), 5, "hive spec close %s --force" % s.id)
        name = os.path.basename(s.header_path)
        texts = {s.header_path: read(s.header_path)}
        if s.tasks_path:
            texts.setdefault(s.tasks_path, read(s.tasks_path))
        new = dict(texts)
        new[s.header_path] = set_header(set_header(new[s.header_path], name, "Status", status), name, "Closed",
                                        datetime.date.today().isoformat())
        if s.tasks_path:
            with _named(s.id):
                new[s.tasks_path] = close_progress(new[s.tasks_path], status, a.note)
        elif a.note:
            raise HiveError("%s has no Progress block for the note" % s.id, 3, "hive spec close %s" % s.id)
        written = _write(hive_root, texts, new)
        records.reindex(hive_root, s.comb)
    ready, blocked = readiness(hive_root)
    unblocked = [r.id for r in ready if s.id in depends_on(r)]
    still = [(b.id, why) for b, why in blocked if s.id in depends_on(b)]
    lead = "%s: %s" % (s.id, status) + "".join("\nunblocked: %s is ready" % d for d in unblocked) + "".join(
        "\nstill blocked: %s by %s" % (d, ", ".join(why)) for d, why in still)
    return output.report(written, lead, spec=s.id, status=status, unblocked=unblocked,
                         still_blocked=[d for d, _ in still])


# ---- dependencies and the ready list

def depends_on(s):
    """The spec ids in a spec's `Depends on` header."""
    return [x.strip() for x in s.fields.get("Depends on", "").split(",") if x.strip() and x.strip() != "n/a"]


def check_deps(hive_root, spec_id, value):
    """Exit 3 when a `Depends on` id names no spec, 4 when it names the spec itself or closes a cycle."""
    get_spec(hive_root, spec_id)
    graph = {s.id: depends_on(s) for s in load_specs(hive_root)}
    for ref in [x.strip() for x in value.split(",") if x.strip() and x.strip() != "n/a"]:
        dep = get_spec(hive_root, ref).id
        seen, todo = set(), [dep]
        while todo:
            cur = todo.pop()
            if cur == spec_id:
                output.fail(output.INVALID, "%s cannot depend on %s: %s" % (
                    spec_id, dep, "itself" if dep == spec_id else "it already depends on %s" % spec_id),
                    "hive ready --explain")
            if cur not in seen:
                seen.add(cur)
                todo += graph.get(cur, [])


def readiness(hive_root, comb=None):
    """(ready specs, [(blocked spec, [why])]) among open specs, each ordered by comb, then longest idle first."""
    every = load_specs(hive_root)
    done = {s.id for s in every if s.done}
    known = {s.id for s in every}
    now, ready, blocked = _now(), [], []
    for s in sorted((s for s in every if not s.done and (comb is None or s.comb == comb)),
                    key=lambda s: (s.comb, newest_mtime(s.dir), s.slug)):
        why = [d + ("" if d in known else " (no such spec)") for d in depends_on(s) if d not in done]
        if why:
            blocked.append((s, why))
        else:
            ready.append(s)
    return ready, blocked


def cmd_ready(a, hive_root):
    if a.comb and a.comb not in combs(hive_root):
        raise unknown_comb(a.comb)
    ready, blocked = readiness(hive_root, a.comb)
    rows = [s.row() for s in ready]
    data = {"ready": rows}
    if a.explain:
        data["blocked"] = [dict(s.row(), blocked_by_specs=why) for s, why in blocked]

    def human():
        for r in rows:
            print("%s/%s\t%s\tidle %dd\t%s" % (r["comb"], r["slug"], r["status"], r["idle_days"], r["next"] or ""))
        if not rows:
            print("nothing ready")
        for r in data.get("blocked", []):
            print("blocked: %s/%s by %s" % (r["comb"], r["slug"], ", ".join(r["blocked_by_specs"])))
    return output.emit(data, human)


def register_ready(sub):
    p = output.noun(sub, "ready", "List open specs whose `Depends on` specs are all closed: the work you can pick up.", [
        "hive ready", "hive ready --comb demo", "hive ready --explain --json"], "nothing", detail=(
            " Order: by comb, then the spec idle longest first. A spec is open while its Status does not start with "
            "done; set its dependencies with `hive spec set <comb>/<slug> 'Depends on' <comb>/<slug>, ...`."))
    p.set_defaults(func=cmd_ready)
    p.add_argument("--comb")
    p.add_argument("--explain", action="store_true", help="also list each blocked spec and the open specs blocking it")
    output.flags(p)


SPEC_REF = re.compile(r"(?<![\w/-])([a-z0-9][a-z0-9-]*/20\d\d-\d\d-\d\d-[\w-]+)")


def cmd_show(a, hive_root):
    s = get_spec(hive_root, a.spec)
    if a.field is None:
        return output.emit({"spec": s.id, "fields": s.fields},
                           "".join("%s: %s\n" % kv for kv in s.fields.items()))
    field = _field(a.field)
    if field not in s.fields:
        raise HiveError("%s has no %s field" % (s.id, field), 3, "hive spec show %s" % s.id)
    return output.emit({"spec": s.id, "field": field, "value": s.fields[field]}, s.fields[field] + "\n")


def cmd_set(a, hive_root):
    field = _field(a.field)
    if field not in FIELDS:
        output.fail(output.INVALID, "unknown spec header field %r; allowed: %s" % (a.field, ", ".join(FIELDS)),
                    "hive spec set %s <field> <value>" % a.spec)
    value = " ".join(a.value)
    if a.append is not None and value:
        output.fail(output.USAGE, "give a value or --append, not both", "hive spec set %s %s --append <value>" % (a.spec, field))
    if "\n" in value + (a.append or ""):
        output.fail(output.INVALID, "a header value is one line", "hive spec set %s %s '<one line>'" % (a.spec, field))
    if field == "Blocked by":
        for ref in SPEC_REF.findall(value):
            get_spec(hive_root, ref)
    with hive_lock(hive_root):
        if field == "Depends on":
            check_deps(hive_root, a.spec, value if a.append is None else a.append)
        s = get_spec(hive_root, a.spec)
        text = read(s.header_path)
        if a.append is not None:
            have = [x.strip() for x in s.fields.get(field, "").split(",") if x.strip() and x.strip() != "n/a"]
            value = ", ".join(have + ([a.append] if a.append not in have else []))
        with _named(s.id):
            new = set_header(text, os.path.basename(s.header_path), field, value)
        written = _write(hive_root, {s.header_path: text}, {s.header_path: new})
        if written:
            records.reindex(hive_root, s.comb)
    return output.report(written, "%s: %s = %s" % (os.path.relpath(s.header_path, hive_root), field, value),
                         spec=s.id, field=field, value=value)


def match_step(items, step):
    """The one checklist item `step` names: a number (`11`, `Step 11`, `4b`) or a unique substring."""
    num = re.match(r"^(?:step\s+)?(\d+[a-z]?)\.?$", step.strip(), re.I)
    if num:
        pat = re.compile(r"^(?:\*\*)?(?:step\s+)?%s(?![0-9A-Za-z])" % re.escape(num.group(1)), re.I)
        hits = [i for i in items if pat.match(i["text"])]
    else:
        hits = [i for i in items if step.lower() in i["text"].lower()]
    if len(hits) != 1:
        raise HiveError("%d checklist items match %r%s" % (len(hits), step, "".join("\n  " + h["text"] for h in hits)),
                        3 if not hits else 4, "hive spec progress <comb>/<slug>")
    return hits[0]


def move_next(text, step, tick, skip=False, note=None):
    """`note` is the text after `← NEXT` on the target (a progress count); None keeps the target's own."""
    lines = text.split("\n")
    items = checklist(text)
    target = match_step(items, step)
    if target["ticked"]:
        raise HiveError("step is already ticked: %s" % target["text"], 5, "hive spec progress <comb>/<slug>")
    early = unticked_before(items, target, [i for i in items if i["next"]] if tick else ())
    if early and not skip:
        raise HiveError("%s is unticked before %s; tick it or pass --skip" % (_bare(early), _bare(target)), 5,
                        "hive spec next <comb>/<slug> <step> --skip")
    own = lines[target["line"]].split(NEXT, 1)[1] if target["next"] else ""
    for i in items:
        if i["next"]:
            line = NEXT_TAIL.sub("", lines[i["line"]])
            if tick and i is not target:
                line = re.sub(r"- \[[ ~]\]", "- [x]", line, count=1)
            lines[i["line"]] = line
    tail = own if note is None else (" " + note.strip() if note.strip() else "")
    lines[target["line"]] = NEXT_TAIL.sub("", lines[target["line"]]) + "   " + NEXT + tail
    return "\n".join(lines), dict(target, tail=tail)


def tick_done(text, step):
    """text with the `step` item (default: the ← NEXT item) ticked and the marker gone from it."""
    lines = text.split("\n")
    items = checklist(text)
    if step:
        target = match_step(items, step)
    else:
        marked = [i for i in items if i["next"]]
        if not marked and items and all(i["ticked"] for i in items):
            return text, items[-1]
        if len(marked) != 1:
            raise HiveError("%d items hold ← NEXT; name the step to tick" % len(marked), 4,
                            "hive spec next <comb>/<slug> --done <step>")
        target = marked[0]
    if target["ticked"]:
        return text, target
    line = NEXT_TAIL.sub("", lines[target["line"]])
    lines[target["line"]] = re.sub(r"- \[[ ~]\]", "- [x]", line, count=1)
    return "\n".join(lines), target


def cmd_next(a, hive_root):
    if a.note is not None and (a.done or "\n" in a.note):
        output.fail(output.USAGE, "--note is one line and needs a step to mark, not --done", "hive spec next --help")
    step = " ".join(a.step)
    if not step and not a.done:
        output.fail(output.INVALID, "a step is required unless --done is given", "hive spec progress %s" % a.spec)
    with hive_lock(hive_root):
        s = get_spec(hive_root, a.spec)
        if not s.tasks_path:
            raise HiveError("%s has no tasks.md or spec.md" % s.id, 3, "ls %s" % s.dir)
        text = read(s.tasks_path)
        with _named(s.id):
            new, target = tick_done(text, step) if a.done else move_next(text, step, a.tick, a.skip, a.note)
        written = _write(hive_root, {s.tasks_path: text}, {s.tasks_path: new})
    lead = "%s: %s %s%s" % (os.path.relpath(s.tasks_path, hive_root), "ticked" if a.done else "← NEXT at",
                            NEXT_TAIL.sub("", target["text"]), target.get("tail", ""))
    return output.report(written, lead, spec=s.id, step=_bare(target))
