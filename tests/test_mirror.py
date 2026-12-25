"""Unit tests for mirror.py. They use no network, git remote or GitHub."""

import contextlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import override
from unittest.mock import patch

from packaging.version import Version

import mirror

ROOT = Path(__file__).parent.parent


def versions(*numbers: str) -> set[Version]:
    return {Version(number) for number in numbers}


class ParseVersionTest(unittest.TestCase):
    def test_accepts_versions_with_and_without_v(self) -> None:
        self.assertEqual(mirror.parse_version("v1.2.3"), Version("1.2.3"))
        self.assertEqual(mirror.parse_version("1.2.3"), Version("1.2.3"))

    def test_rejects_anything_else(self) -> None:
        for value in ["v1.2.3-beta.1", "v1.2", "latest", "", "v1.2.3; ls"]:
            with self.subTest(value), self.assertRaises(ValueError):
                _ = mirror.parse_version(value)


class FetchStableVersionsTest(unittest.TestCase):
    def test_ignores_prereleases(self) -> None:
        body = io.BytesIO(b'{"versions": {"1.2.3": {}, "2.0.0-alpha.1": {}}}')
        with patch("mirror.urllib.request.urlopen", return_value=body):
            found = mirror.fetch_stable_versions("markuplint")
        self.assertEqual(found, versions("1.2.3"))


class ResolvePluginVersionTest(unittest.TestCase):
    def resolve(self, version: str, published: set[Version]) -> Version:
        with patch("mirror.fetch_stable_versions", return_value=published):
            return mirror.resolve_plugin_version("plugin", Version(version))

    def test_uses_the_same_version_when_published(self) -> None:
        published = versions("5.9.0", "5.10.0", "5.11.0")
        self.assertEqual(self.resolve("5.10.0", published), Version("5.10.0"))

    def test_falls_back_to_the_newest_older_version(self) -> None:
        published = versions("5.9.0", "5.10.0", "5.12.0")
        self.assertEqual(self.resolve("5.11.0", published), Version("5.10.0"))

    def test_does_not_use_another_major_version(self) -> None:
        with self.assertRaises(ValueError):
            _ = self.resolve("5.0.0", versions("4.9.0"))


class UpdateVersionInFilesTest(unittest.TestCase):
    """Runs on copies of the real files, so reformatting them is covered."""

    @override
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        for path in [mirror.HOOKS_PATH, mirror.README_PATH]:
            _ = shutil.copy(ROOT / path, directory.name)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(directory.name)

    def test_updates_every_version(self) -> None:
        # The plugins have no 9.8.7, so they should get 9.8.0.
        with patch(
            "mirror.fetch_stable_versions", return_value=versions("9.8.0")
        ):
            mirror.update_version_in_files(Version("9.8.7"))

        hooks = mirror.HOOKS_PATH.read_text()
        readme = mirror.README_PATH.read_text()
        self.assertIn('"markuplint@9.8.7"', hooks)
        self.assertIn("rev: v9.8.7", readme)
        self.assertIn('rev = "v9.8.7"', readme)
        self.assertIn("- markuplint@9.8.7", readme)
        self.assertIn("@markuplint/vue-parser@9.8.0", readme)
        self.assertIn("@markuplint/vue-spec@9.8.0", readme)
        # No old version may be left behind.
        self.assertNotRegex(hooks + readme, r"[@v](?!9\.8\.[07])\d+\.\d+\.\d+")

    def test_changes_nothing_when_a_version_is_missing(self) -> None:
        _ = mirror.README_PATH.write_text("no versions here")
        hooks = mirror.HOOKS_PATH.read_text()

        with self.assertRaises(ValueError):
            mirror.update_version_in_files(Version("9.8.7"))

        self.assertEqual(mirror.HOOKS_PATH.read_text(), hooks)


class MainTest(unittest.TestCase):
    """Checks which commands main() would run, without running them."""

    def run_main(
        self, version: str, *, tag: bool, release: bool
    ) -> list[tuple[str, ...]]:
        with (
            patch("sys.argv", ["mirror.py", version]),
            patch(
                "mirror.fetch_stable_versions",
                return_value=versions("1.2.7", "1.2.8"),
            ),
            patch("mirror.ref_exists", return_value=tag),
            patch("mirror.release_exists", return_value=release),
            patch("mirror.update_version_in_files"),
            patch("mirror.has_staged_changes", return_value=True),
            patch("mirror.run") as run,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            mirror.main()
        return [call.args for call in run.call_args_list]

    def test_new_latest_version(self) -> None:
        commands = self.run_main("v1.2.8", tag=False, release=False)

        self.assertIn(("git", "tag", "v1.2.8"), commands)
        self.assertIn(
            ("git", "push", "origin", "HEAD:refs/heads/main"), commands
        )
        self.assertIn(("git", "push", "origin", "refs/tags/v1.2.8"), commands)
        self.assertEqual(
            commands[-1][:4], ("gh", "release", "create", "v1.2.8")
        )
        self.assertEqual(commands[-1][-1], "--latest")

    def test_hook_is_tested_after_commit_and_before_tag_and_push(self) -> None:
        commands = self.run_main("v1.2.8", tag=False, release=False)

        steps = [command[:2] for command in commands if command[0] == "git"]
        self.assertEqual(
            steps,
            [
                ("git", "add"),
                ("git", "commit"),
                ("git", "tag"),
                ("git", "push"),
                ("git", "push"),
            ],
        )
        self.assertEqual(commands[2][-1], "tests.test_hook")

    def test_old_version_does_not_change_main(self) -> None:
        commands = self.run_main("v1.2.7", tag=False, release=False)

        self.assertNotIn(
            ("git", "push", "origin", "HEAD:refs/heads/main"), commands
        )
        self.assertIn(("git", "push", "origin", "refs/tags/v1.2.7"), commands)
        self.assertEqual(commands[-1][-1], "--latest=false")

    def test_existing_tag_only_creates_the_release(self) -> None:
        commands = self.run_main("v1.2.8", tag=True, release=False)

        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0][:3], ("gh", "release", "create"))

    def test_existing_release_is_only_marked_as_latest(self) -> None:
        self.assertEqual(
            self.run_main("v1.2.8", tag=True, release=True),
            [("gh", "release", "edit", "v1.2.8", "--latest")],
        )
        self.assertEqual(self.run_main("v1.2.7", tag=True, release=True), [])

    def test_unpublished_version_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "not published"):
            _ = self.run_main("v9.9.9", tag=False, release=False)


if __name__ == "__main__":
    _ = unittest.main()
