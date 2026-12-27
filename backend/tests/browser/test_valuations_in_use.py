"""Assets that are valued by hand, in the finished interface."""

from playwright.sync_api import Page, expect

from household import to_account
from interface import field, go_to, no_dialog, open_register, press, row, table


def test_a_fund_from_its_statements(opened: Page, household) -> None:
    """The example of docs/ACCOUNTING_RULES.md, section 8, as the user does it."""
    bank = household.open_account(opening_balance="5000.00")
    fund = household.open_account("Fund", "Pension funds", opening_balance="100000.00")
    household.enter(bank, "-2000.00", [to_account(fund, "-2000.00")], "2026-02-10")
    opened.reload()
    open_register(opened, "Fund")
    expect(opened.get_by_text("Last stated on 01/01/2026")).to_be_visible()
    press(opened, "State the value")
    expect(field(opened, "Value")).to_be_focused()
    opened.keyboard.type("104,500")
    field(opened, "At the end of").fill("31/03/2026")
    expect(opened.get_by_label("What it means")).to_contain_text("The rest is growth of ₪2,500.00.")
    opened.keyboard.press("Enter")
    no_dialog(opened)
    expect(row(opened, "Stated value")).to_contain_text("104,500.00")
    assert table(opened)[-1]["Deposit"] == "2,500.00"

    household.enter(bank, "-1000.00", [to_account(fund, "-1000.00")], "2026-03-20")  # a forgotten one
    opened.reload()
    open_register(opened, "Fund")
    assert [(one["Date"], one["Deposit"], one["Balance"]) for one in table(opened)[-2:]] == [
        ("20/03/2026", "1,000.00", "103,000.00"), ("31/03/2026", "1,500.00", "104,500.00"),
    ]  # fmt: skip

    row(opened, "Stated value").get_by_text("Stated value").dblclick()
    field(opened, "Value").fill("104,600")
    press(opened, "Save")
    no_dialog(opened)
    expect(row(opened, "Stated value")).to_contain_text("1,600.00")
    press(opened, "Values")
    expect(opened.get_by_role("dialog").get_by_role("row", name="31/03/2026")).to_contain_text("104,600.00")
    opened.keyboard.press("Escape")
    no_dialog(opened)
    go_to(opened, "Transactions")
    expect(row(opened, "Stated value")).to_contain_text("1,600.00")
    assert household.problems() == []
