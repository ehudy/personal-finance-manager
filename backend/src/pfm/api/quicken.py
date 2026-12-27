"""The addresses for importing what Quicken has exported."""

from fastapi import APIRouter

from pfm.api.context import InContext
from pfm.api.household import Saved
from pfm.fields import RecordId
from pfm.quicken import service

router = APIRouter()


@router.post("/quicken/preview")
def preview(files: service.QuickenFiles, context: InContext) -> service.QuickenPreview:
    """What the files contain and would mean. Nothing is saved."""
    with context.database.read() as session:
        return service.preview_files(session, files)


@router.post("/quicken/import", status_code=201)
def import_files(wanted: service.QuickenWanted, context: InContext) -> Saved:
    """After a complete backup, everything that the preview has shown, or nothing."""
    return Saved(id=service.import_files(context.database, context.backups, wanted))


@router.get("/quicken")
def list_imports(context: InContext) -> list[service.QuickenImport]:
    with context.database.read() as session:
        return service.list_imports(session)


@router.get("/quicken/{number}")
def read_import(number: RecordId, context: InContext) -> service.FinishedQuickenImport:
    with context.database.read() as session:
        return service.read_import(session, number)
