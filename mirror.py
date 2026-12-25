# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "packaging",
#     "pre-commit",
# ]
# ///
#
# Adapted from https://github.com/tombi-toml/tombi-pre-commit
# Copyright (c) 2025 tombi-toml, MIT License (same permission text as in LICENSE).
"""Mirror a markuplint release: update the pinned versions, test, tag and release.

This pushes to origin and creates a GitHub release, so it is meant to run in CI.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from http.client import HTTPResponse
from pathlib import Path
from typing import cast

from packaging.version import Version

NPM_REGISTRY_URL = "https://registry.npmjs.org"
MARKUPLINT_RELEASE_URL_BASE = (
    "https://github.com/markuplint/markuplint/releases/tag"
)

HOOKS_PATH = Path(".pre-commit-hooks.yaml")
README_PATH = Path("README.md")

VERSION_PATTERN = r"\d+\.\d+\.\d+"


class Args(argparse.Namespace):
    """Tells type checkers which arguments the parser returns."""

    version: str = ""


def main() -> None:
    parser = argparse.ArgumentParser()
    _ = parser.add_argument(
        "version", help="markuplint version to mirror, for example v5.11.0"
    )
    args = parser.parse_args(namespace=Args())

    version = parse_version(args.version)
    tag_name = f"v{version}"
    print(f"Version to mirror: {tag_name}")

    published = fetch_stable_versions("markuplint")
    if version not in published:
        raise ValueError(f"markuplint {version} is not published on npm")
    is_latest = version == max(published)
    latest_option = "--latest" if is_latest else "--latest=false"

    tag_exists = ref_exists(f"refs/tags/{tag_name}")
    if tag_exists and release_exists(tag_name):
        print(f"Tag and release {tag_name} already exist.")
        if is_latest:
            run("gh", "release", "edit", tag_name, "--latest")
        return

    if tag_exists:
        print(f"Tag {tag_name} already exists. Creating only the release.")
    else:
        commit_and_tag(version, tag_name, push_main=is_latest)

    run(
        "gh",
        "release",
        "create",
        tag_name,
        "--title",
        tag_name,
        "--notes",
        f"Mirrors [markuplint {tag_name}]({MARKUPLINT_RELEASE_URL_BASE}/{tag_name}).",
        "--generate-notes",
        "--verify-tag",
        latest_option,
    )


def parse_version(value: str) -> Version:
    """Accept `1.2.3` or `v1.2.3`, and nothing else (no pre-releases)."""
    number = value.removeprefix("v")
    if not re.fullmatch(VERSION_PATTERN, number):
        raise ValueError(
            f"Expected a stable version such as v1.2.3, got: {value}"
        )
    return Version(number)


def fetch_stable_versions(package: str) -> set[Version]:
    url = f"{NPM_REGISTRY_URL}/{urllib.parse.quote(package, safe='@')}"
    request = urllib.request.Request(
        # npm's short metadata format: much smaller than the full document.
        url,
        headers={"Accept": "application/vnd.npm.install-v1+json"},
    )
    with cast(
        HTTPResponse, urllib.request.urlopen(request, timeout=30)
    ) as response:
        metadata = cast(dict[str, dict[str, object]], json.load(response))

    versions = {
        Version(number)
        for number in metadata["versions"]
        if re.fullmatch(VERSION_PATTERN, number)
    }
    if not versions:
        raise ValueError(f"No stable versions of {package} found on npm")
    return versions


def resolve_plugin_version(package: str, version: Version) -> Version:
    """Newest release of a plugin that is not newer than markuplint itself.

    Plugins are not always published with every markuplint release, so the same
    version number may not exist for them.
    """
    candidates = [
        candidate
        for candidate in fetch_stable_versions(package)
        if candidate.major == version.major and candidate <= version
    ]
    if not candidates:
        raise ValueError(
            f"No version of {package} matches markuplint {version}"
        )
    return max(candidates)


def commit_and_tag(version: Version, tag_name: str, *, push_main: bool) -> None:
    update_version_in_files(version)

    run("git", "add", str(HOOKS_PATH), str(README_PATH))
    if has_staged_changes():
        run("git", "commit", "-m", f"chore: update markuplint to {tag_name}")
    else:
        print("Version files are already up to date.")

    # Everything so far is local. A failure here stops before anything is pushed.
    test_hook()

    run("git", "tag", tag_name)
    if push_main:
        run("git", "push", "origin", "HEAD:refs/heads/main")
    else:
        # Mirroring an old version must not downgrade the files on main.
        print("Not the latest version. Pushing only the tag.")
    run("git", "push", "origin", f"refs/tags/{tag_name}")


def test_hook() -> None:
    """Install the committed hook and run it on the test fixtures."""
    # The hook runs packages from npm, which have no need for the GitHub token.
    env = {name: os.environ[name] for name in os.environ if name != "GH_TOKEN"}
    run(sys.executable, "-m", "unittest", "-v", "tests.test_hook", env=env)


def update_version_in_files(version: Version) -> None:
    hooks = HOOKS_PATH.read_text()
    hooks = replace(
        rf"markuplint@{VERSION_PATTERN}", f"markuplint@{version}", hooks
    )

    readme = README_PATH.read_text()
    readme = replace(rf"rev: v{VERSION_PATTERN}", f"rev: v{version}", readme)
    readme = replace(
        rf'rev = "v{VERSION_PATTERN}"', f'rev = "v{version}"', readme
    )
    readme = replace(
        rf"markuplint@{VERSION_PATTERN}", f"markuplint@{version}", readme
    )
    packages: list[str] = re.findall(r"(@markuplint/[\w-]+)@\d", readme)
    for package in sorted(set(packages)):
        plugin_version = resolve_plugin_version(package, version)
        readme = replace(
            rf"{package}@{VERSION_PATTERN}",
            f"{package}@{plugin_version}",
            readme,
        )

    # Written last, so that an error above leaves both files untouched.
    _ = HOOKS_PATH.write_text(hooks)
    _ = README_PATH.write_text(readme)


def replace(pattern: str, replacement: str, content: str) -> str:
    """`re.sub`, but finding nothing to replace is an error."""
    updated, count = re.subn(pattern, replacement, content)
    if count == 0:
        raise ValueError(f"Nothing matches {pattern!r}")
    return updated


def ref_exists(ref: str) -> bool:
    # git ls-remote --exit-code: 0 = found, 2 = not found, others = real errors.
    return check("git", "ls-remote", "--exit-code", "origin", ref, no=2)


def release_exists(tag_name: str) -> bool:
    return check("gh", "release", "view", tag_name, no=1)


def has_staged_changes() -> bool:
    # git diff --quiet: 0 = no changes, 1 = changes.
    return not check("git", "diff", "--cached", "--quiet", no=1)


def run(*command: str, env: dict[str, str] | None = None) -> None:
    _ = subprocess.run(command, check=True, env=env)


def check(*command: str, no: int) -> bool:
    """Run a command that answers yes with exit code 0 and no with `no`."""
    result = subprocess.run(command, stdout=subprocess.DEVNULL, check=False)
    if result.returncode == no:
        return False
    result.check_returncode()
    return True


if __name__ == "__main__":
    main()
