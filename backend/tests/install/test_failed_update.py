"""An update that goes wrong must give back the previous version and the data."""

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from contextlib import closing, suppress
from pathlib import Path

import pytest

from pfm.db.checks import integrity_problems, read_identity, row_counts, schema_of
from pfm.db.connection import connect_file

from .conftest import (
    MIGRATION_FILE,
    NEXT,
    NEXT_MIGRATION,
    SERVER_FILE,
    add_a_setting,
    git,
    with_code_after_the_migration,
    without_that_code,
)

BACK = "The update did not work. Version 1.0.0 and your data are back."


def contents(database: Path) -> tuple[object, ...]:
    with closing(connect_file(database)) as connection:
        assert integrity_problems(connection) == []
        return schema_of(connection), row_counts(connection), read_identity(database)


@pytest.fixture
def installed(project, applications: Path, install):
    project.release("1.0.0")
    folder = applications / "personal-finance-manager"
    git(applications, "clone", "--quiet", "--branch", "release", "--single-branch", str(project.root), str(folder))
    computer = install(folder)
    computer.ok("setup", "--no-browser", "--no-shortcut")
    add_a_setting(computer.settings.database)
    return computer


def check_that_everything_returns(installed, update: Callable[[], str]) -> None:
    database = installed.settings.database
    before = contents(database)
    commit = git(installed.folder, "rev-parse", "HEAD")
    assert BACK in update()
    assert "version 1.0.0" in installed.ok("status")
    assert git(installed.folder, "rev-parse", "HEAD") == commit
    assert git(installed.folder, "status", "--porcelain") == ""
    assert contents(database) == before
    assert not [file.name for file in database.parent.glob("pfm.sqlite3.*")]


def failing_update(installed) -> str:
    result = installed.run("update", "--yes", "--no-browser")
    assert result.returncode == 1
    return result.stderr


def test_a_failed_migration(installed, project) -> None:
    project.release("1.1.0", {MIGRATION_FILE: f"{NEXT_MIGRATION}    raise RuntimeError('fictional failure')\n"})
    check_that_everything_returns(installed, lambda: failing_update(installed))


def test_packages_that_cannot_be_installed(installed, project) -> None:
    broken = {MIGRATION_FILE: NEXT_MIGRATION, "backend/uv.lock": lambda text: text + "\nthis is not a lock file\n"}
    project.release("1.1.0", broken)
    check_that_everything_returns(installed, lambda: failing_update(installed))


def test_a_server_that_fails_after_the_migration(installed, project) -> None:
    crash = with_code_after_the_migration('raise RuntimeError("fictional failure")')
    project.release("1.1.0", {MIGRATION_FILE: NEXT_MIGRATION, SERVER_FILE: crash})
    check_that_everything_returns(installed, lambda: failing_update(installed))

    # The next version, which works, can be installed as usual.
    project.release("1.2.0", {SERVER_FILE: without_that_code})
    assert "Updated to version 1.2.0." in installed.ok("update", "--yes", "--no-browser")
    assert read_identity(installed.settings.database).revision == NEXT


@pytest.mark.skipif(sys.platform == "win32", reason="Ctrl+C is sent in a different way there")
@pytest.mark.parametrize("impatient", [False, True], ids=["once", "again and again"])
def test_cancelling_while_the_new_version_starts(installed, project, impatient: bool) -> None:
    hang = with_code_after_the_migration('(settings.run / "hanging").touch(); import time; time.sleep(100)')
    project.release("1.1.0", {MIGRATION_FILE: NEXT_MIGRATION, SERVER_FILE: hang})

    def cancelled_update() -> str:
        command = [*installed.command, "update", "--yes", "--no-browser"]
        process = subprocess.Popen(
            command, cwd=installed.folder, env=installed.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, encoding="utf-8", start_new_session=True,
        )  # fmt: skip
        deadline = time.monotonic() + 60
        while not (installed.settings.run / "hanging").exists():
            assert time.monotonic() < deadline
            time.sleep(0.05)
        # Like Ctrl+C in a terminal, which reaches every program that runs there.
        os.killpg(process.pid, signal.SIGINT)
        while impatient and process.poll() is None:
            time.sleep(0.003)
            with suppress(ProcessLookupError, PermissionError):  # it may just have ended
                os.killpg(process.pid, signal.SIGINT)
        return process.communicate(timeout=60)[1]

    check_that_everything_returns(installed, cancelled_update)
