"""Reports as a user reads them: the first page, a report, its entries, and its files."""

import csv
import io
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import openpyxl
from playwright.sync_api import Locator, Page, expect

from household import to_category
from interface import go_to, no_dialog, press

TODAY = date.today()  # noqa: DTZ011
THIS_YEAR, LAST_YEAR = TODAY.replace(month=1, day=1), TODAY.replace(year=TODAY.year - 1, month=1, day=1)


def table(page: Page, name: str) -> Locator:
    return page.get_by_role("table", name=name)


def test_from_the_first_page_to_an_entry(opened: Page, household) -> None:
    bank = household.open_account("Bank A", opening_balance="1000.00", opening_date=str(LAST_YEAR))
    food = household.add_category("Food")
    household.enter(
        bank, "500.00", [to_category(household.add_category("Salary", "income"), "500.00")], str(TODAY.replace(day=1))
    )
    household.pay(bank, food, "120.00", str(TODAY.replace(day=1)), payee_name="Corner Shop")
    household.repeat(
        bank, "-30.00", [to_category(food, "-30.00")], TODAY + timedelta(days=5), TODAY, payee_name="Weekly box"
    )
    opened.reload()
    go_to(opened, "Dashboard")
    main = opened.get_by_role("main")
    expect(main.get_by_role("definition").first).to_have_text("₪1,380.00")
    expect(main.get_by_text("+₪380.00 this month")).to_be_visible()
    expect(table(opened, "Upcoming transactions").get_by_role("row")).to_contain_text(["Weekly box"])
    expect(table(opened, "Recent transactions").get_by_role("row").first).to_contain_text("₪120.00")
    # The charts are drawn. What they show is also in the tables of the reports.
    expect(main.locator("svg .recharts-line-curve")).to_have_count(1)
    expect(main.locator("svg .recharts-bar-rectangle path").first).to_be_visible()

    table(opened, "Expenses this month").get_by_role("button", name="Food").first.click()
    entries = opened.get_by_role("dialog")
    expect(entries.get_by_role("row", name="Total")).to_contain_text("₪120.00")
    entries.get_by_role("link", name="Bank A").click()
    no_dialog(opened)
    expect(opened.get_by_role("heading", name="Bank A")).to_be_visible()


def test_a_report_with_filters_and_its_files(opened: Page, household, tmp_path: Path) -> None:
    bank, card = (
        household.open_account("Bank A", opening_date=str(LAST_YEAR)),
        household.open_account("Card", "Credit cards"),
    )
    food = household.add_category("Food")
    groceries, travel = household.add_category("מכולת", parent_id=food), household.add_category("Travel")
    household.pay(bank, groceries, "75.10", str(LAST_YEAR), payee_name="Corner Shop")
    household.pay(bank, groceries, "100.20", str(THIS_YEAR), payee_name="Corner Shop")
    household.pay(card, travel, "1234.50", str(THIS_YEAR))
    opened.reload()
    go_to(opened, "Reports")
    expect(opened.get_by_role("heading", name="Net worth", exact=False).first).to_be_visible()
    opened.get_by_role("link", name="Expenses by category").click()
    opened.get_by_label("Period").select_option("This year")
    amounts = table(opened, "By category")
    expect(amounts.get_by_role("row", name="Together")).to_contain_text("₪1,334.70")

    # Only one account, by keyboard, and compared with the year before.
    opened.get_by_role("button", name="Accounts: All accounts").focus()
    opened.keyboard.press("Enter")
    opened.get_by_role("menuitemcheckbox", name="Bank A").press("Enter")
    opened.keyboard.press("Escape")
    expect(amounts.get_by_role("row", name="Together")).to_contain_text("₪100.20")
    opened.get_by_label("Compare with").select_option("With the same period last year")
    expect(amounts.get_by_role("row", name="Together")).to_contain_text("₪75.10")
    expect(amounts.get_by_role("row", name="Travel")).to_have_count(0)

    opened.reload()  # the choices are in the address
    expect(amounts.get_by_role("row", name="Together")).to_contain_text("₪75.10")
    for button, ending in (("Export to Excel", "xlsx"), ("CSV", "csv")):
        with opened.expect_download() as download:
            press(opened, button)
        assert download.value.suggested_filename == f"expenses-{TODAY}.{ending}"
        download.value.save_as(tmp_path / f"report.{ending}")
        expect(opened.get_by_text("The report was exported.").first).to_be_visible()
    sheet = openpyxl.load_workbook(tmp_path / "report.xlsx")["By category"]
    rows = {str(line[0]).strip(): line for line in sheet.iter_rows(values_only=True)}
    assert Decimal(str(rows["Together"][1])) == Decimal("100.20")
    assert rows["Together"][3] == 1  # entry
    assert Decimal(str(rows["Together"][4])) == Decimal("75.10")
    assert "מכולת" in rows
    lines = list(csv.reader(io.StringIO((tmp_path / "report.csv").read_text(encoding="utf-8-sig"))))
    together = next(line for line in lines if line[:1] == ["Together"])
    assert together[1:6] == ["100.20", "", "1", "75.10", "25.10"]

    # Back to the net worth of the same time, and to the account behind it.
    opened.get_by_role("link", name="Net worth", exact=True).click()
    expect(opened.get_by_label("Period")).to_have_value("year")
    table(opened, "Accounts on").get_by_role("link", name="Bank A").click()
    expect(opened.get_by_role("heading", name="Bank A")).to_be_visible()


