"""`hive spec new|check|brief|lesson`: scaffold a spec from the templates, lint it, brief an implementer, log a lesson."""

import datetime
import os
import re
import sys

from . import output, records, specs
from .common import HiveError, comb_path, combs, read, read_or_none, short, trim, unknown_comb
from .lock import hive_lock

TEMPLATES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "templates",
                         "spec")
ARCHETYPES = ("feature", "infra", "migration", "bugfix", "chore", "research")
EFFORTS = ("low", "med", "high")
TRIPLET = ("requirements.md", "design.md", "tasks.md", "lessons.md")
DATED = re.compile(r"^20\d\d-\d\d-\d\d-")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
KEEP = re.compile(r"^<!-- keep for: (.*?)-->\s*$")
STEP_HEAD = re.compile(r"^step\s+(\d+[a-z]?)(?![0-9a-z])", re.I)
PLACEHOLDER = re.compile(r"<[A-Za-z#][^<>\n]*>|YYYY-MM-DD")
ELLIPSIS = re.compile(r"(?:^|[\s|(:])(?:\.\.\.|…)(?=$|[\s|).])")
REQ_CITE = re.compile(r"requirements?\s+((?:\d+(?:\s*[–-]\s*\d+)?(?:\s*(?:,|and|&)\s*)?)+)", re.I)


def _today():
    return datetime.date.today().isoformat()


def _template(name):
    return read(os.path.join(TEMPLATES, name))


# ---- pruning the templates

def drop_comment_blocks(text, lead="<!--"):
    """text without each HTML comment whose opening line starts with `lead` and holds nothing else of note."""
    out, skip = [], False
    for line in text.split("\n"):
        opens = line.rstrip() == lead if lead == "<!--" else line.startswith(lead)
        if not skip and opens and "-->" not in line:
            skip = True
            continue
        if skip:
            skip = "-->" not in line
            continue
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


def prune_requirements(text, arch):
    """Keep only `arch`'s add-on block, un-commented, in place of the ARCHETYPE ADD-ONS comment."""
    m = re.search(r"\n---\n<!--\nARCHETYPE ADD-ONS.*?\n-->\n?", text, re.S)
    if not m:
        return text
    k = re.search(r"^### %s\n(.*?)(?=^### |^-->)" % re.escape(arch), m.group(0), re.S | re.M)
    block = re.sub(r"\n(?=## )", "\n\n", k.group(1).rstrip("\n")) if k else ""
    return text[:m.start()] + ("\n" + block + "\n" if block else "")


def keeps(spec, arch):
    names = {w.strip().lower() for w in re.split(r"[(.—]", spec, 1)[0].split(",")}
    return "all" in names or arch in names


def prune_design(text, arch):
    """Keep the `## ` sections whose `keep for:` marker names `arch` (or all), and drop the markers."""
    lines = drop_comment_blocks(text, "<!-- Keep the sections").split("\n")
    heads = [i for i, l in enumerate(lines) if l.startswith("## ")] + [len(lines)]
    out = lines[:heads[0]]
    for a, b in zip(heads, heads[1:]):
        sec = lines[a:b]
        m = KEEP.match(sec[1]) if len(sec) > 1 else None
        if m and not keeps(m.group(1), arch):
            continue
        out += [sec[0]] + sec[2:] if m else sec
    return "\n".join(out).rstrip("\n") + "\n"


def drop_pr_plan(text):
    """tasks.md without its PR Plan section and the checklist item that verifies a PR, later steps renumbered."""
    lines = text.split("\n")
    span = specs.section_span(lines, specs.sections(text), "PR Plan")
    if span:
        del lines[span[0]:span[1]]
    text = "\n".join(lines)
    gone = None
    out = []
    for line in text.split("\n"):
        m = specs.ITEM.match(line)
        if m and re.search(r"\bPR-\d", m.group(3)):
            gone = int(re.match(r"\D*(\d+)", m.group(3)).group(1))
            continue
        n = re.match(r"^(- \[[ xX~]\] Step )(\d+)", line) if m else None
        if n and gone is not None and int(n.group(2)) > gone:
            line = n.group(1) + str(int(n.group(2)) - 1) + line[n.end():]
        out.append(line)
    return "\n".join(out)


