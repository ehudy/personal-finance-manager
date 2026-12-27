"""Investments in the finished interface: the row, the window, and the pages with the results."""

import pytest
from playwright.sync_api import Page, expect

from interface import choose, field, go_to, in_sidebar, next_entry, no_dialog, open_register, press, row, table


@pytest.fixture
def broker(opened: Page, household) -> Page:
    """An account with 10,000 dollars, and a security."""
    for day in ("2026-01-01", "2026-02-02", "2026-03-02", "2026-06-01"):
        household.store_rate("3.60", day)
    household.open_account(
        "Broker", "Investment accounts", currency_code="USD", opening_balance="10000.00", opening_date="2026-01-01"
    )
    household.add_security("Alpha", "USD", symbol="ALP")
    opened.reload()
    return opened


def new_entry(page: Page, **typed: str) -> None:
    """Type into the row for new entries like a person: from field to field with Tab, without waiting."""
    next_entry(page).fill(typed["day"])
    page.keyboard.press("Tab")
    page.keyboard.type(typed["action"])
    for name in ("security", "shares", "price", "commission"):
        page.keyboard.press("Tab")
        page.keyboard.type(typed.get(name, ""))
    page.keyboard.press("Enter")


def test_purchases_and_sales_are_typed_in_the_row(broker: Page, household) -> None:
    open_register(broker, "Broker")
    new_entry(broker, day="03/02/2026", action="buy", security="alp", shares="100", price="10", commission="5")
    expect(row(broker, "Alpha")).to_have_count(1)
    expect(next_entry(broker)).to_be_focused()  # the next one can follow at once
    expect(next_entry(broker, "Action")).to_have_value("")
    assert table(broker)[1] | {"Actions": ""} == table(broker)[1] | {
        "Action": "Buy", "Shares": "100", "Price": "10.00", "Commission": "5.00", "Withdrawal": "1,005.00",
        "Cash balance": "8,995.00", "Actions": "",
    }  # fmt: skip
    new_entry(broker, day="03/03/2026", action="sell", security="Alpha", shares="40", price="12", commission="5")
    expect(row(broker, "Sell")).to_contain_text("475.00")
    assert table(broker)[2]["Shares"] == "-40"
    assert household.problems() == []

    # More than there is: the row stays as it was typed, with the reason.
    new_entry(broker, day="04/03/2026", action="sell", security="Alpha", shares="61", price="12")
    expect(broker.get_by_text("holds 60 on 04/03/2026, and not 61")).to_be_visible()
    expect(next_entry(broker, "Shares")).to_have_value("61")
    broker.get_by_role("row", name="New entry").get_by_role("button", name="Cancel").click()
    press(broker, "Discard")
    expect(next_entry(broker, "Action")).to_have_value("")


def test_a_payment_in_the_same_row(broker: Page, household) -> None:
    household.add_category("Bank charges")
    broker.reload()
    open_register(broker, "Broker")
    next_entry(broker, "Security / payee").click()
    broker.keyboard.type("Example Bank")
    next_entry(broker, "Category").click()
    broker.keyboard.type("bank")
    next_entry(broker, "Withdrawal").click()
    broker.keyboard.type("12")
    broker.keyboard.press("Enter")
    expect(row(broker, "Example Bank")).to_contain_text("9,988.00")


