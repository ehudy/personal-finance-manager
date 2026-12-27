"""Budgets, compared with what was spent. The numbers behind them are added up here a second time, by hand."""

from datetime import date
from typing import Any

import pytest

from household import Household, to_account, to_category
from pfm import categories
from pfm.budgets import budgets
from pfm.errors import Problem
from pfm.fields import to_minor
from pfm.preferences import save_preferences
from pfm.reports.lines import EntryLines, LinesWanted, read_lines

TODAY = date(2026, 6, 15)


class Plan:
    """Short ways to plan and to read what became of it."""

    def __init__(self, household: Household) -> None:
        self.household = household
        self.bank = household.open_account("Bank A", opening_balance="10000.00", opening_date="2025-01-01")
        self.food = household.add_category("Food")
        self.groceries = household.add_category("Groceries", parent_id=self.food)
        self.eating_out = household.add_category("Eating out", parent_id=self.food)
        self.car = household.add_category("Car")

    def add(
        self, category: int | None, *amounts: str, unit: Any = "month", carry: bool = False, year: int = 2026
    ) -> int:
        count = {"month": 12, "quarter": 4, "year": 1}[unit]
        each = list(amounts) if len(amounts) == count else [amounts[0]] * count
        fields = budgets.BudgetLineFields(category_id=category, unit=unit, carry_forward=carry, amounts=each)
        with self.household.database.write() as session:
            return budgets.create_line(session, year, fields)

    def state(self, year: int = 2026, today: date = TODAY) -> budgets.BudgetState:
        with self.household.database.read() as session:
            return budgets.read_budget(session, year, today)

    def line(self, category: int | None, year: int = 2026, today: date = TODAY) -> budgets.BudgetLineDetails:
        return next(one for one in self.state(year, today).lines if one.category_id == category)

    def alerts(self, today: date = TODAY) -> int:
        with self.household.database.read() as session:
            return budgets.count_alerts(session, today)

    def behind(self, **wanted: Any) -> EntryLines:
        fields = {"date_from": "2026-01-01", "date_to": "2026-12-31", "kind": "expense"} | wanted
        with self.household.database.read() as session:
            return read_lines(session, LinesWanted.model_validate(fields))


@pytest.fixture
def plan(household: Household) -> Plan:
    return Plan(household)


def columns(line: budgets.BudgetLineDetails, *names: str) -> list[tuple[str, ...]]:
    return [tuple(getattr(period, name) for name in names) for period in line.periods]


def test_a_category_and_its_subcategories_count_once(plan: Plan) -> None:
    pay = plan.household.pay
    pay(plan.bank, plan.food, "10.00", "2026-01-05")
    pay(plan.bank, plan.groceries, "200.00", "2026-01-06")
    pay(plan.bank, plan.eating_out, "30.00", "2026-01-31")
    pay(plan.bank, plan.car, "500.00", "2026-01-07")
    plan.add(None, "1000.00")
    plan.add(plan.food, "300.00")
    plan.add(plan.groceries, "250.00")

    assert columns(plan.line(None), "planned", "actual", "remaining")[0] == ("1000.00", "740.00", "260.00")
    assert columns(plan.line(plan.food), "planned", "actual", "remaining")[0] == ("300.00", "240.00", "60.00")
    assert columns(plan.line(plan.groceries), "planned", "actual", "remaining")[0] == ("250.00", "200.00", "50.00")
    state = plan.state()
    assert state.total == "740.00"
    assert [(one.category_id, one.total, one.months[0]) for one in state.unplanned] == [(plan.car, "500.00", "500.00")]
    # The main category contains its subcategories, and each entry is in exactly one main category.
    totals = {one.category_id: one.total for one in state.spending}
    assert totals == {plan.food: "240.00", plan.groceries: "200.00", plan.eating_out: "30.00", plan.car: "500.00"}


