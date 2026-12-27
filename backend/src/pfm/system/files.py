"""Files that only the user may read, and replacing a file safely."""

import contextlib
import os
import secrets
import shutil
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO


def private_folder(folder: Path) -> Path:
    """Create a folder that only the user can open. Windows protects it through the user's own folder."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if sys.platform != "win32":
        folder.chmod(0o700)
    return folder


def flush_file(path: Path) -> None:
    """Make sure the content is on the disk, not only in a cache."""
    # Windows can flush only a file that is open for writing.
    descriptor = os.open(path, os.O_RDWR)
    try:
        if sys.platform == "darwin":
            import fcntl

            try:
                fcntl.fcntl(descriptor, fcntl.F_FULLFSYNC)
            except OSError:  # some external disks do not support it
                os.fsync(descriptor)
        else:
            os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _flush_folder(folder: Path) -> None:
    if sys.platform != "win32":
        descriptor = os.open(folder, os.O_RDONLY)
        try:
            with contextlib.suppress(OSError):  # some external disks do not support it
                os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _patiently(action: Callable[[], object]) -> None:
    """On Windows, a virus scanner or a program that is just ending may hold a file open for a moment."""
    for _ in range(20):
        try:
            action()
            return
        except PermissionError:
            if sys.platform != "win32":
                raise
            time.sleep(0.25)
    action()


def replace_file(source: Path, target: Path) -> None:
    """Put `source` in the place of `target` in one step. Afterwards there is one or the other, never half."""
    _patiently(lambda: source.replace(target))
    _flush_folder(target.parent)


def remove_folder(folder: Path) -> None:
    """Delete a folder with everything in it. It does not have to exist."""
    if folder.exists():
        _patiently(lambda: shutil.rmtree(folder))


def new_private_file(path: Path) -> BinaryIO:
    """Open a new file for writing that only the user can read. It must not exist yet."""
    # Without O_BINARY, Windows would change every line end.
    return os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "w+b")


def write_private(path: Path, text: str) -> None:
    """Write a small file that only the user can read. It appears complete or not at all."""
    temporary = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
        replace_file(temporary, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            temporary.unlink()
