"""`hive init` (fresh and --upgrade from a services/ root) and `hive setup`."""

import json
import os
import subprocess
import tempfile
import unittest

from tests.test_contract import Fixture
from tests.test_smoke import HIVE, REPO, SPEC, write

READS = [["learn", "list", "--json"], ["lex", "list", "--comb", "demo", "--json"],
         ["decision", "list", "--comb", "demo", "--json"], ["spec", "progress", SPEC], ["comb", "list"]]


class TempHome(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home")
        os.makedirs(self.home)
        self.env = dict(os.environ, HOME=self.home, GIT_CONFIG_NOSYSTEM="1")
        self.env.pop("HIVEMIND_ROOT", None)

    def tearDown(self):
        self.tmp.cleanup()

    def hive(self, *args, code=0, cwd=None):
        r = subprocess.run([HIVE, *args], env=self.env, capture_output=True, text=True, cwd=cwd,
                           stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, code, "hive %s\nstdout:\n%s\nstderr:\n%s" % (" ".join(args), r.stdout, r.stderr))
        return r

    def git_log(self, root):
        return subprocess.run(["git", "-C", root, "log", "--format=%s"], env=self.env, capture_output=True,
                              text=True).stdout.splitlines()


class Init(TempHome):
    def test_init_is_idempotent(self):
        root = os.path.join(self.tmp.name, "root")
        self.hive("init", "--root", root)
        for rel in ("combs", "workflow", "registry.jsonl", ".git"):
            self.assertTrue(os.path.exists(os.path.join(root, rel)), rel)
        with open(os.path.join(root, ".gitattributes")) as f:
            self.assertIn("*.jsonl merge=union", f.read())
        self.assertEqual(self.git_log(root), ["hive init"])
        r = self.hive("init", "--root", root, "--json")
        self.assertTrue(json.loads(r.stdout)["data"]["unchanged"])
        self.assertEqual(self.git_log(root), ["hive init"])
        self.assertEqual(subprocess.run(["git", "-C", root, "status", "--porcelain"], capture_output=True,
                                        text=True).stdout, "")

    def test_retry_commits_after_a_failed_commit(self):
        root = os.path.join(self.tmp.name, "root")
        subprocess.run(["git", "init", "-q", root], check=True)
        hook = os.path.join(root, ".git", "hooks", "pre-commit")
        write(hook, "#!/bin/sh\nexit 1\n")
        os.chmod(hook, 0o755)
        self.hive("init", "--root", root, code=1)
        os.unlink(hook)
        self.assertIn("commit registry.jsonl", self.hive("init", "--root", root).stdout)
        self.assertEqual(self.git_log(root), ["hive init"])
        self.assertIn("unchanged", self.hive("init", "--root", root).stdout)

    def test_dry_run_writes_nothing(self):
        root = os.path.join(self.tmp.name, "root")
        self.assertIn("would git init", self.hive("init", "--root", root, "--dry-run").stdout)
        self.assertFalse(os.path.exists(root))


class Upgrade(Fixture):
    """The contract fixture, turned back into a root as it was before the rename."""

    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.root, ".home")
        os.makedirs(self.home)
        self.env.update(HOME=self.home, GIT_CONFIG_NOSYSTEM="1")
        os.rename(os.path.join(self.root, "combs"), os.path.join(self.root, "services"))
        reg = os.path.join(self.root, "registry.jsonl")
        with open(reg) as f:
            rows = [json.loads(l) for l in f if l.strip()]
        write(reg, "".join(json.dumps({("service" if k == "comb" else k): v for k, v in r.items()}) + "\n"
                           for r in rows))
        self.hive("index")

    def reads(self):
        return [self.hive(*argv).stdout.replace("services/", "combs/") for argv in READS]

    def test_old_root_still_reads_and_writes_old_form(self):
        self.assertIn("demo", self.hive("prime", "demo").stdout)
        r = self.hive("comb", "set", "demo", "purpose", "changed")
        self.assertIn("hive init --upgrade --dry-run", r.stderr)
        with open(os.path.join(self.root, "registry.jsonl")) as f:
            self.assertIn('"service": "demo"', f.read())
        self.hive("init", code=5)

    def test_upgrade_dry_run_lists_moves_and_writes_nothing(self):
        before = self.snapshot()
        out = self.hive("init", "--upgrade", "--dry-run").stdout
        self.assertIn("would move services/demo/ -> combs/demo/", out)
        self.assertIn("would move services/other/ -> combs/other/", out)
        self.assertIn("would rewrite registry.jsonl", out)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(os.path.exists(os.path.join(self.root, ".git")))

    def test_upgrade_keeps_every_id(self):
        before = self.reads()
        with open(os.path.join(self.root, "ids.json")) as f:
            ids = f.read()
        self.hive("init", "--upgrade")
        self.assertFalse(os.path.exists(os.path.join(self.root, "services")))
        self.assertEqual(self.reads(), before)
        self.assertIn("← NEXT", self.hive("spec", "progress", SPEC).stdout)
        with open(os.path.join(self.root, "ids.json")) as f:
            self.assertEqual(f.read(), ids)
        with open(os.path.join(self.root, "registry.jsonl")) as f:
            self.assertIn('"comb": "demo"', f.read())
        self.hive("index", "--check")
        self.assertEqual(len(subprocess.run(["git", "-C", self.root, "log", "--format=%s"], capture_output=True,
                                            text=True).stdout.splitlines()), 2)
        self.assertIn("unchanged", self.hive("init", "--upgrade").stdout)
        r = self.hive("comb", "set", "demo", "purpose", "changed")
        self.assertNotIn("--upgrade", r.stderr)

    def test_upgrade_imports_a_table_only_registry(self):
        os.unlink(os.path.join(self.root, "registry.jsonl"))
        self.hive("init", "--upgrade")
        with open(os.path.join(self.root, "registry.jsonl")) as f:
            self.assertEqual(sorted(json.loads(l)["comb"] for l in f), ["demo"])
        self.hive("index", "--check")

    def test_upgrade_refuses_a_table_row_it_cannot_import(self):
        os.unlink(os.path.join(self.root, "registry.jsonl"))
        with open(os.path.join(self.root, "index.md"), "a") as f:
            f.write("| [`odd`](./services/odd/) | no backticks | x | y | z |\n")
        before = self.snapshot()
        r = self.hive("init", "--upgrade", code=5)
        self.assertIn("no backticks", r.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_upgrade_keeps_unknown_fields_and_sees_hand_edits(self):
        reg, idx = os.path.join(self.root, "registry.jsonl"), os.path.join(self.root, "index.md")
        with open(reg) as f:
            rows = [json.loads(l) for l in f]
        rows[0]["legacy-extra"] = "kept"
        write(reg, "".join(json.dumps(r) + "\n" for r in rows))
        self.hive("index")
        with open(idx) as f:
            text = f.read()
        write(idx, text.replace(" | %s | " % rows[0]["purpose"], " | hand edit | ", 1))
        r = self.hive("init", "--upgrade")
        self.assertIn("index.md was edited by hand", r.stdout)
        with open(idx) as f:
            self.assertIn("hand edit", f.read())
        with open(reg) as f:
            self.assertIn('"legacy-extra": "kept"', f.read())

    def test_upgrade_retry_commits_after_a_failed_commit(self):
        git = lambda *a: subprocess.run(["git", "-C", self.root, *a], env=self.env, capture_output=True, text=True)
        git("init", "-q")
        git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "before")
        hook = os.path.join(self.root, ".git", "hooks", "pre-commit")
        write(hook, "#!/bin/sh\nexit 1\n")
        os.chmod(hook, 0o755)
        self.assertEqual(self.run_hive("init", "--upgrade").returncode, 1)
        os.unlink(hook)
        out = self.hive("init", "--upgrade").stdout
        self.assertNotIn("unchanged", out)
        self.assertEqual(git("ls-tree", "--name-only", "HEAD", "--", "services").stdout, "")
        self.assertEqual([l for l in git("status", "--porcelain").stdout.splitlines() if ".hive.lock" not in l], [])
        self.assertIn("unchanged", self.hive("init", "--upgrade").stdout)


