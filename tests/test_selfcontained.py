"""The repo ships only the CLI and its text, and none of it points at anything outside the repo."""

import os
import re
import subprocess
import unittest

from tests.test_smoke import REPO

LEAKS = re.compile(r"nopany|/code-review|\bExplore\b|\bretro\b|hive-(seed|prime|spec|grill|ship|sync)|workplace|"
                   r"rishinopany|Rishi")
# The project's own public address is the one owner reference the repo may carry.
OWN_REPO = "github.com/rishinopany/hivemind"
# CHANGELOG.md may name what the release replaced; this file has to spell the pattern out.
EXEMPT = {"CHANGELOG.md", os.path.join("tests", "test_selfcontained.py")}
TOP_LEVEL = {"assets", "bin", "schema", "templates", "guides", "agents", "install.sh", "tests", "README.md",
             "CHANGELOG.md", "LICENSE", ".gitignore"}
BINARY_MAGIC = (b"\x7fELF", b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe",
                b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")


def repo_files():
    """Tracked and untracked files git does not ignore; a plain walk when the tree is not a git checkout."""
    try:
        out = subprocess.run(["git", "-C", REPO, "ls-files", "-co", "--exclude-standard", "-z"],
                             capture_output=True, check=True).stdout.decode("utf-8")
        return sorted(f for f in out.split("\0") if f and os.path.isfile(os.path.join(REPO, f)))
    except (OSError, subprocess.CalledProcessError):
        files = []
        for d, dirs, names in os.walk(REPO):
            dirs[:] = [x for x in dirs if x not in (".git", "__pycache__")]
            files += [os.path.relpath(os.path.join(d, n), REPO) for n in names
                      if n not in (".git", ".DS_Store") and not n.endswith(".pyc")]
        return sorted(files)


class SelfContained(unittest.TestCase):
    def test_no_reference_outside_the_repo(self):
        hits = []
        for f in repo_files():
            if f in EXEMPT:
                continue
            with open(os.path.join(REPO, f), encoding="utf-8", errors="replace") as fh:
                hits += ["%s:%d: %s" % (f, n, line.strip()) for n, line in enumerate(fh, 1) if LEAKS.search(line.replace(OWN_REPO, ""))]
        self.assertEqual(hits, [], "\n".join(hits))

    def test_only_the_release_layout_ships(self):
        files = repo_files()
        self.assertLessEqual({f.split(os.sep, 1)[0] for f in files}, TOP_LEVEL)
        binaries = []
        for f in files:
            with open(os.path.join(REPO, f), "rb") as fh:
                if fh.read(4).startswith(BINARY_MAGIC):
                    binaries.append(f)
        self.assertEqual(binaries, [])


if __name__ == "__main__":
    unittest.main()