def test_later_sales_change_only_after_a_question(broker: Page, household) -> None:
    account, alpha = household.everything().rows[0].entered_in, 1
    first = household.trade("buy", account, alpha, "2026-02-03", quantity="100", price="10", commission="5.00")
    household.trade("sell", account, alpha, "2026-03-03", quantity="40", price="12")
    broker.reload()
    open_register(broker, "Broker")
    row(broker, "1,005.00").get_by_text("Buy").dblclick()
    dialog = broker.get_by_role("dialog")
    expect(dialog.get_by_label("What it means")).to_contain_text("$1,005.00")
    field(broker, "Price").fill("11")
    expect(dialog.get_by_label("What it means")).to_contain_text("This also changes later transactions")
    press(broker, "Save")
    question = broker.get_by_role("dialog", name="Change later transactions too?")
    expect(question).to_contain_text("03/03/2026")
    question.get_by_role("button", name="Change nothing").click()
    assert household.details_of(first).price == "10.00"
    press(broker, "Save")
    question.get_by_role("button", name="Save").click()
    no_dialog(broker)
    expect(row(broker, "1,105.00")).to_be_visible()
    assert household.details_of(first).price == "11.00"
    assert household.problems() == []

    # A purchase whose shares were sold cannot disappear.
    row(broker, "1,105.00").get_by_text("Alpha").click()
    broker.keyboard.press("ControlOrMeta+d")
    press(broker, "Delete")
    expect(broker.get_by_role("dialog").get_by_role("alert")).to_contain_text("other transactions need these shares")
    broker.keyboard.press("Escape")


def test_a_split_and_a_sale_with_chosen_shares(broker: Page, household) -> None:
    account, alpha = household.everything().rows[0].entered_in, 1
    household.trade("buy", account, alpha, "2026-02-03", quantity="100", price="10", commission="5.00")
    household.trade("buy", account, alpha, "2026-02-04", quantity="50", price="20")
    broker.reload()
    open_register(broker, "Broker")
    next_entry(broker, "Action").click()
    broker.keyboard.type("split")
    broker.keyboard.press("Tab")
    field(broker, "Security").fill("Alpha")
    broker.keyboard.press("Tab")
    field(broker, "Date").fill("01/03/2026")
    field(broker, "New shares").fill("2")
    field(broker, "for old shares").fill("1")
    press(broker, "Save")
    no_dialog(broker)
    go_to(broker, "Investments")
    expect(row(broker, "Alpha")).to_contain_text("300")
    expect(row(broker, "Alpha")).to_contain_text("$2,005.00")

    press(broker, "New transaction")
    dialog = broker.get_by_role("dialog")
    field(broker, "Action").select_option("Sell")
    field(broker, "Security").fill("alp")
    broker.keyboard.press("Tab")
    field(broker, "Shares").fill("30")
    field(broker, "Price").fill("15")
    field(broker, "Cost method").select_option("specific")
    dialog.get_by_label("Taken from the purchase of 04/02/2026").fill("30")
    expect(dialog.get_by_label("What it means")).to_contain_text("$300.00")  # 30 of 100 that cost 1,000
    expect(dialog.get_by_label("What it means")).to_contain_text("$150.00")
    press(broker, "Save")
    no_dialog(broker)
    expect(row(broker, "Alpha")).to_contain_text("270")
    assert household.problems() == []


def test_a_commission_from_a_bank_account_and_the_calculated_value(broker: Page, household) -> None:
    household.open_account("Bank A", opening_balance="500.00", opening_date="2026-01-01")
    broker.reload()
    go_to(broker, "Investments")
    press(broker, "New transaction")
    meaning = broker.get_by_role("dialog").get_by_label("What it means")
    field(broker, "Security").fill("alp")
    broker.keyboard.press("Tab")
    field(broker, "Date").fill("02/02/2026")
    field(broker, "Shares").fill("10")
    field(broker, "Price").fill("100")
    field(broker, "Commission paid from").select_option(label="Bank A (ILS)")
    field(broker, "Commission in ILS").fill("36")
    expect(field(broker, "Total")).to_have_value("1,010.00")
    expect(field(broker, "Total")).to_have_attribute("readonly", "")
    expect(field(broker, "Commission")).to_have_attribute("placeholder", "10.00")
    expect(meaning).to_contain_text("₪36.00")

    # Now the price follows from the others, and again whenever one of them changes.
    broker.get_by_label("Calculate: Price").click()
    expect(field(broker, "Price")).to_have_value("100.00")
    field(broker, "Total").fill("1210")
    expect(field(broker, "Price")).to_have_value("120.00")
    broker.get_by_label("Calculate: Shares").click()
    field(broker, "Total").fill("610")
    expect(field(broker, "Shares")).to_have_value("5")
    field(broker, "Total").fill("5")
    expect(broker.get_by_role("dialog")).to_contain_text("Nothing remains of the total")
    field(broker, "Total").fill("610")
    expect(field(broker, "Shares")).to_have_value("5")
    press(broker, "Save")
    no_dialog(broker)

    open_register(broker, "Bank A")
    expect(row(broker, "Commission: Buy 5 [Broker]")).to_contain_text("36.00")
    assert table(broker)[1]["Balance"] == "464.00"
    row(broker, "Commission: Buy 5 [Broker]").get_by_text("Alpha").dblclick()
    expect(field(broker, "Commission in ILS")).to_have_value("36.00")
    expect(field(broker, "Price")).to_have_value("120.00")
    broker.keyboard.press("Escape")
    assert household.problems() == []


