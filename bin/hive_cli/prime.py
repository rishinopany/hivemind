"""`hive prime [<comb>]`: the priming read in one call.

Bare, it prints the workflow rules, the session-close checklist and the ready list; with a comb, that comb's
brief and rules, detail named for reading on demand; `--spec` adds a task's resume verdict.
"""

import collections
import json
import os
import re
import sys

from . import caps, guide, output, records, render, specs
from .common import HiveError, comb_path, combs, read_or_none, short, unknown_comb


INDEX_WIDTH = 100
READ_RULE = ("Read a detail file only when the brief does not answer the question or you are unsure; "
             "do not read ahead.")


def _bytes(text):
    return len(text.encode("utf-8"))


def overview_over_cap(text):
    """The overview's (bytes, lines) when either is over its cap, else None."""
    size, n = _bytes(text), text.count("\n")
    return (size, n) if size > caps.OVERVIEW_MAX_BYTES or n > caps.OVERVIEW_MAX_LINES else None


def _brief_block(hive_root, svc):
    """The overview inlined when it is within its caps; an untrimmed one is a pointer, so it never fills prime."""
    ov = comb_path(hive_root, svc, "overview.md")
    text = read_or_none(ov) or ""
    if overview_over_cap(text):
        return ["# %s brief" % svc, "", "Brief not trimmed yet: read %s sections as needed (start with Purpose, "
                "Architecture, Security)" % ov, ""]
    # Naming the file saves an agent a search when it wants to cite the brief.
    return [render.split_frontmatter(text)[1].strip("\n"), "", "Source: %s" % ov, ""]


def _workflow_block(hive_root, form):
    recs = records.Scope(hive_root, "learning", "workflow").load()
    if not recs:
        return []
    cmd = "`hive learn list --workflow --full` (narrow with `--section` or `--grep`)"
    if form == "index":
        return (["# Workflow learnings (index)", "", "Rules cut to one line; whole: %s." % cmd, ""] +
                ["- " + short("%s %s" % (r["id"], r["rule"]), INDEX_WIDTH) for r in recs] + [""])
    counts = collections.Counter(r["section"] for r in recs)
    return ["# Workflow learnings (not shown)", "",
            "%d rules (%s): %s." % (len(recs), ", ".join("%s %d" % kv for kv in counts.items()), cmd), ""]


def _rules_block(hive_root, svc, form):
    """The comb's learnings as bare rules with ids (the why is one command away), or cut to an index."""
    recs = records.Scope(hive_root, "learning", svc).load()
    if not recs:
        return []
    cmd = "`hive learn list --comb %s --grep '<id>' --full`" % svc
    if form == "index":
        return (["# %s learnings (index)" % svc, "", "Rules cut to one line; the whole rule and its why: %s."
                 % cmd, ""] + ["- " + short("%s %s" % (r["id"], r["rule"]), INDEX_WIDTH) for r in recs] + [""])
    out = ["# %s learnings (rules)" % svc, "", "The why behind a rule: %s." % cmd]
    for section in dict.fromkeys(r["section"] for r in recs):
        out += ["", "## %s" % section, ""]
        out += ["- %s %s" % (r["id"], r["rule"]) for r in recs if r["section"] == section]
    return out + [""]


def disambiguation_block(hive_root, svc):
    recs = [r for r in records.Scope(hive_root, "lexicon", svc).load() if r["table"] == "disambiguation"]
    if not recs:
        return []
    _, hdr, sep = render.DEFAULT_LEX_HEADER["disambiguation"]
    cols = render.lex_columns(render.split_row(hdr), "disambiguation")
    return ["# %s disambiguations" % svc, "", hdr, sep] + [render.lex_row(r, cols) for r in recs] + [""]


def _read_when(path):
    first = (read_or_none(path) or "").split("\n", 1)[0]
    m = re.match(r"^> Read when:\s*(.*)$", first)
    return m.group(1).strip() if m else "(no `> Read when:` line)"


def _disclosure_block(hive_root, svc):
    """One line per on-demand source, each with when to read it."""
    d = comb_path(hive_root, svc)
    out = ["# Read more (on demand)", ""]
    detail = os.path.join(d, "overview")
    if os.path.isdir(detail):
        for name in sorted(n for n in os.listdir(detail) if n.endswith(".md")):
            path = os.path.join(detail, name)
            out.append("- %s: read when %s" % (path, _read_when(path)))
    links = os.path.join(d, "links.md")
    if os.path.isfile(links):
        out.append("- %s: read when you need an onboarding ticket, SDLC page, design doc, launch or readiness-review page, "
                   "Slack channel or team contact" % links)
    dec = os.path.join(d, "decisions", "README.md")
    if os.path.isfile(dec):
        out.append("- %s: read when a past design choice bears on the task (the table, then one decision)" % dec)
    out += ["- `hive learn list --comb %s --full`: read when you need the why behind a rule" % svc,
            "- `hive lex list --comb %s --table terms --full`: read when a domain term is unclear" % svc,
            "", READ_RULE]
    return out


