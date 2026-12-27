"""Standalone packages, on a computer without uv, Git and Python."""

import contextlib
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
import zipfile
from collections.abc import Iterator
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
    settings_in,
)

TITLE = "Personal Finance Manager"
RUN = "Contents/Resources/app/scripts/run.sh"
only_mac = pytest.mark.skipif(sys.platform != "darwin", reason="a package for the Mac")


PART_OF_WINDOWS = {
    f"{name}.dll"
    for name in (
        "advapi32", "bcrypt", "bcryptprimitives", "crypt32", "iphlpapi", "kernel32", "msvcrt", "ntdll", "ole32",
        "oleaut32", "propsys", "rpcrt4", "user32", "version", "winmm", "ws2_32",
    )
}  # fmt: skip


def files_needed_by(program: bytes) -> list[str]:
    """The libraries that a Windows program asks for, from the two lists in its header."""

    def number(place: int) -> int:
        return int(struct.unpack_from("<I", program, place)[0])

    header = number(0x3C)
    machine, sections = struct.unpack_from("<HH", program, header + 4)
    assert (program[header : header + 4], machine) == (b"PE\0\0", 0x8664), "not for 64-bit Windows"
    after_options = header + 24 + struct.unpack_from("<H", program, header + 20)[0]
    parts = [struct.unpack_from("<8xIIII", program, after_options + 40 * index) for index in range(sections)]

    def place_of(address: int) -> int:
        return next(
            at + address - start for size, start, length, at in parts if start <= address < start + max(size, length)
        )

    needed = []
    for entry, size, name in ((1, 20, 12), (13, 32, 4)):  # those loaded at once, and those loaded when needed
        address = number(header + 24 + 112 + 8 * entry)
        row = place_of(address) if address else None
        while row is not None and number(row + name):
            at = place_of(number(row + name))
            needed.append(program[at : program.index(b"\0", at)].decode())
            row += size
    return needed


@contextlib.contextmanager
def opened(image: Path, folder: Path) -> Iterator[Path]:
    """The disk image, as after a double-click, but without a window."""
    folder.mkdir()
    subprocess.run(["hdiutil", "attach", "-quiet", "-nobrowse", "-mountpoint", str(folder), str(image)], check=True)
    try:
        yield folder
    finally:
        subprocess.run(["hdiutil", "detach", "-quiet", "-force", str(folder)], check=True)


@only_mac
def test_a_mac_without_anything_installs_updates_and_uninstalls(
    project, applications: Path, make_launcher, tmp_path: Path
) -> None:
    traps = tmp_path / "traps"
    traps.mkdir()
    for name in ("uv", "git", "python", "python3", "node"):
        (traps / name).write_text("#!/bin/sh\nexit 77\n", encoding="utf-8")
        (traps / name).chmod(0o755)
    browser, addresses = other_browser(tmp_path)
    nothing = {"PATH": f"{traps}:/usr/bin:/bin", "HOME": str(tmp_path), "BROWSER": str(browser)}
    app = applications / f"{TITLE}.app"
    machine = {"arm64": "aarch64"}.get(platform.machine(), platform.machine())

    def computer(place: Path):
        return make_launcher(["sh", str(place / RUN)], place.parent, **nothing)

    def double_click() -> None:
        subprocess.run([str(app / "Contents/MacOS/start")], env=computer(app).env, cwd="/", check=True)

    project.release("1.0.0")
    with opened(project.package(f"macos-{machine}"), tmp_path / "image 1") as image:
        assert (image / "Applications").readlink() == Path("/Applications")
        assert "1.0.0" in (image / "Read me first.txt").read_text(encoding="utf-8")
        result = computer(image / app.name).run("start", "--no-browser")
        assert (result.returncode, "Drag it into the folder Applications" in result.stderr) == (1, True)
        subprocess.run(["ditto", str(image / app.name), str(app)], check=True)
    first = computer(app)
    data = first.settings.data
    assert not first.settings.database.exists()
    double_click()
    assert "version 1.0.0" in first.ok("status")
    assert f"<title>{TITLE}</title>" in first_page(first.state["port"])
    assert (data / "config.toml").exists()
    double_click()
    assert ["#key=" in line for line in addresses.read_text().splitlines()] == [True, True]
    add_a_setting(first.settings.database)
    assert "PFM-" in first.ok("backup")
    result = first.run("update", "--yes")
    assert (result.returncode, "This is a standalone package." in result.stderr) == (1, True)

    # The new version takes the place of the old one, which is still running.
    project.release("1.1.0", {MIGRATION_FILE: NEXT_MIGRATION})
    with opened(project.package(f"macos-{machine}"), tmp_path / "image 2") as image:
        shutil.rmtree(app)
        subprocess.run(["ditto", str(image / app.name), str(app)], check=True)
    double_click()
    assert "version 1.1.0" in first.ok("status")
    assert (settings_in(first.settings.database), read_identity(first.settings.database).revision) == (1, NEXT)
    copy = list_safety_copies(first.settings.safety)[0]
    assert (copy.reason, read_identity(copy.path).revision, settings_in(copy.path)) == ("migration", NEWEST, 1)
    # Running it has changed nothing in it.
    subprocess.run(["codesign", "--verify", "--strict", str(app)], check=True)

    first.ok("stop")
    shutil.rmtree(app)
    assert settings_in(first.settings.database) == 1


