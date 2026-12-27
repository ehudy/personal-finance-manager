"""Typing into a register, in a real browser. The random operations are in test_random_use.py."""

import os
from decimal import Decimal

import pytest
from playwright.sync_api import Page, expect

from household import to_account
from interface import field, go_to, in_sidebar, next_entry, no_dialog, open_register, press, row, table, type_fields


def amount(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


def test_ten_entries_with_the_keyboard_alone(opened: Page, household) -> None:
    """Acceptance point 1, with everything that can happen on the way: new payees and categories, suggestions, a
    transfer, a split, a refund, a cancelled cheque, and a mistake that is corrected."""
    bank = household.open_account("Bank A", opening_balance="5000.00")
    savings = household.open_account("Savings")
    food, salary = household.add_category("Food"), household.add_category("Salary", kind="income")
    opened.reload()
    keys, column = opened.keyboard, lambda name: next_entry(opened, name)
    in_sidebar(opened, "Bank A").focus()
    keys.press("Enter")
    expect(column("Date")).to_be_focused()

    # 1. A new payee. Three letters are enough for the category.
    type_fields(opened, "2/1/26", "101", "Corner Shop", "foo", "Bread", "54.9")
    keys.press("Enter")
    expect(row(opened, "Corner Shop")).to_be_visible()
    # 2. The next day, the same payee again. Everything else is filled in.
    expect(column("Date")).to_have_value("02/01/2026")
    type_fields(opened, "+", "", "cor", "")
    expect(column("Category")).to_have_value("Food")
    expect(column("Withdrawal")).to_have_value("54.90")
    keys.press("Enter")
    # 3. A category that does not exist yet.
    type_fields(opened, "", "", "Garage", "Fuel")
    keys.press("Enter")
    expect(field(opened, "Name")).to_have_value("Fuel")
    keys.press("Enter")
    no_dialog(opened)
    expect(column("Category")).to_have_value("Fuel")
    type_fields(opened, "", "", "200")
    keys.press("Enter")
    # 4. Income.
    type_fields(opened, "10/1/26", "", "Employer", "sal", "January", "", "8000")
    keys.press("Enter")
    # 5. A transfer, without a payee.
    type_fields(opened, "", "", "", "sav", "", "1000")
    keys.press("Enter")
    # 6. A split.
    type_fields(opened, "", "", "Supermarket", "", "", "350")
    keys.press("ControlOrMeta+s")
    expect(field(opened, "Category or account, line 1")).to_be_focused()
    type_fields(opened, "foo", "", "300", "fue")
    keys.press("Enter")  # takes the suggestion
    keys.press("Enter")  # saves
    no_dialog(opened)
    expect(column("Date")).to_be_focused()
    # 7. A refund. The payee fills in an expense, and the deposit takes its place.
    type_fields(opened, "", "", "cor", "")
    expect(column("Withdrawal")).to_have_value("54.90")
    type_fields(opened, "", "", "", "4.9")
    keys.press("Enter")
    # 8. A cancelled cheque.
    type_fields(opened, "", "102", "Mistake", "foo", "cancelled", "0")
    keys.press("Enter")
    # 9. The last day of the month.
    type_fields(opened, "h", "", "Garage", "foo", "", "1")
    keys.press("Enter")
    # 10. Without a category, it is refused and explained. The keyboard is already in the right field.
    type_fields(opened, "", "", "Kiosk", "", "", "10")
    keys.press("Enter")
    expect(opened.get_by_role("alert").filter(has_text="Choose a category")).to_be_visible()
    expect(column("Category")).to_be_focused()
    keys.type("foo")
    keys.press("Tab")
    keys.press("Enter")

    expect(column("Date")).to_have_value("31/01/2026")
    expect(row(opened, "Kiosk")).to_be_visible()
    fuel = household.rows("SELECT id FROM categories WHERE name = 'Fuel'")[0][0]
    entries = [
        (str(entry.date), entry.reference, entry.payee, entry.amount, [(line.category_id, line.account_id, line.amount)
         for line in entry.lines], entry.balance)
        for entry in household.register(bank).rows[1:]
    ]  # fmt: skip
    assert entries == [
        ("2026-01-02", "101", "Corner Shop", "-54.90", [(food, None, "-54.90")], "4945.10"),
        ("2026-01-03", None, "Corner Shop", "-54.90", [(food, None, "-54.90")], "4890.20"),
        ("2026-01-03", None, "Garage", "-200.00", [(fuel, None, "-200.00")], "4690.20"),
        ("2026-01-10", None, "Employer", "8000.00", [(salary, None, "8000.00")], "12690.20"),
        ("2026-01-10", None, None, "-1000.00", [(None, savings, "-1000.00")], "11690.20"),
        ("2026-01-10", None, "Supermarket", "-350.00", [(food, None, "-300.00"), (fuel, None, "-50.00")], "11340.20"),
        ("2026-01-10", None, "Corner Shop", "4.90", [(food, None, "4.90")], "11345.10"),
        ("2026-01-10", "102", "Mistake", "0.00", [(food, None, "0.00")], "11345.10"),
        ("2026-01-31", None, "Garage", "-1.00", [(food, None, "-1.00")], "11344.10"),
        ("2026-01-31", None, "Kiosk", "-10.00", [(food, None, "-10.00")], "11334.10"),
    ]
    expect(in_sidebar(opened, "Bank A")).to_contain_text("₪11,334.10")
    expect(in_sidebar(opened, "Savings")).to_contain_text("₪1,000.00")
    assert household.problems() == []


def test_changing_an_entry_of_last_year_corrects_every_later_balance(opened: Page, household) -> None:
    """Acceptance point 2."""
    bank = household.open_account("Bank A", opening_date="2025-01-01", opening_balance="1000.00")
    savings = household.open_account("Savings", opening_date="2025-01-01")
    food = household.add_category("Food")
    for month in range(1, 13):
        household.pay(bank, food, f"{month}.00", f"2025-{month:02}-15")
    household.enter(bank, "-100.00", [to_account(savings, "-100.00")], "2025-02-20")
    for day in range(1, 6):
        household.pay(bank, food, "10.00", f"2026-01-{day:02}")
    opened.reload()
    open_register(opened, "Bank A")
    before = [amount(one["Balance"]) for one in table(opened)]
    assert before[:4] == [1000, 999, 997, 897]
    assert before[-1] == 1000 - 78 - 100 - 50
    keys = opened.keyboard
    keys.press("ControlOrMeta+Home")
    for key in ["ArrowDown"] * 2 + ["ArrowRight"] * 5:
        keys.press(key)
    keys.type("102")
    keys.press("Enter")
    expect(in_sidebar(opened, "Bank A")).to_contain_text("₪672.00")
    expect(opened.get_by_role("gridcell", name="672.00", exact=True)).to_be_visible()
    assert [amount(one["Balance"]) for one in table(opened)] == [
        *before[:2],
        *(balance - 100 for balance in before[2:]),
    ]

    # The transfer after it now moves another amount, and both registers follow.
    keys.press("ArrowDown")
    keys.type("250.5")
    keys.press("Enter")
    expect(in_sidebar(opened, "Bank A")).to_contain_text("₪521.50")
    expect(in_sidebar(opened, "Savings")).to_contain_text("₪250.50")
    expect(opened.get_by_role("gridcell", name="521.50", exact=True)).to_be_visible()
    after = [amount(one["Balance"]) for one in table(opened)]
    assert after == [*before[:2], before[2] - 100, *(balance - Decimal("250.5") for balance in before[3:])]
    open_register(opened, "Savings")
    assert [one["Balance"] for one in table(opened)] == ["0.00", "250.50"]
    assert household.problems() == []


def test_a_filtered_register_shows_the_same_balances(opened: Page, household) -> None:
    """Acceptance point 3."""
    bank = household.open_account("Bank A", opening_balance="100.00")
    food, car = household.add_category("Food"), household.add_category("Car")
    for number in range(20):
        shop, category = ("Corner Shop", food) if number % 3 else ("Garage", car)
        household.pay(bank, category, f"{number}.50", f"2026-01-{number + 1:02}", payee_name=shop)
    opened.reload()
    open_register(opened, "Bank A")
    complete = table(opened)
    assert len(complete) == 21
    balances = [amount(one["Balance"]) for one in complete]
    changes = [amount(one["Deposit"] or "0") - amount(one["Withdrawal"] or "0") for one in complete]
    assert balances == [sum(changes[: place + 1]) for place in range(21)]

    def check(count: int, *, is_sorted: bool = False) -> None:
        expect(opened.get_by_text(f"{count} entries found")).to_be_visible()
        shown = table(opened)
        assert len(shown) == count
        assert all(one in complete for one in shown)
        if not is_sorted:
            assert shown == [one for one in complete if one in shown]

    opened.keyboard.press("ControlOrMeta+f")
    opened.keyboard.type("garage")
    check(7)
    press(opened, "Filter")
    type_fields(opened, "5/1/26", "15/1/26")
    opened.keyboard.press("Tab")
    check(3)
    opened.get_by_role("columnheader", name="Withdrawal").click()
    opened.get_by_role("columnheader", name="Withdrawal").click()
    expect(opened.locator("[data-cell$=':outgoing']").first).to_have_text("12.50")
    check(3, is_sorted=True)
    assert [one["Withdrawal"] for one in table(opened)] == ["12.50", "9.50", "6.50"]


def test_a_split_that_does_not_add_up_cannot_be_saved(opened: Page, household) -> None:
    """Acceptance point 4."""
    bank = household.open_account("Bank A", opening_balance="1000.00")
    food, car = household.add_category("Food"), household.add_category("Car")
    opened.reload()
    open_register(opened, "Bank A")
    keys, dialog = opened.keyboard, opened.get_by_role("dialog")
    type_fields(opened, "5/1/26", "", "Supermarket", "", "", "350")
    keys.press("ControlOrMeta+s")
    expect(field(opened, "Category or account, line 1")).to_be_focused()
    type_fields(opened, "foo", "", "300", "car", "", "49.99")
    expect(dialog.get_by_text("Remaining: 0.01")).to_be_visible()
    for _ in range(2):
        keys.press("Enter")
        expect(dialog.get_by_role("alert")).to_have_text("The lines do not add up to the amount. 0.01 remain.")
    assert household.register(bank).count == 1
    field(opened, "Amount, line 2").fill("60")
    expect(dialog.get_by_text("Remaining: -10.00")).to_be_visible()
    field(opened, "Amount, line 2").fill("50")
    expect(dialog.get_by_text("Remaining: 0.00")).to_be_visible()
    expect(dialog.get_by_role("alert")).to_be_empty()
    keys.press("Enter")
    no_dialog(opened)
    expect(row(opened, "Supermarket")).to_contain_text("Split")
    lines = household.register(bank).rows[-1].lines
    assert [(line.category_id, line.amount) for line in lines] == [(food, "-300.00"), (car, "-50.00")]


@pytest.mark.parametrize("ending", ["the tab is closed at once", "the browser is killed a moment later"])
def test_closing_the_tab_loses_nothing(opened: Page, household, running_household, ending: str) -> None:
    """Acceptance point 5."""
    bank = household.open_account("Bank A", opening_balance="1000.00")
    food = household.add_category("Food")
    old = household.pay(bank, food, "20.00", payee_name="Garage")
    opened.reload()
    open_register(opened, "Bank A")
    type_fields(opened, "5/2/26", "77", "Corner Shop", "foo", "half a comm")
    if ending == "the browser is killed a moment later":
        opened.wait_for_timeout(1000)
        opened.context.set_offline(True)  # so that nothing can be sent at the end
    opened.close()

    page = opened.context.new_page()
    page.context.set_offline(False)
    page.goto(f"{running_household.origin}/#key={running_household.keys.new_one_time_key()}")
    expect(in_sidebar(page, "Bank A").get_by_label("An entry was not saved")).to_be_visible()
    open_register(page, "Bank A")
    expect(page.get_by_text("An entry that was not saved: 05/02/2026, Corner Shop")).to_be_visible()
    press(page, "Continue")
    typed = {"Date": "05/02/2026", "Ref": "77", "Payee": "Corner Shop", "Category": "Food", "Comment": "half a comm"}
    for column, text in typed.items():
        expect(next_entry(page, column)).to_have_value(text)
    next_entry(page, "Withdrawal").fill("30")
    page.keyboard.press("Enter")
    expect(row(page, "Corner Shop")).to_contain_text("950.00")
    expect(page.get_by_text("An entry that was not saved")).to_have_count(0)
    assert household.rows("SELECT count(*) FROM drafts") == [(0,)]

    # The same for a change of an older entry.
    page.keyboard.press("ControlOrMeta+f")
    page.keyboard.type("garage")
    expect(page.get_by_text("1 entry found")).to_be_visible()
    page.keyboard.press("Enter")
    for key in ["ArrowRight"] * 5:
        page.keyboard.press(key)
    page.keyboard.type("25")
    page.close()
    again = opened.context.new_page()
    again.goto(f"{running_household.origin}/#key={running_household.keys.new_one_time_key()}")
    open_register(again, "Bank A")
    press(again, "Continue")
    expect(field(again, "Withdrawal")).to_have_value("25")
    again.keyboard.press("Enter")
    no_dialog(again)
    expect(in_sidebar(again, "Bank A")).to_contain_text("₪945.00")
    assert household.version_of(old) == 2
    assert household.rows("SELECT count(*) FROM drafts") == [(0,)]


def test_deleting_and_restoring_take_effect_everywhere(opened: Page, household) -> None:
    """Acceptance point 6, with a transfer, which two registers show."""
    bank, savings = household.open_account("Bank A", opening_balance="1000.00"), household.open_account("Savings")
    food = household.add_category("Food")
    household.pay(bank, food, "1.00", "2026-02-03", payee_name="Before")
    household.enter(bank, "-100.00", [to_account(savings, "-100.00")], "2026-02-03", comment="For later")
    household.pay(bank, food, "10.00", "2026-02-03", payee_name="After")
    opened.reload()
    keys = opened.keyboard

    def is_everywhere(is_there: bool) -> None:
        expected = {"Bank A": ["1000.00", "999.00", "899.00", "889.00"], "Savings": ["0.00", "100.00"]}
        if not is_there:
            expected = {"Bank A": ["1000.00", "999.00", "989.00"], "Savings": ["0.00"]}
        for account, balances in expected.items():
            expect(in_sidebar(opened, account)).to_contain_text(f"₪{Decimal(balances[-1]):,}")
        for account, balances in expected.items():
            open_register(opened, account)
            assert [one["Balance"].replace(",", "") for one in table(opened)] == balances
        go_to(opened, "Transactions")
        expect(row(opened, "For later")).to_have_count(1 if is_there else 0)
        go_to(opened, "Recycle Bin")
        expect(row(opened, "For later")).to_have_count(0 if is_there else 1)
        assert household.problems() == []

    is_everywhere(True)
    open_register(opened, "Savings")
    keys.press("ArrowUp")
    keys.press("ControlOrMeta+d")
    expect(opened.get_by_role("dialog", name="Delete the entry?")).to_be_visible()
    expect(opened.get_by_role("button", name="Cancel")).to_be_focused()  # Enter alone deletes nothing
    keys.press("Tab")
    keys.press("Enter")
    no_dialog(opened)
    is_everywhere(False)
    expect(opened.locator("[data-cell]:focus")).to_be_visible()
    keys.press("Enter")
    expect(opened.get_by_role("menuitem", name="Restore")).to_be_focused()
    keys.press("Enter")
    expect(opened.get_by_text("The recycle bin is empty.")).to_be_visible()
    is_everywhere(True)


SHOWS_BALANCES = """(name) => new Promise((done) => {
  const look = () => {
    const cells = document.querySelectorAll(`[role=grid][aria-label="Register of ${name}"] [data-cell$=":balance"]`);
    if ([...cells].some((cell) => cell.textContent !== "")) requestAnimationFrame(() => done(performance.now()));
    else setTimeout(look, 4);
  };
  look();
})"""


def test_a_register_with_80_000_rows_opens_in_less_than_a_second(opened: Page, household) -> None:
    """Acceptance point 7. The last rows are in sight, with their balances."""
    bank, food = household.open_account("Bank A", opening_date="1996-01-01"), household.add_category("Food")
    household.pay_many(bank, food, 80_000)
    address = opened.url.replace("/accounts", f"/accounts/{bank}")
    by_address, by_click = [], []
    for _ in range(3):  # the fastest one counts, because other tests can run at the same time
        opened.goto(address, wait_until="commit")
        by_address.append(opened.evaluate(SHOWS_BALANCES, "Bank A"))
        expect(opened.get_by_text("80,001 entries")).to_be_visible()
        go_to(opened, "Categories")
        started = opened.evaluate("performance.now()")
        in_sidebar(opened, "Bank A").click()
        by_click.append(opened.evaluate(SHOWS_BALANCES, "Bank A") - started)
    print(f"by address {min(by_address):.0f} ms, by click {min(by_click):.0f} ms")
    limit = 3000 if "CI" in os.environ else 1000  # the shared computers of GitHub say little about a real one
    assert min(by_address) < limit
    assert min(by_click) < limit

    # Also an entry at the very end, and one of the first year, which changes 79,999 balances.
    for day in ("1/2/2026", "1/2/1996"):
        open_register(opened, "Bank A")
        type_fields(opened, day, "", f"Shop {day}", "foo", "", "1000000")
        started = opened.evaluate("performance.now()")
        opened.keyboard.press("Enter")
        expect(row(opened, f"Shop {day}")).to_be_visible()
        assert opened.evaluate("performance.now()") - started < 3 * limit
    opened.keyboard.press("ControlOrMeta+End")
    expect(opened.locator("[data-cell]:focus")).to_have_text("01/02/2026")
    assert table(opened)[-1]["Balance"].replace(",", "") == household.account(bank).balance
