"""Quicken's file in a real browser: from choosing it to the report, and back to before the import."""

import re
from pathlib import Path

from playwright.sync_api import Page, expect

FILE = Path(__file__).parents[1] / "fixtures" / "fictional_quicken_household.qif"


def test_a_file_of_quicken_is_imported_and_taken_back(opened: Page, household) -> None:
    household.open_account("Typed", opening_date="1999-01-01", opening_balance="5.00")
    page = opened
    page.reload()
    page.get_by_role("link", name="Import / Export").click()
    page.get_by_role("button", name="Import from Quicken").click()
    page.get_by_label("Files of Quicken").set_input_files(FILE)
    accounts = page.get_by_role("table", name="Accounts")
    expect(accounts.get_by_role("row").filter(has_text="ארנק")).to_contain_text("111.50")
    page.get_by_label("Account for Holiday Fund").select_option("Typed (ILS)")
    expect(page.get_by_label("Type of Holiday Fund")).to_have_count(0)
    page.get_by_role("button", name="Import", exact=True).click()
    expect(page).to_have_url(re.compile(r"/import/quicken/\d+$"))
    balances = page.get_by_role("table", name="Balances")
    expect(balances.get_by_role("row").filter(has_text="Checking")).to_contain_text("None")
    expect(balances.get_by_role("row").filter(has_text="Typed")).to_contain_text("305.00")

    balances.get_by_role("link", name="Checking").click()
    expect(page.get_by_role("heading", name="Checking")).to_be_visible()
    expect(page.get_by_text("סופר דוגמה")).to_be_visible()
    page.go_back()

    household.database.close()  # a database that another program has open is not replaced
    page.get_by_role("button", name="Go back to before the import ...").click()
    page.get_by_role("button", name="Replace my data").click()
    expect(page.get_by_text("The backup was restored.")).to_be_visible()
    expect(page).to_have_url(re.compile(r"/import/quicken$"))  # ready for another try
    expect(page.get_by_role("link", name="Typed")).to_contain_text("5.00")
    expect(page.get_by_role("link", name="Checking")).to_have_count(0)
    assert household.problems() == []
