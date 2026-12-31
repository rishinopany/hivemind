"""Markdown views rendered from the JSONL records. A view keeps its hand-kept skeleton and regenerates only
what the records own (entries, table rows, a decision's title and `>` header). Learnings and lexicon views
are printed on demand, never written."""

import difflib
import os
import re

from .common import HiveError, read_or_none, trim

WIDTH = 110
DEFAULT_LEX_HEADER = {
    "disambiguation": ("## ⚠️ Disambiguations", "| Term | What it means here | Why it's a trap |",
                       "|------|--------------------|-----------------|"),
    "terms": ("## Terms", "| Term | Definition | AKA / aliases | Notes |",
              "|------|------------|---------------|-------|"),
}
UNSAFE_START = re.compile(r"^([-+*]|\d+[.)]|#{1,6}|=+|-+)$|^(>|```|~~~)")


# ---- markdown forms

COMB_SECTIONS = {
    "Coding conventions": "coding-conventions",
    "Gotchas & corrected assumptions": "gotchas",
    "Agent workflow rules": "agent-workflow",
    "Design boundaries": "design-boundaries",
}
WORKFLOW_SECTIONS = {
    "Agent workflow": "agent-workflow",
    "Git & build": "git-build",
    "Local environment": "local-environment",
}
EMPTY_SECTION = "_(none yet)_"


def split_frontmatter(text):
    """(frontmatter including both --- lines and the newline after, rest)."""
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end >= 0:
            return text[:end + 5], text[end + 5:]
    return "", text


def frontmatter_fields(text):
    """last-verified, status and the packages map from a `---` block."""
    fm, _ = split_frontmatter(text)
    out, pkgs, in_pkgs = {}, {}, False
    for line in fm.split("\n")[1:-2]:
        if in_pkgs and line.startswith("  ") and ":" in line:
            k, v = line.strip().split(":", 1)
            pkgs[k.strip()] = v.strip()
            continue
        in_pkgs = False
        if ":" in line:
            k, v = line.split(":", 1)
            if k.strip() == "packages":
                in_pkgs = True
            else:
                out[k.strip()] = v.strip()
    out["packages"] = pkgs
    return out


def entry_text(rec):
    """The one-line markdown of a learning record."""
    anchor = '<a id="%s"></a>' % rec["anchor"] if rec.get("anchor") else ""
    why = rec.get("why", "")
    sep = rec.get("sep", ": ") if why else ""
    return "- %s**%s**%s%s" % (anchor, rec["rule"], sep, why)


SEPARATOR_ROW = re.compile(r"^\|[\s:|-]+\|$")


def split_row(line):
    cells = re.split(r"(?<!\\)\|", trim(line))
    return [trim(c).replace("\\|", "|") for c in cells[1:-1]]


def lex_table_of(heading):
    return "disambiguation" if heading.startswith("## ⚠️") else "terms"


def lex_columns(header_cells, table):
    """Record field for each column, from the header names: Term, then meaning/trap/aka/notes."""
    cols = ["term"]
    for name in header_cells[1:]:
        n = name.lower()
        if "aka" in n or "alias" in n:
            cols.append("aka")
        elif "note" in n:
            cols.append("notes")
        elif table == "disambiguation" and len(cols) >= 2:
            cols.append("trap")
        else:
            cols.append("meaning")
    return cols


def lex_tables(lines):
    """[(table, header line index, first data line, end)] for each table under a `## ` heading."""
    out, heading, i = [], "", 0
    while i < len(lines):
        if lines[i].startswith("## "):
            heading = lines[i]
        if (lines[i].startswith("|") and i + 1 < len(lines) and SEPARATOR_ROW.match(trim(lines[i + 1]))
                and heading):
            j = i + 2
            while j < len(lines) and lines[j].startswith("|"):
                j += 1
            out.append((lex_table_of(heading), i, i + 2, j))
            i = j
            continue
        i += 1
    return out


class RenderError(HiveError):
    def __init__(self, msg):
        super().__init__(msg, 1)


# ---- shared

def ensure_stamp(lines, stamp):
    """Lines with `stamp` on its own line after the first `# ` title (added once)."""
    if stamp in lines:
        return lines
    h1 = next((i for i, l in enumerate(lines) if l.startswith("# ")), None)
    if h1 is None:
        return [stamp, ""] + lines
    return lines[:h1 + 1] + ["", stamp] + lines[h1 + 1:]


def wrap(text, width=WIDTH, indent="  "):
    """Greedy word wrap with a two-space continuation that never starts a line with a block marker."""
    words = text.split()
    lines, cur = [], ""
    for w in words:
        if not cur:
            cur = w
            continue
        glued = cur in ("-",) or cur.endswith("<a") or UNSAFE_START.search(w)
        if len(cur) + 1 + len(w) <= width or glued:
            cur += " " + w
        else:
            lines.append(cur)
            cur = indent + w
    if cur:
        lines.append(cur)
    return lines


