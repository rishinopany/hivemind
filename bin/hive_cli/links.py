"""`hive links add`: one `- [title](url) — read when ...` line under a section of a comb's links.md."""

import os
import re

from . import output
from .comb import TEMPLATES
from .common import HiveError, comb_path, comb_rel, combs, read, read_or_none, unknown_comb
from .lock import hive_lock

PLACEHOLDER = re.compile(r"^- \[[^\]]*<[^>]*>[^\]]*\]\(<")


def sections():
    return [l[3:].strip() for l in read(os.path.join(TEMPLATES, "links.md")).split("\n") if l.startswith("## ")]


def add_link(text, section, line):
    """text with `line` as the last entry of `## section`, its template placeholder dropped."""
    lines = text.split("\n")
    start = next((i for i, l in enumerate(lines) if l.startswith("## ") and l[3:].strip() == section), None)
    if start is None:
        lines = lines + ([""] if lines and lines[-1].strip() else []) + ["## " + section, ""]
        start = len(lines) - 2
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    body = [l for l in lines[start + 1:end] if not PLACEHOLDER.match(l)]
    while body and not body[-1].strip():
        body.pop()
    tail = [""] if end < len(lines) else []
    out = lines[:start + 1] + body + [line] + tail + lines[end:]
    return "\n".join(out).rstrip("\n") + "\n"


def cmd_add(a, hive_root):
    if a.comb not in combs(hive_root):
        raise unknown_comb(a.comb)
    valid = sections()
    section = next((s for s in valid if s.lower() == a.section.lower()), None)
    if section is None:
        output.fail(output.INVALID, "unknown section %r; valid: %s" % (a.section, ", ".join(valid)),
                    "hive links add --help")
    if any("\n" in v for v in (a.title, a.url, a.when)):
        output.fail(output.INVALID, "title, url and when are one line each", "hive links add --help")
    when = re.sub(r"^read when\s+", "", a.when.strip())
    line = "- [%s](%s) — read when %s" % (a.title.strip(), a.url.strip(), when)
    rel = comb_rel(hive_root, a.comb, "links.md")
    with hive_lock(hive_root):
        text = read_or_none(comb_path(hive_root, a.comb, "links.md"))
        if text is None:
            text = read(os.path.join(TEMPLATES, "links.md")).replace("<comb>", a.comb)
        mine = [l for l in text.split("\n") if "](%s)" % a.url.strip() in l]
        if mine and line not in mine:
            raise HiveError("%s already lists %s: %s" % (rel, a.url, mine[0]), output.CONFLICT,
                            "grep -n '%s' %s" % (a.url, comb_path(hive_root, a.comb, "links.md")))
        written = [rel] if not mine and output.write_if_changed(hive_root, rel, add_link(text, section, line)) else []
    return output.report(written, line, comb=a.comb, section=section, line=line)


def register(sub):
    n = output.noun(sub, "links", "Add reference links to a comb's links.md.", [
        "hive links add demo --section 'Design docs' --title 'Design' --url https://example.com/d --when "
        "'the data flow is unclear'",
        "hive links add demo --section 'Slack channels' --title '#demo' --url https://example.com/c --when "
        "'you need the owning team' --dry-run",
    ], "add: the comb's links.md (created from the template when absent)")
    vs = output.verbs(n)
    p = output.verb(vs, "add", cmd_add, "append one link under a section; a repeat is unchanged", write=True)
    p.add_argument("comb")
    p.add_argument("--section", required=True, help="; ".join(sections()))
    p.add_argument("--title", required=True)
    p.add_argument("--url", required=True)
    p.add_argument("--when", required=True, help="the question it answers: '- ... — read when <WHEN>'")
