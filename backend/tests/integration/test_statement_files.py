"""Statements from a file: which entries are there, which are missing, and that nothing happens by itself."""

import io
from collections.abc import Sequence
from contextlib import closing
from datetime import date, datetime

import pytest
from openpyxl import Workbook

from household import Household, to_account, to_category
from pfm.db.connection import connect_file
from pfm.db.models import PayeeAlias
from pfm.errors import Problem
from pfm.reconciliation import imports
from pfm.reconciliation.files import read_table
from pfm.reconciliation.mapping import read_amount, read_date

HEBREW = """בנק לדוגמה
חשבון 123

תאריך,אסמכתא,תיאור,חובה,זכות,יתרה
05/01/2026,1001,מכולת השכונה,"1,050.00",,8950.00
10/01/2026,1002,משכורת,,"9,000.50",17950.50
סה"כ,,,1050.00,9000.50,
"""


@pytest.fixture
def bank(household: Household) -> int:
    return household.open_account(opening_balance="1000.00")


@pytest.fixture
def food(household: Household) -> int:
    return household.add_category("Food")


@pytest.fixture(autouse=True)
def books_are_correct(household: Household):
    yield
    assert household.problems() == []


def of_bank(*rows: tuple[str, str, str]) -> bytes:
    lines = [f"{day},{amount},{text}" for day, amount, text in rows]
    return "\n".join(["Date,Amount,Description", *lines]).encode()


def states(household: Household, number: int) -> list[str]:
    return [row.state for row in household.imported(number).rows]


def workbook(*sheets: Sequence[Sequence[object]]) -> bytes:
    book, content = Workbook(), io.BytesIO()
    book.remove(book.active)
    for number, rows in enumerate(sheets, 1):
        sheet = book.create_sheet(f"Sheet {number}")
        for row in rows:
            sheet.append(row)
    book.save(content)
    return content.getvalue()


# --- Acceptance ---------------------------------------------------------------------------------------------------


def test_the_same_file_twice_adds_nothing(household, bank, food) -> None:
    """Acceptance point 4."""
    file = of_bank(("05/01/2026", "-50.00", "Shop"), ("06/01/2026", "-7.00", "Kiosk"))
    first = household.import_file(bank, file)
    assert len(household.create_missing(first)) == 2
    assert states(household, first) == ["created", "created"]
    preview = household.preview_file(bank, file)
    assert (preview.counts.duplicate, preview.counts.new) == (2, 0)
    assert preview.imported_at is not None
    second = household.import_file(bank, file)
    assert states(household, second) == ["duplicate", "duplicate"]
    assert household.register(bank).count == 3
    # A longer file from the same bank only adds what is new.
    third = household.import_file(bank, file + b"\n07/01/2026,-3.00,Kiosk")
    assert states(household, third) == ["duplicate", "duplicate", "new"]


def test_two_equal_purchases_on_one_day_are_both_kept(household, bank) -> None:
    """Acceptance point 5."""
    file = of_bank(("05/01/2026", "-12.00", "Bus"), ("05/01/2026", "-12.00", "Bus"))
    number = household.import_file(bank, file)
    assert len(household.create_missing(number)) == 2
    assert states(household, household.import_file(bank, file)) == ["duplicate", "duplicate"]
    more = household.import_file(bank, file + b"\n05/01/2026,-12.00,Bus")
    assert states(household, more) == ["duplicate", "duplicate", "new"]


def test_an_uncertain_match_is_never_accepted(household, bank, food) -> None:
    """Acceptance point 6. Not even a certain one is accepted without the user."""
    only = household.pay(bank, food, "50.00", "2026-01-04")
    for _ in range(2):
        household.pay(bank, food, "12.00", "2026-01-05")
    household.pay(bank, food, "8.00", "2026-01-01")  # a week before
    file = of_bank(("05/01/2026", "-50.00", "A"), ("06/01/2026", "-12.00", "B"), ("08/01/2026", "-8.00", "C"))
    number = household.import_file(bank, file)
    rows = household.imported(number).rows
    assert [row.state for row in rows] == ["new"] * 3
    assert [row.suggestion is not None for row in rows] == [True] * 3
    assert [row.is_certain for row in rows] == [True, False, False]
    assert {row.clear_status for row in household.register(bank).rows if row.kind == "ordinary"} == {"none"}
    assert household.accept_certain(number) == 1
    assert states(household, number) == ["matched", "new", "new"]
    cleared = [row.transaction_id for row in household.register(bank, clear_status="cleared").rows]
    assert cleared == [only]


