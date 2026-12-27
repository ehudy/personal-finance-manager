"""The addresses for backups, for restoring one, and for the folder dialog."""

from fastapi import APIRouter, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from pfm.api.context import Context, InContext
from pfm.backup.files import Kind
from pfm.backup.folder import (
    BackupFile,
    FolderContents,
    Place,
    choose_folder,
    complete_path,
    create_folder,
    list_backups,
    look_into,
    warnings_about,
)  # fmt: skip
from pfm.backup.service import Preview, Reminder
from pfm.errors import Problem
from pfm.fields import Fields
from pfm.recurring.daily import process_today

router = APIRouter()
RESET = "RESET"


class BackupState(BaseModel):
    reminder: Reminder
    folder: str
    is_usual_folder: bool
    is_there: bool  # not if its drive is disconnected, or if there was no backup yet
    warnings: list[str]
    files: list[BackupFile]


class BackupWish(Fields):
    kind: Kind


class ChosenFolder(Fields):
    folder: str | None = Field(max_length=4000)  # None is the usual one


class NewFolder(Fields):
    parent: str = Field(max_length=4000)
    name: str = Field(max_length=200)


class ChosenFile(Fields):
    path: str = Field(max_length=4000)


class ReceivedFile(Fields):
    checksum: str = Field(min_length=64, max_length=64)


class Restoring(Fields):
    id: str = Field(min_length=64, max_length=64)


class NewSession(BaseModel):
    session: str


class Resetting(Fields):
    typed: str = Field(max_length=20)


class Reset(NewSession):
    backup: str  # the file with everything that was there before


@router.get("/backups")
def backups(context: InContext) -> BackupState:
    settings = context.settings
    folder, files = settings.backup_folder, []
    with context.database.read() as session:
        reminder = context.backups.reminder(session)
    try:
        is_there = folder.is_dir()
        files = list_backups(folder) if is_there else []
    except OSError:
        is_there = False
    return BackupState(
        reminder=reminder,
        folder=str(folder),
        is_usual_folder=folder == settings.default_backup_folder,
        is_there=is_there,
        warnings=warnings_about(settings) if is_there or folder == settings.default_backup_folder else [],
        files=files,
    )


@router.post("/backups", status_code=201)
def make_backup(wish: BackupWish, context: InContext) -> BackupFile:
    """Make a backup and check it completely. Only then does it count."""
    path = context.backups.make(wish.kind)
    return next(file for file in list_backups(path.parent) if file.name == path.name)


@router.post("/backups/download", response_class=Response)
def download_backup(context: InContext) -> Response:
    """A complete backup for the downloads folder of the browser."""
    made = context.backups.download()
    headers = {"Content-Disposition": f'attachment; filename="{made.name}"', "X-PFM-Checksum": made.checksum}
    return Response(made.content, media_type="application/zip", headers=headers)


@router.post("/backups/downloaded", status_code=204)
def confirm_download(received: ReceivedFile, context: InContext) -> None:
    """The page has received the whole file, so the backup counts."""
    context.backups.confirm_download(received.checksum)


@router.get("/backups/files/{name}", response_class=FileResponse)
def copy_of_backup(name: str, context: InContext) -> FileResponse:
    """A file of the backup folder, unchanged, for the downloads folder of the browser. No other file can be read."""
    try:
        file = next((one for one in list_backups(context.settings.backup_folder) if one.name == name), None)
    except OSError:
        file = None
    if file is None:
        advice = "It was moved or deleted, or its drive is not connected."
        raise Problem("backup_missing", "This backup is not in the backup folder any more.", advice, status=404)
    return FileResponse(file.path, media_type="application/zip")


@router.post("/backups/later", status_code=204)
def remind_later(context: InContext) -> None:
    context.backups.remind_later()


@router.put("/backups/folder", status_code=204)
def change_folder(chosen: ChosenFolder, context: InContext) -> None:
    choose_folder(context.settings, None if chosen.folder is None else complete_path(chosen.folder))


@router.get("/folders")
def folder_contents(context: InContext, path: str | None = None) -> FolderContents:
    """What the folder dialog shows. Without a path, it begins where the backups are."""
    if path is not None:
        return look_into(complete_path(path))
    usual = context.settings.backup_folder
    return look_into(next(one for one in (usual, *usual.parents) if one.is_dir()))


@router.post("/folders", status_code=201)
def new_folder(new: NewFolder) -> Place:
    folder = create_folder(complete_path(new.parent), new.name)
    return Place(name=folder.name, path=str(folder))


@router.post("/restore/check")
def check_backup(chosen: ChosenFile, context: InContext) -> Preview:
    """Check a backup completely and say what is in it. The current data stays as it is."""
    return context.backups.open(complete_path(chosen.path))


@router.delete("/restore", status_code=204)
def cancel_restore(context: InContext) -> None:
    context.backups.cancel()


@router.post("/restore")
def restore(wanted: Restoring, context: InContext) -> NewSession:
    """Replace the current data by the backup that was checked before.

    Every other open page is disconnected, because what it shows belongs to the data that was replaced. Saving
    something there could otherwise change a different record that has the same number.
    """
    context.backups.restore(wanted.id)
    return _begin_again(context)


@router.post("/demo/reset")
def reset_demo(context: InContext) -> NewSession:
    """Bring back the original demo data. In every other environment, this is refused."""
    context.backups.reset_demo()
    return _begin_again(context)


@router.post("/reset")
def reset(wanted: Resetting, context: InContext) -> Reset:
    """Delete all data of this installation, after a complete backup. Other installations have other data."""
    if wanted.typed != RESET:
        raise Problem("not_confirmed", f"Type {RESET} in capital letters.", "Nothing was changed.", field="typed")
    backup = context.backups.reset()
    return Reset(session=_begin_again(context).session, backup=str(backup))


def _begin_again(context: Context) -> NewSession:
    process_today(context.database)  # as after a start: the dates since the backup have passed
    context.keys.end_all_sessions()
    session = context.keys.exchange(context.keys.new_one_time_key())
    if session is None:
        raise RuntimeError("a new key was not accepted")
    return NewSession(session=session)
