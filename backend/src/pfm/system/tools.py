"""Finding programs, and describing the computer."""

import platform
import shutil
import sys
from pathlib import Path


def venv_python(environment: Path, *, window: bool = True) -> Path:
    """The Python of a virtual environment. On Windows there is a second one that opens no window."""
    if sys.platform == "win32":
        return environment / "Scripts" / ("python.exe" if window else "pythonw.exe")
    return environment / "bin" / "python"


def packaged_python(folder: Path, *, window: bool = True) -> Path:
    """The Python that a standalone package brings along."""
    if sys.platform == "win32":
        return folder / ("python.exe" if window else "pythonw.exe")
    return folder / "bin" / "python3"


def ask_in_terminal(question: str) -> str | None:
    """The answer, or None if nobody is there to give one."""
    if sys.stdin is None or not sys.stdin.isatty():
        return None
    try:
        return input(question).strip()
    except EOFError:  # Windows takes its empty input NUL for a terminal, too
        return None


def find_program(name: str, *extra_folders: Path) -> Path | None:
    """Look in the given folders, then through PATH, then in the usual folders of tools installed by the user."""
    usual = [Path.home() / ".local" / "bin", Path.home() / ".cargo" / "bin"]
    if sys.platform != "win32":
        usual += [Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    for path in [*map(str, extra_folders), None, *map(str, usual)]:
        found = shutil.which(name, path=path)
        if found:
            return Path(found)
    return None


def package_file_for(system: str, machine: str, kernel: str, version: str) -> str | None:
    """The name of the standalone package for a computer, or None if there is none for it."""
    if system == "win32":  # Windows for ARM runs it too
        return f"personal-finance-manager-{version}-windows-x86_64.zip"
    if system == "darwin":  # a program for Intel processors is told that it runs on one, but the kernel is not
        processor = "aarch64" if machine == "arm64" or "ARM64" in kernel else "x86_64"
        return f"personal-finance-manager-{version}-macos-{processor}.dmg"
    return None


def package_file(version: str) -> str | None:
    return package_file_for(sys.platform, platform.machine(), platform.version(), version)


def describe_system() -> str:
    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]} ({platform.machine()})"
    if sys.platform == "win32":
        return f"Windows {platform.release()}, build {platform.version()} ({platform.machine()})"
    return f"{platform.system()} {platform.release()} ({platform.machine()})"
