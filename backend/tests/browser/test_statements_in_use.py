"""Statements as a user works with them: ticking, completing, importing a file, and changing something afterwards."""

import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from household import to_account, to_category
from interface import field, fill, go_to, no_dialog, open_register, press, row, table

FILE = (Path(__file__).parents[1] / "fixtures" / "fictional_bank_statement.csv").read_text(encoding="utf-8")


@pytest.fixture
def bank(opened: Page, household) -> Page:
    """Account 1 with 5,000.00, and account 2 is a card with a debt of 200.00."""
    bank = household.open_account("Bank A", opening_balance="5000.00", opening_date="2026-01-01")
    card = household.open_account("Card C", "Credit cards", opening_balance="-200.00", opening_date="2026-01-01")
    food = household.add_category("Food")
    household.add_category("Salary", "income")
    household.enter(bank, "-50.00", [to_category(food, "-50.00")], "2026-01-04", payee_name="Corner Shop")
    household.enter(bank, "-200.00", [to_account(card, "-200.00")], "2026-01-09")
    household.enter(bank, "-75.00", [to_category(food, "-75.00")], "2026-01-30", payee_name="Kiosk")
    opened.reload()
    return opened


def ticks(page: Page) -> list[str]:
    return [box.get_attribute("aria-checked") for box in page.get_by_role("checkbox", name="On the statement").all()]


def figure(page: Page, name: str):
    return page.get_by_role("term").filter(has_text=name).locator("xpath=following-sibling::dd[1]")


def begin(page: Page, account: str, closing: str) -> None:
    go_to(page, "Reconciliation")
    press(page, f"New statement for {account}")
    fill(page, Closing_date="31/01/2026")
    field(page, "Closing balance (ILS)").fill(closing)
    press(page, "Start")
    expect(page.get_by_text("Statement from 01/01/2026 to 31/01/2026")).to_be_visible()


def test_a_statement_is_ticked_and_completed(bank: Page, household) -> None:
    begin(bank, "Bank A", "4,750")
    expect(figure(bank, "Remaining difference")).to_have_text("-₪250.00")
    boxes = bank.get_by_role("checkbox", name="On the statement")
    boxes.first.click()  # and then with the keyboard, which is already there
    bank.keyboard.press("ArrowDown")
    bank.keyboard.press("Space")
    expect(figure(bank, "Remaining difference")).to_have_text("₪0.00")
    assert ticks(bank) == ["true", "true", "false"]
    bank.reload()  # everything is already saved
    expect(figure(bank, "Remaining difference")).to_have_text("₪0.00")
    press(bank, "Complete")
    expect(bank.get_by_role("cell", name="Completed", exact=True)).to_be_visible()
    # The other side of the transfer is not reconciled, because it stands on the statement of the card.
    assert [one.clear_status for one in household.register(1).rows] == ["none", "reconciled", "reconciled", "none"]
    assert [one.clear_status for one in household.register(2).rows] == ["none", "none"]
    open_register(bank, "Bank A")
    expect(row(bank, "Corner Shop").get_by_text("Reconciled")).to_have_count(1)
    assert household.problems() == []


def test_every_tick_counts_although_they_follow_each_other_fast(bank: Page, household) -> None:
    for day in range(2, 25):
        household.enter(1, "-1.00", [to_category(1, "-1.00")], f"2026-01-{day:02}")
    begin(bank, "Bank A", "4,900")
    boxes = bank.get_by_role("checkbox", name="On the statement")
    expect(boxes.nth(15)).to_be_visible()
    bank.evaluate(
        """() => { for (const box of [...document.querySelectorAll("[data-tick]")].slice(0, 15)) box.click(); }"""
    )
    boxes.nth(3).click()  # taken back at once
    expect(bank.get_by_text("previous balance and 14 ticked entries")).to_be_visible()
    seen = [index not in {3} for index in range(15)]
    assert [one == "true" for one in ticks(bank)[:15]] == seen
    found = [one for one in household.register(1).rows if one.kind != "opening_balance"]
    assert [one.clear_status == "cleared" for one in found[:15]] == seen


