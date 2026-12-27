"""Reading registers: running balances, searching, sorting, and what the application remembers."""

import random
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from functools import partial

import pytest
from sqlalchemy import event

from household import Household, to_account, to_category
from pfm.config import Environment, Settings
from pfm.db.connection import Database
from pfm.db.migrate import prepare_database
from pfm.db.models import Transaction
from pfm.register import entries, memory
from pfm.register.rows import RowDetails
from pfm.register.search import amounts, pattern

COLUMNS = (
    "date", "account", "reference", "payee", "category", "transfer_account", "comment", "outgoing", "incoming",
    "clear_status",
)  # fmt: skip


@pytest.fixture(scope="module")
def year(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict]:
    """A household with a year of entries of every kind, used by the tests that only read."""
    folder = tmp_path_factory.mktemp("year")
    settings = Settings(Environment.TEST, folder, folder, 0)
    settings.create_folders()
    prepare_database(settings)
    database = Database(settings.database)
    household = Household(database)
    chance = random.Random(7)  # noqa: S311
    accounts = [household.open_account(name, opening_balance="100.00") for name in ("Bank A", "Savings", "Zoo fund")]
    main = [household.add_category(name) for name in ("Food", "Car", "Éducation", "אוכל")]
    categories = [*main, *(household.add_category(name, parent_id=main[0]) for name in ("Groceries", "Bakery"))]
    payees = ["Corner Shop", "corner bakery", "Ångström", "מכולת", "Zoo", None]
    comments = [None, "Bread", "for the CAR", "Émile's birthday", 'חשבון חשמל ת"א', "100% * [wool]"]
    with database.write() as session:
        for number in range(300):
            account, other = chance.sample(accounts, 2)
            values = [f"{chance.randrange(-30000, 30000) / 100:.2f}" for _ in range(chance.choice([1, 1, 1, 3]))]
            lines = [to_category(chance.choice(categories), value, chance.choice(comments)) for value in values]
            if chance.random() < 0.25:
                lines[-1] = to_account(other, values[-1])
                lines[0] = to_account(other, values[0])  # often another line, so the other register shows two rows
            total = str(sum(map(Decimal, values)))
            day = str(date(2026, 1, 1) + timedelta(days=chance.randrange(120)))
            fields = household.entry_fields(
                account, total, lines, day, payee_name=chance.choice(payees), comment=chance.choice(comments),
                reference=chance.choice([None, None, str(number), f"A-{number}"]),
                request_id=f"00000000-0000-4000-8000-{number:012}",
            )  # fmt: skip
            made = entries.create_entry(session, entries.NewEntry(**fields))
            if chance.random() < 0.1:
                entries.delete_entry(session, made, 1)
    assert household.problems() == []
    yield {"household": household, "accounts": accounts, "main": main, "categories": categories}
    database.close()


def test_a_filtered_register_shows_the_same_balances(year) -> None:
    """Acceptance point 3, for every way to look at every register."""
    household = year["household"]
    for account in year["accounts"]:
        complete = household.register(account)
        balance = Decimal(0)
        for row in complete.rows:
            balance += Decimal(row.amount)
            assert Decimal(row.balance) == balance
        assert complete.rows[-1].balance == household.account(account).balance == complete.sum
        places = [(row.date, row.id) for row in complete.rows]
        assert [day for day, _ in places] == sorted(day for day, _ in places)
        assert len(complete.rows) == complete.count > 100
        known = {row.id: row for row in complete.rows}
        views = [
            *({"sort": column, "descending": descending} for column in COLUMNS for descending in (False, True)),
            {"search": "corner"}, {"search": "car bread"}, {"category_id": year["main"][0]}, {"direction": "incoming"},
            {"date_from": "2026-02-01", "date_to": "2026-02-28", "sort": "payee"}, {"amount_to": "50"},
        ]  # fmt: skip
        for view in views:
            found = household.register(account, **view)
            assert all(row == known[row.id] for row in found.rows), view
            assert found.count == len(found.rows) == len({row.id for row in found.rows}), view
            assert Decimal(found.sum) == sum(Decimal(row.amount) for row in found.rows), view
            assert (
                found.count == complete.count if "sort" in view and len(view) == 2 else 0 < found.count < complete.count
            )


def lines_of(year: dict, row: RowDetails) -> set[int]:
    return {line.category_id for line in row.lines if line.category_id}


