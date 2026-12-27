"""Statements that are read from a file: which rows are already in the register, and which ones are missing.

A suggestion is only a suggestion. Nothing is matched or created without the user.
"""

import base64
import binascii
import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import Row, func, select, text
from sqlalchemy.orm import Session

from pfm import ledger
from pfm.clock import now
from pfm.db.models import (
    Account,
    AccountType,
    ImportBatch,
    ImportMapping,
    ImportRow,
    Payee,
    PayeeAlias,
    Posting,
    Reconciliation,
    Transaction,
)
from pfm.editing import find
from pfm.errors import Problem
from pfm.fields import Fields, Name, RecordId, to_minor, to_text
from pfm.names import clean, comparable
from pfm.payees import know_as
from pfm.reconciliation.files import Encoding, Format, Table, cell_text, read_table
from pfm.reconciliation.mapping import BankRow, Mapping, fits, headers_of, propose, read_rows
from pfm.reconciliation.statements import require_reconcilable
from pfm.register import entries

State = Literal["new", "matched", "created", "duplicate", "ignored", "error"]

_NEAR = 10  # days between the entry and the statement. Payments by card often take a week
_CERTAIN = 3
_SHOWN = 100  # rows of a preview, and entries for one row to choose from
_UNMATCHED = 200


# --- What the interface sends -------------------------------------------------------------------------------------


class StatementFile(Fields):
    account_id: RecordId
    file_name: Annotated[str, AfterValidator(lambda name: clean(name)[-200:] or "file")]
    content: str = Field(max_length=7_000_000)  # as base64

    def bytes(self) -> bytes:
        try:
            return base64.b64decode(self.content, validate=True)
        except binascii.Error:
            raise Problem("file_unreadable", "This file did not arrive completely.", "Choose it again.") from None


class PreviewFields(StatementFile):
    mapping: Mapping | None  # None to have one proposed
    sheet: str | None  # for the proposal
    encoding: Encoding | None


class ImportFields(StatementFile):
    mapping: Mapping
    template_name: Name | None  # saves what the columns mean, for the next file


class Match(Fields):
    row_id: RecordId
    posting_id: RecordId


class Matches(Fields):
    matches: list[Match] = Field(min_length=1, max_length=5_000)


class RowNumbers(Fields):
    row_ids: list[RecordId] = Field(min_length=1, max_length=5_000)


class Ignored(RowNumbers):
    is_ignored: bool


class MissingEntry(Fields):
    row_id: RecordId
    entry: entries.NewEntry
    knows_payee: bool  # the text of the bank becomes another name of the payee


class MissingEntries(Fields):
    entries: list[MissingEntry] = Field(min_length=1, max_length=1_000)


# --- What it receives ---------------------------------------------------------------------------------------------


class PreviewRow(BaseModel):
    number: int
    state: State
    reason: str | None
    date: date | None
    amount: str | None
    reference: str | None
    description: str | None


class ImportTemplate(BaseModel):
    id: int
    name: str
    mapping: Mapping


class RowCounts(BaseModel):
    """How many rows of a file are what."""

    new: int = 0
    matched: int = 0
    created: int = 0
    duplicate: int = 0
    ignored: int = 0
    error: int = 0


class FilePreview(BaseModel):
    format: Format
    sheets: list[str]
    mapping: Mapping
    template: str | None  # the saved one that fits
    columns: list[str]  # the headers, or what else says which column it is
    beginning: list[list[str]]  # the first rows as they are in the file
    rows: list[PreviewRow]  # what they mean. The first ones only
    counts: RowCounts
    money_in: str
    money_out: str
    date_from: date | None
    date_to: date | None
    imported_at: str | None  # when exactly this file was imported before


class EntryOnStatement(BaseModel):
    """An entry of the register, as far as it matters to find it on a statement."""

    posting_id: int
    transaction_id: int
    date: date
    amount: str
    description: str
    reference: str | None
    is_reconciled: bool


