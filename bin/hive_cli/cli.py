"""Entry point: `hive <noun> <verb> [args]`, one argparse tree. Each noun's module exposes register(sub)."""

import argparse
import shlex
import subprocess
import sys

from . import compact, garden, guide, index, init, links, output, prime, records, registry, setup, specs, worktree
from .common import HiveError, err, root

# Old command names, rewritten to their replacement in the `next:` line.
REMOVED = {("registry",): ["comb"], ("specs",): ["spec", "list"], ("progress",): ["spec", "progress"],
           ("next",): ["spec", "next"], ("spec", "get"): ["spec", "show"], ("learn", "edit"): ["learn", "set"],
           ("lex", "edit"): ["lex", "set"]}
# Earlier noun names that still run, rewritten before parsing so `hive --help` lists only the current name.
ALIASES = {"compact": "cap", "garden": "inspect"}


def build():
    p = output.Parser(prog="hive", formatter_class=argparse.RawDescriptionHelpFormatter, description=(
        "Examples:\n  hive prime\n  hive prime <comb>\n  hive guide\n  hive spec list --open\n  hive learn add --comb <comb> --section gotchas "
        "--rule '...' --source <comb>/<slug>\n"
        "Changes: see each noun's --help; every write takes --dry-run, every command --json.\n\n"
        "HiveMind's CLI: the one writer of its structured data."))
    sub = p.add_subparsers(dest="noun", metavar="<noun>", required=True)
    for m in (init, setup, prime, guide, registry, specs, links, worktree, records, index, garden, compact):
        m.register(sub)
    return p


def removed(argv):
    """Exit 2 naming the replacement when argv uses a removed command or `--service`."""
    fixed, what = list(argv), []
    for old, new in REMOVED.items():
        if tuple(fixed[:len(old)]) == old:
            fixed = new + fixed[len(old):]
            what.append("`hive %s`" % " ".join(old))
            break
    for i, a in enumerate(fixed):
        if a == "--service" or a.startswith("--service="):
            fixed[i] = "--comb" + a[len("--service"):]
            what.append("--service")
    if what:
        output.fail(output.USAGE, "%s was removed; use `hive %s`" % (" and ".join(what), shlex.join(fixed)),
                    "hive " + shlex.join(fixed))


def main(argv):
    try:
        return _run(argv)
    except HiveError as e:
        return _fail(argv, e)
    except BrokenPipeError:
        return 0
    except OSError as e:
        where = e.filename or ""
        return _fail(argv, HiveError("%s%s" % ("%s: " % where if where else "", e.strerror or e), 1,
                                     "ls -ld %s" % shlex.quote(str(where)) if where else None))
    except UnicodeDecodeError as e:
        return _fail(argv, HiveError("a file is not UTF-8 text (%s); re-save it as UTF-8" % e, 1, "hive inspect"))
    except subprocess.TimeoutExpired as e:
        return _fail(argv, HiveError("`%s` timed out after %gs" % (
            e.cmd if isinstance(e.cmd, str) else shlex.join(map(str, e.cmd)), e.timeout), 1,
            "hive %s  # rerun once it responds" % shlex.join(argv)))


def _fail(argv, e):
    err(str(e))
    noun = argv[0] + " " if argv and not argv[0].startswith("-") else ""
    print("next: %s" % (e.next or "hive %s--help" % noun), file=sys.stderr)
    return e.code


def _run(argv):
    if argv and argv[0] in ALIASES:
        argv = [ALIASES[argv[0]]] + list(argv[1:])
    removed(argv)
    p = build()
    a, extra = p.parse_known_args(argv)
    # A positional list after an option (`spec next S --tick 3`) arrives as extras.
    if extra and getattr(a, "extras", None) and not any(x.startswith("-") for x in extra):
        getattr(a, a.extras).extend(extra)
    elif extra:
        p.error("unrecognized arguments: %s" % " ".join(extra))
    output.JSON, output.DRY_RUN = getattr(a, "json", False), getattr(a, "dry_run", False)
    return a.func(a, root()) or 0