def test_the_filters(year) -> None:
    household, (bank, savings, _) = year["household"], year["accounts"]
    complete = household.register(bank).rows

    def found(**view) -> list[int]:
        return [row.id for row in household.register(bank, **view).rows]

    def expected(condition) -> list[int]:
        chosen = [row.id for row in complete if condition(row)]
        assert 0 < len(chosen) < len(complete)
        return chosen

    food, *_, groceries, bakery = year["categories"]
    assert found(category_id=food) == expected(lambda row: lines_of(year, row) & {food, groceries, bakery})
    assert found(category_id=bakery) == expected(lambda row: bakery in lines_of(year, row))
    assert found(account_id=savings) == expected(
        lambda row: row.entered_in == savings or any(line.account_id == savings for line in row.lines)
    )
    payee = next(row.payee_id for row in complete if row.payee == "Zoo")
    assert found(payee_id=payee) == expected(lambda row: row.payee == "Zoo")
    assert found(date_from="2026-02-03", date_to="2026-03-04") == expected(
        lambda row: date(2026, 2, 3) <= row.date <= date(2026, 3, 4)
    )
    assert found(amount_from="50.00", amount_to="-100") == expected(lambda row: 50 <= abs(Decimal(row.amount)) <= 100)
    assert found(direction="outgoing") == expected(lambda row: Decimal(row.amount) < 0)
    assert found(direction="outgoing", payee_id=payee) == expected(
        lambda row: Decimal(row.amount) < 0 and row.payee == "Zoo"
    )


def test_the_search(year) -> None:
    """Every word must appear somewhere: in a name, a comment, a reference, an amount or a date."""
    household, (bank, savings, _) = year["household"], year["accounts"]
    complete = household.register(bank).rows

    def found(search: str) -> list[int]:
        return [row.id for row in household.register(bank, search=search).rows]

    def expected(condition) -> list[int]:
        chosen = [row.id for row in complete if condition(row)]
        assert chosen
        return chosen

    def comments(row: RowDetails) -> str:
        with household.database.read() as session:
            whole = session.get_one(Transaction, row.transaction_id)
            return " | ".join(filter(None, [whole.memo, *(line.comment for line in row.lines)]))

    groceries, education = year["categories"][4], year["main"][2]
    assert found("GROCER") == expected(lambda row: groceries in lines_of(year, row))
    assert found("éduc") == found("ÉDUC") == expected(lambda row: education in lines_of(year, row))
    assert found("ångström") == expected(lambda row: row.payee == "Ångström")
    assert found("מכולת") == expected(lambda row: row.payee == "מכולת")
    assert found("ÉMILE'S") == found("émile’s") == expected(lambda row: "Émile's" in comments(row))
    assert found("ת״א") == expected(lambda row: 'ת"א' in comments(row))
    assert found("100%") == found("* [wool]") == found("[W") == expected(lambda row: "wool" in comments(row))
    assert found("corner bread") == expected(lambda row: "orner" in (row.payee or "") and "Bread" in comments(row))
    assert found("savings") == expected(
        lambda row: row.entered_in == savings or any(line.account_id == savings for line in row.lines)
    )
    assert found("[savings]") == found("savings")  # as the register writes it
    assert found("opening") == expected(lambda row: row.kind == "opening_balance")
    assert found("a-2") == expected(lambda row: "A-2" in (row.reference or ""))
    assert found("03/2026") == expected(lambda row: row.date.month == 3)
    on_a_day = expected(lambda row: row.date == date(2026, 3, 5))
    assert found("05/03/2026") == found("5/3/2026") == found("05.03.26") == found("5-3") == on_a_day
    assert found("5/3/202") == found("5/3/") == on_a_day  # while the user types
    assert found("5/") == expected(lambda row: row.date.day == 5)
    assert found("3/2026") == expected(lambda row: row.date.month == 3)
    assert found("/2026") == [row.id for row in complete]
    assert found("5/3/2025") == []
    amount = complete[5].amount.lstrip("-")
    assert complete[5].id in found(amount)
    assert found("*") == found("[wool]")
    assert found("nothing of this kind") == found("?") == found("[a-z]") == []
    assert found("  ") == [row.id for row in complete]
    # The name of the register itself would find everything.
    assert found("Bank") == []
    assert household.everything(search="bank").count == len(household.everything(account_id=bank).rows)


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("54", (5400, 5499)), ("54.9", (5490, 5499)), ("54.90", (5490, 5490)), ("54.", (5400, 5499)),
        ("-1,234.5", (123450, 123459)), ("+0", (0, 99)), ("12,34", None), ("1.234", None), ("5e3", None), ("٣", None),
        ("", None), ("12345678901234", None),
    ],
)  # fmt: skip
def test_amounts_in_a_search(typed: str, expected: tuple[int, int] | None) -> None:
    assert amounts(typed) == expected


def test_the_pattern_of_a_search() -> None:
    assert pattern("a*^]?") == "*[Aa][*]^][?]*"
    assert pattern("1–2") == pattern("1-2") == "*1[-־‐‑‒–—−]2*"
    assert pattern("ß") == "*ß*"  # its capital has two letters


