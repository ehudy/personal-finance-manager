"""Someone types faster than the application answers, or looks away for a moment. Nothing they typed may get lost, or
end up in another entry or field."""

import time
from collections.abc import Callable

import pytest
from playwright.sync_api import Page, Route, expect

from household import to_category
from interface import field, in_sidebar, next_entry, no_dialog, open_register, press, row, type_fields

ACTIVE = "[data-cell] input:focus"


@pytest.fixture
def bank(opened: Page, household) -> int:
    """An account with three entries, whose register is open."""
    bank = household.open_account("Bank A", opening_balance="100.00")
    food = household.add_category("Food")
    for number, shop in enumerate(("Bakery", "Corner Shop", "Garage"), 1):
        household.pay(bank, food, f"{number}.00", f"2026-01-0{number + 1}", payee_name=shop)
    opened.reload()
    open_register(opened, "Bank A")
    return bank


def slowly(seconds: float) -> Callable[[Route], None]:
    """Like a slow disk."""

    def answer(route: Route) -> None:
        time.sleep(seconds)
        route.continue_()

    return answer


def to_comment(page: Page, row_number: int) -> None:
    keys = ["ControlOrMeta+Home", "Home", *["ArrowDown"] * row_number, *["ArrowRight"] * 4]
    for key in keys:
        page.keyboard.press(key)


def comments(household, bank: int) -> list[str | None]:
    return [entry.comment for entry in household.register(bank).rows[1:]]


def test_correcting_one_row_after_the_other_without_waiting(opened: Page, household, bank: int) -> None:
    type_fields(opened, "9/1/26", "", "Half typed", "", "note")  # nothing of this may be lost
    opened.route("**/api/transactions/*", slowly(0.3))
    to_comment(opened, 1)
    for text in ("one", "two", "three"):
        opened.keyboard.type(text)
        opened.keyboard.press("Enter")
        opened.keyboard.press("ArrowDown")
    opened.keyboard.type("next")
    expect(next_entry(opened, "Comment")).to_have_value("next", timeout=10_000)
    no_dialog(opened)
    assert comments(household, bank) == ["one", "two", "three"]
    expect(next_entry(opened, "Payee")).to_have_value("Half typed")


def test_other_keys_and_a_click_while_a_change_is_saved(opened: Page, household, bank: int) -> None:
    opened.route("**/api/transactions/*", slowly(0.3))
    to_comment(opened, 1)
    opened.keyboard.type("one")
    opened.keyboard.press("Enter")
    opened.keyboard.press("Alt+n")
    opened.keyboard.type("5/1/26")
    opened.keyboard.press("Tab")
    opened.keyboard.press("Tab")
    opened.keyboard.type("Kiosx")
    opened.keyboard.press("Backspace")
    opened.keyboard.type("k")
    expect(next_entry(opened, "Payee")).to_have_value("Kiosk")
    expect(next_entry(opened)).to_have_value("05/01/2026")
    expect(next_entry(opened, "Payee")).to_be_focused()

    to_comment(opened, 1)
    opened.keyboard.type("two")
    opened.keyboard.press("Enter")
    row(opened, "Garage").get_by_text("Garage").click()
    expect(opened.locator("[data-cell]:focus")).to_have_text("Garage")
    no_dialog(opened)
    assert comments(household, bank) == ["two", None, None]


def test_the_first_keys_after_opening_a_slow_register(opened: Page, household, bank: int) -> None:
    household.open_account("Bank B")
    opened.reload()
    opened.route("**/api/accounts/*/register*", slowly(0.4))
    in_sidebar(opened, "Bank B").click()
    expect(next_entry(opened)).to_be_focused()
    type_fields(opened, "15/1/26", "", "Kiosk")
    in_sidebar(opened, "Bank A").click()
    press(opened, "Discard")
    expect(next_entry(opened)).to_be_focused()
    for key in ("ArrowUp", "ArrowRight", "ArrowRight"):
        opened.keyboard.press(key)
    opened.keyboard.type("Workshop")
    expect(opened.locator(ACTIVE)).to_have_value("Workshop")
    opened.keyboard.press("Escape")
    opened.keyboard.press("Enter")
    expect(row(opened, "Workshop")).to_contain_text("3.00")
    assert household.register(bank).rows[-1].payee == "Workshop"


