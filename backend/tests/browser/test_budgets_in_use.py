"""A budget as a user makes it: a plan for the main categories of this year."""

from datetime import date

from playwright.sync_api import Page, expect

from interface import choose, field, fill, go_to, no_dialog, press, row

TODAY = date.today()  # noqa: DTZ011


def test_a_plan_for_this_year(opened: Page, household) -> None:
    bank = household.open_account("Bank A", opening_balance="9000.00", opening_date="2020-01-01")
    food = household.add_category("Food")
    groceries = household.add_category("Groceries", parent_id=food)
    this_month, last_year = TODAY.replace(day=1), TODAY.replace(year=TODAY.year - 1, day=1)
    household.pay(bank, groceries, "460.00", str(this_month), payee_name="Corner Shop")
    household.pay(bank, food, "300.00", str(last_year))
    opened.reload()
    go_to(opened, "Budgets")
    press(opened, "Plan Food")
    expect(field(opened, "Amount in ILS")).to_be_focused()
    expect(opened.get_by_text(f"Spent in {last_year.year}: ₪300.00")).to_be_visible()
    opened.keyboard.type("500")
    opened.keyboard.press("Enter")
    no_dialog(opened)
    planned = row(opened, "Food")
    expect(planned).to_contain_text("92%")
    expect(planned).to_contain_text("₪40.00")
    expect(planned.get_by_role("img", name="Nearly used up")).to_be_visible()
    expect(opened.get_by_role("link", name="Budgets 1")).to_be_visible()

    # A refund lowers what was spent, and the budget is fine again.
    household.pay(bank, groceries, "-60.00", str(this_month), payee_name="Corner Shop")
    opened.reload()
    expect(planned).to_contain_text("80%")
    opened.get_by_role("button", name="Food, ").first.click()
    entries = opened.get_by_role("dialog")
    expect(entries.get_by_text("Corner Shop")).to_have_count(2)
    expect(entries.get_by_role("row", name="Total")).to_contain_text("₪400.00")
    entries.get_by_role("link", name="Bank A").first.click()  # to the entry in its account
    expect(opened.get_by_role("heading", name="Bank A")).to_be_visible()
    opened.go_back()

    choose(opened, "Food", "Change ...")
    fill(opened, Amount_in_ILS="350")
    press(opened, "Save")
    no_dialog(opened)
    expect(planned.get_by_role("img", name="More than planned")).to_be_visible()
    opened.get_by_role("link", name="Compare years").click()
    years = opened.get_by_role("table", name=f"{last_year.year} and {TODAY.year}")
    expect(years.get_by_role("row", name="All expenses")).to_contain_text("+₪100.00")