def test_every_question_uses_an_index_for_the_names(year) -> None:
    """Without one, SQLite compares every row with every name. With many of both, sorting then takes many seconds."""
    household, plans = year["household"], []
    engine = household.database._engine

    @event.listens_for(engine, "before_cursor_execute")
    def explain(_connection, cursor, statement: str, parameters, *_rest) -> None:
        if "names" in statement:
            plans.append([row[3] for row in cursor.execute("EXPLAIN QUERY PLAN " + statement, parameters).fetchall()])

    for read in (household.everything, household.recycle_bin, partial(household.register, year["accounts"][0])):
        for column in COLUMNS:
            read(sort=column)
            read(sort=column, search="shop")
    event.remove(engine, "before_cursor_execute", explain)
    assert len(plans) > 50
    assert [step for plan in plans for step in plan if step.startswith("SCAN names")] == []


def test_the_order_of_names_follows_every_alphabet(year) -> None:
    household, bank = year["household"], year["accounts"][0]
    payees = [row.payee for row in household.register(bank, sort="payee").rows]
    assert list(dict.fromkeys(payees)) == ["corner bakery", "Corner Shop", "Zoo", "Ångström", "מכולת", None]
    payees = [row.payee for row in household.register(bank, sort="payee", descending=True).rows]
    assert list(dict.fromkeys(payees)) == ["מכולת", "Ångström", "Zoo", "Corner Shop", "corner bakery", None]
    references = [row.reference for row in household.register(bank, sort="reference").rows if row.reference]
    numbers = [int(one) for one in references if one.isdigit()]
    assert numbers == sorted(numbers) and len(numbers) > 10
    # A line of a split can have its own comment, and then the register of its account shows that one.
    rows = household.register(bank, sort="comment").rows
    comments = [(row.line is not None and row.lines[row.line].comment) or row.comment for row in rows]
    assert list(dict.fromkeys(comments)) == [
        "100% * [wool]", "Bread", "for the CAR", "Émile's birthday", 'חשבון חשמל ת"א', None,
    ]  # fmt: skip
    outgoing = [Decimal(row.amount) for row in household.register(bank, sort="outgoing").rows]
    first_other = next(place for place, amount in enumerate(outgoing) if amount >= 0)
    assert outgoing[:first_other] == sorted(outgoing[:first_other], reverse=True)
    assert all(amount >= 0 for amount in outgoing[first_other:])


def test_the_pages_of_a_long_register(year) -> None:
    """Every row is on exactly one page. Without a place, the last page is shown, and never an empty one."""
    household, bank = year["household"], year["accounts"][0]
    for view in ({}, {"sort": "category"}, {"search": "e", "sort": "comment", "descending": True}):
        complete = household.register(bank, **view)
        pages = [household.register(bank, offset=offset, limit=7, **view) for offset in range(0, complete.count, 7)]
        assert [row for page in pages for row in page.rows] == complete.rows
        assert {page.count for page in pages} == {complete.count}
        last = household.register(bank, limit=7, **view)
        assert (last.offset, last.rows) == (complete.count - 7, complete.rows[-7:])
        assert household.register(bank, offset=complete.count + 50, limit=7, **view) == last
    nothing = household.register(bank, search="nothing", offset=50)
    assert (nothing.count, nothing.sum, nothing.offset, nothing.rows) == (0, "0.00", 0, [])


def test_the_rows_around_an_entry(year) -> None:
    """The entry is in the middle, unless the register begins or ends there."""
    household = year["household"]
    for account in year["accounts"]:
        for view in ({}, {"descending": True}, {"sort": "payee", "descending": True}, {"direction": "incoming"}):
            rows = household.register(account, **view).rows
            for number in {row.transaction_id for row in [*rows[:9], *rows[9:-9:8], *rows[-9:]]}:
                place = next(place for place, row in enumerate(rows) if row.transaction_id == number)
                begin = max(0, min(place - 4, len(rows) - 8))
                page = household.register(account, around=number, offset=1, limit=8, **view)
                assert (page.count, page.offset, page.rows) == (len(rows), begin, rows[begin : begin + 8])


def test_an_entry_that_is_not_among_the_rows(year) -> None:
    household, bank = year["household"], year["accounts"][0]
    hidden = next(row for row in household.register(bank).rows if Decimal(row.amount) > 0).transaction_id
    for place in ({"offset": 3}, {}):
        view = place | {"direction": "outgoing", "limit": 7}
        assert household.register(bank, around=hidden, **view) == household.register(bank, **view)
        view = place | {"limit": 7}
        assert household.register(bank, around=10**9, **view) == household.register(bank, **view)
    assert household.register(bank, around=hidden, search="nothing").rows == []


