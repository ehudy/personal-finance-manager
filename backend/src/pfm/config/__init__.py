"""Settings of this computer: which environment, which folders, which port.

These are kept in a small file and never in the database, so that restoring a backup on another
computer does not bring wrong folders with it. Uses only Python's standard library.
"""

import os
import re
import shutil
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from pfm.errors import Problem
from pfm.system import default_data_folder, private_folder, storage_problem, write_private
from pfm.version import REPOSITORY


class Environment(StrEnum):
    PRODUCTION = "production"
    DEVELOPMENT = "development"
    DEMO = "demo"  # an invented household, to try everything
    TEST = "test"


DEFAULT_PORT = {
    Environment.PRODUCTION: 8080, Environment.DEVELOPMENT: 8090, Environment.DEMO: 8095, Environment.TEST: 0,
}  # fmt: skip
# Each of them has folders of its own for data and backups.
SUFFIX = {Environment.PRODUCTION: "", Environment.DEVELOPMENT: "-dev", Environment.DEMO: "-demo", Environment.TEST: ""}
CONFIG_NAME = "config.toml"
NEEDED_SPACE = 20_000_000  # with less, even opening the database could fail


@dataclass(frozen=True)
class Settings:
    environment: Environment
    home: Path
    data: Path
    port: int
    repository: str = REPOSITORY  # where new versions are published

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def config_file(self) -> Path:
        return self.home / CONFIG_NAME

    @property
    def known_database(self) -> Path:
        """Remembers where the database was, to notice if it disappears."""
        return self.home / "database-location.txt"

    def last_database(self) -> Path | None:
        """The database that was used last. After `data_folder` was changed, this is not the present one."""
        try:
            text = self.known_database.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return None
        return Path(text) if text else None

    def remember_database(self) -> None:
        if self.last_database() != self.database:
            write_private(self.known_database, str(self.database))

    @property
    def database(self) -> Path:
        return self.data / "pfm.sqlite3"

    @property
    def safety(self) -> Path:
        return self.data / "safety"

    @property
    def backup_work(self) -> tuple[Path, Path, Path]:
        """Where a backup is put together, where it is tried out, and where a restored database waits."""
        names = ("pfm.sqlite3.copy", "pfm.sqlite3.trial", "pfm.sqlite3.restored")
        return self.data / names[0], self.data / names[1], self.data / names[2]

    @property
    def download_folder(self) -> Path:
        """Where a backup is made before the browser gets it. It is deleted right afterwards."""
        return self.data / "download"

    @property
    def backup_lock(self) -> Path:
        return self.run / "backup.lock"

    @property
    def default_backup_folder(self) -> Path:
        """In the user's own folder. Next to the data only if that was put into a folder of its own, as in tests."""
        place = Path.home() if self.home.parent == default_data_folder().parent else self.home.parent
        return place / f"PersonalFinanceManager{SUFFIX[self.environment]} Backups"

    @property
    def chosen_backup_folder(self) -> Path:
        """This file remembers the folder that the user chose. It belongs to this computer, not to the data."""
        return self.home / "backup-folder.txt"

    @property
    def backup_folder(self) -> Path:
        try:
            text = self.chosen_backup_folder.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            text = ""
        return Path(text) if text else self.default_backup_folder

    @property
    def logs(self) -> Path:
        return self.data / "logs"

    @property
    def run(self) -> Path:
        return self.data / "run"

    @property
    def instance_lock(self) -> Path:
        return self.run / "instance.lock"

    @property
    def update_lock(self) -> Path:
        return self.run / "update.lock"

    @property
    def state_file(self) -> Path:
        return self.run / "server.json"

    def for_programs(self) -> dict[str, str]:
        """The environment for our own programs, so that each uses exactly these settings and this data folder."""
        return {**os.environ, "PFM_ENV": self.environment.value, "PFM_HOME": str(self.home)}

    def create_folders(self) -> None:
        """Check the place of the data, and only then create what is missing.

        The folder for safety copies appears with the first copy.
        """
        problem = storage_problem(self.data)
        if problem:
            raise Problem(
                "unsafe_folder",
                f"{problem} A live database can be damaged there.",
                f"Set another data_folder in {self.config_file}",
            )
        self._refuse_lost_database()
        self._refuse_full_disk()
        try:
            for folder in (self.home, self.data, self.logs, self.run):
                private_folder(folder)
        except OSError as error:
            raise Problem(
                "folder_unusable",
                f"The data folder cannot be used: {self.data}",
                f"If it is on another drive, connect the drive. Otherwise correct data_folder in {self.config_file}",
            ) from error

    def _refuse_full_disk(self) -> None:
        existing = next((folder for folder in (self.data, *self.data.parents) if folder.exists()), None)
        if existing and shutil.disk_usage(existing).free < NEEDED_SPACE:
            raise Problem("disk_full", "The disk is full.", f"Free some space on the disk that holds {self.data}")

    def _refuse_lost_database(self) -> None:
        """Do not begin with an empty database when there used to be a full one, as with a disconnected drive."""
        last = self.last_database()
        if last is None or self.database.exists():
            return
        if last == self.database:
            title = f"The database is not in its place: {last}"
            advice = "If it is on another drive, connect the drive and start again."
        else:
            title = f"There is no database in the data folder {self.data}"
            advice = (
                f"The last one was {last}. Move it to the new folder as INSTALLATION.md, section 6, explains,"
                f" or correct data_folder in {self.config_file}."
            )
        raise Problem(
            "database_missing",
            title,
            f"{advice} To begin with a new, empty database, first delete {self.known_database}",
        )