# --- Matching -----------------------------------------------------------------------------------------------------


def test_matching_by_hand_and_back(household, bank, food) -> None:
    old = household.pay(bank, food, "50.00", "2026-01-01")
    household.pay(bank, food, "51.00", "2026-02-20")
    number = household.import_file(bank, of_bank(("20/02/2026", "-50.00", "A"), ("21/02/2026", "-50.00", "B")))
    first, second = household.imported(number).rows
    assert (first.suggestion, second.suggestion) == (None, None)  # seven weeks are too much to suggest it
    with household.database.read() as session:
        [candidate] = imports.list_candidates(session, number, first.id)
    assert candidate.transaction_id == old
    household.match(number, {first.number: candidate.posting_id})
    now = household.imported(number)
    assert now.rows[0].entry == candidate
    assert [entry.amount for entry in now.unmatched] == ["-51.00"]  # it is within the days of the file
    with pytest.raises(Problem, match="not free"):
        household.match(number, {second.number: candidate.posting_id})
    with pytest.raises(Problem, match="already done"):
        household.match(number, {first.number: candidate.posting_id})
    with pytest.raises(Problem, match="another amount"):
        household.match(number, {second.number: now.unmatched[0].posting_id})
    with household.database.write() as session:
        imports.unmatch_rows(session, number, imports.RowNumbers(row_ids=[first.id]))
    assert states(household, number) == ["new", "new"]
    assert household.register(bank, clear_status="cleared").count == 0


def test_the_better_entry_is_suggested(household, bank, food) -> None:
    """The reference and the payee say more than one day."""
    near = household.pay(bank, food, "20.00", "2026-01-10", payee_name="Pharmacy")
    named = household.pay(bank, food, "20.00", "2026-01-08", payee_name="Book shop")
    numbered = household.pay(bank, food, "20.00", "2026-01-06", reference="777")
    file = b"Date,Amount,Description,Reference\n10/01/2026,-20,BOOK SHOP LTD,\n10/01/2026,-20,X,777\n10/01/2026,-20,Y,"
    rows = household.imported(household.import_file(bank, file)).rows
    assert [row.suggestion.transaction_id for row in rows if row.suggestion] == [named, numbered, near]
    assert not any(row.is_certain for row in rows)


def test_a_transfer_is_called_by_its_other_account(household, bank) -> None:
    card = household.open_account("Card C", "Credit cards", opening_balance="-200.00", opening_date="2026-01-01")
    household.enter(bank, "-200.00", [to_account(card, "-200.00")], "2026-01-09")
    number = household.import_file(bank, of_bank(("09/01/2026", "-200.00", "CARD C PAYMENT")))
    (row,) = household.imported(number).rows
    assert row.suggestion is not None
    assert (row.suggestion.description, row.is_certain) == ("[Card C]", True)


def test_a_reconciled_entry_can_belong_to_a_row(household, bank, food) -> None:
    shop = household.pay(bank, food, "50.00", "2026-01-05")
    household.reconcile(bank, "1000.00", "950.00", "2026-01-31", shop)
    number = household.import_file(bank, of_bank(("05/01/2026", "-50.00", "Shop")))
    [row] = household.imported(number).rows
    assert row.suggestion is not None and row.suggestion.is_reconciled
    household.accept_certain(number)
    household.undo_import(number)
    assert household.register(bank, clear_status="reconciled").count == 1


def test_a_file_helps_to_reconcile(household, bank, food) -> None:
    household.pay(bank, food, "50.00", "2026-01-05")
    statement = household.begin_statement(bank, "1000.00", "943.00", "2026-01-31")
    number = household.import_file(bank, of_bank(("05/01/2026", "-50.00", "Shop"), ("06/01/2026", "-7.00", "Kiosk")))
    assert household.imported(number).reconciliation_id == statement
    household.accept_certain(number)
    assert household.statement(statement).difference == "-7.00"
    household.create_missing(number)
    assert household.statement(statement).difference == "0.00"
    household.complete(statement)
    with pytest.raises(Problem, match="already reconciled"):
        household.undo_import(number)


