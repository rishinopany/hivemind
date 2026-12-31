"""`hive ready`, `Depends on`, hash record ids next to sequential ones, and duplicate ids after a union merge."""

import json
import os
import re
import subprocess
import sys
import time

from tests.test_contract import L1, T1, Fixture
from tests.test_smoke import REPO, SPEC, TASKS, write

sys.path.insert(0, os.path.join(REPO, "bin"))
from hive_cli import records  # noqa: E402


def spec(root, slug, status="in-progress", depends="", age_days=0):
    d = os.path.join(root, "combs", "demo", "specs", slug)
    head = "# S\n\n> Status: %s\n%s\n" % (status, "> Depends on: %s\n" % depends if depends else "")
    write(os.path.join(d, "spec.md"), head + TASKS.split("\n", 1)[1])
    t = time.time() - age_days * 86400
    os.utime(os.path.join(d, "spec.md"), (t, t))
    return "demo/" + slug


class Ready(Fixture):
    def test_ready_orders_by_idle_and_explains_blocks(self):
        old = spec(self.root, "2026-02-01-old", age_days=30)
        dep = spec(self.root, "2026-02-02-dep", depends=old, age_days=40)
        done = spec(self.root, "2026-02-03-done", status="done", age_days=50)
        after_done = spec(self.root, "2026-02-04-after", depends=done, age_days=5)
        data = json.loads(self.hive("ready", "--explain", "--json").stdout)["data"]
        self.assertEqual(["%s/%s" % (r["comb"], r["slug"]) for r in data["ready"]], [old, after_done, SPEC])
        self.assertEqual([(r["slug"], r["blocked_by_specs"]) for r in data["blocked"]], [(dep[5:], [old])])
        self.assertIn("blocked: %s by %s" % (dep, old), self.hive("ready", "--explain").stdout)
        self.assertNotIn(dep, self.hive("ready").stdout)
        self.assertIn("1 blocked by open specs: `hive ready --explain`", self.hive("prime").stdout)
        r = self.hive("spec", "close", old)
        self.assertIn("unblocked: %s is ready" % dep, r.stdout)
        self.assertIn(dep, self.hive("ready", "--comb", "demo").stdout)

    def test_depends_on_refuses_missing_self_and_cycles(self):
        a = spec(self.root, "2026-02-01-a")
        b = spec(self.root, "2026-02-02-b", depends=a)
        self.assertEqual(self.run_hive("spec", "set", a, "Depends on", "demo/2026-09-09-nope").returncode, 3)
        self.assertEqual(self.run_hive("spec", "set", a, "Depends on", a).returncode, 4)
        r = self.run_hive("spec", "set", a, "depends-on", b)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("already depends on %s" % a, r.stderr)
        self.hive("spec", "set", a, "Depends on", SPEC)
        self.assertEqual(self.hive("spec", "show", a, "Depends on").stdout, SPEC + "\n")


class Ids(Fixture):
    def ids_json(self):
        with open(os.path.join(self.root, "ids.json")) as f:
            return f.read()

    def test_new_records_get_hash_ids_and_legacy_ids_keep_resolving(self):
        before = self.ids_json()
        lid = json.loads(self.hive("learn", "add", "--comb", "demo", "--section", "gotchas", "--rule", "Rule two",
                                   "--source", SPEC, "--json").stdout)["data"]["id"]
        tid = json.loads(self.hive("lex", "add", "--comb", "demo", "--table", "terms", "--term", "Gadget",
                                   "--meaning", "a tool", "--json").stdout)["data"]["id"]
        dec = json.loads(self.hive("decision", "add", "--comb", "demo", "--title", "Pick two", "--supersedes",
                                   "D0001", "--json").stdout)["data"]
        wid = json.loads(self.hive("learn", "add", "--workflow", "--section", "agent-workflow", "--rule", "Flow",
                                   "--source", SPEC, "--json").stdout)["data"]["id"]
        self.assertRegex(lid, r"^demo-L-[0-9a-f]{6}$")
        self.assertRegex(tid, r"^demo-T-[0-9a-f]{6}$")
        self.assertRegex(dec["id"], r"^demo-D-[0-9a-f]{6}$")
        self.assertRegex(wid, r"^workflow-L-[0-9a-f]{6}$")
        self.assertTrue(dec["file"].endswith("/%s-pick-two.md" % dec["id"]))
        self.assertEqual(self.ids_json(), before)
        # Both forms resolve in every verb that takes an id.
        for rid in (L1, lid):
            self.hive("learn", "set", rid, "--why", "because")
            self.hive("learn", "confirm", rid)
        for rid in (T1, tid):
            self.hive("lex", "set", rid, "--meaning", "changed")
        for rid in ("D0001", dec["id"]):
            self.hive("decision", "set", rid, "--comb", "demo", "status", "revisited")
        listed = self.hive("decision", "list", "--comb", "demo").stdout
        self.assertIn("demo/D0001 ", listed)
        self.assertIn("demo/%s " % dec["id"], listed)
        with open(os.path.join(self.root, "combs", "demo", "decisions", "README.md")) as f:
            self.assertIn("[%s](./%s-pick-two.md)" % (dec["id"], dec["id"]), f.read())
        self.hive("index", "--check")
        moved = json.loads(self.hive("learn", "mv", L1, "--to", "workflow", "--section", "agent-workflow",
                                     "--json").stdout)["data"]["new_id"]
        self.assertRegex(moved, r"^workflow-L-[0-9a-f]{6}$")
        self.hive("learn", "rm", lid)
        self.hive("lex", "rm", T1)
        self.assertEqual(self.ids_json(), before)

    def test_collision_lengthens_the_id(self):
        real = time.time_ns
        records.time.time_ns = lambda: 42
        try:
            first = records.new_id("learning", "demo", "x", [])
            self.assertRegex(first, r"^demo-L-[0-9a-f]{6}$")
            second = records.new_id("learning", "demo", "x", [first])
            self.assertEqual(len(second), len(first) + 1)
            self.assertTrue(second.startswith(first))
            self.assertEqual(len(records.new_id("learning", "demo", "x", [second + "0"])), len(first) + 2)
        finally:
            records.time.time_ns = real