def test_the_rest_of_a_category_whose_subcategory_has_a_budget(plan: Plan) -> None:
    plan.household.pay(plan.bank, plan.food, "10.00", "2026-01-05")
    plan.household.pay(plan.bank, plan.groceries, "200.00", "2026-01-06")
    plan.household.pay(plan.bank, plan.eating_out, "30.00", "2026-02-06")
    plan.add(plan.groceries, "250.00")
    [rest] = plan.state().unplanned
    assert (rest.category_id, rest.total, rest.months[:2]) == (plan.food, "40.00", ["10.00", "30.00"])
    assert plan.behind(category_id=plan.food, without=[plan.groceries]).total == "40.00"


def test_the_parts_are_more_than_the_whole(plan: Plan) -> None:
    plan.add(plan.food, "300.00")
    plan.add(plan.groceries, "200.00")
    assert not plan.line(plan.food).is_exceeded
    plan.add(plan.eating_out, "301.00", unit="quarter")  # 600 and 301 in three months, of 900
    assert plan.line(plan.food).is_exceeded
    plan.add(plan.car, "100.00", unit="year")
    plan.add(None, "3700.00", unit="year")  # 3600 for food and 100 for the car. The parts of food are not added
    assert not plan.line(None).is_exceeded


def test_only_real_expenses_count(plan: Plan) -> None:
    h = plan.household
    savings, broker = h.open_account("Savings", "Savings"), h.open_account("Broker", "Investment accounts")
    salary = h.add_category("Salary", "income")
    h.pay(plan.bank, plan.food, "100.00", "2026-03-05")
    h.pay(plan.bank, plan.food, "-40.00", "2026-03-20")  # a refund
    h.enter(plan.bank, "-500.00", [to_account(savings, "-500.00")], "2026-03-06")
    h.enter(plan.bank, "-2000.00", [to_account(broker, "-2000.00")], "2026-03-06")
    h.enter(plan.bank, "7000.00", [to_category(salary, "7000.00")], "2026-03-01")
    split = [to_category(plan.car, "-60.00"), to_account(savings, "-10.00")]
    h.enter(plan.bank, "-70.00", split, "2026-03-07")
    h.pay(plan.bank, plan.food, "999.00", "2026-03-08", in_recycle_bin=True)
    plan.add(None, "200.00")
    plan.add(plan.food, "100.00")
    assert columns(plan.line(plan.food), "actual", "remaining", "percent")[2] == ("60.00", "40.00", 60)
    assert columns(plan.line(None), "actual")[2] == ("120.00",)
    # A month with more refunds than purchases has spent less than nothing.
    h.pay(plan.bank, plan.food, "-15.00", "2026-04-02")
    assert columns(plan.line(plan.food), "actual", "remaining", "percent", "state")[3] == ("-15.00", "115.00", 0, "ok")


def test_what_is_left_over_moves_to_the_next_period(plan: Plan) -> None:
    pay = plan.household.pay
    pay(plan.bank, plan.food, "70.00", "2026-01-05")
    pay(plan.bank, plan.food, "150.00", "2026-02-05")
    pay(plan.bank, plan.food, "20.00", "2026-04-05")
    pay(plan.bank, plan.food, "10.00", "2025-12-05")
    plan.add(plan.food, "100.00", carry=True, year=2025)
    plan.add(plan.food, "100.00", carry=True)
    assert columns(plan.line(plan.food), "carried", "actual", "remaining")[:8] == [
        ("0.00", "70.00", "30.00"),  # nothing comes from December of the year before
        ("30.00", "150.00", "-20.00"),
        ("0.00", "0.00", "100.00"),  # what was spent too much is not taken away
        ("100.00", "20.00", "180.00"),
        ("180.00", "0.00", "280.00"),
        ("280.00", "0.00", "380.00"),  # this month
        ("0.00", "0.00", "100.00"),  # it has not ended yet, so nothing is left over from it
        ("0.00", "0.00", "100.00"),
    ]
    plan.add(plan.car, "100.00", unit="quarter")  # without carrying
    assert columns(plan.line(plan.car), "carried", "remaining") == [("0.00", "100.00")] * 4