# --- Missing entries ----------------------------------------------------------------------------------------------


def test_missing_entries_know_their_payee(household, bank, food) -> None:
    household.pay(bank, food, "50.00", "2026-01-05", payee_name="Shop")
    file = of_bank(("05/02/2026", "-31.00", "SHOP Haifa"), ("06/02/2026", "-9.00", "Unknown"))
    number = household.import_file(bank, file)
    first, second = household.imported(number).rows
    assert (first.payee_id, first.category_id) == (household.payee_of(first_entry(household, bank)), food)
    assert (second.payee_id, second.category_id) == (None, None)
    [made] = household.create_missing(number, second.number, payee_name="Kiosk", knows_payee=True, category_id=food)
    assert household.payee_of(made) is not None
    later = household.import_file(bank, of_bank(("06/03/2026", "-9.00", "unknown")))
    [row] = household.imported(later).rows
    assert (row.payee_id, row.category_id) == (household.payee_of(made), food)


def first_entry(household: Household, account: int) -> int:
    return next(row.transaction_id for row in household.register(account).rows if row.kind == "ordinary")


def test_a_text_with_a_number_is_no_name(household, bank) -> None:
    number = household.import_file(bank, of_bank(("06/02/2026", "-9.00", "Card 4711")))
    household.create_missing(number, payee_name="Kiosk", knows_payee=True)
    with household.database.read() as session:
        assert session.query(PayeeAlias).count() == 0


def test_a_new_entry_has_to_agree_with_its_row(household, bank, food) -> None:
    number = household.import_file(bank, of_bank(("06/02/2026", "-9.00", "Kiosk")))
    [row] = household.imported(number).rows
    for account, amount in ((bank, "-9.01"), (household.open_account("Other"), "-9.00")):
        entry = household.entry_fields(account, amount, [to_category(food, amount)], request_id="0" * 32)
        fields = imports.MissingEntries(entries=[{"row_id": row.id, "entry": entry, "knows_payee": False}])
        with pytest.raises(Problem, match="differs from row 2"), household.database.write() as session:
            imports.create_missing(session, number, fields)
    assert household.register(bank).count == 1


def test_the_same_request_again_creates_nothing(household, bank, food) -> None:
    number = household.import_file(bank, of_bank(("06/02/2026", "-9.00", "Kiosk")))
    [row] = household.imported(number).rows
    entry = household.entry_fields(bank, "-9.00", [to_category(food, "-9.00")], request_id="0" * 32)
    fields = imports.MissingEntries(entries=[{"row_id": row.id, "entry": entry, "knows_payee": False}])
    for _ in range(2):
        with household.database.write() as session:
            imports.create_missing(session, number, fields)
    assert household.register(bank).count == 2


def test_a_deleted_entry_opens_its_row_again(household, bank) -> None:
    file = of_bank(("06/02/2026", "-9.00", "Kiosk"))
    number = household.import_file(bank, file)
    [made] = household.create_missing(number)
    household.delete_entry(made)
    assert states(household, number) == ["new"]
    assert states(household, household.import_file(bank, file)) == ["new"]
    household.erase_entry(made)
    assert states(household, number) == ["new"]


def test_undoing_an_import(household, bank, food) -> None:
    household.pay(bank, food, "50.00", "2026-01-05")
    file = of_bank(("05/01/2026", "-50.00", "Shop"), ("06/01/2026", "-7.00", "Kiosk"))
    number = household.import_file(bank, file)
    household.accept_certain(number)
    household.create_missing(number)
    household.undo_import(number)
    assert (household.register(bank).count, household.recycle_bin().count) == (2, 1)
    assert household.register(bank, clear_status="cleared").count == 0
    details = household.imported(number)
    assert (details.is_undone, details.unmatched, [row.suggestion for row in details.rows]) == (True, [], [None, None])
    with pytest.raises(Problem, match="was undone"):
        household.create_missing(number)
    assert states(household, household.import_file(bank, file)) == ["new", "new"]


