"""The way from the chosen files to the finished import.

The interface always sends the files together with what the user has chosen, so nothing is kept between the steps. The
preview has a checksum. Only what the user has seen is imported.
"""

import base64
import binascii
import hashlib
import json
import logging
from collections import Counter
from datetime import date
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from pfm import ledger
from pfm.backup.service import Backups
from pfm.clock import now
from pfm.db.connection import Database, connection_of
from pfm.db.models import ImportBatch
from pfm.errors import Problem
from pfm.fields import Fields, RecordId, to_text
from pfm.names import clean, comparable
from pfm.quicken.content import Content, Kind, State, understand
from pfm.quicken.plan import Choices, Plan, make_plan
from pfm.quicken.qif import ENCODINGS, Encoding, Record, decode, read
from pfm.quicken.report import QuickenReport, ReviewItem, left_out, make_report, quicken_balances, review_items
from pfm.quicken.values import DateOrder, DecimalSign, Unreadable, has_new_years, read_date
from pfm.quicken.writing import keep_records, write

log = logging.getLogger("pfm.quicken")

LARGEST_FILES = 20_000_000  # all of them together
_SHOWN = 200  # entries of the preview
_UTF_16 = (b"\xff\xfe", b"\xfe\xff")
_SAMPLES = 5  # texts that show whether the letters are right


class QuickenFile(Fields):
    name: Annotated[str, AfterValidator(lambda name: clean(name)[-200:] or "file")]
    content: str = Field(max_length=28_000_000)  # as base64


class QuickenFiles(Fields):
    files: list[QuickenFile] = Field(min_length=1, max_length=200)
    choices: Choices


class QuickenWanted(QuickenFiles):
    seen: str = Field(max_length=64)  # the checksum of the preview


class Letters(BaseModel):
    """The same texts in one of the possible encodings."""

    encoding: Encoding
    samples: list[str]


class DateSample(BaseModel):
    text: str
    as_day: date | None  # if the day comes first
    as_month: date | None


class PlannedAccount(BaseModel):
    name: str  # in Quicken
    quicken_type: str
    is_named_by_file: bool
    is_investment: bool
    account_id: int | None  # None for a new one
    new_name: str
    account_type_id: int | None  # None for loans and other debts
    currency_code: str
    records: int
    new: int  # of them, that will be entered
    date_from: date | None
    date_to: date | None
    opening_balance: str
    quicken_balance: str  # at the end


class PlannedCategory(BaseModel):
    kind: Kind
    name: str
    is_new: bool


class PlannedSecurity(BaseModel):
    name: str
    symbol: str | None
    currency_code: str
    is_in_hundredths: bool
    is_new: bool
    transactions: int
    quotes: int  # how many prices there are


class PlannedEntry(BaseModel):
    date: date
    account: str
    payee: str | None
    text: str  # the categories, the other account, or the investment action
    amount: str
    state: State


class QuickenPreview(BaseModel):
    seen: str
    encoding: Encoding
    letters: list[Letters]
    date_order: DateOrder
    date_is_certain: bool
    dates: list[DateSample]
    decimal_sign: DecimalSign
    records: int
    new: int
    transfers: int
    one_sided: int
    known: int
    left_out: int
    similar: int
    payees: int
    quotes: int  # how many prices there are
    shares_without_cost: int
    accounts: list[PlannedAccount]
    categories: list[PlannedCategory]
    securities: list[PlannedSecurity]
    entries: list[PlannedEntry]  # the first ones, and all accounts among them
    notes: list[str]
    review: list[ReviewItem]
    obstacles: list[str]


class QuickenImport(BaseModel):
    id: int
    files: list[str]
    created_at: str
    entries: int
    review: int
    differences: int


class FinishedQuickenImport(BaseModel):
    id: int
    created_at: str
    report: QuickenReport


# --- Reading ------------------------------------------------------------------------------------------------------


def _bytes(files: list[QuickenFile]) -> list[bytes]:
    try:
        contents = [base64.b64decode(file.content, validate=True) for file in files]
    except binascii.Error:
        raise Problem("file_unreadable", "A file did not arrive completely.", "Choose it again.") from None
    if sum(map(len, contents)) > LARGEST_FILES:
        advice = (
            f"All files together can have {LARGEST_FILES // 1_000_000} MB. Import the accounts one after the other."
        )
        raise Problem("file_too_large", "These files are too large.", advice, field="files")
    return contents