def drop_placeholder_lines(text, section, level=2, pattern=r"^- (?:\*\*\w+:\*\* )?\.\.\.$"):
    lines = text.split("\n")
    span = specs.section_span(lines, specs.sections(text), section, level)
    if not span:
        return text
    keep = [l for l in lines[span[0]:span[1]] if not re.match(pattern, l.strip())]
    return "\n".join(lines[:span[0]] + keep + lines[span[1]:])


def scaffold(name, arch, title, issue, lands_main, depends):
    """The text of one template file, pruned for `arch` and stamped."""
    text = _template(name)
    if name in specs.SINGLE_FILE:
        text = drop_comment_blocks(text)
        text = re.sub(r"^# <[^>\n]*>$", "# " + title, text, count=1, flags=re.M)
    if name == "requirements.md":
        text = prune_requirements(text, arch)
    elif name == "design.md":
        text = prune_design(text, arch)
    elif name == "lessons.md":
        text = text.replace("<task>", title)
        text = text[:text.index("\n## YYYY-MM-DD")] + "\n"
    if name == "tasks.md" and lands_main:
        text = drop_pr_plan(text)
    if name in specs.HEADER_ORDER:
        fields = specs.index.header_fields(text)
        stamps = [("Status", "in-progress"), ("Issue", issue), ("Archetype", arch), ("Worktree", "n/a"),
                  ("PR(s)", "n/a" if name == "research.md" else ""), ("Blocked by", "n/a"), ("Closed", "")]
        for k, v in stamps:
            if k in fields or k == "Issue":
                text = specs.set_header(text, name, k, v)
        if lands_main and name == "spec.md":
            text = "\n".join(l for l in text.split("\n") if not l.startswith("> PR(s):"))
        if depends:
            text = specs.set_header(text, name, "Depends on", ", ".join(depends))
    if name in ("tasks.md",) + specs.SINGLE_FILE:
        text = specs.edit_progress(text, {"State": "not started", "Working in": "n/a", "Build": "n/a",
                                          "Blocked on": "nothing"}, None, add=False)
        text = drop_placeholder_lines(text, "Handoff notes", 3)
        text = drop_placeholder_lines(text, "Lessons")
        text, _ = specs.move_next(text, "1", False)
    return text


def slug_words(slug):
    return {w for w in DATED.sub("", slug).split("-") if len(w) > 3}


def cmd_new(a, hive_root):
    if a.comb not in combs(hive_root):
        raise unknown_comb(a.comb)
    slug = a.slug if DATED.match(a.slug) else "%s-%s" % (_today(), a.slug)
    if not SLUG.match(slug):
        output.fail(output.INVALID, "slug %r: use lower-case letters, digits and dashes" % a.slug,
                    "hive spec new %s <slug> --archetype %s" % (a.comb, a.archetype))
    effort = a.effort or ("low" if a.archetype in ("bugfix", "chore") else "med")
    files = ("research.md",) if a.archetype == "research" else ("spec.md",) if effort == "low" else TRIPLET
    depends = [specs.get_spec(hive_root, d).id for d in a.depends_on or []]
    title = a.title or DATED.sub("", slug).replace("-", " ").capitalize()
    issue = a.issue or "n/a"
    lands_main = specs.lands_by_comb(hive_root).get(a.comb) == "main"
    sid = "%s/%s" % (a.comb, slug)
    words = slug_words(slug)
    for s in specs.load_specs(hive_root, a.comb):
        shared = sorted(words & slug_words(s.slug))
        if not s.done and s.slug != slug and shared:
            print("hive: warning: open spec %s shares %s; extend it if it covers this work"
                  % (s.id, ", ".join(shared)), file=sys.stderr)
    with hive_lock(hive_root):
        d = comb_path(hive_root, a.comb, "specs", slug)
        new = {os.path.join(d, n): scaffold(n, a.archetype, title, issue, lands_main, depends) for n in files}
        if os.path.isdir(d):
            have = sorted(n for n in os.listdir(d) if n.endswith(".md"))
            if have != sorted(files) or any(read(p) != t for p, t in new.items()):
                raise HiveError("%s already exists" % sid, output.CONFLICT, "hive spec progress %s" % sid)
        written = specs._write(hive_root, {p: None for p in new}, new) if not os.path.isdir(d) else []
        if written:
            records.reindex(hive_root, a.comb)
    return output.report(written, "%s: %s, effort %s" % (sid, a.archetype, effort), spec=sid, effort=effort,
                         files=list(files))