class Setup(TempHome):
    def test_snippet_is_short(self):
        with open(os.path.join(REPO, "agents", "snippet.md")) as f:
            text = f.read()
        self.assertLessEqual(len(text.splitlines()), 15)
        for want in ("hive prime", "hive --help"):
            self.assertIn(want, text)

    def test_readme_quotes_the_snippet(self):
        with open(os.path.join(REPO, "agents", "snippet.md")) as f:
            snippet = f.read().strip()
        with open(os.path.join(REPO, "README.md")) as f:
            self.assertIn(snippet, f.read())

    def test_claude_keeps_outside_text_and_other_keys(self):
        cwd = os.path.join(self.tmp.name, "proj")
        write(os.path.join(cwd, "CLAUDE.md"), "# Mine\n\nkeep me\n")
        settings = os.path.join(cwd, ".claude", "settings.json")
        write(settings, json.dumps({"model": "x", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "a"}]}]}}))
        self.hive("setup", "claude", "--check", cwd=cwd, code=3)
        self.hive("setup", "claude", cwd=cwd)
        with open(os.path.join(cwd, "CLAUDE.md")) as f:
            md = f.read()
        self.assertTrue(md.startswith("# Mine\n\nkeep me\n\n<!-- hivemind:begin v=1 sha="))
        with open(settings) as f:
            data = json.load(f)
        self.assertEqual(data["model"], "x")
        self.assertEqual(data["hooks"]["Stop"], [{"hooks": [{"type": "command", "command": "a"}]}])
        self.assertEqual(data["hooks"]["SessionStart"], [{"hooks": [{"type": "command", "command": "hive prime --hook"}]}])
        self.assertIn("unchanged", self.hive("setup", "claude", cwd=cwd).stdout)
        self.hive("setup", "claude", "--check", cwd=cwd)

        write(os.path.join(cwd, "CLAUDE.md"), md.replace("sha=", "sha=0") + "after\n")
        r = self.hive("setup", "claude", "--check", cwd=cwd, code=5)
        self.assertIn("next: hive setup claude", r.stderr)
        self.hive("setup", "claude", cwd=cwd)
        with open(os.path.join(cwd, "CLAUDE.md")) as f:
            self.assertEqual(f.read(), md + "after\n")

    def test_blank_settings_gets_the_hook(self):
        cwd = os.path.join(self.tmp.name, "proj")
        settings = os.path.join(cwd, ".claude", "settings.json")
        write(settings, "\n")
        self.hive("setup", "claude", cwd=cwd)
        with open(settings) as f:
            self.assertIn("SessionStart", json.load(f)["hooks"])

    def test_missing_end_marker_is_refused(self):
        path = os.path.join(self.tmp.name, "AGENTS.md")
        self.hive("setup", "agents-md", "--file", path)
        with open(path) as f:
            broken = f.read().replace("<!-- hivemind:end -->", "") + "user text\n"
        write(path, broken)
        for argv in ([], ["--check"]):
            r = self.hive("setup", "agents-md", "--file", path, *argv, code=5)
            self.assertIn("hivemind:end", r.stderr)
        with open(path) as f:
            self.assertEqual(f.read(), broken)

    def test_codex_global_and_agents_md_file(self):
        self.hive("setup", "codex", "--global")
        self.assertTrue(os.path.isfile(os.path.join(self.home, ".codex", "AGENTS.md")))
        path = os.path.join(self.tmp.name, "docs", "AGENTS.md")
        write(path, "before\n")
        self.hive("setup", "agents-md", "--file", path, "--dry-run")
        with open(path) as f:
            self.assertEqual(f.read(), "before\n")
        self.hive("setup", "agents-md", "--file", path)
        self.hive("setup", "agents-md", "--file", path, "--check")


if __name__ == "__main__":
    unittest.main()
