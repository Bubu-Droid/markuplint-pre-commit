"""End-to-end test: installs the hook with pre-commit and runs it.

Needs network access and Node.js 24 or later. It tests the last commit plus
any uncommitted changes to tracked files.
"""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent


def pre_commit(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pre_commit", *args],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )


def run_hook(filename: str) -> subprocess.CompletedProcess[str]:
    path = f"tests/fixtures/{filename}"
    return pre_commit(
        "try-repo", ".", "markuplint", "--verbose", "--files", path
    )


class HookTest(unittest.TestCase):
    def test_manifest_is_valid(self) -> None:
        result = pre_commit("validate-manifest", ".pre-commit-hooks.yaml")
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_valid_file_passes(self) -> None:
        result = run_hook("valid.html")
        self.assertEqual(result.returncode, 0, result.stdout)
        # Without this, a skipped file would look like a pass.
        self.assertIn("1 file checked", result.stdout)

    def test_invalid_file_fails(self) -> None:
        result = run_hook("invalid.html")
        self.assertEqual(result.returncode, 1, result.stdout)
        # Without this, a failed install would look like a lint error.
        self.assertIn("id-duplication", result.stdout)


if __name__ == "__main__":
    _ = unittest.main()
