"""The row for new entries with the mouse, the projected balance, and a backup through the browser."""

from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import Locator, Page, expect

from interface import go_to, in_sidebar, next_entry, no_dialog, open_register, press, row, table, type_fields

TODAY = date.today()  # noqa: DTZ011


def shown(day: date) -> str:
    return day.strftime("%d/%m/%Y")


def test_the_projected_balance_is_told_apart(opened: Page, household) -> None:
    bank = household.open_account("Bank A", opening_balance="1000.00", opening_date="2020-01-01")
    rent = household.add_category("Rent")
    household.pay(bank, rent, "100.00", TODAY.isoformat(), payee_name="Today")
    next_week, next_month = TODAY + timedelta(days=7), TODAY + timedelta(days=30)
    household.pay(bank, rent, "400.00", next_month.isoformat(), payee_name="Landlord")
    opened.reload()
    expect(in_sidebar(opened, "Bank A")).to_contain_text("₪900.00")
    open_register(opened, "Bank A")
    expect(opened.get_by_text("Balance today").locator("..")).to_contain_text("₪900.00")
    expect(opened.get_by_text(f"Projected, {shown(next_month)}").locator("..")).to_contain_text("₪500.00")

    # An earlier one, typed later, changes the projection but not today's balance.
    next_entry(opened).click()
    next_entry(opened).fill(shown(next_week))
    next_entry(opened, "Payee").click()
    opened.keyboard.type("Insurance")
    next_entry(opened, "Category").click()
    opened.keyboard.type("Rent")
    next_entry(opened, "Withdrawal").click()
    opened.keyboard.type("50")
    opened.get_by_role("row", name="New entry").get_by_role("button", name="Save").click()
    expect(opened.get_by_text(f"Projected, {shown(next_month)}").locator("..")).to_contain_text("₪450.00")
    expect(in_sidebar(opened, "Bank A")).to_contain_text("₪900.00")
    expect(next_entry(opened, "Payee")).to_have_value("")
    expect(row(opened, "Insurance")).to_be_visible()
    assert [one["Balance"] for one in table(opened)] == ["1,000.00", "900.00", "850.00", "450.00"]
    expect(opened.get_by_title("Projected, with the entries up to this date")).to_have_count(2)

    opened.get_by_role("searchbox").fill("Landlord")
    expect(row(opened, "Insurance")).to_have_count(0)
    assert [one["Balance"] for one in table(opened)] == ["450.00"]  # a filter does not change it


def test_the_entry_row_stands_right_below_the_last_entry(opened: Page, household) -> None:
    """In a large window it was once far below, at the bottom, where nobody found it."""
    opened.set_viewport_size({"width": 1900, "height": 1100})
    bank, food = household.open_account("Bank A"), household.add_category("Food")
    new, rows = opened.get_by_role("row", name="New entry"), opened.locator("[role=row][aria-selected]")

    def top() -> float:
        return new.bounding_box()["y"]

    def bottom(element: Locator) -> float:
        box = element.bounding_box()
        return box["y"] + box["height"]

    for entries in (0, 80):
        for number in range(entries):
            household.pay(bank, food, "1.00", f"2026-01-{1 + number % 28:02d}", payee_name=f"Shop {number}")
        opened.reload()
        for page in ("Transactions", "Bank A"):
            if page == "Transactions":
                go_to(opened, page)
            else:
                open_register(opened, page)
            expect(new.get_by_label("Payee")).to_have_attribute("placeholder", "New entry ...")
            if entries == 0:
                expect(rows).to_have_count(1)  # the opening balance
                assert abs(top() - bottom(rows.last)) <= 2
            else:  # more than fit into the window: always in sight, over the rows that scroll
                place = top()
                assert 900 < place < 1070
                for wheel in (600, -5000):
                    opened.mouse.move(900, 500)
                    opened.mouse.wheel(0, wheel)
                    opened.wait_for_timeout(100)
                    assert abs(top() - place) < 1
            opened.get_by_role("searchbox").fill("nothing like this")
            expect(opened.get_by_text("Nothing was found.")).to_be_visible()
            assert abs(top() - bottom(opened.get_by_role("columnheader", name="Payee"))) <= 2
            opened.get_by_role("searchbox").fill("")
            expect(rows.first).to_be_visible()
            new.get_by_label("Comment").click()  # a click into any field is enough to type there
            expect(new.get_by_label("Comment")).to_be_focused()


