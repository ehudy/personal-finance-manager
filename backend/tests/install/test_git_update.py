"""Installing and updating with Git."""

import subprocess
import sys
from pathlib import Path

import pytest

from pfm.backup.safety import list_safety_copies
from pfm.db.checks import read_identity

from .conftest import (
    MIGRATION_FILE,
    NEWEST,
    NEXT,
    NEXT_MIGRATION,
    add_a_setting,
    git,
    opening,
    put_back_the_safety_copy,
    settings_in,
)


@pytest.fixture
def installed(project, applications: Path, install):
    """The newest version, installed from the release branch, with some data."""
    project.release("1.0.0")
    folder = applications / "personal-finance-manager"
    git(applications, "clone", "--quiet", "--branch", "release", "--single-branch", str(project.root), str(folder))
    computer = install(folder)
    computer.ok("setup", "--no-browser", "--no-shortcut")
    add_a_setting(computer.settings.database)
    return computer


def test_updating(installed, project, tmp_path: Path) -> None:
    installed.ok("setup", "--no-browser", "--shortcut-folder", str(tmp_path / "Desktop"))
    assert "is up to date" in installed.ok("update", "--yes", "--no-browser")
    old_commit = git(installed.folder, "rev-parse", "HEAD")
    identity = read_identity(installed.settings.database)

    project.release("1.1.0", {MIGRATION_FILE: NEXT_MIGRATION})
    # Without a terminal nobody can agree, so nothing may happen.
    refused = installed.run("update", "--no-browser")
    assert (refused.returncode, "needs your agreement" in refused.stderr) == (1, True)
    assert "Installed: 1.0.0. Available: 1.1.0." in refused.stdout
    assert git(installed.folder, "rev-parse", "HEAD") == old_commit
    assert "version 1.0.0" in installed.ok("status")

    output = installed.ok("update", "--yes", "--no-browser")
    assert "Updated to version 1.1.0." in output
    assert "version 1.1.0" in installed.ok("status")
    assert git(installed.folder, "status", "--porcelain") == ""
    if sys.platform != "win32":
        shortcut = next((tmp_path / "Desktop").iterdir())
        installed.ok("stop")
        # In place of the browser, a program that does nothing.
        subprocess.run(opening(shortcut), env={**installed.env, "BROWSER": "true"}, check=True, capture_output=True)
        assert "version 1.1.0" in installed.ok("status")
    updated = read_identity(installed.settings.database)
    assert (updated.uuid, updated.revision) == (identity.uuid, NEXT)
    assert settings_in(installed.settings.database) == 1
    copies = list_safety_copies(installed.settings.safety)
    assert [copy.reason for copy in copies] == ["migration", "update"]
    assert {read_identity(copy.path).revision for copy in copies} == {NEWEST}


def test_going_back_and_updating_again(installed, project) -> None:
    project.release("1.3.0", {MIGRATION_FILE: NEXT_MIGRATION})
    installed.ok("update", "--yes", "--no-browser")
    installed.ok("stop")
    put_back_the_safety_copy(installed.settings.data)
    versions = git(installed.folder, "log", "--oneline").splitlines()
    letters, _, name = versions[1].partition(" ")
    assert (versions[0].partition(" ")[2], name) == ("Release 1.3.0", "Release 1.0.0")
    git(installed.folder, "reset", "--hard", letters)
    result = installed.run("start", "--no-browser")
    assert (result.returncode, "Run the setup again." in result.stderr) == (1, True)
    installed.ok("setup", "--no-browser", "--no-shortcut")
    assert "version 1.0.0" in installed.ok("status")
    assert settings_in(installed.settings.database) == 1

    installed.ok("update", "--yes", "--no-browser")
    assert "version 1.3.0" in installed.ok("status")
    assert settings_in(installed.settings.database) == 1


def test_changed_files_are_never_overwritten(installed, project) -> None:
    file = installed.folder / "README.md"
    file.write_text("changed by the user\n", encoding="utf-8")
    result = installed.run("update", "--yes", "--no-browser")
    assert (result.returncode, "were changed on this computer" in result.stderr) == (1, True)
    assert file.read_text(encoding="utf-8") == "changed by the user\n"
    assert installed.run("status").returncode == 0


def test_without_a_connection_nothing_changes(installed) -> None:
    git(installed.folder, "remote", "set-url", "origin", str(installed.folder / "missing"))
    result = installed.run("update", "--yes", "--no-browser")
    assert (result.returncode, "Asking for the new version did not work." in result.stderr) == (1, True)
    assert installed.run("status").returncode == 0


def test_a_different_history_is_refused(installed, project) -> None:
    """An update must continue the installed version. Anything else could be somebody else's program."""
    git(installed.folder, "config", "user.name", "Example")
    git(installed.folder, "config", "user.email", "example@example.com")
    git(installed.folder, "commit", "--quiet", "--allow-empty", "-m", "Own change")
    commit = git(installed.folder, "rev-parse", "HEAD")
    project.release("1.9.0")
    result = installed.run("update", "--yes", "--no-browser")
    assert (result.returncode, "does not continue the installed one" in result.stderr) == (1, True)
    assert git(installed.folder, "rev-parse", "HEAD") == commit
    assert installed.run("status").returncode == 0