class ImportRowDetails(BaseModel):
    id: int
    number: int  # in the file
    cells: list[str]
    state: State
    reason: str | None
    date: date | None
    amount: str | None
    reference: str | None
    description: str | None
    entry: EntryOnStatement | None  # that belongs to it. For a duplicate, through the earlier file
    suggestion: EntryOnStatement | None
    is_certain: bool  # there is only this one entry for the row, and only this row for the entry
    payee_id: int | None  # for a new entry
    category_id: int | None


class ImportSummary(BaseModel):
    id: int
    account_id: int
    file_name: str
    created_at: str
    is_undone: bool
    counts: RowCounts


class ImportDetails(ImportSummary):
    reconciliation_id: int | None  # the statement in progress
    date_from: date | None
    date_to: date | None
    rows: list[ImportRowDetails]
    unmatched: list[EntryOnStatement]  # entries of these days that are not in the file
    unmatched_count: int


# --- Reading a file -----------------------------------------------------------------------------------------------


def _account(session: Session, account_id: int) -> tuple[Account, date]:
    account = find(session, Account, account_id)
    require_reconcilable(session, account)
    return account, session.get_one(Transaction, account.opening_transaction_id).txn_date


def list_templates(session: Session) -> list[ImportTemplate]:
    """The last one that was used comes first."""
    saved = session.scalars(select(ImportMapping).order_by(ImportMapping.updated_at.desc(), ImportMapping.id.desc()))
    return [
        ImportTemplate(id=one.id, name=one.name, mapping=Mapping(**json.loads(one.config_json)["mapping"]))
        for one in saved
    ]


def delete_template(session: Session, number: int) -> None:
    template = session.get(ImportMapping, number)
    if template is not None:
        session.delete(template)


def _known_mapping(session: Session, table: Table) -> tuple[str, Mapping] | None:
    """The saved one for a file with exactly these headers."""
    newest = select(ImportMapping).order_by(ImportMapping.updated_at.desc(), ImportMapping.id.desc())
    for one in session.scalars(newest):
        config = json.loads(one.config_json)
        # The sheet and the letters are those of this file, because banks give them changing names.
        mapping = Mapping(**config["mapping"] | {"sheet": table.sheet, "encoding": table.encoding})
        if config["headers"] and fits(table, mapping) and headers_of(table, mapping.header_row) == config["headers"]:
            return one.name, mapping
    return None


def _fingerprints(account: Account, rows: Iterable[BankRow]) -> dict[int, str]:
    """The same transaction in two files has the same one. Equal ones within a file are counted, so all are kept."""
    seen: Counter[tuple[object, ...]] = Counter()
    found = {}
    for row in rows:
        if row.state == "new":
            what = (
                account.id,
                str(row.day),
                row.amount,
                comparable(row.reference or ""),
                comparable(row.description or ""),
            )
            seen[what] += 1
            found[row.number] = hashlib.sha256(json.dumps([*what, seen[what]]).encode()).hexdigest()
    return found


# An entry that already belongs to a row of another file with the same fingerprint.
_DUPLICATE = """
    SELECT min(p.id) FROM import_rows o JOIN import_batches b ON b.id = o.batch_id AND b.status = 'committed'
    JOIN active_postings p ON p.id = o.posting_id WHERE o.fingerprint = {} AND o.batch_id <> {}"""


def _read(
    session: Session, file: StatementFile, mapping: Mapping | None, sheet: str | None, encoding: Encoding | None
) -> tuple[Account, bytes, Table, Mapping, str | None, list[BankRow]]:  # fmt: skip
    account, begins = _account(session, file.account_id)
    content = file.bytes()
    wanted = (mapping.sheet, mapping.encoding) if mapping else (sheet, encoding)
    table = read_table(content, sheet=wanted[0], encoding=wanted[1])
    name = None
    if mapping is None:
        is_debt = session.get_one(AccountType, account.account_type_id).ledger_class == "liability"
        name, mapping = _known_mapping(session, table) or (None, propose(table, is_debt=is_debt))
    elif not fits(table, mapping):
        advice = "Choose the columns again."
        raise Problem("columns_missing", "This file does not have all these columns.", advice, field="mapping")
    return account, content, table, mapping, name, list(read_rows(table, mapping, begins))


