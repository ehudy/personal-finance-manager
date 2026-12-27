"""Recurring transactions: what is entered by itself, what waits, and that nothing is ever entered twice."""

import threading
from datetime import date, timedelta
from typing import Any

import pytest

from household import Household, to_account, to_category
from pfm import payees
from pfm.db.connection import Database
from pfm.errors import Problem
from pfm.recurring import schedules
from pfm.recurring.occurrences import key_of
from pfm.register import entries

START = date(2026, 1, 31)


class Plans:
    """Short ways to do what the user does on the page, on any day."""

    def __init__(self, household: Household) -> None:
        self.household = household
        self.bank = household.open_account("Bank A", opening_balance="1000.00")
        self.rent = household.add_category("Rent")

    def fields(self, amount: str = "-100.00", lines: Any = None, first: str = "2026-01-31", **other: Any) -> Any:
        lines = lines or [to_category(self.rent, amount)]
        rhythm = {
            "unit": "month", "interval": 1, "end_date": None, "times": None, "is_variable": False,
            "is_automatic": True, "remind_days": 3, "payee_name": "Landlord",
        }  # fmt: skip
        return self.household.entry_fields(self.bank, amount, lines, first, **rhythm | other)

    def create(self, today: date, *what: Any, entered_until: str | None = None, **other: Any) -> int:
        fields = schedules.NewSchedule(**self.fields(*what, **other), entered_until=entered_until)
        with self.household.database.write() as session:
            return schedules.create_schedule(session, fields, today)

    def change(self, number: int, today: date, *what: Any, **other: Any) -> None:
        fields = schedules.ScheduleChange(**self.fields(*what, **other), version=self.schedule(number, today).version)
        with self.household.database.write() as session:
            schedules.change_schedule(session, number, fields, today)

    def start(self, today: date) -> int:
        with self.household.database.write() as session:
            return schedules.process(session, today)

    def state(self, today: date) -> schedules.RecurringState:
        with self.household.database.read() as session:
            return schedules.read_recurring(session, today)

    def schedule(self, number: int, today: date) -> schedules.ScheduleDetails:
        return next(one for one in self.state(today).schedules if one.id == number)

    def set(self, number: int, status: Any, today: date) -> None:
        wanted = schedules.NewStatus(version=self.schedule(number, today).version, status=status)
        with self.household.database.write() as session:
            schedules.set_status(session, number, wanted, today)

    def adjust(self, number: int, due: date, day: str, amount: str = "-100.00", comment: str | None = None) -> None:
        fields = schedules.OccurrenceFields.model_validate({"date": day, "amount": amount, "comment": comment})
        with self.household.database.write() as session:
            schedules.change_occurrence(session, number, due, fields)

    def skip(self, number: int, due: date, *, skipped: bool = True) -> None:
        with self.household.database.write() as session:
            schedules.skip_occurrence(session, number, due, skipped=skipped)

    def enter(self, number: int, due: date) -> int:
        with self.household.database.write() as session:
            return schedules.enter_occurrence(session, number, due)

    def entered(self) -> list[tuple[str, str]]:
        """What is in the register of the account, without its opening balance."""
        rows = self.household.register(self.bank).rows
        return [(f"{row.date:%d/%m}", row.amount) for row in rows if row.kind != "opening_balance"]


@pytest.fixture
def plans(household: Household) -> Plans:
    return Plans(household)


def found(occurrences: list[schedules.OccurrenceDetails]) -> list[tuple[str, str, str]]:
    return [(f"{one.date:%d/%m}", one.amount, one.state) for one in occurrences]


def test_three_months_switched_off(plans: Plans) -> None:
    """Acceptance points 1 and 3: exactly three times, on the last day of shorter months, and back to the 31st."""
    number = plans.create(date(2026, 1, 15), comment="Flat 3")
    assert plans.entered() == []
    assert plans.start(date(2026, 1, 30)) == 0
    assert plans.start(date(2026, 4, 5)) == 3
    assert plans.entered() == [("31/01", "-100.00"), ("28/02", "-100.00"), ("31/03", "-100.00")]
    assert plans.start(date(2026, 4, 5)) == 0
    assert plans.start(date(2026, 4, 1)) == 0  # the clock of the computer was wrong
    assert len(plans.entered()) == 3

    state = plans.state(date(2026, 4, 5))
    assert found(state.unseen) == [
        ("31/01", "-100.00", "entered"),
        ("28/02", "-100.00", "entered"),
        ("31/03", "-100.00", "entered"),
    ]
    assert (state.waiting, found(state.upcoming)[:2]) == (
        [],
        [("30/04", "-100.00", "upcoming"), ("31/05", "-100.00", "upcoming")],
    )
    assert (state.schedules[0].next_date, state.schedules[0].entered) == (date(2026, 4, 30), 3)
    with plans.household.database.write() as session:
        schedules.acknowledge(session, [one.key for one in state.unseen[:2]])
    assert found(plans.state(date(2026, 4, 5)).unseen) == [("31/03", "-100.00", "entered")]
    row = plans.household.register(plans.bank).rows[1]
    assert (row.payee, row.comment, row.lines[0].category_id) == ("Landlord", "Flat 3", plans.rent)
    with plans.household.database.read() as session:
        assert len(schedules.read_history(session, number, date(2026, 4, 5))) == 3
    assert plans.household.problems() == []