class UnionMerge(Fixture):
    def git(self, *args):
        r = subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_duplicate_ids_reported_and_deduped(self):
        self.env.update(HOME=self.root, GIT_CONFIG_NOSYSTEM="1")
        self.hive("init")
        path = os.path.join(self.root, "combs", "demo", "learnings.jsonl")
        base = self.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        line = {"id": "demo-L0002", "section": "gotchas", "source": SPEC, "added": "2026-01-01",
                "confirmed": "2026-01-01"}
        for branch, rule in (("a", "Branch a rule"), ("b", "Branch b rule")):
            self.git("checkout", "-q", "-b", branch, base)
            with open(path, "a") as f:
                f.write(json.dumps(dict(line, rule=rule)) + "\n" + json.dumps(dict(line, id="demo-L0003",
                                                                                    rule="Same on both")) + "\n")
            self.git("commit", "-qam", branch)
        self.git("checkout", "-q", "a")
        self.git("merge", "-q", "b", "-m", "merge")
        with open(path) as f:
            last = f.read().splitlines()[-1]
        with open(path, "a") as f:  # git keeps one copy of a line both sides added; a hand merge can keep two
            f.write(last + "\n")
            f.write(json.dumps(dict(line, rule="Branch b rule")) + "\n")  # a second copy of one version
        found = json.loads(self.hive("inspect", "--no-refs", "--json").stdout)["data"]
        self.assertEqual([f["id"] for f in found if f["check"] == "dup-id"], ["demo-L0003"])
        conflict = [f for f in found if f["check"] == "dup-id-conflict"]
        self.assertEqual([f["id"] for f in conflict], ["demo-L0002"])
        self.assertEqual(sorted(v["rule"] for v in conflict[0]["versions"]), ["Branch a rule", "Branch b rule"])
        self.assertIn("hive learn rm demo-L0002", conflict[0]["fix"])
        before = self.snapshot()
        self.assertIn("next: hive learn rm demo-L0002", self.hive("inspect", "--dedupe", "--dry-run").stdout)
        self.assertEqual(self.snapshot(), before)
        self.hive("inspect", "--dedupe")
        with open(path) as f:
            recs = [json.loads(x) for x in f]
        self.assertEqual([r["rule"] for r in recs if r["id"] == "demo-L0003"], ["Same on both"])
        # Differing versions keep their id: no record is renumbered, only identical copies go.
        self.assertEqual(sorted(r["rule"] for r in recs if r["id"] == "demo-L0002"), ["Branch a rule", "Branch b rule"])
        self.assertFalse([r for r in recs if re.match(r"demo-L-", r["id"])])
        found = json.loads(self.hive("inspect", "--no-refs", "--json").stdout)["data"]
        self.assertEqual([f["check"] for f in found if str(f["check"]).startswith("dup-")], ["dup-id-conflict"])
        self.hive("learn", "rm", "demo-L0002")
        self.assertFalse([f for f in json.loads(self.hive("inspect", "--no-refs", "--json").stdout)["data"]
                          if str(f["check"]).startswith("dup-")])

    def test_identical_decision_copy_collapses_and_keeps_its_file(self):
        self.hive("decision", "add", "--comb", "demo", "--title", "Pick one", "--status", "accepted")
        path = os.path.join(self.root, "combs", "demo", "decisions", "decisions.jsonl")
        with open(path) as f:
            line = f.read().splitlines()[-1]
        with open(path, "a") as f:
            f.write(line + "\n")
        rec = json.loads(line)
        md = os.path.join(self.root, "combs", "demo", "decisions", rec["file"])
        self.assertTrue(os.path.isfile(md))
        self.hive("inspect", "--dedupe")
        with open(path) as f:
            self.assertEqual([x for x in f.read().splitlines() if json.loads(x)["id"] == rec["id"]], [line])
        self.assertTrue(os.path.isfile(md))

    def test_duplicate_registry_comb_is_reported(self):
        path = os.path.join(self.root, "registry.jsonl")
        with open(path) as f:
            rows = [json.loads(x) for x in f if x.strip()]
        row = [r for r in rows if r["comb"] == "demo"][0]
        with open(path, "a") as f:
            f.write(json.dumps(dict(row, workspace="/elsewhere")) + "\n")
        found = [f for f in json.loads(self.hive("inspect", "--no-refs", "--json").stdout)["data"]
                 if f["check"] == "dup-comb"]
        self.assertEqual([f["comb"] for f in found], ["demo"])
        self.assertIn("registry.jsonl", found[0]["fix"])
