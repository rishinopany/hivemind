"""The CLI contract per command: --json envelope, exit codes with `next:`, --dry-run, `unchanged`, removed names."""

import datetime
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests.test_smoke import HIVE, OVERVIEW, REPO, REQUIREMENTS, SPEC, TASKS, write

sys.path.insert(0, os.path.join(REPO, "bin"))
from hive_cli import lock  # noqa: E402
from hive_cli.common import HiveError  # noqa: E402

L1, T1 = "demo-L0001", "demo-T0001"

READS = [
    ["comb", "list"], ["comb", "show", "demo"], ["spec", "list"], ["spec", "show", SPEC], ["spec", "show", SPEC, "Status"],
    ["spec", "progress", SPEC], ["learn", "list"], ["lex", "list", "--comb", "demo"], ["decision", "list"],
    ["index", "--check"], ["inspect", "--no-refs"], ["prime", "demo"], ["prime"], ["prime", "demo", "--spec", SPEC],
    ["guide"], ["guide", "spec"], ["spec", "brief", SPEC], ["inspect", "--status", "--comb", "demo"],
]

# Each write changes the fixture; REPEATABLE ones report `unchanged` when run a second time.
WRITES = {
    "comb add": ["comb", "add", "--comb", "other", "--workspace", "/src/other", "--package", "`o`", "--purpose", "p"],
    "comb set": ["comb", "set", "demo", "purpose", "new purpose"],
    "spec set": ["spec", "set", SPEC, "Issue", "#2"],
    "spec next": ["spec", "next", SPEC, "--tick", "2"],
    "spec next --done": ["spec", "next", SPEC, "--done", "1"],
    "spec close": ["spec", "close", SPEC, "--note", "finished"],
    "learn add": ["learn", "add", "--comb", "demo", "--section", "gotchas", "--rule", "Rule two", "--source", SPEC],
    "learn set": ["learn", "set", L1, "--why", "a new why"],
    "learn confirm": ["learn", "confirm", L1],
    "learn rm": ["learn", "rm", L1],
    "learn mv": ["learn", "mv", L1, "--to", "workflow", "--section", "agent-workflow"],
    "lex add": ["lex", "add", "--comb", "demo", "--table", "terms", "--term", "Gadget", "--meaning", "a tool"],
    "lex set": ["lex", "set", T1, "--meaning", "a bigger part"],
    "lex rm": ["lex", "rm", T1],
    "decision add": ["decision", "add", "--comb", "demo", "--title", "Pick two"],
    "decision set": ["decision", "set", "D0001", "--comb", "demo", "status", "revisited"],
    "index": ["index"],
    "spec new": ["spec", "new", "demo", "2026-01-02-extra", "--archetype", "chore"],
    "spec progress": ["spec", "progress", SPEC, "--state", "in progress", "--note", "step 1 done"],
    "spec set --append": ["spec", "set", SPEC, "PR(s)", "--append", "#7"],
    "spec lesson": ["spec", "lesson", SPEC, "--correction", "it broke", "--takeaway", "check first"],
    "links add": ["links", "add", "demo", "--section", "Design docs", "--title", "D", "--url", "https://x/d",
                  "--when", "the flow is unclear"],
}
NOT_REPEATABLE = {"learn rm", "learn mv", "lex rm"}  # the second run finds no record: exit 3