@only_mac
def test_the_package_for_windows_is_complete(project, tmp_path: Path) -> None:
    """Only what can be seen from here. The next test runs it, but only on Windows."""
    project.release("1.0.0")
    with zipfile.ZipFile(project.package("windows-x86_64")) as archive:
        top = "personal-finance-manager-1.0.0/"
        names = {name.removeprefix(top) for name in archive.namelist() if not name.endswith("/")}
        assert {
            "Set up.cmd", "Demo.cmd", "Read me first.txt", "config.example.toml", "scripts/run.cmd",
            "scripts/windows/setup.cmd", "backend/src/pfm/web/index.html", "python/python.exe", "python/pythonw.exe",
            "python/DLLs/_sqlite3.pyd", "python/Lib/site-packages/sqlalchemy/__init__.py",
        } <= names  # fmt: skip
        assert not [name for name in names if name.endswith((".so", ".dylib")) or "bin/" in name]
        assert any(name.startswith("python/Lib/site-packages/pydantic_core/") and ".pyd" in name for name in names)
        # Python comes with a compiled file beside each of its modules, which shows whether one was removed by mistake.
        compiled = {name for name in names if re.fullmatch(r"python/Lib/__pycache__/\w+\.cpython-314\.pyc", name)}
        modules = {name.replace("__pycache__/", "").replace(".cpython-314.pyc", ".py") for name in compiled}
        assert "python/Lib/threading.py" in modules
        assert modules - names == set()
        assert archive.read(f"{top}python/Lib/site-packages/pfm.pth") == b"../../../backend/src\n"
        for name in ("Set up.cmd", "Demo.cmd", "scripts/run.cmd"):
            text = archive.read(top + name)
            assert text.count(b"\r\n") == text.count(b"\n") > 3
        assert max(map(len, names)) < 130, "Windows allows 260 letters for the whole path"
        # Nothing of the developer, and every document that a message or another document of the package names.
        assert not [
            name for name in names if ("/tests/" in name and name.startswith("backend/")) or "scripts/dev" in name
        ]
        documents = {name for name in names if name.startswith("docs/")}
        assert {"docs/INSTALL_WINDOWS.md", "docs/INSTALLATION.md", "docs/USER_GUIDE.md"} <= documents
        assert {"LICENSE", "THIRD_PARTY_NOTICES.md"} <= names
        programs = [name for name in names if name.endswith((".exe", ".dll", ".pyd"))]
        present = {name.rpartition("/")[2].casefold() for name in programs}
        needed = {file.casefold() for name in programs for file in files_needed_by(archive.read(top + name))}
        assert len(programs) > 30
        assert {file for file in needed - present - PART_OF_WINDOWS if not file.startswith("api-ms-win-")} == set()


@pytest.mark.skipif(sys.platform != "win32", reason="a package for Windows")
def test_a_windows_without_anything_installs_updates_and_uninstalls(
    project, applications: Path, make_launcher, tmp_path: Path
) -> None:
    """The complete life of the package, with nothing on the path but Windows itself."""
    folders = r"{0}\System32;{0};{0}\System32\WindowsPowerShell\v1.0".format(os.environ["SYSTEMROOT"])
    desktop = tmp_path / "שולחן"
    browser, addresses = other_browser(tmp_path)

    def install(version: str):
        with zipfile.ZipFile(project.package("windows-x86_64")) as archive:
            archive.extractall(applications)
        folder = applications / f"personal-finance-manager-{version}"
        computer = make_launcher(["cmd", "/c", r"scripts\run.cmd"], folder, PATH=folders, BROWSER=str(browser))
        return folder, computer, computer.ok("setup", "--no-browser", "--shortcut-folder", str(desktop))

    project.release("1.0.0")
    old_folder, old, output = install("1.0.0")
    assert "Created an empty database" in output
    assert f"<title>{TITLE}</title>" in first_page(old.state["port"])
    assert [file.name for file in desktop.iterdir()] == [f"{TITLE}.lnk"]
    add_a_setting(old.settings.database)
    assert "PFM-" in old.ok("backup")
    old.ok("stop")
    subprocess.run(opening(desktop / f"{TITLE}.lnk"), env=old.env, check=True, capture_output=True)
    assert "version 1.0.0" in old.ok("status")
    assert keys_in(addresses) == ["key="]

    project.release("1.1.0", {MIGRATION_FILE: NEXT_MIGRATION})
    new_folder, new, output = install("1.1.0")
    assert "Stopped the running application." in output
    assert "Found your database" in output
    assert (settings_in(new.settings.database), read_identity(new.settings.database).revision) == (1, NEXT)
    result = old.run("setup", "--no-browser", "--no-shortcut")
    assert (result.returncode, "belongs to the newer version 1.1.0" in result.stderr) == (1, True)
    assert "version 1.1.0" in new.ok("status")

    new.ok("stop")
    subprocess.run(opening(desktop / f"{TITLE}.lnk"), env=new.env, check=True, capture_output=True)
    assert "version 1.1.0" in new.ok("status")

    new.ok("stop")
    for folder in (old_folder, new_folder):
        shutil.rmtree(folder)
    assert settings_in(new.settings.database) == 1
