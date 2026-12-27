"""Installing from release archives, and updating with a newer one."""

import hashlib
import subprocess
import sys
import tarfile
import zipfile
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
    first_page,
    keys_in,
    opening,
    other_browser,
    put_back_the_safety_copy,
    settings_in,
)

NAME = "personal-finance-manager"


def unpack(archive: Path, folder: Path) -> Path:
    """With the tools of the system, as a user does."""
    if archive.suffix == ".zip" and sys.platform == "darwin":
        command = ["ditto", "-x", "-k", str(archive), str(folder)]
    elif archive.suffix == ".zip" and sys.platform != "win32":
        command = ["unzip", "-q", str(archive), "-d", str(folder)]
    else:
        command = ["tar", "-xf", str(archive)]  # on Windows, tar does not accept every name after -C
    subprocess.run(command, check=True, cwd=folder)
    return folder / archive.name.removesuffix(".zip").removesuffix(".tar.gz")


def test_both_archives_contain_the_same_complete_application(project) -> None:
    project.release("1.0.0")
    made = project.archives()
    first = {file.name: hashlib.sha256(file.read_bytes()).hexdigest() for file in made}
    again = {file.name: hashlib.sha256(file.read_bytes()).hexdigest() for file in project.archives()}
    assert again == first, "the same version must always give the same archives"
    checksums = (project.root / "dist" / f"{NAME}-1.0.0.sha256").read_text(encoding="utf-8")
    assert checksums == "".join(f"{checksum}  {name}\n" for name, checksum in first.items())

    with zipfile.ZipFile(made[0]) as file:
        zipped = {entry.filename: (file.read(entry), entry.external_attr >> 16) for entry in file.infolist()}
    with tarfile.open(made[1]) as file:
        packed = {entry.name: (file.extractfile(entry).read(), entry.mode | 0o100000) for entry in file.getmembers()}
    assert zipped == packed
    top = f"{NAME}-1.0.0/"
    assert all(name.startswith(top) for name in zipped)
    names = {name.removeprefix(top) for name in zipped}
    assert {"backend/src/pfm/web/index.html", "backend/uv.lock", "scripts/run.cmd", "README.md"} <= names
    assert not [name for name in names if "node_modules" in name or ".venv" in name or name.endswith(".sqlite3")]
    assert zipped[f"{top}scripts/run.cmd"][0].count(b"\r\n") > 10
    assert b"\r" not in zipped[f"{top}scripts/run.sh"][0]
    if sys.platform != "win32":  # there, Git does not learn from the files of a copy which ones are programs
        assert zipped[f"{top}scripts/macos/setup.command"][1] == 0o100755


def install_with_shortcut(project, applications: Path, install, tmp_path: Path, number: int) -> None:
    project.release("1.0.0")
    folder = unpack(project.archives()[number], applications)
    desktop = tmp_path / "Desktop"
    browser, addresses = other_browser(tmp_path)
    computer = install(folder, BROWSER=str(browser))

    output = computer.ok("setup", "--no-browser", "--shortcut-folder", str(desktop))
    assert "Created an empty database" in output
    assert "The setup is complete." in output
    assert "version 1.0.0" in computer.ok("status")
    data = computer.settings.data
    assert (data / "config.toml").read_bytes() == (folder / "config.example.toml").read_bytes()
    assert "<title>Personal Finance Manager</title>" in first_page(computer.state["port"])

    shortcut = next(desktop.iterdir())
    first = computer.state["pid"]
    subprocess.run(opening(shortcut), env=computer.env, check=True, capture_output=True)
    assert computer.state["pid"] == first
    computer.ok("stop")
    subprocess.run(opening(shortcut), env=computer.env, check=True, capture_output=True)
    assert computer.state["pid"] != first
    assert keys_in(addresses) == ["key=", "key="]

    # Running the setup again keeps everything.
    add_a_setting(computer.settings.database)
    (data / "config.toml").write_text("# changed by the user\n", encoding="utf-8")
    assert "Found your database" in computer.ok("setup", "--no-browser", "--no-start", "--no-shortcut")
    assert computer.run("status").returncode == 3
    assert settings_in(computer.settings.database) == 1
    assert (data / "config.toml").read_text(encoding="utf-8") == "# changed by the user\n"

    # It has no history, so the way to update is a new archive.
    result = computer.run("update", "--yes")
    assert (result.returncode, "was made from an archive" in result.stderr) == (1, True)


