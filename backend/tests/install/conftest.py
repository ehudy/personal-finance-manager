"""Publishes a copy of this project in a temporary folder, so that installing and updating can be tested for real."""

import http.client
import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import pytest

from pfm.api.interface import WEB
from pfm.db.connection import connect_file
from pfm.db.migrate import newest_revision

ROOT = Path(__file__).parents[3]
# The settings of the person who runs the tests must not matter.
GIT = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(folder: Path, *arguments: str) -> str:
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")} | GIT
    return subprocess.run(
        ["git", *arguments], cwd=folder, env=env, check=True, capture_output=True, encoding="utf-8"
    ).stdout.strip()


@dataclass
class Project:
    """The source of the application, as its developer has it."""

    root: Path

    def tool(self, *arguments: str, tool: str = "release.py") -> str:
        """Run the release tool of this copy, or another one."""
        done = subprocess.run(
            [sys.executable, str(self.root / "scripts" / "dev" / tool), *arguments],
            cwd=self.root, env={**os.environ, **GIT}, capture_output=True, encoding="utf-8",
        )  # fmt: skip
        assert done.returncode == 0, done.stderr
        return done.stdout

    def commit(self, message: str) -> None:
        git(self.root, "add", "--all")
        git(self.root, "commit", "--quiet", "-m", message)

    def release(self, version: str, changes: dict[str, str | Callable[[str], str]] | None = None) -> None:
        """Make a new version with these files: a new text, or a function that changes the present text."""
        for name, change in (changes or {}).items():
            file = self.root / name
            text = change if isinstance(change, str) else change(file.read_text(encoding="utf-8"))
            file.write_text(text, encoding="utf-8", newline="\n")
        self.tool("version", version)
        log = self.root / "CHANGELOG.md"
        log.write_text(f"{log.read_text(encoding='utf-8')}\n## {version}\n\nExample.\n", encoding="utf-8", newline="\n")
        self.commit(f"Version {version}")
        self.tool("branch", "--keep-interface")

    def package(self, name: str) -> Path:
        """A standalone package. The Pythons are the same as those of the project, so they are downloaded only once."""
        pythons = ROOT / ".tools" / "packages"
        pythons.mkdir(parents=True, exist_ok=True)
        if not (self.root / ".tools").exists():
            (self.root / ".tools").mkdir()
            (self.root / ".tools" / "packages").symlink_to(pythons, target_is_directory=True)
        return Path(self.tool("--for", name, "--keep-interface", tool="package.py").splitlines()[-1])

    def archives(self) -> list[Path]:
        return [Path(line) for line in self.tool("archive", "--keep-interface").splitlines()]


@pytest.fixture
def project(tmp_path_factory: pytest.TempPathFactory) -> Project:
    assert WEB.exists(), "build the interface first: see DEVELOPMENT.md"
    root = tmp_path_factory.mktemp("developer") / "project"
    names = git(ROOT, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    for name in filter(None, names):
        if (ROOT / name).is_file():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, root / name)
    shutil.copytree(WEB, root / WEB.relative_to(ROOT))
    git(root, "init", "--quiet", "--initial-branch=main")
    git(root, "config", "user.name", "Example")
    git(root, "config", "user.email", "example@example.com")
    return Project(root)


# A next version that changes the database.
NEWEST = newest_revision()
NEXT = "9999"
NEXT_MIGRATION = f'''"""Example"""
from alembic import op

revision = "{NEXT}"
down_revision = "{NEWEST}"


def upgrade() -> None:
    op.execute("CREATE TABLE example (id INTEGER PRIMARY KEY) STRICT")
'''
MIGRATION_FILE = "backend/src/pfm/db/migrations/versions/9999_example.py"


# In the server, this comes after the migration. Broken versions fail here, when most has already changed.
AFTER_THE_MIGRATION = "        database = Database(settings.database)\n"
SERVER_FILE = "backend/src/pfm/server.py"