def test_linked_cash_agorot_and_missing_data(opened: Page, household) -> None:
    household.open_account("Bank A", opening_balance="50000.00", opening_date="2025-01-01")
    opened.reload()
    press(opened, "New account")
    field(opened, "Name").fill("Tel Aviv")
    field(opened, "Type").select_option(label="Investment accounts")
    field(opened, "Opening date").fill("01/01/2025")
    field(opened, "Cash").select_option(label="In Bank A (ILS)")
    field(opened, "Cost of sold shares").select_option("average")
    press(opened, "Create")
    no_dialog(opened)
    open_register(opened, "Tel Aviv")
    expect(next_entry(opened, "Action")).to_have_value("Buy")  # there is no cash here that could be spent
    next_entry(opened).fill("02/02/2025")
    next_entry(opened, "Security / payee").click()
    opened.keyboard.type("Beta")
    opened.keyboard.press("ArrowDown")
    opened.keyboard.press("Enter")
    field(opened, "Prices").select_option("hundredths")
    press(opened, "Create")
    no_dialog(opened)
    next_entry(opened, "Shares").click()
    opened.keyboard.type("1000")
    opened.keyboard.press("Tab")
    opened.keyboard.type("250")
    opened.keyboard.press("Enter")
    expect(row(opened, "Beta")).to_contain_text("[Bank A]")
    expect(in_sidebar(opened, "Bank A")).to_contain_text("₪47,500.00")
    expect(in_sidebar(opened, "Tel Aviv")).to_contain_text("₪2,500.00")
    expect(opened.get_by_text("Total₪50,000.00")).to_be_visible()  # moved, and counted once

    go_to(opened, "Investments")
    expect(opened.get_by_text("Some prices are old")).to_be_visible()
    press(opened, "Prices")
    field(opened, "New price of Beta").fill("300")
    press(opened, "Save")
    no_dialog(opened)
    expect(opened.get_by_text("Some prices are old")).to_have_count(0)
    expect(row(opened, "Beta")).to_contain_text("₪3,000.00")
    expect(row(opened, "Beta")).to_contain_text("20.00 %")

    opened.get_by_label("On", exact=True).fill("01/02/2025")
    expect(opened.get_by_text("No securities were held on 01/02/2025")).to_be_visible()
    opened.get_by_role("link", name="Performance").click()
    expect(row(opened, "Tel Aviv")).to_contain_text("20.00 %")
    expect(opened.get_by_text("money-weighted return")).to_be_visible()

    opened.get_by_role("link", name="Securities", exact=True).click()
    choose(opened, "Beta", "All prices ...")
    expect(row(opened, "From a purchase or sale")).to_contain_text("250.00")
    opened.keyboard.press("Escape")  # once is enough, although there are buttons with a tooltip
    no_dialog(opened)