# ---- check

def _blank_comments(text):
    """text with each HTML comment's characters blanked, newlines kept, so line numbers still match."""
    return re.sub(r"<!--.*?-->", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)


def lint_file(rel, text):
    out = []
    if "<!-- keep for:" in text:
        out.append("%s: unpruned `<!-- keep for:` marker(s); keep the archetype's sections, drop the markers" % rel)
    if "ARCHETYPE ADD-ONS" in text:
        out.append("%s: unpruned archetype add-on blocks; keep one" % rel)
    fence = False
    for n, line in enumerate(_blank_comments(text).split("\n"), 1):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        bare = re.sub(r"`[^`]*`", "", line)
        if fence or not bare.strip():
            continue
        if PLACEHOLDER.search(bare) or ELLIPSIS.search(bare):
            out.append("%s:%d: template placeholder: %s" % (rel, n, short(line, 90)))
    return out


def check(hive_root, s):
    out = []
    for name in sorted(os.listdir(s.dir)):
        if name.endswith(".md") and name != "README.md":
            out += lint_file(os.path.relpath(os.path.join(s.dir, name), hive_root), read(os.path.join(s.dir, name)))
    if s.header_path.endswith("spec.md"):
        lines = s.header_text.split("\n")
        span = specs.section_span(lines, specs.sections(s.header_text), "Changes")
        rows = [l for l in lines[span[0]:span[1]] if l.startswith("|")][2:] if span else []
        if not [r for r in rows if not PLACEHOLDER.search(r)]:
            out.append("%s: the Changes table names no file" % os.path.relpath(s.header_path, hive_root))
    items = s.items()
    if not s.done and any(not i["ticked"] for i in items) and not any(i["next"] for i in items):
        out.append("%s: open spec with no ← NEXT step" % os.path.relpath(s.tasks_path, hive_root))
    return out


def cmd_check(a, hive_root):
    s = specs.get_spec(hive_root, a.spec)
    found = check(hive_root, s)
    if not found:
        return output.emit({"spec": s.id, "findings": []}, "%s: ok\n" % s.id)
    if output.JSON:
        output.emit({"spec": s.id, "findings": found}, "")
    output.fail(output.INVALID, "%d finding(s) in %s:\n  %s" % (len(found), s.id, "\n  ".join(found)),
                "hive spec check %s" % s.id)


# ---- brief

def section_text(text, title, level=2):
    lines = text.split("\n")
    span = specs.section_span(lines, specs.sections(text), title, level)
    return "\n".join(lines[span[0]:span[1]]).rstrip("\n") + "\n" if span else None


def step_sections(text):
    """{step number: the text of its `## Step N...` section}."""
    lines, heads = text.split("\n"), specs.sections(text)
    out = {}
    for n, (i, lvl, t) in enumerate(heads):
        m = STEP_HEAD.match(t) if lvl == 2 else None
        if m:
            end = next((j for j, l2, _ in heads[n + 1:] if l2 <= 2), len(lines))
            out[m.group(1).lower()] = "\n".join(lines[i:end]).rstrip("\n") + "\n"
    return out


