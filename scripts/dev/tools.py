"""Shared by the other development scripts."""

import io
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import NoReturn

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND / "src"))

from pfm.errors import Problem  # noqa: E402
from pfm.launcher.application import NODE_FOLDERS, NODE_MAJOR, Application, run  # noqa: E402
from pfm.system import find_program  # noqa: E402
from pfm.version import REPOSITORY  # noqa: E402

__all__ = [
    "BACKEND", "FRONTEND", "REPOSITORY", "ROOT", "Application", "Problem", "find_program", "node_env", "npm", "run",
    "run_script", "vite",
]  # fmt: skip


def node_env() -> dict[str, str]:
    """The environment for interface tools, with the project's own Node.js first."""
    folders = [str(ROOT / folder) for folder in NODE_FOLDERS if (ROOT / folder).exists()]
    return {**os.environ, "PATH": os.pathsep.join([*folders, os.environ.get("PATH", "")])}


def _node_program(name: str) -> str:
    program = find_program(name, *(ROOT / folder for folder in NODE_FOLDERS))
    if program is None:
        raise Problem("node_missing", f"Node.js {NODE_MAJOR} is needed.", "See DEVELOPMENT.md, section 1.")
    return str(program)


def npm(*arguments: str) -> Sequence[str]:
    return [_node_program("npm"), *arguments]


def vite() -> Sequence[str]:
    """The development server of the interface, as one process that can be stopped on every system."""
    return [_node_program("node"), str(FRONTEND / "node_modules" / "vite" / "bin" / "vite.js")]


def run_script(main: Callable[[], int]) -> NoReturn:
    """Explain problems instead of showing where in the code they happened."""
    for stream in (sys.stdout, sys.stderr):  # the letters of Windows do not include Hebrew
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main())
    except Problem as problem:
        sys.exit(f"{problem.title}\n{problem.advice}".strip())
    except KeyboardInterrupt:
        sys.exit("\nStopped.")