def test_installing_from_the_zip_file(project, applications: Path, install, tmp_path: Path) -> None:
    install_with_shortcut(project, applications, install, tmp_path, 0)


def test_installing_from_the_tar_file(project, applications: Path, install, tmp_path: Path) -> None:
    install_with_shortcut(project, applications, install, tmp_path, 1)


def test_updating_with_a_newer_archive(project, applications: Path, install, tmp_path: Path) -> None:
    project.release("1.0.0")
    old = install(unpack(project.archives()[1], applications))
    old.ok("setup", "--no-browser", "--shortcut-folder", str(tmp_path / "Desktop"))
    add_a_setting(old.settings.database)
    identity = read_identity(old.settings.database)

    # The old version is still running, as it would be for most users.
    project.release("1.1.0", {MIGRATION_FILE: NEXT_MIGRATION})
    new = install(unpack(project.archives()[0], applications))
    output = new.ok("setup", "--no-browser", "--shortcut-folder", str(tmp_path / "Desktop"))
    assert "Stopped the running application." in output
    assert "Found your database" in output
    assert "version 1.1.0" in new.ok("status")
    assert settings_in(new.settings.database) == 1
    updated = read_identity(new.settings.database)
    assert (updated.uuid, updated.revision, updated.last_app_version) == (identity.uuid, NEXT, "1.1.0")
    copy = list_safety_copies(new.settings.safety)[0]
    assert (copy.reason, read_identity(copy.path).revision, settings_in(copy.path)) == ("migration", NEWEST, 1)
    shortcuts = list((tmp_path / "Desktop").iterdir())
    assert len(shortcuts) == 1
    encoding = "utf-16-le" if sys.platform == "win32" else "utf-8"
    assert f"{NAME}-1.1.0".encode(encoding) in shortcuts[0].read_bytes()

    # The old version cannot open the new database, and says so.
    new.ok("stop")
    result = old.run("start", "--no-browser")
    assert result.returncode == 1
    assert "created by a newer version" in result.stderr
    assert "version 1.1.0" in result.stderr
    assert read_identity(new.settings.database).revision == NEXT

    put_back_the_safety_copy(old.settings.data)
    old.ok("setup", "--no-browser", "--shortcut-folder", str(tmp_path / "Desktop"))
    assert "version 1.0.0" in old.ok("status")
    assert settings_in(old.settings.database) == 1
    if sys.platform != "win32":
        assert f"{NAME}-1.0.0" in shortcuts[0].read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform == "win32", reason="the shortcut is different there")
def test_the_setup_repairs_a_moved_and_damaged_installation(project, applications: Path, install, tmp_path) -> None:
    project.release("1.0.0")
    folder = unpack(project.archives()[1], applications)
    desktop = tmp_path / "Desktop"
    computer = install(folder)
    computer.ok("setup", "--no-browser", "--no-start", "--shortcut-folder", str(desktop))
    add_a_setting(computer.settings.database)

    folder = folder.rename(applications / "moved")
    command = opening(next(desktop.iterdir()))
    if sys.platform == "darwin":
        shortcut = subprocess.run(command, env=computer.env, capture_output=True, encoding="utf-8")
        assert (shortcut.returncode, "was moved or deleted" in shortcut.stdout) == (1, True)
    else:  # the desktop of Linux itself says that the program is missing
        assert not Path(command[0]).exists()
    computer = install(folder)
    result = computer.run("start", "--no-browser")
    assert (result.returncode, "moved to another folder" in result.stderr) == (1, True)
    computer.ok("setup", "--no-browser", "--shortcut-folder", str(desktop))
    command = [*opening(next(desktop.iterdir())), "--no-browser"]
    subprocess.run(command, env=computer.env, check=True, capture_output=True)
    computer.ok("stop")

    next((folder / "backend" / ".venv").rglob("uvicorn/server.py")).unlink()
    result = computer.run("start", "--no-browser")
    assert (result.returncode, "Run the setup again. It repairs the installation" in result.stderr) == (1, True)
    computer.ok("setup", "--no-browser", "--no-shortcut")
    assert "Running and healthy" in computer.ok("status")
    assert settings_in(computer.settings.database) == 1