def unified(a, b, name):
    return "".join(difflib.unified_diff(a.splitlines(True), b.splitlines(True), "rendered/" + name, "on-disk/" + name))


# ---- learnings

def render_learnings(current, records, workflow):
    names = WORKFLOW_SECTIONS if workflow else COMB_SECTIONS
    heading_of = {v: k for k, v in names.items()}
    order = list(heading_of)
    by_section = {s: [r for r in records if r["section"] == s] for s in order}
    stray = [r["section"] for r in records if r["section"] not in by_section]
    if stray:
        raise RenderError("section(s) %s are not valid here; valid: %s" % (sorted(set(stray)), order))
    fm, body = split_frontmatter(current)
    lines = body.split("\n")
    out, seen, i = [], set(), 0
    while i < len(lines):
        line = lines[i]
        sec = names.get(trim(line[3:])) if line.startswith("## ") else None
        if sec is None or sec in seen:
            out.append(line)
            i += 1
            continue
        seen.add(sec)
        j = i + 1
        while j < len(lines) and not lines[j].startswith(("## ", "# ")):
            j += 1
        out += section_lines(line, by_section[sec])
        if j < len(lines):
            out.append("")
        i = j
    missing = [s for s in order if s not in seen and by_section[s]]
    for s in missing:
        while out and out[-1] == "":
            out.pop()
        out.append("")
        out += section_lines("## " + heading_of[s], by_section[s])
    while out and out[-1] == "":
        out.pop()
    return fm + "\n".join(out) + "\n"


def section_lines(heading, records):
    if not records:
        return [heading, EMPTY_SECTION]
    out = [heading, ""]
    for r in records:
        out += wrap(entry_text(r))
    return out


# ---- lexicon

def lex_extra(rec, cols=None):
    """Fields `rec` carries that its table has no column for; prime would fail to render them."""
    if cols is None:
        cols = lex_columns(split_row(DEFAULT_LEX_HEADER[rec["table"]][1]), rec["table"])
    return [k for k in ("trap", "aka", "notes", "meaning") if rec.get(k) and k not in cols]


def lex_row(rec, cols):
    extra = lex_extra(rec, cols)
    if extra:
        raise RenderError("%s: the %s table has no column for %s" % (rec.get("id", rec["term"]), rec["table"],
                                                                     ", ".join(extra)))
    return "| " + " | ".join(rec.get(c, "").replace("|", "\\|") for c in cols) + " |"


def render_lexicon(current, records):
    fm, body = split_frontmatter(current)
    lines = body.split("\n")
    tables = lex_tables(lines)
    seen = set()
    out, last = [], 0
    for table, hdr, start, end in tables:
        if table in seen:
            continue
        seen.add(table)
        cols = lex_columns(split_row(lines[hdr]), table)
        out += lines[last:start]
        out += [lex_row(r, cols) for r in records if r["table"] == table]
        last = end
    out += lines[last:]
    for table in ("disambiguation", "terms"):
        recs = [r for r in records if r["table"] == table]
        if table in seen or not recs:
            continue
        heading, hdr, sep = DEFAULT_LEX_HEADER[table]
        while out and out[-1] == "":
            out.pop()
        cols = lex_columns(split_row(hdr), table)
        out += ["", heading, "", hdr, sep] + [lex_row(r, cols) for r in recs]
    while out and out[-1] == "":
        out.pop()
    return fm + "\n".join(out) + "\n"


# ---- decisions

def decision_header(rec):
    status = rec["status"] + (" by %s" % rec["superseded_by"] if rec.get("superseded_by") else "")
    out = ["> Date: %s" % rec["date"], "> Status: %s" % status]
    if rec.get("supersedes"):
        out.append("> Supersedes: %s" % rec["supersedes"])
    out += ["> Spec: %s" % (rec.get("spec") or "n/a"), "> PR(s): %s" % (", ".join(rec.get("crs") or []) or "n/a")]
    return out


def decision_template(hive_root):
    t = read_or_none(os.path.join(hive_root, "templates", "decision.md"))
    return t or "# D0000 — <decision>\n\n> Date:\n\n## Question\n\n## Options\n\n## Decision\n\n## Why\n\n## Consequences\n"


def render_decision(current, rec):
    lines = current.split("\n")
    title = "# %s — %s" % (rec["id"], rec["title"])
    h1 = next((i for i, l in enumerate(lines) if l.startswith("# ")), None)
    if h1 is None:
        lines = [title, ""] + lines
        h1 = 0
    else:
        lines[h1] = title
    i = h1 + 1
    while i < len(lines) and not trim(lines[i]):
        i += 1
    if i < len(lines) and lines[i].startswith(">"):
        j = i
        while j < len(lines) and lines[j].startswith(">"):
            j += 1
        lines[i:j] = decision_header(rec)
    else:
        lines[h1 + 1:h1 + 1] = [""] + decision_header(rec)
    return "\n".join(lines)
