"""`hive compact`: analyze lists old closed specs; apply swaps in a summary, commits, and git restores the original."""

import json
import os
import subprocess

from tests.test_contract import Fixture
from tests.test_smoke import SPEC, write

REL = "combs/demo/specs/2026-01-01-smoke"


class Compact(Fixture):
    def git(self, *args):
        return subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                              capture_output=True, text=True).stdout

    def close_old(self):
        self.hive("spec", "close", SPEC)
        self.hive("spec", "set", SPEC, "Closed", "2026-01-02")

    def test_refuses_outside_git_and_open_specs(self):
        body = os.path.join(self.root, ".body")
        write(body, "Summary.\n")
        r = self.run_hive("compact", "--apply", SPEC, "--body-file", body)
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("next: hive spec close", r.stderr)
        self.close_old()
        r = self.run_hive("compact", "--apply", SPEC, "--body-file", body)
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("not a git repo", r.stderr)

    def test_apply_commits_and_git_restores_the_original(self):
        self.close_old()
        self.env.update(HOME=self.root, GIT_CONFIG_NOSYSTEM="1")
        self.hive("init")
        self.git("add", "-A")
        self.git("commit", "-qm", "closed")
        data = json.loads(self.hive("compact", "--analyze", "--json").stdout)["data"]
        self.assertEqual([r["spec"] for r in data["specs"]], [SPEC])
        self.assertIn("learnings: skipped", data["note"])
        self.assertEqual(json.loads(self.hive("compact", "--analyze", "--days", "9999", "--json").stdout)["data"]["specs"], [])

        with open(os.path.join(self.root, REL, "requirements.md"), encoding="utf-8") as f:
            original = f.read()
        body = os.path.join(self.root, ".cache", "body.txt")
        write(body, "Smoke test spec: two steps, both trivial.\n")
        write(os.path.join(self.root, REL, "tasks.md"), "dirty\n")
        r = self.run_hive("compact", "--apply", SPEC, "--body-file", body)
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("uncommitted changes", r.stderr)
        self.git("checkout", "--", REL)

        before = self.snapshot()
        self.assertIn("would remove %s/requirements.md" % REL,
                      self.hive("compact", "--apply", SPEC, "--body-file", body, "--dry-run").stdout)
        self.assertEqual(self.snapshot(), before)

        out = self.hive("compact", "--apply", SPEC, "--body-file", body).stdout
        self.assertIn("restore with: git -C %s show " % self.root, out)
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, REL))), ["summary.md"])
        with open(os.path.join(self.root, REL, "summary.md"), encoding="utf-8") as f:
            summary = f.read()
        self.assertIn("> Status: done", summary)
        self.assertIn("> Restore: git -C %s show " % self.root, summary)
        self.assertIn("Smoke test spec: two steps", summary)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertTrue(self.git("log", "-1", "--format=%B").startswith("hive compact %s" % SPEC))
        self.assertEqual(self.git("show", "HEAD~1:%s/requirements.md" % REL), original)
        listed = self.hive("spec", "list", "--done").stdout
        self.assertIn(SPEC, listed)
        self.hive("index", "--check")
        self.assertEqual(json.loads(self.hive("compact", "--analyze", "--json").stdout)["data"]["specs"], [])
        self.assertIn("already compacted", self.hive("compact", "--apply", SPEC, "--body-file", body).stdout)

    def committed_root(self, closed="2026-01-02"):
        self.hive("spec", "close", SPEC)
        self.hive("spec", "set", SPEC, "Closed", closed)
        self.env.update(HOME=self.root, GIT_CONFIG_NOSYSTEM="1")
        self.hive("init")
        self.git("add", "-A")
        self.git("commit", "-qm", "closed")
        body = os.path.join(self.root, ".cache", "body.txt")
        write(body, "Summary.\n")
        return body

    def test_refuses_a_file_git_never_stored(self):
        body = self.committed_root()
        write(os.path.join(self.root, REL, "notes.txt"), "only here\n")
        with open(os.path.join(self.root, ".git", "info", "exclude"), "a") as f:
            f.write("notes.txt\n")
        r = self.run_hive("compact", "--apply", SPEC, "--body-file", body)
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("notes.txt is not in git's HEAD", r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.root, REL, "notes.txt")))
        self.assertTrue(os.path.isfile(os.path.join(self.root, REL, "requirements.md")))

    def test_retry_finishes_an_uncommitted_compaction(self):
        body = self.committed_root()
        hook = os.path.join(self.root, ".git", "hooks", "pre-commit")
        write(hook, "#!/bin/sh\nexit 1\n")
        os.chmod(hook, 0o755)
        self.assertNotEqual(self.run_hive("compact", "--apply", SPEC, "--body-file", body).returncode, 0)
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, REL))), ["summary.md"])
        os.remove(hook)
        self.assertIn("compacted; restore with", self.hive("compact", "--apply", SPEC, "--body-file", body).stdout)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertTrue(self.git("log", "-1", "--format=%B").startswith("hive compact %s" % SPEC))
        self.assertIn("already compacted", self.hive("compact", "--apply", SPEC, "--body-file", body).stdout)

    def test_apply_refuses_what_analyze_would_not_list(self):
        import datetime
        body = self.committed_root(closed=datetime.date.today().isoformat())
        r = self.run_hive("compact", "--apply", SPEC, "--body-file", body)
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("not more than --days 30", r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.root, REL, "requirements.md")))

    def test_analyze_skips_an_invalid_closed_date(self):
        self.hive("spec", "close", SPEC)
        self.hive("spec", "set", SPEC, "Closed", "2026-02-30")
        data = json.loads(self.hive("compact", "--analyze", "--json").stdout)["data"]
        self.assertEqual(data["specs"], [])
        self.assertEqual([(r["spec"], r["why"]) for r in data["skipped"]],
                         [(SPEC, "%s has invalid Closed date 2026-02-30" % SPEC)])
        body = os.path.join(self.root, ".body")
        write(body, "Summary.\n")
        r = self.run_hive("compact", "--apply", SPEC, "--body-file", body)
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("invalid Closed date", r.stderr)
