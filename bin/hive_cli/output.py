"""The CLI contract: the `--json` envelope, the exit-code table, `--dry-run` writes and the parser shape.

Every failure exits with its class's code and prints a `next:` line naming a command that fixes it.
"""

import argparse
import difflib
import json
import os
import sys

from .common import HiveError, read, write_atomic

SCHEMA_VERSION = 1
OTHER, USAGE, NOT_FOUND, INVALID, CONFLICT = 1, 2, 3, 4, 5

# Set once per run from the parsed flags.
JSON = False
DRY_RUN = False
_diffs = []


def emit(data, human):
    """`{"schema_version", "data"}` on stdout under --json, else `human` (a string, or a callable that prints)."""
    if JSON:
        print(json.dumps({"schema_version": SCHEMA_VERSION, "data": data}, ensure_ascii=False))
    elif callable(human):
        human()
    else:
        sys.stdout.write(human)
    return 0


def fail(code, msg, next_cmd=None):
    raise HiveError(msg, code, next_cmd)


def info():
    """Where progress lines go: stderr under --json, so stdout holds only the envelope."""
    return sys.stderr if JSON else sys.stdout


def write(path, rel, old, new):
    """Replace `path` with `new`; under --dry-run keep the diff for `report` instead."""
    if DRY_RUN:
        _diffs.append("".join(difflib.unified_diff((old or "").splitlines(True), new.splitlines(True),
                                                   "a/" + rel, "b/" + rel)))
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_atomic(path, new)


def write_if_changed(hive_root, rel, new):
    """`write` when `new` differs from the file; True when it did (or would under --dry-run)."""
    path = os.path.join(hive_root, rel)
    old = read(path) if os.path.isfile(path) else None
    if old == new:
        return False
    write(path, rel, old, new)
    return True


def report(written, lead=None, **data):
    """The result of a write: the files written (or under --dry-run the diff), or `unchanged`."""
    data.update(written=written, unchanged=not written, dry_run=DRY_RUN)
    if DRY_RUN:
        data["diff"] = "".join(_diffs)

    def human():
        if lead:
            print(lead)
        sys.stdout.write(data.get("diff", ""))
        for rel in written:
            print(("would write %s" if DRY_RUN else "wrote %s") % rel)
        if not written:
            print("unchanged")
    return emit(data, human)


def body(a, flag):
    """The value of `--<flag>`, or the text of `--body-file PATH` (`-` reads stdin)."""
    path = getattr(a, "body_file", None)
    if path is None:
        return getattr(a, flag)
    if getattr(a, flag) is not None:
        fail(USAGE, "give --%s or --body-file, not both" % flag)
    if path == "-":
        return sys.stdin.read().strip()
    try:
        return read(path).strip()
    except OSError as e:
        fail(NOT_FOUND, "%s: %s" % (path, e.strerror), "ls %s" % os.path.dirname(os.path.abspath(path)))


# ---- the parser tree

class Parser(argparse.ArgumentParser):
    """argparse that fails with the contract's codes: a bad enum or missing field is 4, the rest usage (2)."""

    def error(self, message):
        field = ("invalid choice" in message or "required" in message) and "<noun>" not in message \
            and "<verb>" not in message
        fail(INVALID if field else USAGE, message, "%s --help" % self.prog)


def noun(sub, name, summary, examples, changes, detail=""):
    """A `hive <name>` parser whose help leads with its examples and what it changes."""
    desc = "Examples:\n%sChanges: %s\n\n%s%s" % ("".join("  %s\n" % e for e in examples), changes, summary, detail)
    return sub.add_parser(name, help=summary, description=desc, formatter_class=argparse.RawDescriptionHelpFormatter)


def verbs(p):
    return p.add_subparsers(dest="verb", metavar="<verb>", required=True)


def flags(p, write=False):
    p.add_argument("--json", action="store_true", help="print one JSON object {schema_version, data} on stdout")
    if write:
        p.add_argument("--dry-run", action="store_true", help="validate and print the change; write nothing")


def verb(vs, name, func, summary, write=False, description=None, examples=None, changes=None):
    """A `<noun> <name>` parser; with `examples` its help leads with them and a `Changes:` line."""
    if examples:
        description = "Examples:\n%sChanges: %s\n\n%s" % ("".join("  %s\n" % e for e in examples), changes,
                                                          description or summary)
    p = vs.add_parser(name, help=summary, description=description or summary,
                      formatter_class=argparse.RawDescriptionHelpFormatter if examples else argparse.HelpFormatter)
    p.set_defaults(func=func)
    flags(p, write)
    return p