def test_an_entry_is_typed_in_the_list_of_all_entries(opened: Page, household) -> None:
    household.open_account("Bank A", opening_balance="1000.00", is_favorite=True)
    household.open_account("Visa", "Credit cards")
    household.add_category("Food")
    opened.reload()
    go_to(opened, "Transactions")
    new = opened.get_by_role("row", name="New entry")
    expect(new.get_by_label("Account")).to_have_value("Bank A")
    expect(new.get_by_role("button", name="Save")).to_have_count(0)
    new.get_by_label("Account").click()
    opened.keyboard.press("ControlOrMeta+a")
    opened.keyboard.type("vi")
    opened.get_by_role("option", name="Visa").click()
    for column, text in (("Payee", "Supermarket"), ("Category", "Food"), ("Withdrawal", "75.5")):
        new.get_by_label(column).click()
        opened.keyboard.type(text)
    save = new.get_by_role("button", name="Save")
    expect(save).to_be_in_viewport(ratio=1)
    expect(new.get_by_role("button", name="Cancel")).to_be_in_viewport(ratio=1)
    save.click()
    expect(row(opened, "Supermarket")).to_be_visible()
    expect(in_sidebar(opened, "Visa")).to_contain_text("-₪75.50")
    expect(new.get_by_label("Payee")).to_have_value("")
    expect(new.get_by_label("Account")).to_have_value("Visa")
    expect(new.get_by_label("Date")).to_be_focused()

    new.get_by_label("Comment").click()
    opened.keyboard.type("A mistake")
    new.get_by_role("button", name="Cancel").click()
    press(opened, "Discard")
    no_dialog(opened)
    expect(new.get_by_label("Comment")).to_have_value("")
    assert household.problems() == []


def test_a_backup_is_downloaded_and_restored(opened: Page, household, tmp_path: Path) -> None:
    bank = household.open_account("Bank A", opening_balance="1000.00")
    food = household.add_category("Food")
    household.pay(bank, food, "50.00")
    opened.reload()
    go_to(opened, "Backup / Restore")
    with opened.expect_download() as download:
        press(opened, "Download backup")
    name = download.value.suggested_filename
    assert name.startswith("PFM-")
    assert name.endswith("-full.zip")
    file = tmp_path / name
    download.value.save_as(file)
    expect(opened.get_by_text("Nothing new since then.")).to_be_visible()

    household.pay(bank, food, "7.00")
    opened.reload()
    expect(in_sidebar(opened, "Bank A")).to_contain_text("₪943.00")
    press(opened, "Choose another file ...")
    dialog = opened.get_by_role("dialog")
    dialog.get_by_label("Folder", exact=True).fill(str(tmp_path))
    opened.keyboard.press("Enter")
    dialog.get_by_role("button", name=name).click()
    household.database.close()  # a database that another program has open is not replaced
    press(opened, "Replace my data")
    expect(opened.get_by_text("The backup was restored.")).to_be_visible()
    expect(in_sidebar(opened, "Bank A")).to_contain_text("₪950.00")


def test_a_date_is_chosen_in_a_calendar(opened: Page, household) -> None:
    """In a register, in the list of all transactions, in an existing entry, and in the window with all details."""
    bank, food = household.open_account("Bank A", opening_balance="1000.00"), household.add_category("Food")
    household.pay(bank, food, "20.00", "2026-01-05", payee_name="Garage")
    opened.reload()
    calendar = opened.get_by_role("group", name="Calendar")
    open_register(opened, "Bank A")
    expect(calendar).to_have_count(0)  # the cursor is in the field, but nobody asked for it
    next_entry(opened).click()
    expect(calendar).to_be_visible()
    calendar.get_by_role("button", name="One month back").click()
    calendar.get_by_role("button", name="15", exact=False).first.click()
    chosen = next_entry(opened).input_value()
    assert chosen.startswith("15/")
    expect(next_entry(opened)).to_be_focused()
    expect(calendar).to_have_count(0)

    go_to(opened, "Transactions")
    next_entry(opened).click()
    expect(calendar).to_be_visible()
    type_fields(opened, "7/1/26", "", "", "Kiosk", "Food", "", "3")  # typing still works, with the calendar open
    expect(calendar).to_have_count(0)
    opened.keyboard.press("Enter")
    expect(row(opened, "Kiosk")).to_contain_text("07/01/2026")

    next_entry(opened).click()
    opened.keyboard.press("ControlOrMeta+s")
    dialog = opened.get_by_role("dialog")
    dialog.get_by_label("Date", exact=True).click()
    expect(calendar).to_be_visible()
    opened.keyboard.press("Escape")  # closes only the calendar
    expect(calendar).to_have_count(0)
    expect(dialog).to_be_visible()
    opened.keyboard.press("Escape")
    no_dialog(opened)

    open_register(opened, "Bank A")
    row(opened, "Garage").get_by_text("05/01/2026").dblclick()  # the row becomes fields under the mouse
    expect(calendar.get_by_text("January 2026")).to_be_visible()
    calendar.get_by_role("button", name="Tuesday, 6 January 2026").click()
    opened.keyboard.press("Enter")
    expect(row(opened, "Garage")).to_contain_text("06/01/2026")
    assert household.problems() == []