def test_starting_twice_at_the_same_moment(plans: Plans) -> None:
    """Acceptance point 2: several at once, each with a connection of its own, as if there were several servers."""
    for _ in range(3):
        plans.create(date(2026, 1, 1), "-10.00", unit="day", first="2026-01-02")
    ready, results = threading.Barrier(6), []

    def start() -> None:
        database = Database(plans.household.database.path)
        ready.wait()
        with database.write() as session:
            results.append(schedules.process(session, date(2026, 2, 1)))
        database.close()

    threads = [threading.Thread(target=start) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [0, 0, 0, 0, 0, 93]  # three times the 31 days from 2 January to 1 February
    assert len(plans.entered()) == 93


def test_the_database_refuses_a_second_entry_for_the_same_date(plans: Plans) -> None:
    number = plans.create(date(2026, 1, 15), is_automatic=False)
    first = plans.enter(number, START)
    with pytest.raises(Problem, match="was already entered"):
        plans.enter(number, START)
    # The window for the same date was still open in another tab, with another amount.
    fields = plans.household.entry_fields(plans.bank, "-120.00", [to_category(plans.rent, "-120.00")], "2026-01-31")
    with pytest.raises(Problem, match="already saved"), plans.household.database.write() as session:
        entries.create_entry(session, entries.NewEntry(**fields, request_id=key_of(number, START)))
    # It was deleted, even for good. It does not come back by itself, and not through the old window either.
    plans.household.delete_entry(first)
    assert plans.start(date(2026, 2, 5)) == 0
    plans.household.erase_entry(first)
    assert plans.start(date(2026, 2, 6)) == 0
    with pytest.raises(Problem, match="was already entered"), plans.household.database.write() as session:
        entries.create_entry(session, entries.NewEntry(**fields, request_id=key_of(number, START)))
    assert plans.entered() == []
    with plans.household.database.read() as session:
        (old,) = schedules.read_history(session, number, date(2026, 2, 6))
    assert (old.state, old.transaction_id, old.is_deleted) == ("entered", None, True)


def test_one_date_is_changed_or_skipped(plans: Plans) -> None:
    """Acceptance point 4: the others stay as they are."""
    number = plans.create(date(2026, 1, 15))
    plans.adjust(number, date(2026, 2, 28), "2026-03-02", "-150.00", "With the deposit")
    plans.skip(number, date(2026, 3, 31))
    plans.skip(number, date(2026, 4, 30))
    plans.skip(number, date(2026, 4, 30), skipped=False)
    assert found(plans.state(date(2026, 2, 10)).upcoming) == [
        ("02/03", "-150.00", "upcoming"), ("31/03", "-100.00", "skipped"),
    ]  # fmt: skip
    assert plans.start(date(2026, 2, 28)) == 1  # only January. The one of February has another day now
    assert plans.start(date(2026, 5, 31)) == 3
    assert plans.entered() == [("31/01", "-100.00"), ("02/03", "-150.00"), ("30/04", "-100.00"), ("31/05", "-100.00")]
    assert [row.comment for row in plans.household.register(plans.bank).rows][1:3] == [None, "With the deposit"]
    # Moved to an earlier day, it is entered on that one, and not again on its own.
    plans.adjust(number, date(2026, 6, 30), "2026-06-10")
    assert plans.start(date(2026, 6, 10)) == 1
    assert plans.start(date(2026, 7, 1)) == 0
    assert plans.household.problems() == []


def test_a_variable_amount_waits(plans: Plans) -> None:
    """Acceptance point 5."""
    bill = plans.create(date(2026, 1, 15), "-80.00", is_variable=True, is_automatic=False, payee_name="Electricity")
    assert plans.start(date(2026, 3, 1)) == 0
    assert plans.entered() == []
    state = plans.state(date(2026, 3, 1))
    assert found(state.waiting) == [("31/01", "-80.00", "waiting"), ("28/02", "-80.00", "waiting")]
    # The user corrects the amount in the window, which saves an ordinary entry under the number of this date.
    fields = plans.household.entry_fields(plans.bank, "-93.10", [to_category(plans.rent, "-93.10")], "2026-02-02")
    with plans.household.database.write() as session:
        entries.create_entry(session, entries.NewEntry(**fields, request_id=state.waiting[0].key))
    assert found(plans.state(date(2026, 3, 1)).waiting) == [("28/02", "-80.00", "waiting")]
    plans.enter(bill, date(2026, 2, 28))
    assert plans.entered() == [("02/02", "-93.10"), ("28/02", "-80.00")]
    # Decided otherwise, the estimate is entered.
    plans.create(date(2026, 3, 1), "-5.00", first="2026-03-02", is_variable=True, is_automatic=True)
    assert plans.start(date(2026, 3, 2)) == 1


def test_a_plan_that_begins_in_the_past(plans: Plans) -> None:
    today = date(2026, 4, 15)
    plans.create(today, "-1.00")
    assert plans.entered() == [("31/01", "-1.00"), ("28/02", "-1.00"), ("31/03", "-1.00")]
    plans.create(today, "-2.00", entered_until="2026-04-14")
    assert plans.start(date(2026, 4, 30)) == 2
    assert [one for one in plans.entered() if one[1] == "-2.00"] == [("30/04", "-2.00")]
    with pytest.raises(Problem, match="More than 400 dates"):
        plans.create(today, unit="day", first="2025-01-01")
    plans.create(today, "-3.00", first="2025-12-31")  # the account did not exist yet
    (first,) = plans.state(today).waiting
    assert (first.date, "begins on 01/01/2026" in (first.problem or "")) == (date(2025, 12, 31), True)


def test_pausing_and_ending(plans: Plans) -> None:
    number = plans.create(date(2026, 1, 15))
    waiting = plans.create(date(2026, 1, 15), "-7.00", is_automatic=False)
    for one in (number, waiting):
        plans.set(one, "paused", date(2026, 2, 5))  # the last day of January passed while the computer was off
    assert plans.entered() == [("31/01", "-100.00")]
    state = plans.state(date(2026, 3, 5))
    assert ([one.status for one in state.schedules], state.upcoming) == (["paused", "paused"], [])
    assert found(state.waiting) == [("31/01", "-7.00", "waiting")]
    assert plans.start(date(2026, 3, 5)) == 0
    for one in (number, waiting):
        plans.set(one, "active", date(2026, 4, 1))
    assert plans.start(date(2026, 4, 30)) == 1
    assert plans.entered() == [("31/01", "-100.00"), ("30/04", "-100.00")]
    assert found(plans.state(date(2026, 4, 30)).waiting) == [
        ("31/01", "-7.00", "waiting"),
        ("30/04", "-7.00", "waiting"),
    ]

    plans.set(waiting, "cancelled", date(2026, 5, 1))
    assert plans.state(date(2026, 5, 1)).waiting == []
    with pytest.raises(Problem, match="was ended"):
        plans.set(waiting, "active", date(2026, 5, 1))
    plans.start(date(2026, 8, 1))
    assert {amount for _, amount in plans.entered()} == {"-100.00"}
    count = len(plans.entered())
    with plans.household.database.write() as session:
        schedules.delete_schedule(session, number, plans.schedule(number, date(2026, 8, 1)).version)
    assert len(plans.entered()) == count  # what it has entered stays
    assert plans.household.problems() == []


def test_an_end(plans: Plans) -> None:
    number = plans.create(date(2026, 1, 15), times=3)
    assert plans.start(date(2026, 12, 31)) == 3
    assert plans.schedule(number, date(2026, 12, 31)).status == "finished"
    with pytest.raises(Problem, match="before the first one"):
        plans.create(date(2026, 1, 15), end_date="2026-01-30")


def test_a_changed_plan_is_for_later_dates(plans: Plans) -> None:
    number = plans.create(date(2026, 1, 15))
    plans.adjust(number, date(2026, 3, 31), "2026-03-31", "-111.00")
    plans.change(number, date(2026, 2, 10), "-200.00", first="2026-01-31")
    assert plans.start(date(2026, 3, 31)) == 2
    assert plans.entered() == [("31/01", "-100.00"), ("28/02", "-200.00"), ("31/03", "-111.00")]
    plans.skip(number, date(2026, 4, 30))
    plans.change(number, date(2026, 4, 1), "-200.00", first="2026-01-05")  # now on the 5th. The past does not come back
    assert found(plans.state(date(2026, 4, 1)).upcoming) == [
        ("05/04", "-200.00", "upcoming"),
        ("05/05", "-200.00", "upcoming"),
    ]
    assert plans.start(date(2026, 5, 5)) == 2


def test_a_split_and_a_transfer(plans: Plans) -> None:
    household = plans.household
    savings, dollars = (
        household.open_account("Savings", "Savings"),
        household.open_account("Dollars", currency_code="USD"),
    )
    split = [to_category(plans.rent, "-70.00", "Flat"), to_account(savings, "-30.00")]
    number = plans.create(date(2026, 1, 15), "-100.00", split)
    exchange = plans.create(date(2026, 1, 15), "-36.00", [to_account(dollars, "-36.00", other_amount="-10.00")])
    for one in (number, exchange):
        with pytest.raises(Problem, match="several amounts"):
            plans.adjust(one, START, "2026-01-31", "-90.00")
        plans.adjust(one, START, "2026-01-30", plans.schedule(one, START).amount)
    assert plans.start(START) == 2
    assert household.account(savings).balance == "30.00"
    assert household.account(dollars).balance == "10.00"
    assert plans.entered() == [("30/01", "-100.00"), ("30/01", "-36.00")]
    assert household.problems() == []


def test_what_is_not_possible_waits_with_the_reason(plans: Plans) -> None:
    plans.create(date(2026, 1, 15))
    plans.create(date(2026, 1, 15), "-3.00", [to_category(plans.household.add_category("Other"), "-3.00")])
    plans.household.change_category(plans.rent, is_active=False)
    assert plans.start(date(2026, 2, 1)) == 1  # the other one is entered all the same
    state = plans.state(date(2026, 2, 1))
    assert [(one.state, one.problem) for one in state.waiting] == [
        ("waiting", 'The category "\u2068Rent\u2069" is inactive.')
    ]
    plans.household.change_category(plans.rent, is_active=True)
    assert plans.start(date(2026, 2, 1)) == 1
    assert plans.household.problems() == []


def delete_payee(household: Household, payee_id: int) -> None:
    with household.database.write() as session:
        payees.delete_payee(session, payee_id, household.payee(payee_id).version)


def test_what_a_plan_needs_is_not_deleted(plans: Plans) -> None:
    household = plans.household
    savings, landlord = household.open_account("Savings", "Savings"), household.add_payee("Landlord")
    plans.create(date(2026, 1, 15), "-9.00", [to_account(savings, "-9.00")])
    plans.create(date(2026, 1, 15), "-9.00", payee_name=None)
    for delete in (
        lambda: household.delete_account(savings),
        lambda: household.delete_category(plans.rent),
        lambda: delete_payee(household, landlord),
    ):
        with pytest.raises(Problem, match="because it is in use") as refused:
            delete()
        assert any("recurring transaction" in detail for detail in refused.value.details)
    with pytest.raises(Problem, match="The currency is fixed"):
        household.change_account(savings, currency_code="USD")
    household.merge_payees(landlord, household.add_payee("City"))
    assert plans.state(START).schedules[0].payee == "City"


def test_the_page(running_household: Any, household: Household) -> None:
    """The addresses, as the page uses them, with the real calendar."""
    plans, today = Plans(household), date.today()  # noqa: DTZ011
    ask = running_household.as_page()
    first = today - timedelta(days=2)
    text = plans.fields("-4.00", unit="day", first=first.isoformat(), is_automatic=False)
    dates = ask("GET", f"schedules/dates?start_date={first}&unit=day&interval=1")
    assert (dates["passed"], dates["next"][0]) == (2, today.isoformat())
    number = ask("POST", "schedules", text | {"entered_until": first.isoformat()}, 201)["id"]
    state = ask("GET", "schedules")
    assert [one["date"] for one in state["waiting"]] == [(today - timedelta(days=1)).isoformat(), today.isoformat()]
    assert ask("GET", "status")["recurring"] == {"waiting": 2, "unseen": 0, "soon": 3}
    ask("POST", f"schedules/{number}/dates/{today}/entry", None, 201)
    yesterday = state["waiting"][0]["due_date"]
    ask("PUT", f"schedules/{number}/dates/{yesterday}/skipped", {"skipped": True}, 204)
    ask(
        "PUT",
        f"schedules/{number}/dates/{today + timedelta(days=1)}",
        {"date": today.isoformat(), "amount": "-5.00", "comment": None},
        204,
    )
    assert [one["amount"] for one in ask("GET", "schedules")["waiting"]] == ["-5.00"]
    assert [one["state"] for one in ask("GET", f"schedules/{number}/history")] == ["entered", "skipped"]
    ask(
        "PUT",
        f"schedules/{number}",
        text | {"version": 1, "amount": "-6.00", "lines": [to_category(plans.rent, "-6.00")]},
        204,
    )
    ask("PUT", f"schedules/{number}/status", {"version": 2, "status": "paused"}, 204)
    ask("POST", "schedules/seen", {"keys": []}, 204)
    ask("DELETE", f"schedules/{number}?version=3", None, 204)
    assert ask("GET", "schedules")["schedules"] == []