def test_rows_that_are_not_wanted(household, bank) -> None:
    file = b"Date,Amount,Description\n06/02/2026,-9.00,Kiosk\nTotal,-9.00,"
    number = household.import_file(bank, file)
    first, total = household.imported(number).rows
    assert (total.state, total.reason) == ("error", "The date cannot be read.")
    for is_ignored, state in ((True, "ignored"), (False, "new")):
        with household.database.write() as session:
            imports.ignore_rows(session, number, imports.Ignored(row_ids=[first.id], is_ignored=is_ignored))
        assert states(household, number)[0] == state
    with pytest.raises(Problem, match="not a transaction"), household.database.write() as session:
        imports.ignore_rows(session, number, imports.Ignored(row_ids=[total.id], is_ignored=True))


# --- Files --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1255"])
def test_a_hebrew_statement_is_understood(household, bank, encoding: str) -> None:
    preview = household.preview_file(bank, HEBREW.encode(encoding))
    rows = [(row.state, str(row.date), row.amount, row.reference, row.description) for row in preview.rows]
    assert rows[:2] == [
        ("new", "2026-01-05", "-1050.00", "1001", "מכולת השכונה"), ("new", "2026-01-10", "9000.50", "1002", "משכורת"),
    ]  # fmt: skip
    assert (preview.mapping.header_row, preview.money_in, preview.money_out) == (4, "9000.50", "1050.00")
    assert [row.state for row in preview.rows[2:]] == ["ignored"]  # the totals


def test_an_excel_statement(household) -> None:
    card = household.open_account("Card", "Credit cards")
    first = [["Card ending 0000"], [], ["Transaction date", "Merchant", "Charge amount"]]
    rows = [
        [datetime(2026, 1, 5), "Shop", 50],  # noqa: DTZ001
        [date(2026, 1, 6), "Kiosk", 7.1 + 0.2],
        ["07/01/2026", "Refund", "-3.5"],
    ]
    content = workbook([*first, *rows], [["Another sheet"]])
    preview = household.preview_file(card, content)
    assert (preview.format, preview.sheets, preview.mapping.sheet) == ("xlsx", ["Sheet 1", "Sheet 2"], "Sheet 1")
    assert preview.mapping.is_reversed  # a card says without a minus what was paid
    assert [(str(row.date), row.amount) for row in preview.rows] == [
        ("2026-01-05", "-50.00"), ("2026-01-06", "-7.30"), ("2026-01-07", "3.50"),
    ]  # fmt: skip
    assert household.preview_file(card, content, sheet="Sheet 2").beginning == [["Another sheet"]]


def test_columns_are_remembered(household, bank) -> None:
    file = b"When;What;How much\n01.02.2026;Shop;-5,50"
    guess = household.preview_file(bank, file)
    assert (guess.template, guess.mapping.header_row) == (None, 0)
    right = {"header_row": 1, "date_column": 0, "description_column": 1, "amount_column": 2, "decimal_mark": "comma"}
    household.import_file(bank, file, "My bank", **right)
    again = household.preview_file(bank, b"When;What;How much\n02.03.2026;Kiosk;-1.005,50")
    assert (again.template, again.rows[0].amount, again.rows[0].description) == ("My bank", "-1005.50", "Kiosk")
    assert household.preview_file(bank, b"When;What;Price\n02.03.2026;Kiosk;-1.005,50").template is None
    household.import_file(bank, file, "my BANK", **right)  # the same name replaces it
    with household.database.write() as session:
        [template] = imports.list_templates(session)
        imports.delete_template(session, template.id)
    assert household.preview_file(bank, file).template is None


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"", "is empty"),
        (b"\n \n", "is empty"),
        (b"%PDF-1.7", "is a PDF"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1", "of the old kind"),
        (b"<html><table>", "is a web page"),
        (b"PK\x03\x04 broken", "Excel file cannot be read"),
        (b"a,b\0c", "not a CSV or Excel file"),
        (b"x," * 70 + b"x", "more than 60 columns"),
        (b"a,b\n" * 5_001, "more than 5,000 rows"),
        (b"a" * 5_000_001, "larger than 5 MB"),
    ],
)
def test_files_that_are_no_statement(content: bytes, expected: str) -> None:
    with pytest.raises(Problem, match=expected) as refused:
        read_table(content)
    assert refused.value.code == "file_unreadable"