def _understand(files: QuickenFiles) -> tuple[Content, Encoding, list[bytes]]:
    contents = _bytes(files.files)
    marked = [content.startswith(_UTF_16) for content in contents]
    others = b"\n".join(content for content, is_marked in zip(contents, marked, strict=True) if not is_marked)
    wanted = "utf-16" if all(marked) else files.choices.encoding or decode(others, None)[1]
    records: list[Record] = []
    for file, content, is_marked in zip(files.files, contents, marked, strict=True):
        records += read(file.name, decode(content, "utf-16" if is_marked else wanted)[0])
    understood = understand(records, files.choices.date_order)
    if not understood.registers:
        advice = "Export it again, with the transactions and the list of accounts."
        raise Problem("nothing_to_import", "There is no account in these files.", advice, field="files")
    return understood, wanted, contents


def _letters(contents: list[bytes]) -> list[Letters]:
    """Only texts with letters that are not the same in every encoding. UTF-16 files say themselves what they are."""
    files = [content for content in contents if not content.startswith(_UTF_16)]
    lines = [line for content in files for line in content.splitlines() if any(byte > 127 for byte in line)]
    samples = list(dict.fromkeys(line[1:] for line in lines if line[:1] in b"NPMLY"))[:_SAMPLES]
    found = []
    for encoding in ENCODINGS:
        if samples and encoding != "utf-16":
            found.append(Letters(encoding=encoding, samples=[one.decode(encoding, "replace") for one in samples]))
    return found


# --- The preview --------------------------------------------------------------------------------------------------


def _action(plan: Plan, row: Any) -> str:
    if row.is_valuation:
        return "Stated value"
    parts = [part.category or f"[{plan.targets[part.account].register.name}]" if part.account or part.category
             else "Adjustment" if part.is_adjustment else "No category" for part in row.parts]  # fmt: skip
    if row.trade:
        security = plan.content.securities[row.trade.security].name
        parts.insert(0, f"{row.trade.kind.replace('_', ' ').capitalize()}: {security}")
    return ", ".join(parts)


def _preview(plan: Plan, encoding: Encoding, contents: list[bytes]) -> QuickenPreview:
    content, states = plan.content, Counter(row.state for row in plan.rows)
    balances = quicken_balances(plan)
    by_account: dict[str, list[Any]] = {name: [] for name in plan.targets}
    for row in plan.rows:
        by_account[row.account].append(row)
    transactions = Counter(row.trade.security for row in plan.rows if row.trade)
    prices = Counter(name for name, _ in content.prices)

    def shown(name: str) -> PlannedAccount:
        target, rows = plan.targets[name], by_account[name]
        return PlannedAccount(
            name=target.register.name, quicken_type=target.register.quicken_type,
            is_named_by_file=target.register.is_named_by_file, is_investment=target.register.is_investment,
            account_id=target.account_id, new_name=target.name, account_type_id=target.type_id,
            currency_code=target.currency, records=len(rows), new=sum(row.state in {"new", "merged"} for row in rows),
            date_from=rows[0].day if rows else None, date_to=rows[-1].day if rows else None,
            opening_balance=to_text(target.file_opening), quicken_balance=to_text(balances[name]),
        )  # fmt: skip

    preview = QuickenPreview(
        seen="", encoding=encoding, letters=_letters(contents), date_order=content.order,
        date_is_certain=content.order_is_certain,
        dates=[DateSample(text=one, as_day=_read(one, "day", content), as_month=_read(one, "month", content))
               for one in content.dates],
        decimal_sign=content.sign, records=content.records, new=states["new"] + states["merged"],
        transfers=plan.transfers - len(plan.one_sided), one_sided=len(plan.one_sided),
        known=states["known"] + states["changed"], left_out=left_out(plan), similar=states["similar"],
        payees=len({comparable(row.payee) for row in plan.rows if row.payee}), quotes=len(content.prices),
        shares_without_cost=plan.without_cost, accounts=[shown(name) for name in plan.targets],
        categories=sorted(
            (PlannedCategory(kind=one.kind, name=": ".join(filter(None, [one.main, one.sub])),
                             is_new=one.category_id is None) for one in plan.categories.values()),
            key=lambda one: (one.kind, comparable(one.name)),
        ),
        securities=[
            PlannedSecurity(
                name=one.source.name, symbol=one.source.symbol, currency_code=one.currency,
                is_in_hundredths=one.is_in_hundredths, is_new=one.security_id is None,
                transactions=transactions[name], quotes=prices[name],
            ) for name, one in plan.securities.items()
        ],
        entries=[
            PlannedEntry(date=row.day, account=content.registers[row.account].name, payee=row.payee,
                         text=_action(plan, row), amount=to_text(row.amount), state=row.state)
            for row in plan.rows[:_SHOWN]
        ],
        notes=plan.notes, review=review_items(plan), obstacles=plan.obstacles,
    )  # fmt: skip
    everything = [preview.model_dump(mode="json"), [[row.identity, row.state] for row in plan.rows]]
    preview.seen = hashlib.sha256(json.dumps(everything).encode()).hexdigest()
    return preview


