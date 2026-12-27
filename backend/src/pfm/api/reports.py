"""The addresses for the first page, the reports, and the entries behind their numbers."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Query, Response

from pfm.api.context import InContext
from pfm.reports.catalog import Name, ReportName, list_reports, make_report
from pfm.reports.dashboard import Dashboard, read_dashboard
from pfm.reports.files import MEDIA, Format, make_file
from pfm.reports.lines import EntryLines, LinesWanted, read_lines
from pfm.reports.report import Report
from pfm.reports.view import Wish

router = APIRouter()


class FileWish(Wish):
    format: Format


@router.get("/dashboard")
def dashboard(context: InContext) -> Dashboard:
    with context.database.read() as session:
        return read_dashboard(session, date.today())  # noqa: DTZ011 - the day of this computer


@router.get("/reports")
def reports() -> list[ReportName]:
    return list_reports()


@router.get("/reports/{name}")
def report(name: Name, wish: Annotated[Wish, Query()], context: InContext) -> Report:
    with context.database.read() as session:
        return make_report(session, name, wish)


@router.get("/reports/{name}/file", response_class=Response)
def report_file(name: Name, wish: Annotated[FileWish, Query()], context: InContext) -> Response:
    """The same report as a file. Its name says which one it is and when it ends, and nothing about its content."""
    with context.database.read() as session:
        found = make_report(session, name, Wish.model_validate(wish.model_dump(exclude={"format"})))
    content = make_file(found, wish.format, datetime.now())  # noqa: DTZ005 - for the user, in the time of this computer
    headers = {"Content-Disposition": f'attachment; filename="{name}-{wish.date_to}.{wish.format}"'}
    return Response(content, media_type=MEDIA[wish.format], headers=headers)


@router.get("/entry-lines")
def entry_lines(wanted: Annotated[LinesWanted, Query()], context: InContext) -> EntryLines:
    """The single lines that a number of a budget or a report consists of."""
    with context.database.read() as session:
        return read_lines(session, wanted)