def with_code_after_the_migration(code: str) -> Callable[[str], str]:
    def change(server: str) -> str:
        assert server.count(AFTER_THE_MIGRATION) == 1
        return server.replace(AFTER_THE_MIGRATION, f"        {code}\n{AFTER_THE_MIGRATION}")

    return change


def without_that_code(server: str) -> str:
    before, line, after = server.partition(AFTER_THE_MIGRATION)
    return before[: before.rstrip("\n").rindex("\n") + 1] + line + after


def add_a_setting(database: Path) -> None:
    """Something that must survive."""
    with closing(connect_file(database)) as connection:
        connection.execute("INSERT INTO app_settings VALUES ('example', '1', '2026-01-01T00:00:00Z')")


def settings_in(database: Path) -> int:
    with closing(connect_file(database)) as connection:
        count: int = connection.execute("SELECT count(*) FROM app_settings").fetchone()[0]
        return count


def put_back_the_safety_copy(data: Path) -> None:
    """Steps 2 and 3 of the way back to an older version in BACKUP_RESTORE.md, section 7."""
    (data / "newer").mkdir()
    for file in data.glob("pfm.sqlite3*"):
        file.rename(data / "newer" / file.name)
    newest = max(file for file in (data / "safety").iterdir() if "migration" in file.name)
    shutil.copyfile(newest, data / "pfm.sqlite3")


def opening(shortcut: Path) -> list[str]:
    """What a double-click runs. On a Mac the file is a program. On Linux, the desktop reads the command in it."""
    if shortcut.suffix == ".lnk":
        return ["cmd", "/c", "start", "", "/wait", str(shortcut)]
    if shortcut.suffix != ".desktop":
        return [str(shortcut)]
    lines = shortcut.read_text(encoding="utf-8").replace("%%", "%").splitlines()
    return shlex.split(next(line for line in lines if line.startswith("Exec=")).removeprefix("Exec="))


def other_browser(folder: Path) -> tuple[Path, Path]:
    """In place of the browser, a program that writes down the addresses. The second path is what it writes."""
    addresses = folder / "addresses"
    if sys.platform == "win32":
        program, text = folder / "browser.cmd", f'@echo %*>>"{addresses}"\n'
    else:
        program, text = folder / "browser", f"#!/bin/sh\necho \"$1\" >> '{addresses}'\n"
    program.write_text(text, encoding="utf-8")
    program.chmod(0o755)
    return program, addresses


def keys_in(addresses: Path) -> list[str]:
    return [line.partition("#")[2][:4] for line in addresses.read_text(encoding="utf-8").splitlines()]


def first_page(port: int) -> str:
    with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=10)) as connection:
        connection.request("GET", "/")
        return connection.getresponse().read().decode()


@pytest.fixture
def applications(tmp_path_factory) -> Path:
    """The folder in which a user installs the application. Its name is as difficult as names can be."""
    # Not inside of the folder with the long name of the test, because Windows loads no program from a very long path.
    folder = tmp_path_factory.mktemp("on") / "Programs דוגמה #1 100% & it's more"
    folder.mkdir()
    return folder


@pytest.fixture
def install(make_launcher, tmp_path: Path):
    """The start script of an application folder, on a computer with a trap in place of Node.js."""
    traps = tmp_path / "traps"
    traps.mkdir()
    for name in ("node", "npm", "npx"):
        file = traps / (f"{name}.cmd" if sys.platform == "win32" else name)
        file.write_text("exit 77\n" if sys.platform == "win32" else "#!/bin/sh\nexit 77\n", encoding="utf-8")
        file.chmod(0o755)

    def make(folder: Path, **extra: str):
        command = ["cmd", "/c", r"scripts\run.cmd"] if sys.platform == "win32" else ["sh", "scripts/run.sh"]
        path = os.pathsep.join([str(traps), os.environ["PATH"]])
        return make_launcher(command, folder, PATH=path, **GIT, **extra)

    return make