def preview_file(session: Session, fields: PreviewFields) -> FilePreview:
    """What would be imported. Nothing is saved."""
    _, content, table, mapping, name, rows = _read(session, fields, fields.mapping, fields.sheet, fields.encoding)
    account = session.get_one(Account, fields.account_id)
    fingerprints = _fingerprints(account, rows)
    known = _DUPLICATE.format("f.value", 0)
    found = session.execute(
        text(f"SELECT f.value FROM json_each(:all) f WHERE ({known}) IS NOT NULL"),  # noqa: S608
        {"all": json.dumps(list(fingerprints.values()))},
    )
    duplicates = set(found.scalars())
    states: dict[int, State] = {
        row.number: "duplicate" if fingerprints.get(row.number) in duplicates else row.state for row in rows
    }
    usable = [row for row in rows if row.state == "new"]
    amounts, days = [row.amount or 0 for row in usable], [row.day for row in usable if row.day]
    headers = table.rows[mapping.header_row - 1] if mapping.header_row else [""] * table.columns
    earlier = select(func.max(ImportBatch.created_at)).where(
        ImportBatch.file_sha256 == hashlib.sha256(content).hexdigest(), ImportBatch.account_id == account.id,
        ImportBatch.status == "committed",
    )  # fmt: skip
    return FilePreview(
        format=table.format, sheets=list(table.sheets), mapping=mapping, template=name,
        columns=[cell_text(cell) for cell in headers],
        beginning=[[cell_text(cell) for cell in row] for row in table.rows[:_SHOWN]],
        rows=[
            PreviewRow(
                number=row.number, state=states[row.number], reason=row.reason, date=row.day,
                amount=None if row.amount is None else to_text(row.amount), reference=row.reference,
                description=row.description,
            ) for place, row in enumerate(rows) if place < _SHOWN or row.state == "error"
        ],
        counts=_counts(states.values()),
        money_in=to_text(sum(amount for amount in amounts if amount > 0)),
        money_out=to_text(-sum(amount for amount in amounts if amount < 0)),
        date_from=min(days, default=None), date_to=max(days, default=None), imported_at=session.scalar(earlier),
    )  # fmt: skip


def _counts(states: Iterable[str]) -> RowCounts:
    return RowCounts(**{str(state): count for state, count in Counter(states).items()})


def _save_template(session: Session, name: str, table: Table, mapping: Mapping) -> ImportMapping:
    config = {"headers": headers_of(table, mapping.header_row), "mapping": mapping.model_dump()}
    template = session.scalar(select(ImportMapping).where(ImportMapping.name == name)) or ImportMapping(name=name)
    template.config_json, template.updated_at = json.dumps(config, ensure_ascii=False), now()
    session.add(template)
    session.flush()
    return template


def import_file(session: Session, fields: ImportFields) -> int:
    """Keeps the rows of the file. The register does not change yet."""
    account, content, table, mapping, _, rows = _read(session, fields, fields.mapping, None, None)
    if not any(row.state == "new" for row in rows):
        advice = "Look at the columns and the format of the dates and amounts."
        raise Problem("nothing_to_import", "There is no transaction in this file.", advice, field="mapping")
    template = _save_template(session, fields.template_name, table, mapping) if fields.template_name else None
    in_progress = (Reconciliation.account_id == account.id) & (Reconciliation.status == "in_progress")
    batch = ImportBatch(
        purpose="statement", file_format=table.format, file_name=fields.file_name,
        file_sha256=hashlib.sha256(content).hexdigest(), account_id=account.id,
        reconciliation_id=session.scalar(select(Reconciliation.id).where(in_progress)),
        mapping_id=template.id if template else None, status="committed", committed_at=now(),
    )  # fmt: skip
    session.add(batch)
    session.flush()
    fingerprints = _fingerprints(account, rows)
    session.add_all(
        ImportRow(
            batch_id=batch.id, row_no=row.number, raw_json=json.dumps(row.cells, ensure_ascii=False),
            txn_date=row.day, amount_minor=row.amount, currency_code=account.currency_code, reference=row.reference,
            description=row.description, fingerprint=fingerprints.get(row.number), status=row.state,
            error_text=row.reason,
        )
        for row in rows
    )  # fmt: skip
    session.flush()
    return batch.id


