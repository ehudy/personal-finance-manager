"""The application folder: where its parts are, and how to install and build them."""

import hashlib
import os
import re
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from pfm.errors import Problem
from pfm.system import find_program, is_read_only, own_group, packaged_python, remove_folder, venv_python

NODE_MAJOR = 24
# A Node.js for this project only. It is directly in the folder on Windows, and in "bin" elsewhere.
NODE_FOLDERS = (".tools/node/bin", ".tools/node")


def run(command: Sequence[str], *, folder: Path, what: str, env: Mapping[str, str] | None = None) -> str:
    """Run a program and return its output. If it fails, explain which step failed and why."""
    try:
        result = subprocess.run(
            command, cwd=folder, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            encoding="utf-8", errors="replace", process_group=own_group(),
        )  # fmt: skip
    except OSError as error:
        raise Problem("step_failed", f"{what} did not work.", str(error)) from error
    if result.returncode != 0:
        lines = (result.stderr.strip() or result.stdout.strip()).splitlines()[-8:]
        raise Problem("step_failed", f"{what} did not work.", "\n".join(lines))
    return result.stdout


def forget_compiled_files(folder: Path) -> None:
    """Delete what Python compiled from an earlier version of the source code.

    Python recognizes an old compiled file only by the size and the time of the source, in whole seconds.
    When a failed update is undone within a second, it would go on running parts of the wrong version.
    """
    for compiled in list(folder.rglob("__pycache__")):
        shutil.rmtree(compiled, ignore_errors=True)


@dataclass(frozen=True)
class Application:
    root: Path

    @classmethod
    def here(cls) -> Application:
        return cls(Path(__file__).resolve().parents[4])

    @property
    def backend(self) -> Path:
        return self.root / "backend"

    @property
    def interface(self) -> Path:
        return self.backend / "src" / "pfm" / "web" / "index.html"

    @property
    def is_package(self) -> bool:
        """A standalone package brings Python and the packages along. Nothing in its folder is ever changed."""
        return (self.root / "python").is_dir()

    def known_revisions(self) -> set[str]:
        """The structures of the database that this version can open. The name of each migration begins with it."""
        folder = self.backend / "src" / "pfm" / "db" / "migrations" / "versions"
        return {file.name.partition("_")[0] for file in folder.glob("[0-9]*_*.py")}

    def python(self, *, window: bool = True) -> Path:
        if self.is_package:
            return packaged_python(self.root / "python", window=window)
        return venv_python(self.backend / ".venv", window=window)

    def command(self, *arguments: str) -> list[str]:
        """A command of the installed application. -I ignores Python settings and files of the user."""
        return [str(self.python()), "-I", "-X", "utf8", "-m", "pfm", *arguments]

    def start_command(self) -> list[str]:
        """What the shortcut runs."""
        launcher = self.root / "scripts" / "launcher.py"
        return [str(self.python(window=False)), "-I", "-X", "utf8", str(launcher), "start"]

    @property
    def _mark(self) -> Path:
        """Written when the packages are complete. It says which packages, and for which folder."""
        return self.backend / ".venv" / "installed.txt"

    def _wanted(self) -> str:
        return hashlib.sha256((self.backend / "uv.lock").read_bytes() + os.fsencode(self.root)).hexdigest()

    def is_installed(self) -> bool:
        """False also if the folder was moved, or if its files were replaced without the setup."""
        if self.is_package:
            return True
        try:
            return self._mark.read_text(encoding="utf-8") == self._wanted()
        except OSError:
            return False

    def require_installed(self) -> None:
        if self.is_package and is_read_only(self.root):
            raise Problem(
                "not_moved_yet",
                "The application must be moved to its place first.",
                "Drag it into the folder Applications. Then open it there.",
            )
        if not self.python().exists():
            raise Problem("not_installed", "The application has not been set up yet.", "Run the setup first.")
        if not self.is_installed():
            raise Problem(
                "setup_needed",
                "The application was changed or moved to another folder.",
                "Run the setup again. Your data is kept.",
            )

    def install_packages(self, *, development: bool = False) -> None:
        """Install the right Python and exactly the locked packages, into the application folder.

        This also repairs a damaged installation.
        """
        if self.is_package:
            if not self._works():
                raise Problem("package_damaged", "This copy of the application is incomplete.", "Unpack it again.")
            return
        forget_compiled_files(self.backend / "src")
        known = os.environ.get("UV", "")
        uv = Path(known) if known and Path(known).exists() else find_program("uv")
        if uv is None:
            raise Problem("uv_missing", "The setup needs uv.", "INSTALLATION.md, section 1, explains how to get it.")
        env = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}
        # A developer who runs the setup or an update keeps the tools for testing.
        development = development or shutil.which("pytest", path=self.python().parent) is not None
        command = [str(uv), "sync", "--frozen", "--managed-python", *([] if development else ["--no-dev"])]
        self._mark.unlink(missing_ok=True)
        run(command, folder=self.backend, env=env, what="Installing the packages")
        if not self._works():
            # uv compares only the list of installed packages, not their files. So begin again from nothing.
            remove_folder(self.backend / ".venv")
            run(command, folder=self.backend, env=env, what="Installing the packages")
        self._mark.write_text(self._wanted(), encoding="utf-8")

    def _works(self) -> bool:
        """Can all parts of the server be loaded?"""
        command = [str(self.python()), "-I", "-X", "utf8", "-c", "import pfm.server"]
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, process_group=own_group())
        return result.returncode == 0

    def build_interface(self) -> None:
        """Build the interface from source. Needed only for a copy of the main branch."""
        folders = [self.root / folder for folder in NODE_FOLDERS]
        node, npm = find_program("node", *folders), find_program("npm", *folders)
        try:
            version = run([str(node), "--version"], folder=self.root, what="Asking Node.js for its version")
        except Problem:
            version = ""
        major = re.match(r"v(\d+)\.", version)
        if node is None or npm is None or major is None or int(major[1]) < NODE_MAJOR:
            raise Problem(
                "interface_missing",
                "This is a copy of the source code, without the finished interface.",
                f"Use a release instead, or install Node.js {NODE_MAJOR} and run this again.",
            )
        env = {**os.environ, "PATH": os.pathsep.join([str(node.parent), os.environ.get("PATH", "")])}
        frontend = self.root / "frontend"
        run([str(npm), "ci", "--no-audit"], folder=frontend, env=env, what="Installing the interface packages")
        run([str(npm), "run", "build"], folder=frontend, env=env, what="Building the interface")
