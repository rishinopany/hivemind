"""Smoke test: every `hive` command runs against a throwaway root."""

import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HIVE = os.path.join(REPO, "bin", "hive")
SPEC = "demo/2026-01-01-smoke"

OVERVIEW = """---
last-verified: 2026-01-01
packages:
  demo: abc123
---
# demo

A comb used only by the smoke test.
"""

REQUIREMENTS = """# Requirements

> Status: in-progress
> Issue: n/a
> Archetype: chore
> Worktree: n/a
> PR(s):
> Closed:

## Context
Smoke.
"""

TASKS = """# Implementation Tasks

## Progress

**State:** not started
**Working in:** n/a
**Build:** n/a
**Blocked on:** nothing

### Handoff notes
- none

## Checklist
- [ ] Step 1: First   ← NEXT
- [ ] Step 2: Second
"""


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class Smoke(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        svc = os.path.join(self.root, "combs", "demo")
        write(os.path.join(svc, "overview.md"), OVERVIEW)
        write(os.path.join(svc, "specs", "2026-01-01-smoke", "requirements.md"), REQUIREMENTS)
        write(os.path.join(svc, "specs", "2026-01-01-smoke", "tasks.md"), TASKS)
        write(os.path.join(self.root, "index.md"), "# HiveMind\n")
        self.env = dict(os.environ, HIVEMIND_ROOT=self.root, HIVEMIND_WORKSPACES=os.path.join(self.root, "ws"))

    def tearDown(self):
        self.tmp.cleanup()

    def hive(self, *args, code=0):
        r = subprocess.run([HIVE, *args], env=self.env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, code, "hive %s\nstdout:\n%s\nstderr:\n%s" % (" ".join(args), r.stdout, r.stderr))
        return r.stdout

    def test_every_command(self):
        self.assertIn("usage: hive", self.hive("--help"))
        self.hive("comb", "add", "--comb", "demo", "--workspace", "demo-repo",
                  "--package", "`demo`", "--purpose", "smoke")
        self.assertIn(os.path.join(self.root, "ws", "demo-repo"), self.hive("comb", "list", "--json"))
        self.hive("index")
        self.hive("index", "--check")
        self.assertIn("2026-01-01-smoke", self.hive("spec", "list", "--open"))
        self.assertIn("Step 1", self.hive("spec", "progress", SPEC))
        self.hive("spec", "set", SPEC, "Issue", "#1")
        self.assertEqual(self.hive("spec", "show", SPEC, "Issue").strip(), "#1")
        self.hive("spec", "next", "--tick", SPEC, "2")
        self.assertIn("- [x] Step 1", self.hive("spec", "progress", SPEC))
        self.hive("learn", "add", "--comb", "demo", "--section", "gotchas", "--rule", "Rule one",
                  "--why", "because", "--source", SPEC)
        self.assertIn("Rule one", self.hive("learn", "list", "--comb", "demo"))
        self.hive("learn", "add", "--workflow", "--section", "agent-workflow", "--rule", "Flow rule",
                  "--why", "because", "--source", SPEC)
        self.hive("lex", "add", "--comb", "demo", "--table", "terms", "--term", "Widget", "--meaning", "a part")
        self.assertIn("Widget", self.hive("lex", "list", "--comb", "demo"))
        self.hive("decision", "add", "--comb", "demo", "--title", "Pick one", "--status", "accepted")
        self.assertIn("Pick one", self.hive("decision", "list", "--comb", "demo"))
        self.hive("inspect", "--no-refs")
        out = self.hive("prime", "demo")
        self.assertIn("Rule one", out)
        self.assertIn("2026-01-01-smoke", out)
        self.assertIn("smoke: done", self.hive("spec", "close", SPEC))

    def test_bare_workspace_needs_env(self):
        del self.env["HIVEMIND_WORKSPACES"]
        self.hive("comb", "add", "--comb", "demo", "--workspace", "demo-repo",
                  "--package", "`demo`", "--purpose", "smoke", code=4)


if __name__ == "__main__":
    sys.exit(unittest.main())
