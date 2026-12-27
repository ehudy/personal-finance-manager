"""The rules of each operating system. Those of Windows and Linux are checked here without running there."""

import ctypes
import io
import os
import signal
import subprocess
import sys
import time
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import SimpleNamespace

import pytest

from pfm.system import ask_in_terminal, files, network, one_interruption
from pfm.system.files import private_folder, remove_folder, replace_file, write_private
from pfm.system.folders import data_folder_for, network_mounts, storage_problem, synced_by
from pfm.system.lock import FolderLock
from pfm.system.network import PortInUse, loopback_socket
from pfm.system.shortcut import linux_file, mac_file

WINDOWS_HOME = PureWindowsPath(r"C:\Users\דוגמה")
MAC_HOME = PurePosixPath("/Users/example")
LINUX_HOME = PurePosixPath("/home/example")


def test_data_folders() -> None:
    local = r"C:\Users\דוגמה\AppData\Local"
    assert data_folder_for("win32", {"LOCALAPPDATA": local}, WINDOWS_HOME) == PureWindowsPath(
        local, "PersonalFinanceManager"
    )
    assert data_folder_for("win32", {}, WINDOWS_HOME) == PureWindowsPath(local, "PersonalFinanceManager")
    mac = MAC_HOME / "Library/Application Support/PersonalFinanceManager"
    assert data_folder_for("darwin", {}, MAC_HOME) == mac
    linux = LINUX_HOME / ".local/share/personal-finance-manager"
    assert data_folder_for("linux", {}, LINUX_HOME) == linux
    assert data_folder_for("linux", {"XDG_DATA_HOME": "relative"}, LINUX_HOME) == linux
    assert data_folder_for("linux", {"XDG_DATA_HOME": "/x"}, LINUX_HOME) == PurePosixPath("/x/personal-finance-manager")


@pytest.mark.parametrize(
    ("folder", "service"),
    [
        (r"C:\Users\דוגמה\AppData\Local\PersonalFinanceManager", None),
        (r"D:\Finance", None),
        (r"C:\Users\דוגמה\OneDrive\Finance", "OneDrive"),
        (r"C:\Users\דוגמה\OneDrive - Example Ltd\Finance", "OneDrive"),
        (r"E:\Cloud\Finance", "OneDrive"),
        (r"C:\Users\דוגמה\Dropbox\Finance", "Dropbox"),
        (r"C:\Users\דוגמה\iCloudDrive\Finance", "iCloud"),
        (r"G:\My Drive\Finance", "Google Drive"),
        (r"C:\Users\דוגמה\My Drive Photos\Finance", None),
    ],
)
def test_synchronized_folders_on_windows(folder: str, service: str | None) -> None:
    assert synced_by(PureWindowsPath(folder), "win32", {"OneDrive": r"e:\cloud"}, WINDOWS_HOME) == service


@pytest.mark.parametrize(
    ("folder", "icloud", "service"),
    [
        ("Library/Application Support/PersonalFinanceManager", True, None),
        ("Library/Mobile Documents/com~apple~CloudDocs/Finance", False, "iCloud"),
        ("Library/CloudStorage/OneDrive-Personal/Finance", False, "a cloud service"),
        ("Documents/Finance", False, None),
        ("Documents/Finance", True, "iCloud"),
        ("Dropbox/Finance", False, "Dropbox"),
    ],
)
def test_synchronized_folders_on_a_mac(folder: str, icloud: bool, service: str | None) -> None:
    assert synced_by(MAC_HOME / folder, "darwin", {}, MAC_HOME, icloud_documents=icloud) == service


def test_network_folders() -> None:
    mac = (
        "/dev/disk1s1 on / (apfs, local, journaled)\n"
        "//user@server/share on /Volumes/My Share (smbfs, nodev, nosuid, mounted by user)\n"
        "/dev/disk4s1 on /Volumes/USB (exfat, local, nodev)\n"
    )
    assert network_mounts("darwin", mac) == ["/Volumes/My Share"]
    linux = "/dev/sda1 / ext4 rw 0 0\nserver:/data /mnt/My\\040Share nfs4 rw 0 0\n"
    assert network_mounts("linux", linux) == ["/mnt/My Share"]


def test_a_synchronized_folder_is_refused(tmp_path: Path) -> None:
    assert storage_problem(tmp_path) is None
    assert storage_problem(tmp_path / "Dropbox" / "Finance") == "This folder is synchronized by Dropbox."


def test_a_link_to_a_synchronized_folder_is_refused(tmp_path: Path) -> None:
    (tmp_path / "Dropbox").mkdir()
    link = tmp_path / "Finance"
    try:
        link.symlink_to(tmp_path / "Dropbox", target_is_directory=True)
    except OSError:
        pytest.skip("this system does not allow links")
    assert storage_problem(link)


def test_the_lock_allows_one_holder(home: Path) -> None:
    first, second = FolderLock(home / "lock"), FolderLock(home / "lock")
    assert not second.held_by_someone()
    assert first.acquire()
    assert not second.acquire()
    assert second.held_by_someone()
    first.release()
    assert second.acquire(wait=1)
    second.release()


