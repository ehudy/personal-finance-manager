"""Recurring transactions as a user has them: the rent, and a bill whose amount is different each time."""

from datetime import date, timedelta

from playwright.sync_api import Page, expect

from household import to_category
from interface import choose, field, fill, go_to, in_sidebar, no_dialog, open_register, press, row
from pfm.recurring.daily import process_today

TODAY = date.today()  # noqa: DTZ011


def shown(day: date) -> str:
    return f"{day:%d/%m/%Y}"


def test_rent_and_a_variable_bill(opened: Page, household) -> None:
    bank = household.open_account("Bank A", opening_balance="1000.00", opening_date="2020-01-01")
    household.add_category("Rent")
    household.add_category("Electricity")
    opened.reload()
    go_to(opened, "Recurring transactions")

    press(opened, "New recurring transaction")
    first = TODAY - timedelta(days=14)
    fill(opened, First_date=shown(first), Payee="Landlord", Withdrawal="100")
    field(opened, "Category or account, line 1").fill("Rent")
    opened.get_by_label("Repeats").select_option("Weekly")
    opened.get_by_label("Also enter the 2 dates that have already passed").check()
    press(opened, "Save")
    no_dialog(opened)
    entered = opened.get_by_role("table", name="Entered automatically")
    expect(entered.get_by_role("row")).to_have_count(4)  # two weeks ago, one week ago, and today
    expect(in_sidebar(opened, "Bank A")).to_contain_text("₪700.00")

    press(opened, "New recurring transaction")
    fill(opened, Payee="Electric company", Withdrawal="80")
    field(opened, "Category or account, line 1").fill("Electricity")
    opened.get_by_label("Amount", exact=True).select_option("Varies, this is an estimate")
    press(opened, "Save")
    no_dialog(opened)
    waiting = opened.get_by_role("table", name="Waiting for your approval")
    expect(waiting.get_by_text("Electric company")).to_be_visible()
    expect(in_sidebar(opened, "Bank A")).to_contain_text("₪700.00")  # an estimate is not a transaction
    press(opened, "Enter ...")
    expect(field(opened, "Withdrawal")).to_be_focused()
    opened.keyboard.type("93.10")
    opened.keyboard.press("Enter")
    no_dialog(opened)
    expect(in_sidebar(opened, "Bank A")).to_contain_text("₪606.90")
    expect(waiting).to_have_count(0)

    press(opened, "OK, I have seen it")
    expect(entered).to_have_count(0)
    # Next week's rent is skipped, and the one after that costs more.
    week, coming = timedelta(days=7), opened.get_by_role("table", name="Coming")
    choose(opened, f"Landlord, {shown(TODAY + week)}", "Skip")
    expect(coming.get_by_text("Skipped")).to_be_visible()
    choose(opened, f"Landlord, {shown(TODAY + 2 * week)}", "Change this date ...")
    fill(opened, Amount_in_ILS="120")
    press(opened, "Save")
    no_dialog(opened)
    expect(coming.get_by_role("row", name="Landlord").nth(1)).to_contain_text("-₪120.00")
    expect(coming.get_by_role("row", name="Landlord").nth(2)).to_contain_text("-₪100.00")

    open_register(opened, "Bank A")
    expect(row(opened, "Electric company")).to_contain_text("93.10")
    assert household.account(bank).balance == "606.90"
    assert household.problems() == []


def test_what_was_entered_while_nobody_looked(opened: Page, household) -> None:
    """The line above every page, and an entry that becomes a recurring one from its menu."""
    bank, gym = household.open_account("Bank A", opening_date="2020-01-01"), household.add_category("Gym")
    yesterday = TODAY - timedelta(days=1)
    household.repeat(bank, "-5.00", [to_category(gym, "-5.00")], TODAY, yesterday, payee_name="Club")
    process_today(household.database)
    opened.reload()
    expect(opened.get_by_text("One recurring transaction was entered automatically.")).to_be_visible()
    opened.get_by_role("link", name="Show", exact=True).click()
    opened.get_by_role("link", name="Show in the register").click()
    expect(opened.get_by_role("heading", name="Bank A", exact=True)).to_be_visible()
    expect(row(opened, "Club")).to_be_visible()

    row(opened, "Club").click(button="right")
    opened.get_by_role("menuitem", name="Make recurring ...").click()
    dialog = opened.get_by_role("dialog", name="New recurring transaction")
    expect(dialog.get_by_label("First date")).to_have_value(shown(TODAY))
    expect(dialog.get_by_text("Next: ")).to_be_visible()
    expect(dialog.get_by_text("Next: ")).not_to_contain_text(shown(TODAY))  # today's is already in the register
    opened.keyboard.press("Escape")
    no_dialog(opened)
    assert household.problems() == []