def _read(text: str, order: DateOrder, content: Content) -> date | None:
    try:
        return read_date(text, order, new_years=has_new_years(content.dates))
    except Unreadable:
        return None


def preview_files(session: Session, files: QuickenFiles) -> QuickenPreview:
    """What the files contain, and what would happen. Nothing is saved."""
    content, encoding, contents = _understand(files)
    return _preview(make_plan(session, content, files.choices), encoding, contents)


# --- The import ---------------------------------------------------------------------------------------------------


def import_files(database: Database, backups: Backups, wanted: QuickenWanted) -> int:
    """Everything that can be entered, or nothing at all. Before it, there is a complete backup that was checked."""
    content, encoding, contents = _understand(wanted)

    def plan_again(session: Session) -> Plan:
        plan = make_plan(session, content, wanted.choices)
        if plan.obstacles:
            raise Problem("not_ready", "Something has to be chosen first.", status=409, details=plan.obstacles)
        if _preview(plan, encoding, contents).seen != wanted.seen:
            advice = "Nothing was imported. The page now shows the current state. Look at it again."
            raise Problem("changed_meanwhile", "The data has changed in the meantime.", advice, status=409)
        if not any(row.state in {"new", "merged", "matched"} for row in plan.rows) and not _changes_accounts(plan):
            advice = "Everything that can be imported is already there."
            raise Problem("nothing_to_import", "There is nothing new in these files.", advice, status=409)
        return plan

    with database.read() as session:
        plan_again(session)
    backup = backups.make("full")
    content = _understand(wanted)[0]  # a plan changes what it was made from
    names = [file.name for file in wanted.files]
    with database.write() as session:
        plan = plan_again(session)
        written = write(session, plan)
        batch = ImportBatch(
            purpose="migration", file_format="qif", file_name=", ".join(names)[:1000],
            file_sha256=hashlib.sha256(b"".join(hashlib.sha256(one).digest() for one in contents)).hexdigest(),
            status="committed", committed_at=now(),
        )  # fmt: skip
        session.add(batch)
        session.flush()
        keep_records(session, plan, batch)
        report = make_report(session, plan, written, names, str(backup))
        batch.report_json = report.model_dump_json()
        session.flush()
        if ledger.accounting_problems(connection_of(session)):
            log.error("the import would have broken an accounting rule")
            advice = "Nothing was imported, and your data is unchanged."
            raise Problem("import_failed", "The result did not pass the check of the accounting rules.", advice)
        number = batch.id
    log.info("imported from Quicken, entries=%d problems=%d", report.counts.entries, report.counts.problems)
    return number


def _changes_accounts(plan: Plan) -> bool:
    """A file can also bring only an account, or only the opening balance of one that is there already."""
    return any(target.account_id is None or target.sets_opening for target in plan.targets.values())


# --- Earlier imports ----------------------------------------------------------------------------------------------


def _reports(session: Session) -> list[tuple[ImportBatch, QuickenReport]]:
    query = select(ImportBatch).where(ImportBatch.purpose == "migration", ImportBatch.report_json.is_not(None))
    return [(one, QuickenReport.model_validate_json(one.report_json or "")) for one in
            session.scalars(query.order_by(ImportBatch.id.desc()))]  # fmt: skip


def list_imports(session: Session) -> list[QuickenImport]:
    """The newest first."""
    return [
        QuickenImport(
            id=batch.id, files=report.files, created_at=batch.created_at, entries=report.counts.entries,
            review=len(report.review), differences=differences(report),
        ) for batch, report in _reports(session)
    ]  # fmt: skip


def differences(report: QuickenReport) -> int:
    return (
        sum(bool(one.reasons) for one in report.accounts if one.quicken_balance is not None)
        + sum(not one.is_same for one in report.holdings)
        + sum(not one.is_same for one in report.years)
    )


def read_import(session: Session, number: RecordId) -> FinishedQuickenImport:
    for batch, report in _reports(session):
        if batch.id == number:
            return FinishedQuickenImport(id=batch.id, created_at=batch.created_at, report=report)
    raise Problem("not_found", "This import no longer exists.", status=404)
