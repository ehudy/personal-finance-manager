"""The folder for backups, and looking around on the disks to choose one."""

import re
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from pfm.backup.files import Kind
from pfm.clock import standard
from pfm.config import Settings
from pfm.errors import Problem
from pfm.system import private_folder, storage_places, storage_problem, write_private

_NAME = re.compile(r"^PFM-(?:DEMO-)?(\d{4}-\d{2}-\d{2}-\d{4})(?:-\d+)?-(full|portable)\.zip$")
_APPLICATION = Path(__file__).resolve().parents[4]
_MOST = 200  # of the newest files in one folder


class BackupFile(BaseModel):
    name: str
    path: str
    kind: Kind | None  # not known if the user has renamed the file
    changed_at: str
    size_bytes: int


class Place(BaseModel):
    name: str
    path: str


class FolderContents(BaseModel):
    path: str
    parent: str | None
    folders: list[Place]
    backups: list[BackupFile]
    places: list[Place]


def new_file(folder: Path, kind: Kind, moment: datetime, *, is_demo: bool = False) -> Path:
    """A name that is still free, with the time of this computer, because the user looks for it in a folder."""
    start = f"PFM-{'DEMO-' if is_demo else ''}{moment.astimezone():%Y-%m-%d-%H%M}"
    names = [f"{start}-{kind}.zip", *(f"{start}-{number}-{kind}.zip" for number in range(2, 100))]
    return next(folder / name for name in names if not (folder / name).exists())


def list_backups(folder: Path) -> list[BackupFile]:
    """Every ZIP file, the newest first. Whether it really is a backup turns out when it is opened."""
    found = []
    for path in folder.iterdir():
        if path.suffix.lower() == ".zip" and not path.name.startswith(".") and path.is_file():
            match, state = _NAME.match(path.name), path.stat()
            kind: Kind | None = None if match is None else "full" if match[2] == "full" else "portable"
            changed = standard(datetime.fromtimestamp(state.st_mtime, UTC))
            found.append(
                BackupFile(name=path.name, path=str(path), kind=kind, changed_at=changed, size_bytes=state.st_size)
            )
    return sorted(found, key=lambda one: (one.changed_at, one.name), reverse=True)[:_MOST]


def _unusable(folder: Path) -> Problem:
    return Problem(
        "folder_unusable",
        f"This folder cannot be used: {folder}",
        "If it is on another drive, connect the drive. Otherwise choose another folder.",
        field="folder",
    )


def look_into(folder: Path) -> FolderContents:
    try:
        folder = folder.resolve(strict=True)
        inside = [one for one in folder.iterdir() if not one.name.startswith((".", "$")) and one.is_dir()]
        backups = list_backups(folder)
    except OSError:
        raise _unusable(folder) from None
    return FolderContents(
        path=str(folder),
        parent=None if folder.parent == folder else str(folder.parent),
        folders=[Place(name=one.name, path=str(one)) for one in sorted(inside, key=lambda one: one.name.casefold())],
        backups=backups,
        places=[Place(name=name, path=str(path)) for name, path in storage_places()],
    )


def complete_path(text: str) -> Path:
    path = Path(text).expanduser()
    if "\0" in text or not path.is_absolute():
        raise Problem("path_incomplete", "Choose a folder from the list.", field="folder")
    return path


def create_folder(parent: Path, name: str) -> Path:
    name = name.strip()
    if not name or name.startswith(".") or name.endswith(".") or re.search(r'[\x00-\x1f<>:"/\\|?*]', name):
        advice = 'It may not begin or end with a point, or contain one of these: < > : " / \\ | ? *'
        raise Problem("name_unusable", "Choose another name for the folder.", advice, field="name")
    folder = parent / name
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError:
        raise Problem("name_taken", "There is already something with this name.", status=409, field="name") from None
    except OSError:
        raise _unusable(parent) from None
    return folder


def choose_folder(settings: Settings, folder: Path | None) -> None:
    """Remember the folder on this computer. None means the usual one again."""
    if folder is None:
        settings.chosen_backup_folder.unlink(missing_ok=True)
        return
    if not folder.is_dir():
        raise _unusable(folder)
    folder = folder.resolve()
    for forbidden, name in ((settings.data, "with the data"), (_APPLICATION, "of the application")):
        if folder.is_relative_to(forbidden.resolve()):
            advice = "Backups must stay when that folder is lost or replaced. Choose another one, best on a USB drive."
            raise Problem("folder_unsafe", f"This is inside the folder {name}.", advice, status=409, field="folder")
    write_private(settings.chosen_backup_folder, str(folder))


def require_folder(settings: Settings) -> Path:
    """Only the usual folder is created. A chosen one that is missing is probably on a drive that is not connected."""
    folder = settings.backup_folder
    if folder == settings.default_backup_folder and not folder.exists():
        try:
            return private_folder(folder)
        except OSError:
            raise _unusable(folder) from None
    if not folder.is_dir():
        raise Problem(
            "backup_folder_missing",
            f"The backup folder is not there: {folder}",
            "Connect its drive, or choose another folder. No backup was made.",
        )
    return folder


def warnings_about(settings: Settings) -> list[str]:
    """What speaks against this folder. It can still be used."""
    folder, found = settings.backup_folder, []
    if problem := storage_problem(folder):
        found.append(f"{problem} Your complete finances would be copied there, and they are not encrypted.")
    existing = next(one for one in (folder, *folder.parents) if one.exists())
    if existing.stat().st_dev == settings.data.stat().st_dev:
        found.append(
            "It is on the same disk as your data, so both would be lost if the disk fails."
            " Copy the backups to a USB drive regularly, or choose a folder there."
        )
    return found