def test_changing_a_reconciled_entry_asks_first_and_marks_the_statement(bank: Page, household) -> None:
    one, two = [row.transaction_id for row in household.register(1).rows][1:3]
    household.reconcile(1, "5000.00", "4750.00", "2026-01-31", one, two)
    open_register(bank, "Bank A")
    row(bank, "Corner Shop").get_by_text("50.00", exact=True).dblclick()
    bank.keyboard.type("55")
    bank.keyboard.press("Enter")
    question = bank.get_by_role("dialog", name="Change a reconciled entry?")
    expect(question).to_contain_text("has to be checked again")
    press(bank, "Change nothing")
    no_dialog(bank)
    assert household.register(1).rows[1].amount == "-50.00"
    expect(bank.locator("input:focus")).to_have_value(re.compile(r"^55"))  # the typed amount is still there
    bank.keyboard.press("Enter")
    press(bank, "Save anyway")
    no_dialog(bank)
    expect(row(bank, "Corner Shop").get_by_text("55.00", exact=True)).to_be_visible()

    go_to(bank, "Reconciliation")
    expect(row(bank, "Check again")).to_contain_text("Bank A")
    bank.get_by_role("main").get_by_role("link", name="Bank A").click()
    bank.get_by_role("link", name="01/01/2026 to 31/01/2026").click()
    expect(bank.get_by_text("Reconciled entries were changed afterwards")).to_be_visible()
    expect(bank.get_by_text("now ₪55.00").or_(bank.get_by_text("now -₪55.00"))).to_be_visible()
    press(bank, "Accept the changes")
    expect(bank.get_by_role("radio")).to_have_count(2)  # an adjustment needs an open statement
    bank.get_by_role("radio", name="Complete with a documented discrepancy").check()
    press(bank, "Complete with the discrepancy")
    expect(bank.get_by_text("Say why there is a difference")).to_be_visible()
    fill(bank, Reason_for_the_difference="The bank charged less")
    press(bank, "Complete with the discrepancy")
    expect(bank.get_by_role("cell", name="Completed with a difference The bank charged less")).to_be_visible()
    assert household.statements(1).statements[0].difference == "5.00"
    assert household.problems() == []


def test_an_adjustment_balances_the_statement(bank: Page, household) -> None:
    begin(bank, "Bank A", "4,740")
    press(bank, "Tick all")
    expect(bank.get_by_text("previous balance and 3 ticked entries")).to_be_visible()
    expect(figure(bank, "Statement closing date")).to_have_text("31/01/2026")
    missing = household.statement(1).difference
    press(bank, "Complete")
    bank.get_by_role("radio", name="Create a balance adjustment and complete").check()
    expect(bank.get_by_text("This entry will be added:")).to_be_visible()
    fill(bank, Reason_for_the_adjustment="An old fee")
    bank.get_by_role("checkbox", name="Add this entry").check()
    press(bank, "Create and complete")
    expect(bank.get_by_role("cell", name="Completed Contains a reconciliation adjustment")).to_be_visible()
    bank.get_by_role("link", name="reconciliation adjustment").click()
    made = row(bank, "An old fee")
    expect(made).to_contain_text("Reconciliation adjustment")
    expect(made).to_contain_text("31/01/2026")
    assert household.statement(1).difference == "0.00"
    assert household.register(1, search="adjustment").rows[0].amount == missing
    # Changed in the register like every reconciled entry.
    made.get_by_text("An old fee").dblclick()
    bank.keyboard.press("ControlOrMeta+a")
    bank.keyboard.type("A fee of last year")
    bank.keyboard.press("Enter")
    press(bank, "Save anyway")
    no_dialog(bank)
    expect(row(bank, "A fee of last year").get_by_text("A fee of last year")).to_be_visible()  # no longer in a field
    assert household.statement(1).adjustment.reason == "A fee of last year"
    assert household.problems() == []


def upload(page: Page, content: str = FILE) -> None:
    go_to(page, "Import / Export")
    press(page, "Import a statement")
    page.get_by_label("Account", exact=True).select_option(label="Bank A (ILS)")
    file = {"name": "fictional_bank.csv", "mimeType": "text/csv", "buffer": content.encode()}
    page.get_by_label("File of the bank").set_input_files(file)
    expect(page.get_by_role("table", name="Rows of the file")).to_be_visible()


