"""`hive setup <host>`: put the HiveMind snippet in an agent's instructions file, between markers.

The snippet is `agents/snippet.md`. For `claude` it also adds a SessionStart hook that runs `hive prime --hook`.
Text outside the markers and every other settings key are left as they are.
"""

import hashlib
import json
import os
import re

from . import output
from .common import HiveError, read_or_none

SNIPPET = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                       "agents", "snippet.md")
VERSION = 1
BEGIN = re.compile(r"^<!-- hivemind:begin v=(\d+) sha=([0-9a-f]+) -->$", re.M)
END = "<!-- hivemind:end -->"
HOOK = "hive prime --hook"
TARGETS = {  # host: (default file, --global file)
    "claude": ("CLAUDE.md", "~/.claude/CLAUDE.md"),
    "codex": ("AGENTS.md", "~/.codex/AGENTS.md"),
    "agents-md": ("AGENTS.md", None),
}


def register(sub):
    p = output.noun(sub, "setup", "Point an agent at HiveMind: write the snippet into its instructions file.", [
        "hive setup claude --global",
        "hive setup codex --check",
        "hive setup agents-md --file docs/AGENTS.md --dry-run",
    ], "the instructions file, between `<!-- hivemind:begin -->` and `<!-- hivemind:end -->` (claude: ./CLAUDE.md, "
       "--global ~/.claude/CLAUDE.md; codex: ./AGENTS.md, --global ~/.codex/AGENTS.md; agents-md: ./AGENTS.md); "
       "claude also adds a SessionStart hook to .claude/settings.json (--global: ~/.claude/settings.json)")
    p.set_defaults(func=main)
    p.add_argument("host", choices=sorted(TARGETS))
    g = p.add_mutually_exclusive_group()
    g.add_argument("--global", dest="global_", action="store_true", help="the host's per-user file")
    g.add_argument("--file", help="this instructions file instead")
    p.add_argument("--check", action="store_true", help="report missing, stale or current; write nothing; "
                   "exit 0 only when current")
    output.flags(p, write=True)


def block():
    text = read_or_none(SNIPPET)
    if text is None:
        raise HiveError("snippet missing: %s" % SNIPPET, 1, "ls %s" % os.path.dirname(SNIPPET))
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    return "<!-- hivemind:begin v=%d sha=%s -->\n%s%s\n" % (VERSION, sha, text if text.endswith("\n") else text + "\n",
                                                            END)


def with_block(path, current, new_block):
    """`current` with its marked block replaced by `new_block` (appended when it has none).

    A begin marker with no end marker before the next begin is refused: pairing it with a later end would
    replace the user's text in between.
    """
    if current is None:
        return new_block
    m = BEGIN.search(current)
    end = current.find(END, m.end()) if m else -1
    if m and (end < 0 or BEGIN.search(current, m.end(), end)):
        raise HiveError("%s: the hivemind:begin marker on line %d has no %s after it; nothing written" % (
            path, current.count("\n", 0, m.start()) + 1, END), 5,
            "hive setup --help  # put %s back after that block, or delete the block, then rerun" % END)
    if m:
        stop = end + len(END) + (1 if current[end + len(END):end + len(END) + 1] == "\n" else 0)
        return current[:m.start()] + new_block + current[stop:]
    return current + ("" if current.endswith("\n") or not current else "\n") + ("\n" if current.strip() else "") + new_block


def with_hook(settings):
    """`settings` (parsed JSON) with the SessionStart hook added unless an identical one is there."""
    entries = settings.setdefault("hooks", {}).setdefault("SessionStart", [])
    if any(h.get("command") == HOOK for e in entries for h in e.get("hooks", [])):
        return settings
    entries.append({"hooks": [{"type": "command", "command": HOOK}]})
    return settings


def _targets(a):
    default, glob = TARGETS[a.host]
    if a.global_ and not glob:
        raise HiveError("%s has no --global file; pass --file PATH" % a.host, 2, "hive setup %s --file AGENTS.md" % a.host)
    md = os.path.expanduser(a.file or (glob if a.global_ else default))
    settings = None
    if a.host == "claude":
        settings = os.path.expanduser("~/.claude/settings.json") if a.global_ else os.path.join(".claude",
                                                                                              "settings.json")
    return os.path.abspath(md), settings and os.path.abspath(settings)


def _settings_text(path):
    cur = read_or_none(path)
    try:
        data = json.loads(cur) if cur and cur.strip() else {}
    except ValueError as e:
        raise HiveError("%s: not JSON: %s" % (path, e), 4, "python3 -m json.tool %s" % path)
    if not isinstance(data, dict):
        raise HiveError("%s: not a JSON object" % path, 4, "python3 -m json.tool %s" % path)
    return cur, json.dumps(with_hook(data), indent=2, ensure_ascii=False) + "\n"


def main(a, hive_root):
    md, settings = _targets(a)
    new_block = block()
    cur = read_or_none(md)
    want = with_block(md, cur, new_block)
    files = [(md, cur, want)]
    if settings:
        s_cur, s_want = _settings_text(settings)
        hook_ok = bool(s_cur and s_cur.strip()) and json.loads(s_cur) == json.loads(s_want)
        files.append((settings, s_cur, s_cur if hook_ok else s_want))
    if a.check:
        has_block = cur is not None and BEGIN.search(cur) and END in cur
        status = "current" if all(c == w for _, c, w in files) else "stale" if has_block else "missing"
        output.emit({"host": a.host, "file": md, "settings": settings, "status": status},
                    lambda: print("%s: %s" % (md, status)))
        if status != "current":
            fix = "hive setup %s%s" % (a.host, " --global" if a.global_ else " --file %s" % a.file if a.file else "")
            output.fail(output.CONFLICT if status == "stale" else output.NOT_FOUND, "%s is %s" % (md, status), fix)
        return 0
    written = []
    for path, old, new in files:
        if old != new:
            output.write(path, path, old, new)
            written.append(path)
    return output.report(written)
