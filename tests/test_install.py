"""install.sh puts a working `hive` on PATH, edits nothing it was not asked to, and reruns as a no-op."""

import os
import subprocess
import tempfile
import unittest

from tests.test_smoke import REPO


class Install(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.env = {"HOME": self.home, "PATH": "/usr/bin:/bin"}

    def tearDown(self):
        subprocess.run(["rm", "-rf", self.home], check=True)

    def install(self, *args):
        return subprocess.run(["sh", os.path.join(REPO, "install.sh")] + list(args), env=self.env,
                              capture_output=True, text=True, cwd=self.home)

    def test_install_then_rerun(self):
        r = self.install()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.rstrip().endswith("next: hive init"))
        self.assertIn("is not on PATH", r.stdout)
        hive = os.path.join(self.home, ".local", "bin", "hive")
        self.assertEqual(subprocess.run([hive, "guide", "spec"], env=self.env, capture_output=True).returncode, 0)
        self.assertEqual(sorted(os.listdir(self.home)), [".local"])
        self.assertIn("the install changed nothing", self.install().stdout)

    def test_dry_run_and_shell_rc(self):
        rc = os.path.join(self.home, ".profile")
        r = self.install("--dry-run", "--shell-rc", rc)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(os.listdir(self.home), [])
        self.install("--shell-rc", rc)
        self.install("--shell-rc", rc)
        with open(rc) as f:
            self.assertEqual(f.read().count("# >>> hivemind >>>"), 1)

    def test_unrelated_prefix_is_kept(self):
        prefix = os.path.join(self.home, "data")
        os.makedirs(os.path.join(prefix, "keep"))
        os.makedirs(prefix + ".new")
        r = self.install("--prefix", prefix)
        self.assertEqual(r.returncode, 2)
        self.assertIn("next:", r.stderr)
        self.assertEqual(os.listdir(prefix), ["keep"])
        self.assertTrue(os.path.isdir(prefix + ".new"))
        os.rmdir(os.path.join(prefix, "keep"))
        self.assertEqual(self.install("--prefix", prefix).returncode, 0)
        self.assertTrue(os.path.isfile(os.path.join(prefix, ".hive-install")))
        self.assertEqual(self.install("--prefix", prefix).returncode, 0)
        self.assertEqual(sorted(os.listdir(self.home)), [".local", "data", "data.new"])

    def test_shell_rc_quotes_bin_dir(self):
        rc, bin_dir = os.path.join(self.home, ".profile"), os.path.join(self.home, "it's $(touch pwned)")
        self.assertEqual(self.install("--bin-dir", bin_dir, "--shell-rc", rc).returncode, 0)
        r = subprocess.run(["sh", "-c", '. "$1"; printf %s "$PATH"', "sh", rc], env=self.env, capture_output=True,
                           text=True, cwd=self.home)
        self.assertEqual(r.stdout.split(":")[0], bin_dir)
        self.assertFalse(os.path.exists(os.path.join(self.home, "pwned")))

    def test_setup_output_follows_install_summary(self):
        self.install()
        out = self.install("--setup", "agents-md").stdout
        self.assertLess(out.index("the install changed nothing"), out.index("AGENTS.md"))

    def test_prefix_inside_source_is_refused(self):
        self.assertEqual(self.install("--prefix", os.path.join(REPO, "x")).returncode, 2)


if __name__ == "__main__":
    unittest.main()