# --- Showing an import --------------------------------------------------------------------------------------------

# A row whose entry was deleted is open again, also while the entry is still in the recycle bin.
_ROWS = f"""
    SELECT r.*, a.id AS entry_id, CASE
        WHEN r.status IN ('ignored', 'error') THEN r.status
        WHEN a.id IS NOT NULL THEN r.status
        WHEN ({_DUPLICATE.format("r.fingerprint", "r.batch_id")}) IS NOT NULL THEN 'duplicate'
        ELSE 'new' END AS state
    FROM import_rows r LEFT JOIN active_postings a ON a.id = r.posting_id"""  # noqa: S608

_ENTRY = """
    p.id, p.transaction_id, p.txn_date, p.amount_minor, p.clear_status, p.reference,
    p.transaction_memo AS memo, p.payee_id,
    coalesce(y.name, (SELECT s.name FROM security_transactions d JOIN securities s ON s.id = d.security_id
      WHERE d.transaction_id = p.transaction_id), p.transaction_memo, (SELECT '[' || a.name || ']' FROM postings o
      JOIN accounts a ON a.ledger_account_id = o.ledger_account_id
      WHERE o.transaction_id = p.transaction_id AND o.id <> p.id ORDER BY o.line_no LIMIT 1), '') AS description"""
_ENTRIES = "active_postings p LEFT JOIN payees y ON y.id = p.payee_id"
_FREE = """p.kind <> 'opening_balance' AND NOT EXISTS (
    SELECT 1 FROM import_rows o JOIN import_batches b ON b.id = o.batch_id AND b.status = 'committed'
      AND b.purpose = 'statement' WHERE o.posting_id = p.id)"""


def _entry_details(row: Row[Any]) -> EntryOnStatement:
    return EntryOnStatement(
        posting_id=row.id, transaction_id=row.transaction_id, date=row.txn_date, amount=to_text(row.amount_minor),
        description=row.description, reference=row.reference, is_reconciled=row.clear_status == "reconciled",
    )  # fmt: skip


def _batch(session: Session, number: int, *, for_change: bool = False) -> ImportBatch:
    batch = session.get(ImportBatch, number)
    if batch is None:
        raise Problem("not_found", "This import no longer exists.", status=404)
    if for_change and batch.status != "committed":
        advice = "Perhaps in another tab. Import the file again if you need it."
        raise Problem("changed_meanwhile", "This import was undone.", advice, status=409)
    return batch


def list_imports(session: Session) -> list[ImportSummary]:
    counts: dict[int, dict[str, int]] = defaultdict(dict)
    for number, state, count in session.execute(
        text(f"SELECT batch_id, state, count(*) FROM ({_ROWS}) GROUP BY batch_id, state")  # noqa: S608
    ):
        counts[number][state] = count
    return [_summary(batch, counts[batch.id]) for batch in _newest_first(session)]


def _newest_first(session: Session) -> Iterable[ImportBatch]:
    return session.scalars(
        select(ImportBatch).where(ImportBatch.purpose == "statement").order_by(ImportBatch.id.desc())
    )


def _summary(batch: ImportBatch, counts: dict[str, int]) -> ImportSummary:
    assert batch.account_id is not None
    return ImportSummary(
        id=batch.id, account_id=batch.account_id, file_name=batch.file_name, created_at=batch.created_at,
        is_undone=batch.status == "undone", counts=RowCounts(**counts),
    )  # fmt: skip