class Fixture(unittest.TestCase):
    """A root with one comb holding a spec, a learning, a term and a decision."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        svc = os.path.join(self.root, "combs", "demo")
        write(os.path.join(svc, "overview.md"), OVERVIEW)
        write(os.path.join(svc, "specs", "2026-01-01-smoke", "requirements.md"), REQUIREMENTS)
        write(os.path.join(svc, "specs", "2026-01-01-smoke", "tasks.md"), TASKS)
        os.makedirs(os.path.join(self.root, "combs", "other"))
        write(os.path.join(self.root, "index.md"), "# HiveMind\n")
        self.env = dict(os.environ, HIVEMIND_ROOT=self.root)
        self.env.pop("HIVEMIND_WORKSPACES", None)
        self.hive("comb", "add", "--comb", "demo", "--workspace", "/src/demo", "--package", "`demo`", "--purpose", "d")
        # Sequential ids, as an existing root holds them: every verb must keep resolving them.
        today = datetime.date.today().isoformat()
        write(os.path.join(svc, "learnings.jsonl"), json.dumps(
            {"id": L1, "section": "gotchas", "rule": "Rule one", "source": SPEC, "added": today, "confirmed": today}) + "\n")
        write(os.path.join(svc, "lexicon.jsonl"), json.dumps(
            {"id": T1, "table": "terms", "term": "Widget", "meaning": "a part"}) + "\n")
        write(os.path.join(svc, "decisions", "decisions.jsonl"), json.dumps(
            {"id": "D0001", "file": "D0001-pick-one.md", "title": "Pick one", "date": today, "status": "accepted",
             "crs": []}) + "\n")
        write(os.path.join(self.root, "ids.json"), '{\n "demo-D": 1,\n "demo-L": 1,\n "demo-T": 1\n}\n')
        self.hive("index")

    def tearDown(self):
        self.tmp.cleanup()

    def fresh(self):
        self.tearDown()
        self.setUp()

    def run_hive(self, *args, stdin=None):
        return subprocess.run([HIVE, *args], env=self.env, capture_output=True, text=True,
                              input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL)

    def hive(self, *args, code=0, stdin=None):
        r = self.run_hive(*args, stdin=stdin)
        self.assertEqual(r.returncode, code, "hive %s\nstdout:\n%s\nstderr:\n%s" % (" ".join(args), r.stdout, r.stderr))
        if code:
            self.assertIn("next: hive ", r.stderr)
        return r

    def snapshot(self):
        out = {}
        for d, _, files in os.walk(self.root):
            for f in files:
                if f != lock.LOCK_NAME:
                    p = os.path.join(d, f)
                    with open(p, "rb") as fh:
                        out[os.path.relpath(p, self.root)] = fh.read()
        return out

    def envelope(self, r):
        obj = json.loads(r.stdout)  # one JSON value and nothing else
        self.assertEqual(sorted(obj), ["data", "schema_version"])
        self.assertEqual(obj["schema_version"], 1)
        return obj["data"]


class Contract(Fixture):
    def test_json_envelope_reads(self):
        for argv in READS:
            with self.subTest(argv=argv):
                self.envelope(self.hive(*argv, "--json"))

    def test_json_envelope_writes(self):
        for name, argv in WRITES.items():
            with self.subTest(name):
                self.fresh()
                data = self.envelope(self.hive(*argv, "--json"))
                self.assertIn("written", data)
                self.assertIn("unchanged", data)

    def test_dry_run_writes_nothing(self):
        req = os.path.join(self.root, "combs", "demo", "specs", "2026-01-01-smoke", "requirements.md")
        write(req, REQUIREMENTS.replace("in-progress", "blocked"))  # leaves the indexes stale for `index --dry-run`
        for name, argv in WRITES.items():
            with self.subTest(name):
                before = self.snapshot()
                r = self.hive(*argv, "--dry-run")
                self.assertEqual(self.snapshot(), before)
                if name != "learn confirm":  # setUp already confirmed it today
                    self.assertIn("would write", r.stdout)
                    if name != "index":
                        self.assertIn("+++ b/", r.stdout)

    def test_repeat_reports_unchanged(self):
        for name, argv in WRITES.items():
            if name in NOT_REPEATABLE:
                continue
            with self.subTest(name):
                self.fresh()
                self.hive(*argv)
                before = self.snapshot()
                self.assertIn("unchanged", self.hive(*argv).stdout)
                self.assertEqual(self.snapshot(), before)
                self.assertTrue(self.envelope(self.hive(*argv, "--json"))["unchanged"])

    def test_not_repeatable_writes_exit_3(self):
        for name in NOT_REPEATABLE:
            with self.subTest(name):
                self.fresh()
                self.hive(*WRITES[name])
                self.hive(*WRITES[name], code=3)

    def test_exit_codes(self):
        cases = [
            (["bogus"], 2, "hive --help"),
            ([], 2, "hive --help"),
            (["spec"], 2, "hive spec --help"),
            (["spec", "list", "--bogus"], 2, "hive --help"),
            (["spec", "show", "demo/2026-09-09-nope"], 3, "hive spec list --comb demo"),
            (["learn", "list", "--comb", "nope"], 3, "hive comb list"),
            (["prime", "nope"], 3, "hive comb list"),
            (["comb", "show", "nope"], 3, "hive comb list"),
            (["learn", "rm", "demo-L0099"], 3, "hive learn list"),
            (["spec", "next", SPEC, "Step 9"], 3, "hive spec progress " + SPEC),
            (["decision", "add", "--comb", "demo", "--title", "t", "--spec", "2026-09-09-nope"], 3, "hive spec list"),
            (["spec", "set", SPEC, "Blocked by", "demo/2026-09-09-nope"], 3, "hive spec list --comb demo"),
            (["decision", "add", "--comb", "demo", "--title", "t", "--status", "bogus"], 4, "accepted"),
            (["learn", "add", "--comb", "demo", "--section", "bogus", "--rule", "r", "--source", "s"], 4, "gotchas"),
            (["learn", "add", "--comb", "demo", "--section", "gotchas", "--source", "s"], 4, "hive learn add --help"),
            (["spec", "set", SPEC, "Bogus", "x"], 4, "Status"),
            (["comb", "set", "demo", "lands", "sideways"], 4, "main"),
            (["comb", "add", "--comb", "other", "--workspace", "bare", "--package", "p", "--purpose", "p"], 4,
             "HIVEMIND_WORKSPACES"),
            (["comb", "add", "--comb", "demo", "--workspace", "/elsewhere", "--package", "p", "--purpose", "p"], 5,
             "hive comb set demo"),
            (["spec", "next", SPEC, "1"], 5, "hive spec progress " + SPEC),
        ]
        self.hive("spec", "next", SPEC, "--tick", "2")
        for argv, code, needle in cases:
            with self.subTest(argv=argv):
                r = self.run_hive(*argv)
                self.assertEqual(r.returncode, code, r.stderr)
                self.assertEqual(r.stdout, "")
                self.assertIn("\nnext: ", "\n" + r.stderr)
                self.assertIn(needle, r.stderr)

    def test_hand_edited_view_exits_5(self):
        path = os.path.join(self.root, "combs", "demo", "decisions", "D0001-pick-one.md")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        write(path, text.replace("accepted", "proposed"))
        os.utime(path, (2 ** 31, 2 ** 31))
        before = self.snapshot()
        r = self.run_hive("decision", "set", "D0001", "--comb", "demo", "title", "Pick one again")
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("next: hive decision set D0001 --comb demo", r.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_lock_held_exits_5_naming_pid(self):
        fd = os.open(os.path.join(self.root, lock.LOCK_NAME), os.O_RDWR | os.O_CREAT)
        os.write(fd, b"4242\n")
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            with self.assertRaises(HiveError) as cm, lock.hive_lock(self.root, timeout=0.1):
                pass
        finally:
            os.close(fd)
        self.assertEqual(cm.exception.code, 5)
        self.assertIn("PID 4242", str(cm.exception))
        self.assertIn("ps -p 4242", cm.exception.next)

    def test_removed_names_exit_2_with_replacement(self):
        cases = [
            (["registry", "list"], "hive comb list"),
            (["specs", "--open"], "hive spec list --open"),
            (["progress", SPEC], "hive spec progress " + SPEC),
            (["next", "--tick", SPEC, "2"], "hive spec next --tick %s 2" % SPEC),
            (["learn", "list", "--service", "demo"], "hive learn list --comb demo"),
            (["garden", "--service=demo"], "hive inspect --comb=demo"),
            (["spec", "get", SPEC, "Status"], "hive spec show %s Status" % SPEC),
            (["learn", "edit", L1, "--why", "x"], "hive learn set %s --why x" % L1),
        ]
        for argv, fix in cases:
            with self.subTest(argv=argv):
                r = self.run_hive(*argv)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn("next: " + fix, r.stderr)

    def test_help_leads_with_examples(self):
        for noun in ("prime", "guide", "comb", "spec", "links", "worktree", "learn", "lex", "decision", "index",
                     "inspect", "cap"):
            with self.subTest(noun):
                out = self.hive(noun, "--help").stdout
                self.assertRegex(out, r"^usage: hive %s[^\n]*(\n[^\n]+)*\n\nExamples:\n  hive %s" % (noun, noun))
                self.assertIn("\nChanges: ", out)

    def test_old_noun_names_run_as_aliases(self):
        for new, old in ((["cap", "--analyze"], ["compact", "--analyze"]), (["inspect"], ["garden"])):
            for extra in ([], ["--json"]):
                with self.subTest(old=old, extra=extra):
                    a, b = self.run_hive(*new, *extra), self.run_hive(*old, *extra)
                    self.assertEqual((a.returncode, a.stdout, a.stderr), (b.returncode, b.stdout, b.stderr))
        out = self.hive("--help").stdout
        for noun in ("cap", "inspect"):
            self.assertRegex(out, r"\n    %s " % noun)
        for noun in ("compact", "garden"):
            self.assertNotIn(noun, out)

    def test_body_file(self):
        r = self.hive("learn", "add", "--comb", "demo", "--section", "gotchas", "--body-file", "-", "--source", SPEC,
                      stdin="Rule from stdin\n")
        rec_id = r.stdout.split("\n")[0]
        self.assertIn("Rule from stdin", self.hive("learn", "list", "--grep", rec_id).stdout)
        p = os.path.join(self.root, "meaning.txt")
        write(p, "a long meaning\n")
        self.hive("lex", "set", T1, "--body-file", p)
        self.assertIn("a long meaning", self.hive("lex", "list", "--full").stdout)
        self.hive("lex", "set", T1, "--meaning", "x", "--body-file", p, code=2)


if __name__ == "__main__":
    sys.exit(unittest.main())
