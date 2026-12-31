"""Failure and edge paths of the record store, the lock, the entry point and prime."""

import json
import os
import sys
import unittest

from tests.test_contract import L1, Fixture
from tests.test_smoke import REPO, write

sys.path.insert(0, os.path.join(REPO, "bin"))
from hive_cli import lock  # noqa: E402


class Records(Fixture):
    def test_line_separator_inside_a_rule_round_trips(self):
        rule = "split here and\x85there"
        self.hive("learn", "add", "--comb", "demo", "--section", "gotchas", "--rule", rule, "--source", "x")
        rows = json.loads(self.hive("learn", "list", "--comb", "demo", "--json").stdout)["data"]
        self.assertIn(rule, [r["rule"] for r in rows])

    def test_decision_file_outside_its_dir_is_refused(self):
        path = os.path.join(self.root, "combs", "demo", "decisions", "decisions.jsonl")
        with open(path) as f:
            row = json.loads(f.readline())
        write(path, json.dumps(dict(row, file="../../../escaped.md")) + "\n")
        r = self.hive("index", code=4)
        self.assertIn("escaped.md", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.root, "escaped.md")))

    def test_mv_to_skill_writes_the_target_before_removing(self):
        skill = os.path.join(self.root, "SKILL.md")
        write(skill, "# Skill\n")
        self.hive("learn", "mv", L1, "--to", "skill:" + skill)
        with open(skill) as f:
            self.assertIn("Rule one", f.read())
        self.assertEqual(json.loads(self.hive("learn", "list", "--comb", "demo", "--json").stdout)["data"], [])
        self.hive("learn", "add", "--comb", "demo", "--section", "gotchas", "--rule", "Two", "--source", "x")
        lid = json.loads(self.hive("learn", "list", "--comb", "demo", "--json").stdout)["data"][0]["id"]
        self.hive("learn", "mv", lid, "--to", "skill:" + os.path.join(self.root, "missing.md"), code=3)
        self.assertEqual(len(json.loads(self.hive("learn", "list", "--comb", "demo", "--json").stdout)["data"]), 1)

    def test_mv_retry_reuses_the_copy_already_moved(self):
        src = os.path.join(self.root, "combs", "demo", "learnings.jsonl")
        with open(src) as f:
            text = f.read()
        new_id = json.loads(self.hive("learn", "mv", L1, "--to", "workflow", "--section", "agent-workflow",
                                      "--json").stdout)["data"]["new_id"]
        write(src, text)  # as if the source write had failed
        again = json.loads(self.hive("learn", "mv", L1, "--to", "workflow", "--section", "agent-workflow",
                                     "--json").stdout)["data"]["new_id"]
        self.assertEqual(again, new_id)
        rows = json.loads(self.hive("learn", "list", "--workflow", "--json").stdout)["data"]
        self.assertEqual([r["id"] for r in rows], [new_id])

    def test_view_lists_keep_the_json_envelope(self):
        for argv in (["learn", "list", "--comb", "demo"], ["lex", "list", "--comb", "demo"]):
            data = json.loads(self.hive(*argv, "--view", "--json").stdout)["data"]
            self.assertIn("# demo", data["view"])
            self.assertEqual(len(data["records"]), 1)


class CombAdd(Fixture):
    def test_refused_add_leaves_no_directory_and_retry_completes(self):
        idx = os.path.join(self.root, "index.md")
        with open(idx) as f:
            text = f.read()
        write(idx, text.replace(" | d | ", " | hand | "))
        argv = ["comb", "add", "fresh", "--workspace", "/src/fresh", "--purpose", "f"]
        self.hive(*argv, code=5)
        fresh = os.path.join(self.root, "combs", "fresh")
        self.assertFalse(os.path.exists(fresh))
        write(idx, text)
        self.hive(*argv)
        for rel in ("overview.md", "links.md", "specs", "decisions", "learnings.jsonl"):
            self.assertTrue(os.path.exists(os.path.join(fresh, rel)), rel)
        self.assertFalse(os.path.exists(os.path.join(self.root, ".cache", "comb-add-fresh")))
        self.assertIn("unchanged", self.hive(*argv).stdout)


class LockAndEntry(Fixture):
    def test_dry_run_leaves_no_lock_file(self):
        path = os.path.join(self.root, lock.LOCK_NAME)
        os.unlink(path)
        self.hive("learn", "confirm", L1, "--dry-run")
        self.assertFalse(os.path.exists(path))
        write(path, "123\n")
        self.hive("learn", "confirm", L1, "--dry-run")
        with open(path) as f:
            self.assertEqual(f.read(), "123\n")

    def test_os_error_gets_a_cause_and_next_line(self):
        os.chmod(os.path.join(self.root, "combs", "demo"), 0o500)
        try:
            r = self.run_hive("learn", "add", "--comb", "demo", "--section", "gotchas", "--rule", "R", "--source", "x")
        finally:
            os.chmod(os.path.join(self.root, "combs", "demo"), 0o755)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("next: ", r.stderr)


class Prime(Fixture):
    def test_hook_and_json_are_exclusive(self):
        self.assertIn("pass one", self.hive("prime", "--hook", "--json", code=2).stderr)

    def test_over_budget_prime_says_so(self):
        rows = [{"id": "demo-T%04d" % i, "table": "disambiguation", "term": "t%d" % i, "meaning": "m" * 200}
                for i in range(100)]
        write(os.path.join(self.root, "combs", "demo", "lexicon.jsonl"), "".join(json.dumps(r) + "\n" for r in rows))
        self.assertIn("over the", self.hive("prime", "demo").stderr)


if __name__ == "__main__":
    unittest.main()