def test_all_entries_together(year) -> None:
    """One row for each entry, seen from the account in which it was entered. There is no balance."""
    household = year["household"]
    everything = household.everything()
    assert everything.count == len(everything.rows) == len({row.transaction_id for row in everything.rows})
    assert household.rows("SELECT count(*) FROM transactions WHERE deleted_at IS NULL") == [(everything.count,)]
    assert {(row.balance, row.line) for row in everything.rows} == {(None, None)}
    assert everything.sum is None
    days = [row.date for row in everything.rows]
    assert days == sorted(days, reverse=True)
    assert household.everything(descending=True).rows == everything.rows[::-1]
    accounts = [row.entered_in for row in household.everything(sort="account").rows]
    assert list(dict.fromkeys(accounts)) == year["accounts"]  # they are in the order of their names
    deleted = household.recycle_bin()
    assert deleted.count == household.rows("SELECT count(*) FROM transactions WHERE deleted_at IS NOT NULL")[0][0] > 10
    assert [row.date for row in household.recycle_bin(sort="date").rows] == sorted(row.date for row in deleted.rows)
    # What was deleted last comes first, because it was perhaps deleted by mistake.
    numbers = [(row.deleted_at, row.transaction_id) for row in deleted.rows]
    assert numbers == sorted(numbers, reverse=True) and len(numbers) > 10
    assert household.recycle_bin(descending=True).rows == deleted.rows[::-1]
    around = household.recycle_bin(around=deleted.rows[6].transaction_id, limit=5)
    assert (around.offset, around.rows) == (4, deleted.rows[4:9])


def remembered(household: Household, account_id: int, payee_id: int) -> memory.Remembered:
    with household.database.read() as session:
        return memory.remember(session, account_id, payee_id)


def test_the_last_entry_of_a_payee_is_remembered(household) -> None:
    bank, card = household.open_account("Bank A"), household.open_account("Card", "Credit cards")
    food, car = household.add_category("Food"), household.add_category("Car")
    shop = household.add_payee("Corner Shop")
    nothing = remembered(household, bank, shop)
    assert (nothing.amount, nothing.lines, nothing.category_ids) == (None, [], [])
    household.pay(bank, car, "10.00", "2026-02-01", payee_id=shop)
    household.pay(bank, food, "20.00", "2026-03-01", payee_id=shop)
    household.pay(card, car, "30.00", "2026-04-01", payee_id=shop)
    household.pay(bank, car, "99.00", "2026-05-01", payee_id=shop, in_recycle_bin=True)
    here = remembered(household, bank, shop)
    assert (here.amount, [line.category_id for line in here.lines], here.category_ids) == (
        "-20.00",
        [food],
        [car, food],
    )
    # In an account without entries of this payee, the last one anywhere counts.
    other = household.open_account("Savings")
    assert (remembered(household, other, shop).amount, remembered(household, card, shop).amount) == ("-30.00", "-30.00")
    dollars = household.open_account("Dollars", currency_code="USD")
    foreign = remembered(household, dollars, shop)
    assert (foreign.amount, [line.category_id for line in foreign.lines]) == (None, [car])
    household.change_category(food, is_active=False)
    here = remembered(household, bank, shop)
    assert (here.amount, here.lines, here.category_ids) == ("-20.00", [], [car])


def test_a_category_below_an_inactive_one_is_not_suggested(household) -> None:
    bank, shop = household.open_account("Bank A"), household.add_payee("Corner Shop")
    food = household.add_category("Food")
    groceries = household.add_category("Groceries", parent_id=food)
    household.pay(bank, groceries, "20.00", payee_id=shop)
    assert remembered(household, bank, shop).category_ids == [groceries]
    household.change_category(food, is_active=False)
    here = remembered(household, bank, shop)
    assert (here.amount, here.lines, here.category_ids) == ("-20.00", [], [])


def test_a_remembered_transfer_or_split(household) -> None:
    bank, savings = household.open_account("Bank A"), household.open_account("Savings")
    food, car = household.add_category("Food"), household.add_category("Car")
    dollars = household.open_account("Dollars", currency_code="USD")
    myself, shop = household.add_payee("Myself"), household.add_payee("Corner Shop")
    household.enter(bank, "-50.00", [to_account(savings, "-50.00")], payee_id=myself)
    seen_there = remembered(household, savings, myself)
    assert (seen_there.amount, [line.model_dump() for line in seen_there.lines]) == (
        "50.00",
        [to_account(bank, "50.00")],
    )
    foreign = remembered(household, dollars, myself)
    assert (foreign.amount, foreign.lines) == (None, [])
    lines = [to_category(food, "-30.00", "Bread"), to_category(car, "-12.50"), to_account(savings, "-7.50")]
    household.enter(bank, "-50.00", lines, payee_id=shop)
    split = remembered(household, bank, shop)
    assert (split.amount, [line.model_dump() for line in split.lines]) == ("-50.00", lines)
    # The other account of a split has no entry of its own that could be repeated.
    assert remembered(household, savings, shop).lines == []
    assert remembered(household, savings, shop).category_ids == [food, car]