def test_the_server_address_is_only_this_computer() -> None:
    with loopback_socket(0) as server:
        assert server.getsockname()[0] == "127.0.0.1"
        server.listen()
        with pytest.raises(PortInUse):
            loopback_socket(server.getsockname()[1])


def test_private_files(home: Path) -> None:
    folder = private_folder(home / "run")
    file = folder / "secret.json"
    write_private(file, "דוגמה\n")
    write_private(file, "second\n")
    assert file.read_bytes() == b"second\n"
    assert [item.name for item in folder.iterdir()] == ["secret.json"]
    if file.stat().st_mode & 0o777 != 0o666:  # Windows reports 0o666 and protects the folder instead
        assert file.stat().st_mode & 0o077 == 0
        assert folder.stat().st_mode & 0o077 == 0


def test_replacing_a_file(home: Path) -> None:
    (home / "new").write_text("new", encoding="utf-8")
    (home / "old").write_text("old", encoding="utf-8")
    replace_file(home / "new", home / "old")
    assert (home / "old").read_text(encoding="utf-8") == "new"
    assert not (home / "new").exists()


def test_shortcut_files_survive_unusual_names() -> None:
    command = ["/Apps/It's $HOME/python", "-I", "a b"]
    assert "'/Apps/It'\"'\"'s $HOME/python' -I 'a b'" in mac_file(command)
    text = linux_file("Name", ['/a"b/100%/$x', "start"])
    assert 'Exec="/a\\"b/100%%/\\$x" "start"' in text


def test_a_question_that_nobody_can_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    assert ask_in_terminal("Sure? ") is None  # the tests have no terminal
    monkeypatch.setattr("sys.stdin", io.StringIO())
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)  # as Windows says about its empty input
    assert ask_in_terminal("Sure? ") is None
    monkeypatch.setattr("builtins.input", lambda _: " yes ")
    assert ask_in_terminal("Sure? ") == "yes"


def test_windows_may_keep_a_port_for_a_moment(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[int] = []

    def refused_twice(port: int) -> str:
        attempts.append(port)
        if len(attempts) < 3:
            raise OSError("in use")
        return "reserved"

    monkeypatch.setattr(network, "_reserve", refused_twice)
    monkeypatch.setattr(network.time, "sleep", lambda _: None)
    monkeypatch.setattr(network.sys, "platform", "darwin")
    with pytest.raises(PortInUse):
        loopback_socket(0)
    monkeypatch.setattr(network.sys, "platform", "win32")
    assert loopback_socket(0) == "reserved"
    # But not if another program really answers there.
    monkeypatch.setattr(network, "_someone_answers", lambda _: True)
    attempts.clear()
    with pytest.raises(PortInUse):
        loopback_socket(8080)
    assert attempts == []


@pytest.mark.skipif(sys.platform == "win32", reason="Ctrl+C is sent in a different way there")
def test_only_the_first_interruption_counts() -> None:
    def interrupt() -> None:
        os.kill(os.getpid(), signal.SIGINT)
        time.sleep(0.01)

    with one_interruption():
        with pytest.raises(KeyboardInterrupt):
            interrupt()
        interrupt()
        slow = [sys.executable, "-c", "import time; print('begins', flush=True); time.sleep(0.3); print('finished')"]
        with subprocess.Popen(slow, stdout=subprocess.PIPE, text=True) as program:
            assert program.stdout
            assert program.stdout.readline() == "begins\n"
            program.send_signal(signal.SIGINT)
            assert program.stdout.read() == "finished\n"
    with one_interruption() as ignore_interruptions:
        ignore_interruptions()
        interrupt()
    with pytest.raises(KeyboardInterrupt):
        interrupt()


def test_windows_is_told_to_ignore_interruptions_too(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[None, bool]] = []
    kernel = SimpleNamespace(SetConsoleCtrlHandler=lambda handler, ignore: calls.append((handler, ignore)))
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(kernel32=kernel), raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    with one_interruption() as ignore_interruptions:
        ignore_interruptions()
        assert calls == [(None, True)]
    assert calls == [(None, True), (None, False)]


def test_windows_may_hold_a_file_for_a_moment(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[int] = []

    def refused_twice() -> None:
        attempts.append(1)
        if len(attempts) < 3:
            raise PermissionError("in use")

    monkeypatch.setattr(files.time, "sleep", lambda _: None)
    monkeypatch.setattr(files.sys, "platform", "win32")
    files._patiently(refused_twice)
    assert len(attempts) == 3
    # Elsewhere it would not help to wait.
    attempts.clear()
    monkeypatch.setattr(files.sys, "platform", "linux")
    with pytest.raises(PermissionError):
        files._patiently(refused_twice)
    assert len(attempts) == 1


def test_a_folder_is_removed(home: Path) -> None:
    (home / "old" / "inside").mkdir(parents=True)
    (home / "old" / "inside" / "file.txt").write_text("x", encoding="utf-8")
    remove_folder(home / "old")
    remove_folder(home / "old")
    assert not (home / "old").exists()