def prime_text(hive_root, svc):
    if svc not in combs(hive_root):
        raise unknown_comb(svc)
    specs_block = ["# %s open specs" % svc, ""]
    open_specs = [s for s in specs.load_specs(hive_root, svc) if not s.done]
    for s in open_specs:
        r = s.row()
        specs_block.append("- `%s` (%s)%s" % (s.slug, s.status, "; next: %s" % r["next"] if r["next"] else ""))
    if not open_specs:
        specs_block.append("_Nothing open._")
    brief, lex = _brief_block(hive_root, svc), disambiguation_block(hive_root, svc)
    tail = specs_block + [""] + _disclosure_block(hive_root, svc)
    # The workflow index shrinks first because most of it does not bear on a given task; the comb's
    # own rules shrink last.
    for wf, own, shrunk in (("index", "rules", []),
                            ("pointer", "rules", ["workflow learnings to a pointer"]),
                            ("pointer", "index", ["workflow learnings to a pointer", "comb learnings to an index"])):
        head = ["shrunk: %s (to fit %d bytes)" % (", ".join(shrunk), caps.PRIME_BUDGET), ""] if shrunk else []
        out = head + brief + _rules_block(hive_root, svc, own) + lex + _workflow_block(hive_root, wf) + tail
        text = "\n".join(out) + "\n"
        if _bytes(text) <= caps.PRIME_BUDGET:
            break
    else:
        # Best effort: the brief, disambiguations, open specs and read-more index are never cut.
        print("hive: prime %s is %d bytes, over the %d-byte budget even shrunk; `hive inspect --status --comb %s` "
              "shows what to trim" % (svc, _bytes(text), caps.PRIME_BUDGET, svc), file=sys.stderr)
    return text


def ready_lines(hive_root):
    """`hive ready`: open specs whose dependencies are closed, with their `← NEXT` step, at most READY_MAX."""
    ready, blocked = specs.readiness(hive_root)
    out = ["# Ready (open specs, dependencies closed)", ""]
    for s in ready[:caps.READY_MAX]:
        nxt = s.row()["next"]
        out.append("- `%s` (%s)%s" % (s.id, s.status, "; next: %s" % short(nxt, INDEX_WIDTH) if nxt else ""))
    if len(ready) > caps.READY_MAX:
        out.append("- %d more: `hive ready`" % (len(ready) - caps.READY_MAX))
    if blocked:
        out.append("- %d blocked by open specs: `hive ready --explain`" % len(blocked))
    if not ready:
        out.append("_Nothing ready._")
    return out + [""]


def root_text(hive_root):
    rules = guide.read_topic("rules")
    return rules.rstrip("\n") + "\n\n" + "\n".join(ready_lines(hive_root)) + \
        "\nPrime one comb with `hive prime <comb>`; resume a task with `hive prime <comb> --spec <slug>`.\n"


def resume_verdict(s):
    if s.done:
        return ("closed%s%s: historical reference only; unchecked boxes are not remaining work."
                % ("; Closed %s" % s.fields["Closed"] if s.fields.get("Closed") else "",
                   "; PR(s) %s" % s.fields["PR(s)"] if s.fields.get("PR(s)") else ""))
    items = s.items()
    nxt = [i for i in items if i["next"]]
    if not nxt:
        return "no ← NEXT step: place it with `hive spec next %s <step>`." % s.id
    verb = "resume at" if any(i["ticked"] for i in items) else "not started; begin at"
    return ("%s ← NEXT: %s. Trust the Progress block over re-deriving from the code, and say so if it "
            "contradicts the working tree." % (verb, specs._bare(nxt[0])))


def spec_block(hive_root, comb, ref):
    if "/" not in ref:
        if not comb:
            raise HiveError("--spec needs <comb>/<slug> without a comb", output.USAGE, "hive spec list --open")
        ref = "%s/%s" % (comb, ref)
    s = specs.get_spec(hive_root, ref)
    progress = specs.progress_text(s.tasks_text, (s.tasks_path or "").endswith("tasks.md")) if s.tasks_path else None
    verdict = resume_verdict(s)
    out = ["# Spec %s" % s.id, "", "Status: %s" % (s.status or "(none)"), "Verdict: %s" % verdict, ""]
    return "\n".join(out) + "\n" + (progress or "_No Progress block._\n"), verdict


def hook_json(text):
    """A SessionStart hook's output in Claude Code's shape; another host gets its own function."""
    return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}},
                      ensure_ascii=False)


def register(sub):
    p = output.noun(sub, "prime", "Print the priming context: the workflow rules, or one comb's.", [
        "hive prime", "hive prime demo", "hive prime demo --spec 2026-01-01-thing", "hive prime --hook"],
        "nothing", detail=(
            " Bare: the workflow rules, the session-close checklist and the open specs with their next step. "
            "With a comb: its brief, its learnings as rules, its disambiguations, the workflow learnings as an "
            "index, its open specs, and an index of what to read on demand; to stay under %d bytes the workflow "
            "index shrinks to a pointer, then the comb rules to an index, and a `shrunk:` line says so (still over: a "
            "stderr warning with the byte count). --spec "
            "adds that spec's status, a resume verdict and its Progress block (outside the budget). --hook "
            "prints the text as a host SessionStart hook's JSON, and cannot be combined with --json." % caps.PRIME_BUDGET))
    p.set_defaults(func=main)
    p.add_argument("comb", nargs="?")
    p.add_argument("--spec", metavar="<slug>", help="a slug of this comb, or <comb>/<slug>")
    p.add_argument("--hook", action="store_true", help="print SessionStart hook JSON instead of text")
    output.flags(p)


def main(a, hive_root):
    if a.hook and output.JSON:
        output.fail(output.USAGE, "--hook and --json are two output contracts; pass one", "hive prime --hook")
    text = prime_text(hive_root, a.comb) if a.comb else root_text(hive_root)
    verdict = None
    if a.spec:
        block, verdict = spec_block(hive_root, a.comb, a.spec)
        text += "\n" + block
    if a.hook:
        print(hook_json(text))
        return 0
    return output.emit({"comb": a.comb, "spec": a.spec, "verdict": verdict, "text": text}, text)