def _similarity(row: Row[Any], entry: Row[Any], other_names: dict[int, list[str]]) -> int:
    """How well they fit, besides the amount and the date."""
    points = 0
    if row.reference and entry.reference and comparable(row.reference) == comparable(entry.reference):
        points += 20
    said = comparable(row.description or "")
    names = [
        comparable(entry.description.strip("[]")),
        comparable(entry.memo or ""),
        *other_names.get(entry.payee_id, ()),
    ]
    if said and any(name and (name in said or said in name) for name in names):
        points += 10
    elif set(said.split()) & {word for name in names for word in name.split() if len(word) > 2}:
        points += 5
    return points


def _suggest(session: Session, batch: ImportBatch, open_rows: Sequence[Row[Any]]) -> dict[int, tuple[Row[Any], bool]]:
    """For each row, the entry that probably belongs to it, and whether there is no other possibility."""
    account = session.get_one(Account, batch.account_id)
    found = session.execute(
        text(f"""
            WITH open AS MATERIALIZED (
              SELECT value ->> 0 AS id, value ->> 1 AS day, value ->> 2 AS amount FROM json_each(:rows)),
            near AS MATERIALIZED (
              SELECT {_ENTRY} FROM {_ENTRIES} WHERE p.ledger_account_id = :ledger
                AND p.amount_minor IN (SELECT amount FROM open) AND {_FREE}
                AND p.txn_date BETWEEN (SELECT date(min(day), :before) FROM open)
                                   AND (SELECT date(max(day), :after) FROM open))
            SELECT open.id AS row_id, abs(julianday(near.txn_date) - julianday(open.day)) AS days, near.*
            FROM open JOIN near ON near.amount_minor = open.amount
              AND near.txn_date BETWEEN date(open.day, :before) AND date(open.day, :after)"""),  # noqa: S608
        {
            "rows": json.dumps([[row.id, row.txn_date, row.amount_minor] for row in open_rows]),
            "ledger": account.ledger_account_id, "before": f"-{_NEAR} days", "after": f"+{_NEAR} days",
        },
    ).all()  # fmt: skip
    other_names = defaultdict(list)
    for payee_id, name in session.execute(select(PayeeAlias.payee_id, PayeeAlias.normalized_alias)):
        other_names[payee_id].append(name)
    by_id = {row.id: row for row in open_rows}
    pairs = [(_similarity(by_id[pair.row_id], pair, other_names) - int(pair.days), pair) for pair in found]
    rows_of, entries_of = Counter(pair.row_id for pair in found), Counter(pair.id for pair in found)
    chosen: dict[int, tuple[Row[Any], bool]] = {}
    taken: set[int] = set()
    # The best pair first. Equal ones in the order of the file, so that two equal purchases do not cross.
    for _, pair in sorted(pairs, key=lambda one: (-one[0], one[1].row_id, one[1].txn_date, one[1].id)):
        if pair.row_id not in chosen and pair.id not in taken:
            is_only = rows_of[pair.row_id] == 1 and entries_of[pair.id] == 1
            chosen[pair.row_id] = pair, is_only and pair.days <= _CERTAIN
            taken.add(pair.id)
    return chosen


def _payee_finder(session: Session) -> Callable[[str | None], int | None]:
    """The payee that the bank means: its exact name, or the longest name within the text of the bank."""
    names = dict(session.execute(select(PayeeAlias.normalized_alias, PayeeAlias.payee_id)).all())
    names |= dict(session.execute(select(Payee.normalized_name, Payee.id)).all())
    long_enough = sorted((name for name in names if len(name) > 2), key=len, reverse=True)
    known: dict[str, int | None] = {"": None}

    def find_in(description: str | None) -> int | None:
        said = comparable(description or "")
        if said not in known:
            padded = f" {said} "
            within = next((name for name in long_enough if f" {name} " in padded), None)
            known[said] = names.get(said, names[within] if within else None)
        return known[said]

    return find_in