def test_the_chart_of_income_and_expenses_in_all_its_views(opened: Page, household) -> None:
    bank = household.open_account("Bank A", opening_date=str(LAST_YEAR))
    food, salary = household.add_category("Food"), household.add_category("Salary", "income")
    for month in range(1, 13):
        day = LAST_YEAR.replace(month=month)
        household.enter(bank, "900.00", [to_category(salary, "900.00")], str(day))
        household.pay(bank, food, "1000.00" if month == 5 else "400.00", str(day), payee_name="Corner Shop")
    opened.reload()
    go_to(opened, "Reports")
    opened.get_by_role("link", name="Income and expenses").click()
    opened.get_by_label("Period").select_option("Last year")
    chart = opened.get_by_role("main").locator("figure svg.recharts-surface").first
    expect(chart.locator("tspan", has_text="Average income")).to_have_count(1)
    expect(chart.locator("tspan", has_text="₪450.00")).to_have_count(1)  # (11 * 400 + 1,000) / 12
    press(opened, "Reference lines ...")
    dialog = opened.get_by_role("dialog", name="Reference lines")
    dialog.get_by_label("Lower line").fill("500")
    press(dialog, "Save")
    no_dialog(opened)
    expect(chart.locator("tspan", has_text="₪500.00")).to_have_count(1)
    press(opened, "Net income")
    expect(chart.locator(".recharts-bar-rectangle path")).to_have_count(12)
    expect(chart.locator('.recharts-bar-rectangle path[fill="#f47230"]')).to_have_count(1)  # May, below zero
    press(opened, "Cumulative")
    expect(chart.locator(".recharts-line-curve")).to_have_count(3)
    chart.hover(position={"x": 400, "y": 100})
    expect(opened.get_by_role("main").locator(".recharts-tooltip-wrapper")).to_contain_text("Net income")

    # This year ends today. Whether its last month is over depends on the day.
    opened.get_by_label("Period").select_option("This year")
    press(opened, "By month")
    is_over = (TODAY + timedelta(days=1)).day == 1
    expect(chart.locator(".recharts-reference-area")).to_have_count(0 if is_over else 1)
    opened.get_by_label("Period").select_option("Last year")

    # From a payee to its entries
    opened.get_by_role("link", name="Payees", exact=True).last.click()
    opened.get_by_label("Search a payee").fill("corner")
    payees = table(opened, "By payee")
    expect(payees.get_by_role("row", name="Corner Shop")).to_contain_text("₪5,400.00")
    payees.get_by_role("button", name="Corner Shop, Expenses: show the entries").click()
    expect(opened.get_by_role("dialog").get_by_role("row", name="Total")).to_contain_text("₪5,400.00")