def test_a_file_of_the_bank_is_compared_and_completed(bank: Page, household) -> None:
    begin(bank, "Bank A", "13,714")
    upload(bank)
    expect(bank.get_by_text("5 transactions from 05/01/2026 to 15/01/2026")).to_be_visible()
    bank.get_by_label("Remember the columns as (optional)").fill("Bank A website")
    press(bank, "Continue")
    expect(bank.get_by_role("heading", name="Probably already in the register (2)")).to_be_visible()
    assert len(household.register(1).rows) == 4  # nothing was added yet
    press(bank, "Match the 2 that are certain")
    expect(bank.get_by_role("heading", name="Not in the register yet (3)")).to_be_visible()

    bank.get_by_label("Category for row 5").fill("Sal")
    bank.keyboard.press("Tab")
    press(bank, "Add all 3 to the register")
    expect(bank.get_by_role("alert")).to_contain_text("Nothing was added. 2 rows are not complete yet")
    bank.get_by_label("Payee for row 6").fill("Coffee House")
    bank.get_by_label("Category for row 6").fill("Foo")
    bank.keyboard.press("Tab")
    press(bank, "Add row 6")
    # The next purchase with the same text now knows its payee and its category.
    expect(bank.get_by_label("Payee for row 7")).to_have_value("Coffee House")
    expect(bank.get_by_label("Category for row 7")).to_have_value("Food")
    press(bank, "Add all 2 to the register")
    expect(bank.get_by_text("Every row of the file is done.")).to_be_visible()

    press(bank, "Go to the statement")
    expect(figure(bank, "Remaining difference")).to_have_text("₪0.00")
    expect(bank.get_by_role("checkbox", name="On the statement")).to_have_count(6)  # the rows come after the figures
    assert ticks(bank) == ["true"] * 5 + ["false"]
    press(bank, "Complete")
    expect(bank.get_by_role("cell", name="Completed", exact=True)).to_be_visible()

    upload(bank)  # the same file again
    expect(bank.get_by_text("This file was already imported on")).to_be_visible()
    expect(bank.get_by_label("Remember the columns as (optional)")).to_have_value("Bank A website")
    assert len(household.register(1).rows) == 7
    assert household.problems() == []


def test_rows_are_decided_one_by_one(bank: Page, household) -> None:
    household.enter(1, "-18.00", [to_category(1, "-18.00")], "2026-01-16", payee_name="Coffee House")
    bank.reload()
    upload(bank, FILE.replace("COFFEE,1004,18.00", "COFFEE,1004,18.oo", 1))
    press(bank, "Continue")
    expect(bank.get_by_role("heading", name="Could not be read (1)")).to_be_visible()
    # With the keyboard: the next decision follows by itself.
    bank.get_by_role("button", name="Match row 3").focus()
    bank.keyboard.press("Enter")
    expect(bank.get_by_role("button", name="Match row 4")).to_be_focused()
    press(bank, "Other possibilities for row 4")
    bank.get_by_role("menuitem", name="It is another entry ...").click()
    press(bank, "This one")
    expect(bank.get_by_role("heading", name="Probably already in the register (1)")).to_be_visible()
    press(bank, "Other possibilities for row 7")
    bank.get_by_role("menuitem", name="It is not in the register yet").click()
    expect(bank.get_by_role("heading", name="Not in the register yet (2)")).to_be_visible()
    expect(bank.get_by_role("table", name="Entries that are not in the file")).to_contain_text("Coffee House")

    # With all details, and afterwards the entry belongs to the row.
    press(bank, "More for row 5")
    bank.get_by_role("menuitem", name="All details ...").click()
    expect(field(bank, "Payee")).to_have_value("מעסיק לדוגמה")
    field(bank, "Category or account, line 1").fill("Salary")
    press(bank, "Save")
    no_dialog(bank)
    expect(bank.get_by_role("heading", name="Not in the register yet (1)")).to_be_visible()
    expect(bank.get_by_role("button", name="More for row 7")).to_be_focused()  # or the menu would close again
    press(bank, "More for row 7")
    bank.get_by_role("menuitem", name="Ignore this row").click()
    expect(bank.get_by_role("heading", name="Done (5)")).to_be_visible()
    press(bank, "Take back row 7")
    expect(bank.get_by_role("heading", name="Done (4)")).to_be_visible()

    press(bank, "Undo the import ...")
    press(bank, "Undo the import")
    expect(bank.get_by_text("This import was undone.")).to_be_visible()
    assert household.problems() == []


def test_the_column_of_the_register_and_its_filter(bank: Page, household) -> None:
    number = household.begin_statement(1, "5000.00", "4750.00", "2026-01-31")
    household.tick(number, household.register(1).rows[1].transaction_id)
    open_register(bank, "Bank A")
    assert [one["Clr"] for one in table(bank)] == ["", "Cleared", "", ""]
    press(bank, "Filter")
    bank.get_by_label("Status", exact=True).select_option(label="Cleared")
    expect(bank.get_by_text("1 entry found")).to_be_visible()
    expect(row(bank, "Corner Shop")).to_be_visible()