def _environment(env: Mapping[str, str]) -> Environment:
    name = env.get("PFM_ENV", "") or Environment.PRODUCTION
    try:
        return Environment(name)
    except ValueError:
        raise Problem(
            "unknown_environment",
            f'The environment "{name}" does not exist.',
            "PFM_ENV must be production, development, demo or test.",
        ) from None


def _home(env: Mapping[str, str], environment: Environment) -> Path:
    chosen = env.get("PFM_HOME", "")
    if chosen:
        home = Path(chosen).expanduser()
        if not home.is_absolute():
            raise Problem("home_not_absolute", "PFM_HOME must be a complete path.")
        return home
    if environment is Environment.TEST:
        raise Problem("test_without_home", "Tests must use a folder of their own.", "Set PFM_HOME.")
    folder = default_data_folder()
    return folder.with_name(folder.name + SUFFIX[environment])


def _config_problem(file: Path, text: str) -> Problem:
    return Problem("config_invalid", f"The settings file has a mistake: {text}", f"Correct it in {file}")


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    environment = _environment(env)
    home = _home(env, environment)
    file = home / CONFIG_NAME
    values: dict[str, object] = {}
    if file.exists():
        try:
            # utf-8-sig, because Windows Notepad may add an invisible mark at the start of the file.
            values = tomllib.loads(file.read_text(encoding="utf-8-sig"))
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
            raise _config_problem(file, str(error)) from None
    unknown = sorted(set(values) - {"port", "data_folder", "repository"})
    if unknown:
        raise _config_problem(file, f'"{unknown[0]}" is not a setting.')

    port = values.get("port", DEFAULT_PORT[environment])
    if isinstance(port, bool) or not isinstance(port, int):
        raise _config_problem(file, "port must be a number.")
    if not 1024 <= port <= 65535 and not (environment is Environment.TEST and port == 0):
        raise _config_problem(file, "port must be between 1024 and 65535.")

    data = home
    if "data_folder" in values:
        chosen = values["data_folder"]
        if not isinstance(chosen, str) or not Path(chosen).expanduser().is_absolute():
            raise _config_problem(file, "data_folder must be a complete path.")
        data = Path(chosen).expanduser()

    repository = values.get("repository", REPOSITORY)
    if not isinstance(repository, str) or not re.fullmatch(r"([A-Za-z0-9-]+/[A-Za-z0-9._-]+)?", repository):
        raise _config_problem(file, 'repository must be a name like "owner/name".')
    return Settings(environment=environment, home=home, data=data, port=port, repository=repository)
