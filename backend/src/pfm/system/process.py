"""Starting the server in the background, and ending it only if it really is ours."""

import contextlib
import ctypes
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from types import FrameType


def background_process(
    command: Sequence[str], *, folder: Path, output: Path, env: Mapping[str, str]
) -> subprocess.Popen[bytes]:
    """Start a program without a window that keeps running after the launcher has ended."""
    with output.open("wb") as log:
        if sys.platform == "win32":
            flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            # A terminal may end everything it started when it closes. Leave its group if that is allowed.
            for extra in (subprocess.CREATE_BREAKAWAY_FROM_JOB, 0):
                with contextlib.suppress(PermissionError):
                    return subprocess.Popen(
                        command, cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=log,
                        stderr=subprocess.STDOUT, creationflags=flags | extra,
                    )  # fmt: skip
            raise PermissionError("Windows refused to start the server")
        return subprocess.Popen(
            command, cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=log,
            stderr=subprocess.STDOUT, start_new_session=True,
        )  # fmt: skip


def command_line(pid: int) -> str:
    """The command a running process was started with, or an empty text."""
    try:
        if sys.platform == "win32":
            query = f'(Get-CimInstance Win32_Process -Filter "ProcessId={pid:d}").CommandLine'
            # Written directly, because PowerShell may break long lines in its ordinary output.
            command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", f"[Console]::Out.Write({query})"]
        else:
            command = ["ps", "-ww", "-o", "command=", "-p", str(pid)]
        return subprocess.run(command, capture_output=True, text=True, timeout=20, errors="replace").stdout
    except OSError, subprocess.SubprocessError:
        return ""


@contextlib.contextmanager
def one_interruption() -> Iterator[Callable[[], None]]:
    """The first Ctrl+C interrupts as usual. From then on nothing can disturb the cleaning up.

    Later ones are ignored, here and in every program started afterwards. The function that is
    returned begins this at once, for cleaning up after another error.
    """

    def ignore() -> None:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        if sys.platform == "win32":
            ctypes.windll.kernel32.SetConsoleCtrlHandler(None, True)

    def first(_number: int, _frame: FrameType | None) -> None:
        ignore()
        raise KeyboardInterrupt

    before = signal.signal(signal.SIGINT, first)
    try:
        yield ignore
    finally:
        signal.signal(signal.SIGINT, before)
        if sys.platform == "win32":
            ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)


def own_group() -> int | None:
    """For `process_group`, when starting a program that we wait for.

    While Ctrl+C is ignored here, it must not reach other programs either. Git, for example, would react
    to it in its own way. In a group of their own, the terminal does not interrupt them. Windows needs no
    such group, because there the programs take over that Ctrl+C is ignored.
    """
    ignored = signal.getsignal(signal.SIGINT) == signal.SIG_IGN
    return 0 if ignored and sys.platform != "win32" else None


def wait_for_end(pid: int, marker: str, patience: float = 5) -> bool:
    """Wait until our process has really ended. Before that, Windows lets nobody replace its files."""
    deadline = time.monotonic() + patience
    while marker in command_line(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def end_process(pid: int, marker: str, patience: float = 5) -> bool:
    """End a process that does not respond, but only if its command contains our own marker."""
    if len(marker) < 8 or marker not in command_line(pid):
        return False
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGTERM)  # on Windows this ends it at once
    if not wait_for_end(pid, marker, patience) and sys.platform != "win32":
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)
        wait_for_end(pid, marker, patience)
    return True
