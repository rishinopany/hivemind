"""Spec references, repeated `spec next --done`, the unpromoted check, registry JSONL and `hive index` validation."""

import json
import os
import sys
import tempfile
import unittest

from tests.test_contract import Fixture
from tests.test_smoke import REPO, SPEC, write

sys.path.insert(0, os.path.join(REPO, "bin"))
from hive_cli import specs  # noqa: E402


class SpecRefs(Fixture):
    def test_refs_outside_the_specs_dir_are_refused(self):
        outside = tempfile.mkdtemp(dir=self.root)
        write(os.path.join(outside, "requirements.md"), "# R\n\n> Status: in-progress\n")
        os.symlink(outside, os.path.join(self.root, "combs", "demo", "specs", "2026-01-01-link"))
        write(os.path.join(self.root, "combs", "other", "requirements.md"), "# R\n\n> Status: in-progress\n")
        before = self.snapshot()
        for ref, code in (("other/..", 4), ("demo/.", 4), ("demo/", 4), ("../combs", 3), ("demo/2026-01-01-link", 3)):
            with self.subTest(ref):
                self.assertEqual(self.run_hive("spec", "set", ref, "Status", "done").returncode, code)
        self.assertEqual(self.snapshot(), before)

    def test_repeated_next_done_reports_unchanged(self):
        self.hive("spec", "next", SPEC, "--done", "1")
        self.hive("spec", "next", SPEC, "2")
        self.hive("spec", "next", SPEC, "--done")
        before = self.snapshot()
        self.assertIn("unchanged", self.hive("spec", "next", SPEC, "--done").stdout)
        self.assertEqual(self.snapshot(), before)


class Unpromoted(Fixture):
    def spec(self, lessons, checklist="- [x] Step 1: Build"):
        d = os.path.join(self.root, "combs", "demo", "specs", "2026-01-01-smoke")
        write(os.path.join(d, "requirements.md"), "# R\n\n> Status: done\n")
        write(os.path.join(d, "tasks.md"), "# T\n\n## Checklist\n%s\n" % checklist)
        write(os.path.join(d, "lessons.md"), lessons)
        return specs.get_spec(self.root, SPEC)

    def test_tasks_bundle_without_a_promotion_step_is_unpromoted(self):
        self.assertTrue(self.spec("- **Takeaway:** check the cache first\n").unpromoted(""))

    def test_every_takeaway_must_be_found(self):
        s = self.spec("- **Takeaway:** check the cache first\n- **Takeaway:** pin the version\n")
        self.assertTrue(s.unpromoted("check the cache first"))
        self.assertFalse(s.unpromoted("check the cache first\npin the version"))

    def test_ticked_promotion_step_or_markup_only_takeaway(self):
        self.assertFalse(self.spec("- **Takeaway:** check\n", "- [x] Promote lessons").unpromoted(""))
        self.assertFalse(self.spec("- **Takeaway:** `**`\n").unpromoted(""))


class RegistryAndIndex(Fixture):
    def test_registry_rows_keep_a_line_separator_inside_a_value(self):
        path = os.path.join(self.root, "registry.jsonl")
        with open(path, encoding="utf-8") as f:
            row = json.loads(f.read())
        row["purpose"] = "one\u2028two"
        write(path, json.dumps(row, ensure_ascii=False) + "\n")
        self.assertEqual(specs.registry_rows(self.root)[0]["purpose"], "one\u2028two")

    def test_index_refuses_a_bad_decision_record_before_writing(self):
        svc = os.path.join(self.root, "combs", "demo")
        req = os.path.join(svc, "specs", "2026-01-01-smoke", "requirements.md")
        with open(req, encoding="utf-8") as f:
            write(req, f.read().replace("in-progress", "blocked"))
        write(os.path.join(svc, "decisions", "decisions.jsonl"),
              json.dumps({"id": "D0001", "file": "D0001-pick-one.md"}) + "\n")
        before = self.snapshot()
        self.hive("index", code=4)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