def _last_categories(session: Session, payees: set[int]) -> dict[int, int]:
    """The active category that was last used with each payee."""
    found = session.execute(
        text("""
            SELECT t.payee_id, c.id, max(t.txn_date || printf('%020d', t.id)) FROM transactions t
            JOIN postings p ON p.transaction_id = t.id JOIN categories c ON c.ledger_account_id = p.ledger_account_id
            LEFT JOIN categories m ON m.id = c.parent_id
            WHERE t.payee_id IN (SELECT value FROM json_each(:payees)) AND t.deleted_at IS NULL
              AND c.is_active AND coalesce(m.is_active, 1) GROUP BY t.payee_id"""),
        {"payees": json.dumps(sorted(payees))},
    )
    return {payee: category for payee, category, _ in found}


def _entries(session: Session, numbers: Iterable[int]) -> dict[int, EntryOnStatement]:
    query = text(f"SELECT {_ENTRY} FROM {_ENTRIES} WHERE p.id IN (SELECT value FROM json_each(:ids))")  # noqa: S608
    found = session.execute(query, {"ids": json.dumps(list(numbers))})
    return {row.id: _entry_details(row) for row in found}


def _duplicates(session: Session, batch: ImportBatch) -> dict[int, int]:
    """The entries that belong to rows of earlier files."""
    query = text(f"""
        SELECT r.id, ({_DUPLICATE.format("r.fingerprint", "r.batch_id")}) FROM import_rows r
        WHERE r.batch_id = :batch AND r.fingerprint IS NOT NULL""")  # noqa: S608
    found = session.execute(query, {"batch": batch.id})
    return {row: posting for row, posting in found if posting is not None}


def _unmatched(
    session: Session, batch: ImportBatch, days: Sequence[str], suggested: Iterable[int]
) -> tuple[list[EntryOnStatement], int]:  # fmt: skip
    """Entries within the days of the file that no row belongs to."""
    if not days:
        return [], 0
    account = session.get_one(Account, batch.account_id)
    where = f"""{_ENTRIES} WHERE p.ledger_account_id = :ledger AND p.txn_date BETWEEN :first AND :last AND {_FREE}
        AND p.clear_status <> 'reconciled' AND p.id NOT IN (SELECT value FROM json_each(:suggested))"""  # noqa: S608
    values = {
        "ledger": account.ledger_account_id, "first": min(days), "last": max(days),
        "suggested": json.dumps(list(suggested)), "limit": _UNMATCHED,
    }  # fmt: skip
    count = session.scalar(text(f"SELECT count(*) FROM {where}"), values) or 0  # noqa: S608
    order = "ORDER BY p.txn_date, p.day_seq, p.id LIMIT :limit"
    rows = session.execute(text(f"SELECT {_ENTRY} FROM {where} {order}"), values)  # noqa: S608
    return [_entry_details(row) for row in rows], count


