"""Workflow commands: comb add, spec new|check|brief|progress|lesson|close, links add."""

import datetime
import os

from tests.test_contract import Fixture
from tests.test_smoke import SPEC, write

TODAY = datetime.date.today().isoformat()


class Workflow(Fixture):
    def spec_dir(self, slug):
        return os.path.join(self.root, "combs", "demo", "specs", slug)

    def files(self, slug):
        return sorted(os.listdir(self.spec_dir(slug)))

    def text(self, slug, name):
        with open(os.path.join(self.spec_dir(slug), name), encoding="utf-8") as f:
            return f.read()

    def test_new_prunes_per_archetype_and_effort(self):
        self.hive("spec", "new", "demo", "add-export", "--archetype", "feature")
        slug = TODAY + "-add-export"
        self.assertEqual(self.files(slug), ["design.md", "lessons.md", "requirements.md", "tasks.md"])
        req, design, tasks = (self.text(slug, n) for n in ("requirements.md", "design.md", "tasks.md"))
        self.assertIn("## Capability & contract", req)
        self.assertNotIn("ARCHETYPE ADD-ONS", req)
        self.assertNotIn("## Regression criterion", req)
        self.assertIn("> Archetype: feature", req)
        self.assertNotIn("keep for:", design)
        self.assertIn("## Data Models", design)
        self.assertIn("- [ ] Step 1   ← NEXT", tasks)
        self.assertIn("## PR Plan", tasks)
        self.assertIn("**State:** not started", tasks)

        self.hive("spec", "new", "demo", "fix-crash", "--archetype", "bugfix", "--effort", "med")
        design = self.text(TODAY + "-fix-crash", "design.md")
        self.assertIn("## Error Handling", design)
        self.assertNotIn("## Data Models", design)
        self.assertNotIn("## Risks", design)

        self.hive("spec", "new", "demo", "bump-dep", "--archetype", "chore", "--issue", "#9")
        self.assertEqual(self.files(TODAY + "-bump-dep"), ["spec.md"])
        spec = self.text(TODAY + "-bump-dep", "spec.md")
        self.assertIn("> Issue: #9", spec)
        self.assertIn("1. <step>   ← NEXT", spec)
        self.assertNotIn("ONE file for the whole task", spec)

        self.hive("spec", "new", "demo", "why-slow", "--archetype", "research")
        self.assertEqual(self.files(TODAY + "-why-slow"), ["research.md"])

    def test_new_on_a_comb_that_lands_on_main_drops_the_pr_plan(self):
        self.hive("comb", "set", "demo", "lands", "main")
        self.hive("spec", "new", "demo", "2026-02-02-direct", "--archetype", "infra")
        tasks = self.text("2026-02-02-direct", "tasks.md")
        self.assertNotIn("PR Plan", tasks)
        self.assertNotIn("PR-1", tasks)
        self.assertIn("- [ ] Step 2: Generate retrospective", tasks)
        self.hive("spec", "new", "demo", "2026-02-02-tiny", "--archetype", "chore")
        self.assertNotIn("> PR(s)", self.text("2026-02-02-tiny", "spec.md"))

    def test_new_refuses_and_warns(self):
        self.run_hive("spec", "new", "nope", "x", "--archetype", "chore")
        self.assertEqual(self.run_hive("spec", "new", "nope", "x", "--archetype", "chore").returncode, 3)
        self.assertEqual(self.run_hive("spec", "new", "demo", "x", "--archetype", "bogus").returncode, 4)
        self.assertEqual(self.run_hive("spec", "new", "demo", "x", "--archetype", "chore", "--depends-on",
                                       "demo/2026-09-09-nope").returncode, 3)
        r = self.hive("spec", "new", "demo", "smoke-again", "--archetype", "chore", "--depends-on", SPEC)
        self.assertIn("open spec %s shares smoke" % SPEC, r.stderr)
        self.assertIn("> Depends on: %s" % SPEC, self.text(TODAY + "-smoke-again", "spec.md"))
        self.hive("spec", "set", "demo/%s-smoke-again" % TODAY, "Issue", "#3")
        r = self.run_hive("spec", "new", "demo", "smoke-again", "--archetype", "chore")
        self.assertEqual(r.returncode, 5, r.stderr)
        r = self.hive("spec", "close", SPEC)
        self.assertIn("unblocked: demo/%s-smoke-again is ready" % TODAY, r.stdout)

    def test_check_flags_placeholders_and_unpruned_blocks(self):
        self.hive("spec", "new", "demo", "2026-03-03-lint", "--archetype", "chore")
        sid = "demo/2026-03-03-lint"
        r = self.run_hive("spec", "check", sid)
        self.assertEqual(r.returncode, 4)
        self.assertIn("template placeholder", r.stderr)
        self.assertIn("Changes table names no file", r.stderr)
        self.assertIn("next: hive spec check " + sid, r.stderr)
        filled = ("# Lint\n\n> Status: in-progress\n> Archetype: chore\n> Issue: n/a\n> Worktree: n/a\n> PR(s):\n"
                  "> Closed:\n\n## Goal\nBump it.\n\n## Changes\n| File | Change |\n|------|--------|\n"
                  "| `a.py` | bump `X` |\n\n## Progress\n\n**State:** not started\n\n- [ ] 1. Bump   ← NEXT\n")
        path = os.path.join(self.spec_dir("2026-03-03-lint"), "spec.md")
        write(path, filled)
        self.assertIn("ok", self.hive("spec", "check", sid).stdout)
        write(path, filled + "\n## Extra\n<!-- keep for: all -->\n")
        self.assertIn("keep for:", self.run_hive("spec", "check", sid).stderr)
        write(path, filled.replace("   ← NEXT", ""))
        self.assertIn("no ← NEXT", self.run_hive("spec", "check", sid).stderr)

    def test_progress_and_lesson_round_trip(self):
        self.hive("spec", "progress", SPEC, "--state", "in progress", "--build", "green", "--working-in", "wt @ /x",
                  "--note", "step 1 done")
        data = self.envelope(self.hive("spec", "progress", SPEC, "--json"))
        self.assertIn("**State:** in progress", data["text"])
        self.assertIn("**Build:** green", data["text"])
        self.assertIn("**Working in:** wt @ /x", data["text"])
        self.assertIn("- step 1 done", data["text"])
        self.assertIn("unchanged", self.hive("spec", "progress", SPEC, "--note", "step 1 done").stdout)

        write(os.path.join(self.spec_dir("2026-01-01-smoke"), "lessons.md"), "# Lessons\n")
        self.hive("spec", "lesson", SPEC, "--correction", "the path was wrong", "--takeaway", "grep before editing")
        self.assertIn("unchanged", self.hive("spec", "lesson", SPEC, "--correction", "the path was wrong",
                                             "--takeaway", "grep before editing").stdout)
        lessons = self.text("2026-01-01-smoke", "lessons.md")
        self.assertIn("## %s — the path was wrong\n- **Correction:** the path was wrong\n"
                      "- **Takeaway:** grep before editing\n" % TODAY, lessons)
        self.assertEqual(lessons.count("**Correction:**"), 1)

        self.hive("spec", "new", "demo", "2026-04-04-one", "--archetype", "chore")
        sid = "demo/2026-04-04-one"
        self.hive("spec", "lesson", sid, "--body-file", "-", "--takeaway", "rule", stdin="from stdin\n")
        spec = self.text("2026-04-04-one", "spec.md")
        self.assertIn("## Lessons", spec)
        self.assertIn("### %s — from stdin\n- **Correction:** from stdin\n- **Takeaway:** rule" % TODAY, spec)

    def test_set_append_and_brief(self):
        self.hive("spec", "set", SPEC, "PR(s)", "--append", "#1")
        self.hive("spec", "set", SPEC, "PR(s)", "--append", "#2")
        self.assertIn("unchanged", self.hive("spec", "set", SPEC, "PR(s)", "--append", "#2").stdout)
        self.assertEqual(self.hive("spec", "show", SPEC, "PR(s)").stdout, "#1, #2\n")
        d = self.spec_dir("2026-01-01-smoke")
        with open(os.path.join(d, "tasks.md"), "a", encoding="utf-8") as f:
            f.write("\n## Step 1: First\nBuild the parser per requirement 2 and the Error Handling section.\n")
        with open(os.path.join(d, "requirements.md"), "a", encoding="utf-8") as f:
            f.write("\n## Behavior\n1. THE CLI SHALL one.\n2. WHEN x, THE CLI SHALL parse.\n")
        write(os.path.join(d, "design.md"), "# Design\n\n## Error Handling\n- bad input: exit 4\n\n## Risks\n- none\n")
        out = self.hive("spec", "brief", SPEC).stdout
        self.assertIn("## Step 1: First", out)
        self.assertIn("2. WHEN x, THE CLI SHALL parse.", out)
        self.assertNotIn("1. THE CLI SHALL one.", out)
        self.assertIn("bad input: exit 4", out)
        self.assertNotIn("Risks", out)

    def test_comb_add_creates_from_templates(self):
        self.hive("comb", "add", "fresh", "--workspace", "/src/fresh", "--package", "`fresh`", "--purpose", "New")
        d = os.path.join(self.root, "combs", "fresh")
        for sub in ("specs", "decisions", "artifacts", "overview"):
            self.assertTrue(os.path.isdir(os.path.join(d, sub)), sub)
        with open(os.path.join(d, "overview.md"), encoding="utf-8") as f:
            ov = f.read()
        self.assertTrue(ov.startswith("---\nlast-verified: %s\npackages:\nstatus: live\n---\n" % TODAY), ov)
        self.assertIn("> New", ov)
        self.assertIn("fresh", self.hive("comb", "list").stdout)
        self.assertTrue(os.path.isfile(os.path.join(d, "specs", "README.md")))
        self.assertIn("unchanged", self.hive("comb", "add", "fresh", "--workspace", "/src/fresh", "--package",
                                             "`fresh`", "--purpose", "New").stdout)

    def test_links_add(self):
        argv = ["links", "add", "demo", "--section", "slack channels", "--title", "#demo", "--url", "https://x/c",
                "--when", "you need the team"]
        self.hive(*argv)
        with open(os.path.join(self.root, "combs", "demo", "links.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("## Slack channels\n- [#demo](https://x/c) — read when you need the team\n\n## Team", text)
        self.assertNotIn("[#<channel>]", text)
        self.assertIn("[<name or team>]", text)
        self.assertIn("unchanged", self.hive(*argv).stdout)
        self.assertEqual(self.run_hive(*argv[:-1], "other text").returncode, 5)
        self.assertEqual(self.run_hive("links", "add", "demo", "--section", "Wiki", "--title", "t", "--url", "u",
                                       "--when", "w").returncode, 4)
