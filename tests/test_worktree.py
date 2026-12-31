"""`hive worktree add|check|retire` against temp git repos, and inspect's registry-path code pointers."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tests.test_contract import Fixture
from tests.test_smoke import REPO, SPEC, write

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.com", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


class Worktree(Fixture):
    def setUp(self):
        super().setUp()
        self.git_tmp = tempfile.TemporaryDirectory()
        base = self.git_tmp.name
        # A PATH holding git and python3 but no gh, so the merge check falls back to merge-base.
        self.bin = os.path.join(base, "bin")
        os.makedirs(self.bin)
        os.symlink(shutil.which("git"), os.path.join(self.bin, "git"))
        os.symlink(sys.executable, os.path.join(self.bin, "python3"))
        self.env.update(GIT_ENV, PATH=self.bin + ":/usr/bin:/bin")
        self.origin = os.path.join(base, "origin.git")
        self.repo = os.path.join(base, "ws", "demo")
        self.git(base, "init", "-q", "--bare", "-b", "main", self.origin)
        self.git(base, "clone", "-q", self.origin, self.repo)
        write(os.path.join(self.repo, "parser.py"), "def parse_line():\n    pass\n")
        self.git(self.repo, "add", ".")
        self.git(self.repo, "commit", "-qm", "init")
        self.git(self.repo, "push", "-q", "origin", "HEAD:main")
        self.git(self.repo, "remote", "set-head", "origin", "main")

    def tearDown(self):
        self.git_tmp.cleanup()
        super().tearDown()

    def git(self, cwd, *args):
        r = subprocess.run(["git"] + list(args), cwd=cwd, env=dict(os.environ, **GIT_ENV), capture_output=True,
                           text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def add(self):
        self.hive("worktree", "add", SPEC, "--repo", self.repo)
        path = os.path.join(os.path.dirname(self.repo), "worktrees", "demo-2026-01-01-smoke")
        self.assertTrue(os.path.isdir(path))
        self.assertIn("2026-01-01-smoke @ %s" % path, self.hive("spec", "show", SPEC, "Worktree").stdout)
        return path

    def commit(self, path, name="feature.py"):
        write(os.path.join(path, name), "x = 1\n")
        self.git(path, "add", name)
        self.git(path, "commit", "-qm", "work on " + name)

    def test_add_reuses_and_check_reports(self):
        path = self.add()
        self.assertIn("reusing", self.hive("worktree", "add", SPEC, "--repo", self.repo).stdout)
        self.commit(path)
        rows = self.envelope(self.hive("worktree", "check", SPEC, "--json"))["worktrees"]
        self.assertEqual(rows[0]["branch"], "2026-01-01-smoke")
        self.assertEqual(len(rows[0]["commits"]), 1)
        self.assertEqual(rows[0]["behind"], 0)
        self.assertEqual(rows[0]["dirty"], [])

    def test_retire_refuses_dirty_and_unmerged(self):
        path = self.add()
        write(os.path.join(path, "scratch.txt"), "uncommitted\n")
        r = self.run_hive("worktree", "retire", SPEC)
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("uncommitted", r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(path, "scratch.txt")))
        os.remove(os.path.join(path, "scratch.txt"))
        self.commit(path)
        r = self.run_hive("worktree", "retire", SPEC)
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("not merged", r.stderr)
        self.assertTrue(os.path.isdir(path))
        self.assertNotIn("removed", self.hive("spec", "show", SPEC, "Worktree").stdout)

    def test_retire_removes_a_merged_clean_tree_and_stamps(self):
        path = self.add()
        self.commit(path)
        self.git(path, "push", "-q", "origin", "HEAD:main")
        self.hive("worktree", "retire", SPEC, "--dry-run")
        self.assertTrue(os.path.isdir(path))
        self.hive("worktree", "retire", SPEC)
        self.assertFalse(os.path.exists(path))
        self.assertRegex(self.hive("spec", "show", SPEC, "Worktree").stdout, r"^removed 20\d\d-\d\d-\d\d\n$")
        self.assertIn("unchanged", self.hive("worktree", "retire", SPEC).stdout)

    def test_gh_merged_at_head_counts_for_a_squash_merge(self):
        path = self.add()
        self.commit(path)
        head = self.git(path, "rev-parse", "HEAD")
        gh = os.path.join(self.bin, "gh")
        write(gh, "#!/bin/sh\necho '{\"state\": \"MERGED\", \"headRefOid\": \"%s\"}'\n" % head)
        os.chmod(gh, 0o755)
        self.commit(path, "after.py")  # a commit after the merge would be lost: refuse
        self.assertEqual(self.run_hive("worktree", "retire", SPEC).returncode, 5)
        self.git(path, "reset", "-q", "--hard", head)
        self.hive("worktree", "retire", SPEC)
        self.assertFalse(os.path.exists(path))

    def test_sweep_covers_closed_specs_only(self):
        path = self.add()
        self.hive("worktree", "retire", "--sweep")
        self.assertTrue(os.path.isdir(path))  # the spec is open
        self.hive("spec", "close", SPEC)
        self.hive("worktree", "retire", "--sweep")
        self.assertFalse(os.path.exists(path))

    def test_retire_keeps_a_path_absent_on_this_host(self):
        path = self.add()
        self.commit(path)
        self.git(path, "push", "-q", "origin", "HEAD:main")
        other = "other @ /nonexistent/elsewhere/demo-other"
        self.hive("spec", "set", SPEC, "Worktree", "2026-01-01-smoke @ %s; %s" % (path, other))
        self.assertIn("kept /nonexistent/elsewhere/demo-other", self.hive("worktree", "retire", SPEC).stdout)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.hive("spec", "show", SPEC, "Worktree").stdout.strip(), other)

    def test_retire_stamps_each_removal_when_a_later_one_fails(self):
        path = self.add()
        second = os.path.join(os.path.dirname(path), "demo-second")
        self.git(self.repo, "worktree", "add", "-q", "-b", "second", second, "origin/main")
        self.git(self.repo, "worktree", "lock", second)
        self.hive("spec", "set", SPEC, "Worktree", "2026-01-01-smoke @ %s; second @ %s" % (path, second))
        r = self.run_hive("worktree", "retire", SPEC)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("removed %s first" % path, r.stderr)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.hive("spec", "show", SPEC, "Worktree").stdout.strip(), "second @ %s" % second)

    def test_retire_refuses_when_status_fails(self):
        path = self.add()
        index = self.git(path, "rev-parse", "--path-format=absolute", "--git-path", "index")
        write(index, "garbage")
        r = self.run_hive("worktree", "retire", SPEC)
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("git status failed", r.stderr)
        self.assertTrue(os.path.isdir(path))

    def test_failed_fetch_is_not_merge_evidence_and_dry_run_skips_fetch(self):
        path = self.add()
        self.commit(path)
        self.git(path, "push", "-q", "origin", "HEAD:main")
        self.git(self.repo, "remote", "set-url", "origin", os.path.join(self.git_tmp.name, "gone.git"))
        r = self.run_hive("worktree", "retire", SPEC, "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("would remove %s" % path, r.stdout)
        self.assertIn("dry run: no fetch", r.stdout)
        r = self.run_hive("worktree", "retire", SPEC)
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("git fetch failed", r.stderr)
        self.assertTrue(os.path.isdir(path))

    def test_add_refuses_a_header_path_that_is_not_its_worktree(self):
        stray = os.path.join(self.git_tmp.name, "stray")
        os.makedirs(stray)
        self.hive("spec", "set", SPEC, "Worktree", "2026-01-01-smoke @ %s" % stray)
        r = self.run_hive("worktree", "add", SPEC, "--repo", self.repo)
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("not the top of a git worktree", r.stderr)

    def test_add_stamps_a_worktree_an_earlier_add_left_unstamped(self):
        path = os.path.join(os.path.dirname(self.repo), "worktrees", "demo-2026-01-01-smoke")
        self.git(self.repo, "worktree", "add", "-q", "-b", "2026-01-01-smoke", path, "origin/main")
        self.add()

    def test_add_cuts_from_the_default_branch_origin_reports(self):
        self.git(self.repo, "push", "-q", "origin", "HEAD:trunk")
        self.commit(self.repo, "trunk.py")
        self.git(self.repo, "push", "-q", "origin", "HEAD:trunk")
        self.git(self.repo, "reset", "-q", "--hard", "origin/main")
        self.git(self.origin, "symbolic-ref", "HEAD", "refs/heads/trunk")  # local origin/HEAD still says main
        path = self.add()
        self.assertTrue(os.path.isfile(os.path.join(path, "trunk.py")))

    def test_inspect_dry_run_does_not_fetch(self):
        self.hive("comb", "set", "demo", "workspace", self.repo)
        sha = self.git(self.repo, "rev-parse", "--short", "HEAD")
        write(os.path.join(self.root, "combs", "demo", "overview.md"),
              "---\nlast-verified: 2020-01-01\npackages:\n  demo: %s\n---\n# demo\n" % sha)
        other = os.path.join(self.git_tmp.name, "other")
        self.git(self.git_tmp.name, "clone", "-q", self.origin, other)
        self.commit(other)
        self.git(other, "push", "-q", "origin", "HEAD:main")
        args = ("inspect", "--comb", "demo", "--drift", "--no-refs", "--json")
        moved = lambda r: [f for f in self.envelope(r)
                           if f["check"] == 5 and "moved" in f["finding"]]
        self.assertEqual(moved(self.hive(*args, "--dry-run")), [])
        self.assertEqual(len(moved(self.hive(*args))), 1)

    def test_never_forces(self):
        with open(os.path.join(REPO, "bin", "hive_cli", "worktree.py"), encoding="utf-8") as f:
            self.assertNotIn("--force", f.read())

    def test_inspect_resolves_pointers_in_the_registry_workspace(self):
        self.hive("comb", "set", "demo", "workspace", self.repo)
        with open(os.path.join(self.root, "combs", "demo", "overview.md"), "a", encoding="utf-8") as f:
            f.write("\nSee `parser.py` and `parse_line`, not `gone_symbol`.\n")
        found = self.envelope(self.hive("inspect", "--comb", "demo", "--json"))
        refs = [f.get("ref") for f in found if f["check"] == "dangling-ref"]
        self.assertEqual(refs, ["gone_symbol"])
        self.assertFalse([f for f in found if f["check"] == "dangling-ref-skipped"])

    def test_drift_compares_the_stamp_with_origin_default(self):
        self.hive("comb", "set", "demo", "workspace", self.repo)
        sha = self.git(self.repo, "rev-parse", "--short", "HEAD")
        write(os.path.join(self.root, "combs", "demo", "overview.md"),
              "---\nlast-verified: 2020-01-01\npackages:\n  demo: %s\n---\n# demo\n" % sha)
        self.commit(self.repo)
        self.git(self.repo, "push", "-q", "origin", "HEAD:main")
        found = self.envelope(self.hive("inspect", "--comb", "demo", "--drift", "--no-refs", "--json"))
        self.assertIn("demo moved 1 commit(s) past %s" % sha, [f["finding"].split(";")[0] for f in found])


class InspectGit(unittest.TestCase):
    def test_a_git_timeout_is_a_failed_call_not_a_crash(self):
        sys.path.insert(0, os.path.join(REPO, "bin"))
        from hive_cli import garden
        with mock.patch.object(garden.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 180)):
            self.assertEqual(garden._git("-C", ".", "fetch", "-q", "origin"), (124, ""))
