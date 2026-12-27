"""Money in several currencies, as a user enters it."""

from playwright.sync_api import Page, expect

from interface import field, go_to, in_sidebar, no_dialog, open_register, press, row, table, type_fields


def total(page: Page) -> str:
    sidebar = page.get_by_role("navigation", name="Accounts with balances")
    return sidebar.locator("section").filter(has=page.get_by_text("Total", exact=True)).inner_text().split("\n")[-1]


def test_the_example_of_the_accounting_rules(opened: Page, household) -> None:
    """An exchange with a fee, as it stands on the receipt of a bank: docs/ACCOUNTING_RULES.md, section 6."""
    household.open_account("Dollars", currency_code="USD", opening_balance="10000.00", opening_rate="3.50")
    household.open_account("Shekels")
    for name in ("Bank fees", "Travel"):
        household.add_category(name)
    opened.reload()
    open_register(opened, "Shekels")
    type_fields(opened, "1/2/2026", "", "Bank", "[Doll", "", "", "3638")
    opened.keyboard.press("Enter")  # the row has no place for the second amount, so the window opens
    expect(field(opened, "Amount in USD, line 1")).to_be_focused()
    opened.keyboard.type("1000")
    field(opened, "Amount, line 1").fill("3650")
    expect(opened.get_by_text("1 USD = 3.6500 ILS")).to_be_visible()
    field(opened, "Category or account, line 2").fill("Bank fees")
    field(opened, "Amount, line 2").fill("-12")
    opened.keyboard.press("Enter")
    no_dialog(opened)
    expect(in_sidebar(opened, "Shekels")).to_contain_text("3,638.00")
    expect(in_sidebar(opened, "Dollars")).to_contain_text("9,000.00")

    open_register(opened, "Dollars")
    assert table(opened)[-1] == {
        "Date": "01/02/2026", "Ref": "", "Payee": "Bank", "Category": "[Shekels]", "Comment": "",
        "Withdrawal": "1,000.00", "Deposit": "", "Exchange rate": "3.6500", "Clr": "", "Balance": "9,000.00", "": "",
    }  # fmt: skip
    type_fields(opened, "10/2/2026", "", "Hotel", "Travel", "", "100")
    opened.keyboard.press("ControlOrMeta+s")
    expect(opened.get_by_text("No rate is known for this day.")).to_be_visible()
    field(opened, "Exchange rate, 1 USD in ILS").fill("3.60")
    opened.keyboard.press("Enter")
    no_dialog(opened)
    expect(in_sidebar(opened, "Dollars")).to_contain_text("8,900.00")

    go_to(opened, "Settings")
    press(opened, "New rate")
    field(opened, "Rate, 1 USD in ILS").fill("3.70")
    opened.keyboard.press("Enter")
    expect(row(opened, "3.7000")).to_be_visible()
    assert total(opened) == "₪36,568.00"

    for currency, sum_ in (("USD", "$9,883.24"), ("ILS", "₪36,568.00")):  # 3638 / 3.70 = 983.24
        press(opened, "Change ...")
        field(opened, "New base currency").select_option(currency)
        expect(opened.get_by_text("All necessary rates are known.")).to_be_visible()
        press(opened, "Change")
        no_dialog(opened)
        assert total(opened) == sum_
    assert household.problems() == []


def test_a_missing_rate_is_visible_until_there_is_one(opened: Page, household) -> None:
    household.open_account("Euros", currency_code="EUR", opening_balance="100.00")
    food = household.add_category("Food")
    card = household.open_account("Card", "Credit cards")
    household.pay(
        card, food, "205.00", "2026-01-05", payee_name="Shop abroad", original_currency="EUR", original_amount="-50.00"
    )
    opened.reload()
    expect(
        opened.get_by_text("The totals are not complete, because there is no exchange rate for EUR.")
    ).to_be_visible()
    expect(row(opened, "Euros").get_by_text("no rate")).to_be_visible()
    go_to(opened, "Transactions")
    expect(opened.get_by_text("3 entries", exact=True)).to_be_visible()
    abroad = next(one for one in table(opened) if one["Payee"] == "Shop abroad")
    assert (abroad["Withdrawal"], abroad["Currency"], abroad["Exchange rate"]) == ("205.00", "EUR 50.00", "4.1000")

    go_to(opened, "Settings")
    press(opened, "Show the entries")
    expect(opened.get_by_text("1 entry found")).to_be_visible()
    assert [one["Exchange rate"] for one in table(opened)] == ["missing"]
    go_to(opened, "Settings")
    press(opened, "New rate")
    field(opened, "Currencies").select_option("EUR/ILS")
    field(opened, "Date").fill("01/01/2026")
    field(opened, "Rate, 1 EUR in ILS").fill("4")
    opened.keyboard.press("Enter")
    press(opened, "Use the stored rates")
    expect(opened.get_by_text("The entry has a rate now.")).to_be_visible()
    expect(opened.get_by_role("button", name="Show the entries")).to_have_count(0)
    assert total(opened) == "₪195.00"  # 100 x 4 - 205, and a sign says that the rate is old
    old = opened.get_by_role("img", name="Calculated with an old exchange rate, of 01/01/2026.")
    expect(old.first).to_be_visible()
