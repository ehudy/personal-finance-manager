"""What happens when something goes wrong while starting or stopping."""

import json
import os
import signal
import socket
import subprocess
import sys
from functools import partial
from pathlib import Path

import pytest

from pfm.errors import Problem
from pfm.launcher import control, main, messages, running
from pfm.launcher.application import Application
from pfm.system import FolderLock, command_line


@pytest.mark.skipif(sys.platform == "win32", reason="needs signals that Windows does not have")
def test_a_server_that_hangs_is_ended(launcher, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(control, "STOP_SECONDS", 0.3)
    monkeypatch.setattr(running, "ANSWER_SECONDS", 0.3)
    monkeypatch.setattr(control, "end_process", partial(control.end_process, patience=0.3))
    launcher.start()
    os.kill(launcher.state["pid"], signal.SIGSTOP)
    assert control.status(launcher.settings) == 1
    assert control.stop(launcher.settings) is True
    assert not FolderLock(launcher.settings.instance_lock).held_by_someone()
    launcher.start()


def test_a_foreign_process_is_never_ended(settings, monkeypatch: pytest.MonkeyPatch) -> None:
    """After a crash, the number of our process may belong to another program."""
    monkeypatch.setattr(control, "STOP_SECONDS", 0.2)
    monkeypatch.setattr(running, "ANSWER_SECONDS", 0.2)
    lock = FolderLock(settings.instance_lock)
    assert lock.acquire()
    innocent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        state = {"pid": innocent.pid, "port": 9, "instance": "0123456789abcdef", "version": "0", "secret": "x"}
        settings.state_file.write_text(json.dumps(state), encoding="utf-8")
        with pytest.raises(Problem) as problem:
            control.stop(settings)
        assert problem.value.code == "stop_failed"
        assert innocent.poll() is None
    finally:
        innocent.kill()
        innocent.wait()
        lock.release()


def test_a_port_used_by_another_program_is_explained(launcher) -> None:
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        port = other.getsockname()[1]
        launcher.settings.config_file.write_text(f"port = {port}\n", encoding="utf-8")
        result = launcher.run("start", "--no-browser")
        assert result.returncode == 1
        assert f"Port {port} is used by another program." in result.stderr
        assert str(launcher.settings.config_file) in result.stderr
    assert f"http://127.0.0.1:{port}/#key=" in launcher.start()


def test_a_problem_with_the_database_is_explained(launcher) -> None:
    launcher.settings.create_folders()
    launcher.settings.database.write_bytes(b"not a database" * 1000)
    result = launcher.run("start", "--no-browser")
    assert (result.returncode, "The database is damaged." in result.stderr) == (1, True)
    assert launcher.settings.database.read_bytes() == b"not a database" * 1000


def test_a_problem_during_the_setup_is_in_the_log(launcher) -> None:
    """The setup and an update prepare the database without starting the server."""
    settings = launcher.settings
    settings.create_folders()
    settings.database.write_bytes(b"not a database" * 1000)
    command = [sys.executable, "-m", "pfm", "database", "prepare"]
    result = subprocess.run(command, env=launcher.env, capture_output=True, encoding="utf-8", timeout=60)
    assert (result.returncode, json.loads(result.stdout)["problem"]["code"]) == (1, "database_damaged")
    log = (settings.logs / "pfm.log").read_text(encoding="utf-8")
    assert "ERROR pfm.database: database prepare failed: database_damaged" in log
    assert "read_identity" in log  # where it happened


def test_a_disconnected_drive_is_explained(launcher, tmp_path: Path) -> None:
    drive, away = tmp_path / "drive", tmp_path / "drive in a drawer"
    drive.mkdir()
    launcher.settings.config_file.write_text(f"data_folder = '{drive / 'Finance'}'\n", encoding="utf-8")
    launcher.start()
    launcher.ok("stop")
    drive.rename(away)
    for command in ("start", "setup"):
        result = launcher.run(command, "--no-browser")
        assert result.returncode == 1
        assert f"The database is not in its place: {drive / 'Finance' / 'pfm.sqlite3'}" in result.stderr
        assert "connect the drive" in result.stderr
    assert launcher.run("status").returncode == 3
    assert launcher.ok("stop").strip() == "It was not running."
    assert not drive.exists()
    away.rename(drive)
    launcher.start()


def test_the_data_folder_may_be_changed_while_the_application_runs(launcher, tmp_path: Path) -> None:
    launcher.start()
    first = launcher.state
    launcher.settings.config_file.write_text(f"data_folder = '{tmp_path / 'other'}'\n", encoding="utf-8")
    assert "Running and healthy" in launcher.ok("status")
    result = launcher.run("start", "--no-browser")
    assert "Another data folder was chosen." in result.stdout
    assert "There is no database in the data folder" in result.stderr
    assert first["instance"] not in command_line(first["pid"])

    launcher.settings.config_file.unlink()
    launcher.start()
    first = launcher.state
    launcher.settings.config_file.write_text(f"data_folder = '{tmp_path / 'other'}'\n", encoding="utf-8")
    assert launcher.ok("stop").strip() == "Stopped."
    assert first["instance"] not in command_line(first["pid"])


def test_no_start_during_an_update(launcher) -> None:
    launcher.settings.create_folders()
    lock = FolderLock(launcher.settings.update_lock)
    assert lock.acquire()
    try:
        result = launcher.run("start", "--no-browser")
    finally:
        lock.release()
    assert (result.returncode, "is being updated" in result.stderr) == (1, True)


def test_an_older_version_that_still_runs_is_replaced(launcher, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    launcher.start()
    old = launcher.state
    monkeypatch.setattr(control, "VERSION", "999.0.0")
    control.start(launcher.settings, Application.here(), browser=False)
    assert f"Version {old['version']} is still running." in capsys.readouterr().out
    assert launcher.state["pid"] != old["pid"]
    # The other way round, the newer version simply opens.
    newer = launcher.state["pid"]
    monkeypatch.setattr(control, "VERSION", "0.0.1")
    control.start(launcher.settings, Application.here(), browser=False)
    assert launcher.state["pid"] == newer


def test_the_server_uses_the_folder_of_its_launcher(settings) -> None:
    """Never the folder that the environment of the launcher happens to name. For a test that would be a disaster."""
    server = control.launch(settings, Application.here())
    try:
        assert settings.database.exists()
        assert server.instance in settings.state_file.read_text(encoding="utf-8")
    finally:
        assert control.stop(settings)


def test_unexpected_errors_are_explained(settings, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    def fail(_: object) -> int:
        raise ZeroDivisionError("fictional")

    monkeypatch.setenv("PFM_ENV", "test")
    monkeypatch.setenv("PFM_HOME", str(settings.home))
    monkeypatch.setattr(main, "status", fail)
    assert main.main(["status", "--no-browser"]) == 1
    assert "Something unexpected went wrong.\nZeroDivisionError: fictional" in capsys.readouterr().err


def test_problems_without_a_terminal_are_shown_in_the_browser(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    opened: list[str] = []
    monkeypatch.setattr(messages.webbrowser, "open", lambda address: opened.append(address) or True)
    monkeypatch.setattr(messages.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(sys, "stderr", None)
    messages.show_problem(Problem("example", "A <b>title</b>", 'Look in "C:\\Users\\דוגמה" & try again'), browser=True)
    page = next(tmp_path.iterdir()).read_text(encoding="utf-8")
    assert opened
    assert opened[0].startswith("file://")
    assert "A &lt;b&gt;title&lt;/b&gt;" in page
    assert "דוגמה&quot; &amp; try again" in page