def test_the_changed_row_moves_while_it_is_typed(opened: Page, household, bank: int) -> None:
    opened.route("**/api/transactions", slowly(0.4))
    type_fields(opened, "2/1/26", "", "Early", "foo", "", "5")
    opened.keyboard.press("Enter")
    for key in ("ArrowUp", "Home", *["ArrowRight"] * 4):
        opened.keyboard.press(key)
    opened.keyboard.type("com")
    expect(row(opened, "Early")).to_be_visible()
    opened.keyboard.type("ment")
    expect(opened.locator(ACTIVE)).to_have_value("comment")
    opened.keyboard.press("Enter")
    expect(opened.locator("[data-cell]:focus")).to_have_text("comment")
    entries = {entry.payee: entry.comment for entry in household.register(bank).rows}
    assert entries["Garage"] == "comment"


def test_what_a_payee_brings_late_is_replaced_by_typing(opened: Page, household, bank: int) -> None:
    household.add_category("Car")
    opened.reload()
    expect(next_entry(opened)).to_be_focused()
    opened.route("**/remembered*", slowly(0.3))
    type_fields(opened, "9/1/26", "", "cor", "")
    expect(next_entry(opened, "Category")).to_have_value("Food")
    opened.keyboard.type("car")
    opened.keyboard.press("Tab")
    expect(next_entry(opened, "Category")).to_have_value("Car")


def test_looking_into_another_window(opened: Page, household, bank: int) -> None:
    """Usually, the browser of a test pretends that its page always has the keyboard. Here, it must not."""
    opened.context.new_cdp_session(opened).send("Emulation.setFocusEmulationEnabled", {"enabled": False})
    opened.bring_to_front()
    type_fields(opened, "9/1/26", "", "Kiosk", "foo", "", "12")
    other = opened.context.new_page()

    def look_away() -> None:
        other.bring_to_front()
        while opened.evaluate("document.hasFocus()"):
            other.wait_for_timeout(20)
        opened.bring_to_front()
        while not opened.evaluate("document.hasFocus()"):
            opened.wait_for_timeout(20)

    look_away()
    opened.keyboard.type("34.5")
    expect(next_entry(opened, "Withdrawal")).to_have_value("1234.5")
    next_entry(opened, "Payee").click()
    opened.keyboard.press("End")
    opened.keyboard.type(" Cen")
    look_away()
    opened.keyboard.type("ter")
    expect(next_entry(opened, "Payee")).to_have_value("Kiosk Center")
    other.close()


def test_a_letter_opens_the_window_in_the_right_field(opened: Page, household, bank: int) -> None:
    car = household.add_category("Car")
    market = household.enter(
        bank,
        "-30.00",
        [to_category(1, "-10.00"), to_category(car, "-20.00")],
        "2026-01-10",
        payee_name="Market",
    )
    opened.reload()
    expect(row(opened, "Market")).to_be_visible()
    expect(next_entry(opened)).to_be_focused()
    for key in ("ArrowUp", "Home", "ArrowRight", "ArrowRight"):
        opened.keyboard.press(key)
    opened.keyboard.type("Super")
    expect(field(opened, "Payee")).to_have_value("Super")
    expect(field(opened, "Category or account, line 1")).to_have_value("Food")
    opened.keyboard.press("Escape")
    opened.keyboard.press("Enter")
    no_dialog(opened)
    expect(row(opened, "Super")).to_contain_text("30.00")

    opened.keyboard.press("ControlOrMeta+Home")
    opened.keyboard.type("500")  # the opening balance is changed only with Enter or F2
    no_dialog(opened)
    entry = next(one for one in household.register(bank).rows if one.transaction_id == market)
    assert [line.amount for line in entry.lines] == ["-10.00", "-20.00"]


def test_dividing_an_entry_whose_payee_is_only_suggested(opened: Page, household, bank: int) -> None:
    opened.route("**/remembered*", slowly(0.3))
    type_fields(opened, "9/1/26", "", "cor")
    expect(opened.get_by_role("option", selected=True)).to_have_text("Corner Shop")  # not chosen yet
    opened.keyboard.press("ControlOrMeta+s")
    expect(field(opened, "Payee")).to_have_value("Corner Shop")
    expect(field(opened, "Withdrawal")).to_have_value("2.00")
    opened.keyboard.press("Enter")
    opened.keyboard.press("Enter")
    no_dialog(opened)
    expect(row(opened, "Corner Shop")).to_have_count(2)
    assert household.rows("SELECT count(*) FROM payees") == [(3,)]