def read_import(session: Session, number: int) -> ImportDetails:
    batch = _batch(session, number)
    query = text(f"SELECT * FROM ({_ROWS}) WHERE batch_id = :batch ORDER BY row_no")  # noqa: S608
    rows = session.execute(query, {"batch": batch.id}).all()
    is_done = batch.status != "committed"
    open_rows = [] if is_done else [row for row in rows if row.state == "new"]
    suggested = _suggest(session, batch, open_rows) if open_rows else {}
    duplicates = _duplicates(session, batch)
    linked = {row.id: row.entry_id if row.entry_id else duplicates.get(row.id) for row in rows}
    known = _entries(session, {posting for posting in linked.values() if posting is not None})
    find_payee_in = _payee_finder(session)
    payees = {row.id: find_payee_in(row.description) for row in open_rows}
    categories = _last_categories(session, {payee for payee in payees.values() if payee is not None})
    days = [row.txn_date for row in rows if row.state not in {"ignored", "error"}]
    unmatched, count = ([], 0) if is_done else _unmatched(session, batch, days, [e.id for e, _ in suggested.values()])
    summary = _summary(batch, Counter(row.state for row in rows))
    in_progress = (Reconciliation.account_id == batch.account_id) & (Reconciliation.status == "in_progress")
    return ImportDetails(
        **summary.model_dump(), reconciliation_id=session.scalar(select(Reconciliation.id).where(in_progress)),
        date_from=min(days, default=None), date_to=max(days, default=None), unmatched=unmatched, unmatched_count=count,
        rows=[
            ImportRowDetails(
                id=row.id, number=row.row_no, cells=json.loads(row.raw_json), state=row.state, reason=row.error_text,
                date=row.txn_date, amount=None if row.amount_minor is None else to_text(row.amount_minor),
                reference=row.reference, description=row.description,
                entry=known.get(linked[row.id] or 0) if row.state in {"matched", "created", "duplicate"} else None,
                suggestion=_entry_details(suggested[row.id][0]) if row.id in suggested else None,
                is_certain=row.id in suggested and suggested[row.id][1],
                payee_id=payees.get(row.id), category_id=categories.get(payees.get(row.id) or 0),
            ) for row in rows
        ],
    )  # fmt: skip


def list_candidates(session: Session, number: int, row_id: int) -> list[EntryOnStatement]:
    """All entries with the same amount that belong to no other row, the nearest first. The date does not matter."""
    batch = _batch(session, number)
    row = _row(session, batch, row_id)
    account = session.get_one(Account, batch.account_id)
    query = text(f"""
        SELECT {_ENTRY} FROM {_ENTRIES} WHERE p.ledger_account_id = :ledger AND p.amount_minor = :amount AND {_FREE}
        ORDER BY abs(julianday(p.txn_date) - julianday(:day)), p.id LIMIT :limit""")  # noqa: S608
    values = {"ledger": account.ledger_account_id, "amount": row.amount_minor, "day": str(row.txn_date)}
    return [_entry_details(found) for found in session.execute(query, values | {"limit": _SHOWN})]


# --- Deciding -----------------------------------------------------------------------------------------------------


def _row(session: Session, batch: ImportBatch, row_id: int) -> ImportRow:
    row = session.get(ImportRow, row_id)
    if row is None or row.batch_id != batch.id:
        raise Problem("not_found", "This row does not belong to the import.", status=404)
    return row


def _is_active(session: Session, posting_id: int | None) -> bool:
    found = session.get(Posting, posting_id) if posting_id is not None else None
    return found is not None and session.get_one(Transaction, found.transaction_id).deleted_at is None


def _open_row(session: Session, batch: ImportBatch, row_id: int) -> ImportRow:
    row = _row(session, batch, row_id)
    if row.fingerprint is None or _is_active(session, row.posting_id):
        advice = "Perhaps in another tab. Nothing was changed now."
        raise Problem("changed_meanwhile", f"Row {row.row_no} is already done.", advice, status=409)
    return row


def match_rows(session: Session, number: int, fields: Matches) -> None:
    """The user says that these entries are the ones of the bank. The entries themselves stay as they are."""
    batch = _batch(session, number, for_change=True)
    ledger_id = session.get_one(Account, batch.account_id).ledger_account_id
    free = text(f"SELECT p.amount_minor FROM {_ENTRIES} WHERE p.id = :id AND p.ledger_account_id = :ledger AND {_FREE}")  # noqa: S608
    for match in fields.matches:
        row = _open_row(session, batch, match.row_id)
        session.flush()
        amount = session.scalar(free, {"id": match.posting_id, "ledger": ledger_id})
        if amount is None:
            advice = "It was deleted, or belongs to another row. Nothing was changed now."
            raise Problem("changed_meanwhile", f"The entry for row {row.row_no} is not free.", advice, status=409)
        if amount != row.amount_minor:
            title = f"The entry has another amount than row {row.row_no}."
            raise Problem("amount_differs", title, "Correct the entry first, if the bank is right.", status=409)
        row.status, row.posting_id = "matched", match.posting_id
        ledger.set_seen(session, match.posting_id, True)


