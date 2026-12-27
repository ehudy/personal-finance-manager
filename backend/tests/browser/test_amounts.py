"""Amounts that the application suggests, and the calculator beside every amount."""

from playwright.sync_api import Page, expect

from interface import click_after, field, next_entry, no_dialog, open_register, press, row


def test_a_suggested_amount_gives_way_to_the_first_digit(opened: Page, household) -> None:
    bank, food = household.open_account("Bank A", opening_balance="9000.00"), household.add_category("Food")
    for shop in ("Bakery", "Corner Shop", "Garage"):
        household.pay(bank, food, "1234.50", "2026-01-02", payee_name=shop)
    opened.reload()
    open_register(opened, "Bank A")
    amount, payee = next_entry(opened, "Withdrawal"), next_entry(opened, "Payee")

    def choose(shop: str) -> None:
        payee.click()
        opened.keyboard.type(shop)
        opened.keyboard.press("Tab")
        expect(amount).to_have_value("1,234.50")

    choose("Corner Shop")
    click_after(amount, 4)
    opened.keyboard.type(".5")
    expect(amount).to_have_value(".5")
    next_entry(opened, "Comment").click()
    expect(amount).to_have_value("0.50")
    click_after(amount, 1)  # it is the user's own amount now, so a click only puts the cursor there
    opened.keyboard.type("7")
    expect(amount).to_have_value("07.50")
    payee.click()
    opened.keyboard.type("Corner")
    opened.keyboard.press("Tab")
    expect(next_entry(opened, "Category")).to_have_value("Food")
    expect(amount).to_have_value("7.50")

    # Accepted as it is, and changed in the middle on purpose.
    opened.keyboard.press("Enter")
    expect(payee).to_have_value("")
    choose("Garage")
    amount.click()
    next_entry(opened, "Comment").click()
    expect(amount).to_have_value("1,234.50")
    amount.click()
    click_after(amount, 4)
    opened.keyboard.type("0")
    expect(amount).to_have_value("12340.50")

    # The window with all details does the same.
    opened.keyboard.press("Enter")
    expect(payee).to_have_value("")
    choose("Bakery")
    opened.keyboard.press("ControlOrMeta+s")
    field(opened, "Withdrawal").click()
    opened.keyboard.type("80")
    expect(field(opened, "Withdrawal")).to_have_value("80")
    press(opened, "Save")
    no_dialog(opened)
    expect(row(opened, "80.00")).to_be_visible()


def test_the_calculator_in_a_row_and_in_a_window(opened: Page, household) -> None:
    household.add_category("Food")
    household.open_account("Bank A", opening_balance="9000.00")
    opened.reload()
    open_register(opened, "Bank A")
    amount = next_entry(opened, "Withdrawal")
    next_entry(opened, "Category").click()
    opened.keyboard.type("Food")
    amount.click()
    opened.keyboard.type("120+35.5*2")  # the first sign opens the calculator, and nothing that follows is lost
    calculator = opened.get_by_role("dialog", name="Calculator")
    expect(calculator).to_contain_text("= 191.00")
    opened.keyboard.press("Enter")
    expect(calculator).to_have_count(0)
    expect(amount).to_have_value("191.00")
    expect(amount).to_be_focused()
    opened.keyboard.press("Enter")
    expect(row(opened, "191.00")).to_be_visible()

    # With the mouse. A click somewhere else closes it and changes nothing.
    amount.click()
    opened.get_by_role("row", name="New entry").get_by_role("button", name="Calculator").click()
    for key in ("9", "Divide", "0"):
        calculator.get_by_role("button", name=key, exact=True).click()
    calculator.get_by_role("button", name="Use result").click()
    expect(calculator).to_contain_text("A division by zero has no result.")
    next_entry(opened, "Comment").click()
    expect(calculator).to_have_count(0)
    expect(next_entry(opened, "Comment")).to_be_focused()
    expect(amount).to_have_value("")

    # Esc closes only the calculator, and not the window around it.
    opened.keyboard.press("ControlOrMeta+s")
    window = opened.get_by_role("dialog", name="New entry")
    window.get_by_label("Deposit", exact=True).fill("10")
    opened.keyboard.type("/3")
    expect(calculator).to_contain_text("Rounded to two decimals")
    opened.keyboard.press("Escape")
    expect(calculator).to_have_count(0)
    expect(window.get_by_label("Deposit", exact=True)).to_be_focused()
    opened.keyboard.type("/3")
    calculator.get_by_role("button", name="Use result").click()
    expect(window.get_by_label("Deposit", exact=True)).to_have_value("3.33")