def test_what_does_not_fit_is_refused(household, bank) -> None:
    file = of_bank(("05/01/2026", "-50.00", "Shop"))
    mapping = household.preview_file(bank, file).mapping.model_dump()
    with pytest.raises(Problem, match="does not have all these columns"):
        household.preview_file(bank, file, mapping | {"amount_column": 9})
    with pytest.raises(Problem, match="no transaction"):
        household.import_file(bank, of_bank(("05/01/2025", "-50.00", "Before the account")))
    fund = household.open_account("Fund", "Pension funds")
    with pytest.raises(Problem, match="stated by hand"):
        household.preview_file(fund, file)


@pytest.mark.parametrize(
    ("text", "mark", "expected"),
    [
        ("1,234.56", "point", 123456), ("1.234,56", "comma", 123456), ("-5", "point", -500), ("5-", "point", -500),
        ("(5.10)", "point", -510), ("\u200e-5.1\u200e", "point", -510), ("₪ 5", "point", 500), ("5 ש\"ח", "point", 500),
        ("\u22125", "point", -500), (".5", "point", 50), ("+7", "point", 700), ("1'000", "point", 100000),
        ("5.100", "point", 510),
        ("1.234,56", "point", None), ("1,23", "point", None), ("1,2345", "point", None), ("5.123", "point", None),
        ("5.5.5", "point", None), ("--5", "point", None), ("five", "point", None), ("", "point", None),
        ("1e5", "point", None), ("9" * 30, "point", None), ("٥", "point", None),
    ],
)  # fmt: skip
def test_amounts_are_read_exactly_or_not_at_all(text: str, mark: str, expected: int | None) -> None:
    assert read_amount(text, mark) == expected


@pytest.mark.parametrize(
    ("text", "order", "expected"),
    [
        ("5/1/2026", "dmy", "2026-01-05"), ("05.01.26", "dmy", "2026-01-05"), ("1/5/2026", "mdy", "2026-01-05"),
        ("2026-01-05", "ymd", "2026-01-05"), ("2026-01-05T10:30:00", "ymd", "2026-01-05"),
        ("05/01/2026 10:30", "dmy", "2026-01-05"), ("13/13/2026", "dmy", None), ("2026-01-05", "dmy", None),
        ("5/1", "dmy", None), ("30/02/2026", "dmy", None), ("05/01/206", "dmy", None), ("today", "dmy", None),
    ],
)  # fmt: skip
def test_dates_are_read_exactly_or_not_at_all(text: str, order, expected: str | None) -> None:
    found = read_date(text, order)
    assert (None if found is None else str(found)) == expected


def test_large_files_and_accounts_are_quick(household, bank, food) -> None:
    """5,000 rows against 20,000 entries. A slow way of comparing them would take minutes."""
    household.pay_many(bank, food, 20_000)
    with closing(connect_file(household.database.path)) as connection:
        found = connection.execute("""SELECT strftime('%d/%m/%Y', txn_date), amount_minor FROM active_postings
            WHERE ledger_account_id = 9 AND kind = 'ordinary' ORDER BY txn_date DESC LIMIT 4900""").fetchall()
    rows = [(day, f"{-(-amount // 100)}.{-amount % 100:02}", "Shop") for day, amount in found]
    with household.database.write() as session:
        session.connection().exec_driver_sql(
            "UPDATE transactions SET txn_date = '1996-01-01' WHERE kind = 'opening_balance'"
        )
    file = of_bank(*[(day, f"-{amount.removeprefix('-')}", text) for day, amount, text in rows])
    number = household.import_file(bank, file)
    started = datetime.now()  # noqa: DTZ005
    details = household.imported(number)
    assert (datetime.now() - started).total_seconds() < 5  # noqa: DTZ005
    assert sum(row.suggestion is not None for row in details.rows) > 4000