def cited(text):
    nums = []
    for group in REQ_CITE.findall(text):
        for a, b in re.findall(r"(\d+)(?:\s*[–-]\s*(\d+))?", group):
            nums += list(range(int(a), int(b or a) + 1))
    return list(dict.fromkeys(nums))


def requirement_lines(text, nums):
    found = {}
    for line in _blank_comments(text).split("\n"):
        m = re.match(r"^(\d+)\.\s", line)
        if m and int(m.group(1)) in nums:
            found.setdefault(int(m.group(1)), line)
    return [found[n] for n in nums if n in found]


def design_sections(text, steps_text):
    out = []
    low = steps_text.lower()
    for _, lvl, t in specs.sections(text):
        if lvl in (2, 3) and len(t) >= 4 and t.lower() in low:
            out.append({"heading": t, "text": section_text(text, t, lvl)})
    return out


def brief(s, unticked):
    data = {"spec": s.id, "progress": specs.progress_text(s.tasks_text, s.tasks_path.endswith("tasks.md"))
            if s.tasks_path else None, "steps": [], "requirements": [], "design": []}
    if not s.tasks_path or not s.tasks_path.endswith("tasks.md"):
        keep = ("Goal", "Changes", "Verification") if s.header_path.endswith("spec.md") else ("Question",)
        data["steps"] = [{"step": t, "text": section_text(s.header_text, t)} for t in keep
                         if section_text(s.header_text, t)]
        return data
    items = [i for i in s.items() if not i["ticked"]]
    if not unticked:
        items = [i for i in items if i["next"]] or items[:1]
    secs = step_sections(s.tasks_text)
    for i in items:
        m = STEP_HEAD.match(re.sub(r"^\*\*", "", i["text"]))
        data["steps"].append({"step": specs._bare(i), "text": secs.get(m.group(1).lower()) if m else None})
    joined = "\n".join(st["text"] or st["step"] for st in data["steps"])
    req = read_or_none(os.path.join(s.dir, "requirements.md")) or ""
    data["requirements"] = requirement_lines(req, cited(joined))
    data["design"] = design_sections(read_or_none(os.path.join(s.dir, "design.md")) or "", joined)
    return data


def cmd_brief(a, hive_root):
    s = specs.get_spec(hive_root, a.spec)
    d = brief(s, a.unticked)

    def human():
        print("# Brief: %s\n" % s.id)
        if d["progress"]:
            print(d["progress"])
        for st in d["steps"]:
            print(st["text"] or "## %s\n_(no section for this step)_\n" % st["step"])
        if d["requirements"]:
            print("## Requirements cited\n\n" + "\n".join(d["requirements"]) + "\n")
        for sec in d["design"]:
            print("## Design: %s\n\n%s" % (sec["heading"], sec["text"].split("\n", 1)[1].lstrip("\n")))
    return output.emit(d, human)


# ---- lesson

def lesson_block(heading, correction, takeaway):
    out = [heading, "- **Correction:** " + correction.replace("\n", "\n  ")]
    if takeaway:
        out.append("- **Takeaway:** " + takeaway.replace("\n", "\n  "))
    return out


def add_lesson(s, correction, takeaway, title):
    """(path, old text, new text) with one dated entry appended to lessons.md, or to spec.md's ## Lessons."""
    head = "%s — %s" % (_today(), title or short(correction, 60))
    path = os.path.join(s.dir, "lessons.md")
    if os.path.isfile(path):
        text = read(path)
        block = lesson_block("## " + head, correction, takeaway)
    elif s.header_path.endswith(specs.SINGLE_FILE):
        path, text = s.header_path, s.header_text
        block = lesson_block("### " + head, correction, takeaway)
    else:
        text = scaffold("lessons.md", "", s.slug, "", False, [])
        block = lesson_block("## " + head, correction, takeaway)
    if block[1] in text.split("\n"):
        return path, text, text
    lines = text.split("\n")
    span = specs.section_span(lines, specs.sections(text), "Lessons") if path == s.header_path else None
    at = span[1] if span else len(lines)
    while at > (span[0] + 1 if span else 0) and not lines[at - 1].strip():
        at -= 1
    if not span and path == s.header_path:
        block = ["## Lessons", ""] + block
    new = lines[:at] + [""] + block + [""]
    return path, text if os.path.isfile(path) else None, "\n".join(new + lines[at:]).rstrip("\n") + "\n"


