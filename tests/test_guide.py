"""Bare `hive prime`, `--spec`, `--hook` and `hive guide`."""

import json
import os
import sys
import unittest

from tests.test_contract import Fixture
from tests.test_smoke import REPO, SPEC, TASKS, write

sys.path.insert(0, os.path.join(REPO, "bin"))
from hive_cli import caps, guide  # noqa: E402

TOPICS = {"rules", "spec", "grill", "seed", "curate", "ship", "close"}


class Prime(Fixture):
    def test_bare_prime_holds_rules_checklist_and_ready_list(self):
        out = self.hive("prime").stdout
        self.assertTrue(out.startswith(guide.read_topic("rules").rstrip("\n")))
        self.assertIn("Session-close checklist", out)
        self.assertIn("- `%s` (in-progress); next: Step 1: First" % SPEC, out)
        self.assertLessEqual(len(out.encode("utf-8")), caps.PRIME_BUDGET)

    def test_ready_list_is_capped(self):
        for i in range(caps.READY_MAX + 5):
            d = os.path.join(self.root, "combs", "demo", "specs", "2026-02-%02d-extra" % (i + 1))
            write(os.path.join(d, "spec.md"), "# Spec\n\n> Status: in-progress\n\n" + TASKS.split("\n", 1)[1])
        out = self.hive("prime").stdout
        self.assertIn("- 6 more: `hive ready`", out)
        self.assertLessEqual(len(out.encode("utf-8")), caps.PRIME_BUDGET)

    def test_spec_verdicts(self):
        data = json.loads(self.hive("prime", "demo", "--spec", "2026-01-01-smoke", "--json").stdout)["data"]
        self.assertTrue(data["verdict"].startswith("not started; begin at ← NEXT: Step 1: First"))
        self.assertIn("**State:** not started", data["text"])
        self.hive("spec", "next", SPEC, "--tick", "2")
        self.assertIn("Verdict: resume at ← NEXT: Step 2", self.hive("prime", "--spec", SPEC).stdout)
        self.hive("spec", "close", SPEC, "--note", "done")
        self.assertIn("Verdict: closed", self.hive("prime", "--spec", SPEC).stdout)
        r = self.run_hive("prime", "--spec", "2026-01-01-smoke")
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_hook_wraps_root_prime(self):
        hook = json.loads(self.hive("prime", "--hook").stdout)["hookSpecificOutput"]
        self.assertEqual(hook["hookEventName"], "SessionStart")
        self.assertEqual(hook["additionalContext"], self.hive("prime").stdout)


class Guides(Fixture):
    def test_every_topic_prints_within_its_cap(self):
        self.assertEqual(set(guide.topics()), TOPICS)
        listing = self.hive("guide").stdout
        for topic, summary in guide.topics().items():
            with self.subTest(topic):
                self.assertTrue(summary)
                self.assertIn(summary, listing)
                out = self.hive("guide", topic).stdout
                self.assertEqual(out, guide.read_topic(topic))
                self.assertLessEqual(len(out.encode("utf-8")), caps.GUIDE_MAX_BYTES)
        self.assertLessEqual(len(guide.read_topic("rules").encode("utf-8")), caps.RULES_MAX_BYTES)
        r = self.run_hive("guide", "nope")
        self.assertEqual(r.returncode, 3)
        self.assertIn("next: hive guide", r.stderr)


if __name__ == "__main__":
    sys.exit(unittest.main())
