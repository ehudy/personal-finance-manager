"""The addresses for statements that are read from a file."""

from fastapi import APIRouter

from pfm.api.context import InContext
from pfm.api.household import Saved
from pfm.fields import RecordId
from pfm.reconciliation import imports

router = APIRouter()


@router.post("/statement-files/preview")
def preview_file(fields: imports.PreviewFields, context: InContext) -> imports.FilePreview:
    """What the file contains and would mean. Nothing is saved."""
    with context.database.read() as session:
        return imports.preview_file(session, fields)


@router.post("/statement-files/import", status_code=201)
def import_file(fields: imports.ImportFields, context: InContext) -> Saved:
    """Keeps the rows of the file. The register does not change yet."""
    with context.database.write() as session:
        return Saved(id=imports.import_file(session, fields))


@router.get("/import-templates")
def list_templates(context: InContext) -> list[imports.ImportTemplate]:
    with context.database.read() as session:
        return imports.list_templates(session)


@router.delete("/import-templates/{number}", status_code=204)
def delete_template(number: RecordId, context: InContext) -> None:
    with context.database.write() as session:
        imports.delete_template(session, number)


@router.get("/imports")
def list_imports(context: InContext) -> list[imports.ImportSummary]:
    with context.database.read() as session:
        return imports.list_imports(session)


@router.get("/imports/{number}")
def read_import(number: RecordId, context: InContext) -> imports.ImportDetails:
    with context.database.read() as session:
        return imports.read_import(session, number)


@router.get("/imports/{number}/rows/{row_id}/candidates")
def list_candidates(number: RecordId, row_id: RecordId, context: InContext) -> list[imports.EntryOnStatement]:
    """Entries with the same amount, to choose one by hand."""
    with context.database.read() as session:
        return imports.list_candidates(session, number, row_id)


@router.post("/imports/{number}/match", status_code=204)
def match_rows(number: RecordId, fields: imports.Matches, context: InContext) -> None:
    with context.database.write() as session:
        imports.match_rows(session, number, fields)


@router.post("/imports/{number}/unmatch", status_code=204)
def unmatch_rows(number: RecordId, fields: imports.RowNumbers, context: InContext) -> None:
    with context.database.write() as session:
        imports.unmatch_rows(session, number, fields)


@router.post("/imports/{number}/ignore", status_code=204)
def ignore_rows(number: RecordId, fields: imports.Ignored, context: InContext) -> None:
    with context.database.write() as session:
        imports.ignore_rows(session, number, fields)


@router.post("/imports/{number}/entries", status_code=204)
def create_missing(number: RecordId, fields: imports.MissingEntries, context: InContext) -> None:
    with context.database.write() as session:
        imports.create_missing(session, number, fields)


@router.post("/imports/{number}/undo", status_code=204)
def undo_import(number: RecordId, context: InContext) -> None:
    """The created entries go into the recycle bin, and the matched ones are free again."""
    with context.database.write() as session:
        imports.undo_import(session, number)