@pytest.mark.parametrize(
    ("spent", "percent", "state"),
    [
        ("89.99", 89, "ok"),
        ("90.00", 90, "near"),
        ("100.00", 100, "near"),
        ("100.01", 100, "over"),
        ("250.00", 250, "over"),
    ],
)
def test_warnings(plan: Plan, spent: str, percent: int, state: str) -> None:
    plan.household.pay(plan.bank, plan.food, spent, "2026-06-01")
    plan.add(plan.food, "100.00")
    plan.add(plan.car, "0.00")
    assert columns(plan.line(plan.food), "percent", "state")[5] == (percent, state)
    assert columns(plan.line(plan.car), "percent", "state")[5] == (None, "ok")
    assert plan.alerts() == (0 if state == "ok" else 1)
    assert plan.alerts(date(2026, 7, 1)) == 0  # another month
    assert plan.alerts(date(2027, 6, 1)) == 0  # another year, without a budget


def test_the_limit_for_warnings_and_a_budget_of_zero(plan: Plan) -> None:
    plan.household.pay(plan.bank, plan.food, "50.00", "2026-06-01")
    plan.household.pay(plan.bank, plan.car, "0.01", "2026-06-01")
    plan.add(plan.food, "100.00")
    plan.add(plan.car, "0.00")
    assert columns(plan.line(plan.car), "percent", "state")[5] == (None, "over")
    assert plan.alerts() == 1
    with plan.household.database.write() as session:
        budgets.change_budget(session, 2026, budgets.BudgetChange(version=1, alert_percent=50))
    assert plan.alerts() == 2


def test_two_years_and_a_copy(plan: Plan) -> None:
    h = plan.household
    h.pay(plan.bank, plan.food, "100.00", "2025-05-05")
    h.pay(plan.bank, plan.groceries, "150.00", "2026-05-05")
    plan.add(plan.food, "1200.00", unit="year", year=2025)
    plan.add(plan.groceries, *(f"{month}.00" for month in range(1, 13)), carry=True, year=2025)
    plan.add(plan.car, "10.00", year=2025)
    h.change_category(plan.car, is_active=False)
    plan.add(plan.food, "1500.00", unit="year")
    with h.database.write() as session:
        assert budgets.copy_budget(session, 2026, 2025) == 1
    assert (plan.line(plan.food).planned, plan.line(plan.food).actual) == ("1500.00", "150.00")
    assert (plan.line(plan.food, 2025).planned, plan.line(plan.food, 2025).actual) == ("1200.00", "100.00")
    copied = plan.line(plan.groceries)
    assert (copied.unit, copied.carry_forward, copied.planned) == ("month", True, "78.00")
    assert columns(copied, "planned")[11] == ("12.00",)
    with h.database.read() as session:
        assert [(one.year, one.lines) for one in budgets.list_budgets(session)] == [(2025, 3), (2026, 2)]
    with pytest.raises(Problem) as nothing, h.database.write() as session:
        budgets.copy_budget(session, 2026, 2024)
    assert nothing.value.code == "nothing_to_copy"


def test_changing_and_deleting(plan: Plan) -> None:
    number = plan.add(plan.food, "100.00")
    salary = plan.household.add_category("Salary", "income")
    for category, code in ((plan.food, "budget_exists"), (salary, "not_an_expense"), (999, "category_unavailable")):
        with pytest.raises(Problem) as refused:
            plan.add(category, "5.00")
        assert refused.value.code == code
    with pytest.raises(Problem) as count, plan.household.database.write() as session:
        wrong = budgets.BudgetLineFields(category_id=plan.car, unit="quarter", carry_forward=False, amounts=["1.00"])
        budgets.create_line(session, 2026, wrong)
    assert count.value.code == "wrong_count"

    change = budgets.BudgetLineChange(
        category_id=plan.food, unit="quarter", carry_forward=True, amounts=["9.00"] * 4, version=1
    )
    with plan.household.database.write() as session:
        budgets.change_line(session, number, change)
    assert (plan.line(plan.food).unit, plan.line(plan.food).planned) == ("quarter", "36.00")
    with pytest.raises(Problem) as old, plan.household.database.write() as session:
        budgets.change_line(session, number, change)
    assert old.value.code == "changed_meanwhile"

    # A category with a budget is in use.
    with pytest.raises(Problem) as used, plan.household.database.write() as session:
        categories.delete_category(session, plan.food, 1)
    assert "The budget for 2026" in used.value.details
    with plan.household.database.write() as session:
        budgets.delete_line(session, number, 2)
        budgets.delete_budget(session, 2026, 1)
    assert plan.state().version is None
    assert plan.household.problems() == []


