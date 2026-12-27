"""Starting and stopping the real server, and what happens when something goes wrong."""

import http.client
import json
import os
import signal
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from pfm.backup.safety import list_safety_copies, make_safety_copy
from pfm.db.connection import connect_file
from pfm.db.migrate import MIGRATIONS, known_revisions
from pfm.errors import Problem
from pfm.launcher import control, install
from pfm.launcher.application import Application
from pfm.launcher.running import RunningServer, read_state
from pfm.system import FolderLock, command_line

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs signals that Windows does not have")


def exchange(address: str) -> int:
    base, _, key = address.partition("/#key=")
    connection = http.client.HTTPConnection(base.removeprefix("http://"), timeout=10)
    with closing(connection):
        body = json.dumps({"key": key})
        connection.request("POST", "/api/session", body, {"Origin": base, "Content-Type": "application/json"})
        return connection.getresponse().status


def add_a_setting(database: Path) -> None:
    with closing(connect_file(database)) as connection:
        connection.execute("INSERT INTO app_settings VALUES ('example', '1', '2026-01-01T00:00:00Z')")


def test_a_normal_day(launcher) -> None:
    assert launcher.run("status").returncode == 3
    address = launcher.start()
    first = launcher.state
    assert "Running and healthy: version" in launcher.ok("status")
    again = launcher.ok("start", "--no-browser")
    assert "already running" in again
    assert launcher.state["pid"] == first["pid"]
    assert again.strip().splitlines()[-1] != address

    assert exchange(address) == 200
    assert exchange(address) == 401

    assert launcher.ok("stop").strip() == "Stopped."
    assert first["instance"] not in command_line(first["pid"]), "the process still runs and holds its files"
    assert launcher.ok("stop").strip() == "It was not running."
    assert launcher.run("status").returncode == 3
    data = launcher.settings.data
    assert not (data / "run" / "server.json").exists()
    assert sorted(file.name for file in data.glob("pfm.sqlite3*")) == ["pfm.sqlite3"]

    # Neither the keys nor the launcher's secret may be in a log.
    logs = "".join(file.read_text(encoding="utf-8") for file in (data / "logs").iterdir())
    assert "started version" in logs
    assert address.partition("#key=")[2] not in logs
    assert first["secret"] not in logs


def test_it_ends_by_itself_and_can_be_opened_again(make_launcher) -> None:
    launcher = make_launcher(PFM_STOP_AFTER_SECONDS="1")
    launcher.start()
    first, data = launcher.state, launcher.settings.data
    deadline = time.monotonic() + 20
    while launcher.settings.state_file.exists():
        assert time.monotonic() < deadline, "it did not stop"
        time.sleep(0.1)
    launcher.start()
    assert launcher.state["instance"] != first["instance"]
    launcher.ok("stop")
    log = (data / "logs" / "pfm.log").read_text(encoding="utf-8")
    assert "nobody uses the application, so it stops" in log
    assert "ERROR" not in log
    assert sorted(file.name for file in data.glob("pfm.sqlite3*")) == ["pfm.sqlite3"], "it was closed properly"


def test_many_starts_at_once_give_one_server(launcher) -> None:
    with ThreadPoolExecutor(5) as pool:
        results = list(pool.map(lambda _: launcher.run("start", "--no-browser"), range(5)))
    assert [result.returncode for result in results] == [0] * 5, [result.stderr for result in results]
    port = launcher.state["port"]
    for result in results:
        assert f"http://127.0.0.1:{port}/#key=" in result.stdout
    log = (launcher.settings.logs / "pfm.log").read_text(encoding="utf-8")
    assert log.count("started version") == 1


@posix_only
def test_after_a_forced_end_the_next_start_works(launcher) -> None:
    launcher.start()
    add_a_setting(launcher.settings.database)
    old = launcher.state
    os.kill(old["pid"], signal.SIGKILL)
    while launcher.run("status").returncode != 3:
        time.sleep(0.05)
    assert launcher.settings.state_file.exists()
    launcher.start()
    assert launcher.state["pid"] != old["pid"]
    with closing(connect_file(launcher.settings.database)) as connection:
        assert connection.execute("SELECT count(*) FROM app_settings").fetchone()[0] == 1