def unmatch_rows(session: Session, number: int, fields: RowNumbers) -> None:
    batch = _batch(session, number, for_change=True)
    for row_id in fields.row_ids:
        row = _row(session, batch, row_id)
        if row.status == "matched" and row.posting_id is not None:
            ledger.set_seen(session, row.posting_id, False)
            row = _row(session, batch, row_id)
            row.status, row.posting_id = "new", None
            session.flush()


def ignore_rows(session: Session, number: int, fields: Ignored) -> None:
    """Rows that the user does not want. Those that are no transaction cannot be taken back."""
    batch = _batch(session, number, for_change=True)
    for row_id in fields.row_ids:
        row = _row(session, batch, row_id)
        if row.fingerprint is None:
            raise Problem("not_a_transaction", f"Row {row.row_no} is not a transaction.", status=409)
        if fields.is_ignored:
            row = _open_row(session, batch, row_id)
            row.status, row.posting_id = "ignored", None
        elif row.status == "ignored":
            row.status = "new"


def create_missing(session: Session, number: int, fields: MissingEntries) -> None:
    """Entries for rows that are not in the register. The user has seen each of them."""
    batch = _batch(session, number, for_change=True)
    account_id = batch.account_id
    for missing in fields.entries:
        sent = missing.entry
        row = _row(session, batch, missing.row_id)
        if _is_active(session, row.posting_id):
            posting = session.get_one(Posting, row.posting_id)
            if session.get_one(Transaction, posting.transaction_id).request_id == str(sent.request_id):
                continue  # the same request again, because its answer was lost
        row = _open_row(session, batch, missing.row_id)
        if sent.account_id != account_id or to_minor(sent.amount) != row.amount_minor:
            title = f"The new entry differs from row {row.row_no}."
            raise Problem("amount_differs", title, "Its account and amount have to be those of the file.", status=409)
        description = row.description or ""
        transaction = session.get_one(Transaction, entries.create_entry(session, sent))
        ledger_id = session.get_one(Account, account_id).ledger_account_id
        own = min(
            (one for one in transaction.postings if one.ledger_account_id == ledger_id), key=lambda one: one.line_no
        )
        if missing.knows_payee and transaction.payee_id is not None and not any(map(str.isdecimal, description)):
            know_as(session, transaction.payee_id, description)
        posting_id = own.id
        ledger.set_seen(session, posting_id, True)
        row = _row(session, batch, missing.row_id)
        row.status, row.posting_id = "created", posting_id
        session.flush()


def undo_import(session: Session, number: int) -> None:
    """The created entries go into the recycle bin, and the matched ones are free again. The history stays."""
    batch = _batch(session, number, for_change=True)
    rows = session.scalars(select(ImportRow).where(ImportRow.batch_id == batch.id, ImportRow.posting_id.is_not(None)))
    linked = [(row.id, row.posting_id, row.status) for row in rows]
    made = [posting for _, posting, status in linked if status == "created" and _is_active(session, posting)]
    if any(session.get_one(Posting, posting).clear_status == "reconciled" for posting in made):
        title = "Some of the created entries are already reconciled."
        raise Problem("reconciled", title, "Open their statement again first, and then undo the import.", status=409)
    for row_id, posting_id, status in linked:
        if status == "created" and _is_active(session, posting_id):
            transaction = session.get_one(Transaction, session.get_one(Posting, posting_id).transaction_id)
            entries.delete_entry(session, transaction.id, transaction.version)
        elif status == "matched" and posting_id is not None:
            ledger.set_seen(session, posting_id, False)
        row = session.get_one(ImportRow, row_id)
        row.status, row.posting_id = "new", None
        session.flush()
    session.get_one(ImportBatch, number).status = "undone"