def test_another_base_currency(plan: Plan) -> None:
    """Amounts in shekels are never compared with values in dollars."""
    plan.add(plan.food, "100.00")
    with plan.household.database.write() as session:
        save_preferences(session, base_currency="USD")
    state = plan.state()
    assert (state.base_currency, state.currency_code, state.lines) == ("USD", "ILS", [])
    with pytest.raises(Problem) as refused:
        plan.add(plan.car, "5.00")
    assert refused.value.code == "other_currency"


def test_the_entries_behind_a_sum(plan: Plan) -> None:
    h = plan.household
    card = h.open_account("Card", "Credit cards", opening_date="2025-01-01")
    euros = h.open_account("Euros", currency_code="EUR", opening_date="2025-01-01")
    h.pay(plan.bank, plan.food, "10.00", "2026-01-05", payee_name="Corner Shop", comment="Bread")
    h.pay(card, plan.groceries, "25.50", "2026-01-06")
    split = [to_category(plan.groceries, "-7.00"), to_category(plan.car, "-3.00")]
    h.enter(card, "-10.00", split, "2026-01-07")
    h.pay(euros, plan.food, "5.00", "2026-01-08")  # without a rate
    found = plan.behind(category_id=plan.food)
    assert (found.count, found.total, found.missing) == (4, "42.50", 1)
    assert [(line.date.day, line.amount, line.value) for line in found.lines] == [
        (8, "5.00", None), (7, "7.00", "7.00"), (6, "25.50", "25.50"), (5, "10.00", "10.00"),
    ]  # fmt: skip
    assert (found.lines[3].payee, found.lines[3].comment, found.lines[3].account_id) == (
        "Corner Shop",
        "Bread",
        plan.bank,
    )
    assert plan.state().missing == 1
    assert plan.state().total == "45.50"
    assert plan.behind().total == "45.50"
    assert plan.behind(accounts=[card]).total == "35.50"
    assert plan.behind(accounts=[card], category_id=plan.car).total == "3.00"
    assert plan.behind(date_to="2026-01-05").total == "10.00"
    assert sum(to_minor(line.value or "0") for line in plan.behind().lines) == 4550


def test_the_page(running_household: Any, household: Household) -> None:
    call = running_household.as_page()
    food = household.add_category("Food")
    line = {"category_id": food, "unit": "quarter", "carry_forward": True, "amounts": ["1.00", "2.00", "3.00", "4.00"]}
    number = call("POST", "budgets/2030/lines", line, 201)["id"]
    state = call("GET", "budgets/2030")
    assert [period["planned"] for period in state["lines"][0]["periods"]] == ["1.00", "2.00", "3.00", "4.00"]
    assert state["lines"][0]["periods"][3]["date_from"] == "2030-10-01"
    assert state["lines"][0]["periods"][3]["date_to"] == "2030-12-31"
    call("PUT", f"budget-lines/{number}", line | {"unit": "year", "amounts": ["9.00"], "version": 1}, 204)
    call("PUT", "budgets/2030", {"version": 1, "alert_percent": 80}, 204)
    assert call("POST", "budgets/2031/copy", {"source_year": 2030}, 201) == {"count": 1}
    assert [one["year"] for one in call("GET", "budgets")] == [2030, 2031]
    lines = call(
        "GET", f"entry-lines?kind=expense&date_from=2030-01-01&date_to=2030-12-31&category_id={food}&without={food}"
    )
    assert lines["lines"] == []
    assert call("GET", "status")["budget_alerts"] == 0
    call("DELETE", f"budget-lines/{number}?version=2", None, 204)
    call("DELETE", "budgets/2030?version=2", None, 204)