@posix_only
def test_moving_the_data_as_the_guide_says(launcher, tmp_path: Path) -> None:
    """INSTALLATION.md, section 6, also after a crash, when the newest entries are still in a side file."""
    launcher.start()
    old = launcher.settings
    make_safety_copy(old.database, old.safety, "update")
    add_a_setting(old.database)
    os.kill(launcher.state["pid"], signal.SIGKILL)
    while launcher.run("status").returncode != 3:
        time.sleep(0.05)
    files = sorted(old.data.glob("pfm.sqlite3*"))
    assert "pfm.sqlite3-wal" in [file.name for file in files]

    new = tmp_path / "Second disk"
    old.config_file.write_text(f"data_folder = '{new}'\n", encoding="utf-8")
    result = launcher.run("start", "--no-browser")
    assert result.returncode == 1
    assert f"There is no database in the data folder {new}" in result.stderr
    assert f"The last one was {old.database}." in result.stderr

    assert not new.exists()
    new.mkdir()
    for file in [*files, old.safety]:
        file.rename(new / file.name)
    launcher.start()
    assert launcher.settings.database == new / "pfm.sqlite3"
    assert len(list_safety_copies(launcher.settings.safety)) == 1
    with closing(connect_file(launcher.settings.database)) as connection:
        assert connection.execute("SELECT count(*) FROM app_settings").fetchone()[0] == 1


@posix_only
@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_the_server_ends_cleanly_when_the_user_logs_out(launcher, number: signal.Signals) -> None:
    launcher.start()
    os.kill(launcher.state["pid"], number)
    deadline = time.monotonic() + 15
    while FolderLock(launcher.settings.instance_lock).held_by_someone():
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert not launcher.settings.state_file.exists()
    assert sorted(file.name for file in launcher.settings.data.glob("pfm.sqlite3*")) == ["pfm.sqlite3"]
    log = (launcher.settings.logs / "pfm.log").read_text(encoding="utf-8")
    assert log.rstrip().endswith("pfm.server: stopped")


def test_settings_of_the_computer_do_not_disturb(make_launcher, tmp_path: Path) -> None:
    (tmp_path / "json.py").write_text("raise RuntimeError('a file of the user was used')", encoding="utf-8")
    unusual = make_launcher(
        http_proxy="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9", PYTHONPATH=str(tmp_path), LC_ALL="C"
    )
    assert exchange(unusual.start()) == 200


def test_the_browser_opens_the_address(launcher, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    opened: list[str] = []
    monkeypatch.setattr(control.webbrowser, "open", lambda address: opened.append(address) or True)
    launcher.start()
    server = read_state(launcher.settings)
    assert isinstance(server, RunningServer)
    control.open_in_browser(server, browser=True)
    assert opened[0].startswith(f"http://127.0.0.1:{server.port}/#key=")
    # The key itself is not shown when the browser opened.
    assert "key=" not in capsys.readouterr().out


def test_a_shortcut_folder_needs_a_complete_path(launcher) -> None:
    refused = launcher.run("setup", "--no-start", "--shortcut-folder", "shortcuts")
    assert refused.returncode == 2
    assert "shortcuts is not a complete path" in refused.stderr
    assert list(launcher.settings.home.iterdir()) == []


def test_an_older_version_opened_by_mistake(launcher, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """For example from an old folder in the downloads. The newer version goes on running."""
    launcher.start()
    first, application = launcher.state, Application.here()
    options = {"browser": False, "start": False, "shortcut": False}
    with closing(connect_file(launcher.settings.database)) as connection:
        connection.execute("UPDATE database_info SET last_app_version = '99.0.0'")
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda _: "")
    install.setup(launcher.settings, application, **options)
    assert "newer version 99.0.0.\nNothing was changed." in capsys.readouterr().out
    monkeypatch.setattr(Application, "known_revisions", lambda _: {"0001"})
    with pytest.raises(Problem) as problem:
        install.setup(launcher.settings, application, **options)
    assert problem.value.code == "newer_database"
    assert launcher.state == first
    assert "Running and healthy" in launcher.ok("status")


def test_the_names_of_the_migrations_are_their_numbers() -> None:
    assert Application.here().known_revisions() == known_revisions(MIGRATIONS)