def cmd_lesson(a, hive_root):
    correction = output.body(a, "correction")
    if not correction:
        output.fail(output.INVALID, "a lesson needs --correction or --body-file", "hive spec lesson --help")
    for v in (a.takeaway, a.title):
        if v and "\n" in v:
            output.fail(output.INVALID, "--takeaway and --title are one line", "hive spec lesson --help")
    with hive_lock(hive_root):
        s = specs.get_spec(hive_root, a.spec)
        path, old, new = add_lesson(s, trim(correction), a.takeaway and trim(a.takeaway), a.title)
        written = specs._write(hive_root, {path: old}, {path: new})
    return output.report(written, "%s: lesson added" % s.id, spec=s.id)


def register(vs):
    nw = output.verb(vs, "new", cmd_new, "scaffold a spec from the templates, pruned for its archetype and effort",
                     write=True, examples=["hive spec new demo add-export --archetype feature",
                                           "hive spec new demo fix-crash --archetype bugfix --issue '#12'",
                                           "hive spec new demo why-slow --archetype research --dry-run"],
                     changes="<comb>/specs/<date>-<slug>/ and the spec indexes", description=(
                         "Effort low (the default for bugfix and chore) writes spec.md; research writes research.md; "
                         "the rest write requirements, design, tasks and lessons. Warns on stderr about open specs "
                         "whose slug shares a word."))
    nw.add_argument("comb")
    nw.add_argument("slug", help="dated with today unless it starts with YYYY-MM-DD-")
    nw.add_argument("--archetype", required=True, choices=ARCHETYPES)
    nw.add_argument("--effort", choices=EFFORTS)
    nw.add_argument("--issue", help="default n/a")
    nw.add_argument("--title", help="the spec.md or research.md title; default from the slug")
    nw.add_argument("--depends-on", nargs="+", metavar="<comb>/<slug>")
    ck = output.verb(vs, "check", cmd_check, "lint a spec: placeholders, unpruned blocks, empty Changes, no ← NEXT",
                     examples=["hive spec check demo/2026-01-01-thing", "hive spec check demo/2026-01-01-thing --json"],
                     changes="nothing; exits 4 listing each finding")
    ck.add_argument("spec", metavar="<comb>/<slug>")
    br = output.verb(vs, "brief", cmd_brief, "print an implementer's brief: Progress, the next step's text, the "
                     "requirements and design sections it names",
                     examples=["hive spec brief demo/2026-01-01-thing", "hive spec brief demo/2026-01-01-thing --unticked"],
                     changes="nothing")
    br.add_argument("spec", metavar="<comb>/<slug>")
    br.add_argument("--unticked", action="store_true", help="every unticked step, not only the ← NEXT one")
    le = output.verb(vs, "lesson", cmd_lesson, "append a dated Correction/Takeaway entry to the spec's lessons",
                     write=True, examples=[
                         "hive spec lesson demo/2026-01-01-thing --correction 'X was wrong' --takeaway 'Check Y first'",
                         "hive spec lesson demo/2026-01-01-thing --body-file notes.txt --dry-run"],
                     changes="lessons.md, or the Lessons section of spec.md or research.md")
    le.add_argument("spec", metavar="<comb>/<slug>")
    le.add_argument("--correction", help="what happened, or what was corrected")
    le.add_argument("--takeaway", help="the one- or two-line rule; omit for task history")
    le.add_argument("--title", help="the entry heading; default the correction's opening words")
    le.add_argument("--body-file", metavar="PATH", help="read the correction from PATH (- for stdin)")
