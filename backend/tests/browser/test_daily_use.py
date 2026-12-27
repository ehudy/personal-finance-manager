"""Working with the interface every day: the keyboard, several tabs, and trouble while something is being typed."""

import re
import time
from contextlib import closing

import pytest
from playwright.sync_api import Page, expect

from interface import choose, field, fill, go_to, no_dialog, press, row
from pfm.db.connection import connect_file

# Like the real clipboard, but without touching the one of the person who runs the tests.
PASTE = """(input, text) => {
  const clipboardData = new DataTransfer();
  clipboardData.setData("text/plain", text);
  input.dispatchEvent(new ClipboardEvent("paste", { clipboardData, bubbles: true, cancelable: true }));
}"""


def focused(page: Page) -> str:
    """What the keyboard would act on, by its name for a screen reader."""
    return str(page.evaluate("document.activeElement.ariaLabel || document.activeElement.textContent"))


def test_everything_works_without_a_mouse(opened: Page, household) -> None:
    keys = opened.keyboard
    opened.get_by_role("button", name="New account").focus()
    keys.press("Enter")
    expect(field(opened, "Name")).to_be_focused()
    keys.type("Bank A")
    for _ in range(4):  # over the type and the currency to the date
        keys.press("Tab")
        if field(opened, "Opening date").evaluate("(input) => input === document.activeElement"):
            break
    keys.type("5/1/2026")
    keys.press("Tab")
    expect(field(opened, "Opening date")).to_have_value("05/01/2026")
    keys.type("1234.5")
    keys.press("Enter")
    no_dialog(opened)
    expect(opened.get_by_role("button", name="New account")).to_be_focused()
    expect(row(opened, "Bank A")).to_contain_text("₪1,234.50")

    opened.get_by_role("button", name="Actions for Bank A").focus()
    keys.press("Enter")
    expect(opened.get_by_role("menuitem", name="Edit ...")).to_be_focused()
    keys.press("Escape")
    expect(opened.get_by_role("button", name="Actions for Bank A")).to_be_focused()
    keys.press("Enter")
    expect(opened.get_by_role("menuitem", name="Edit ...")).to_be_focused()
    keys.press("End")
    expect(opened.get_by_role("menuitem", name="Delete ...")).to_be_focused()
    keys.press("Enter")
    # Enter alone never deletes anything, because the harmless button comes first.
    expect(opened.get_by_role("button", name="Cancel")).to_be_focused()
    keys.press("Tab")
    assert focused(opened) == "Delete"
    # The keyboard cannot leave the dialog.
    for _ in range(5):
        keys.press("Tab")
        assert opened.evaluate("document.activeElement.closest('[role=dialog]') !== null")
    keys.press("Escape")
    no_dialog(opened)
    expect(opened.get_by_role("button", name="Actions for Bank A")).to_be_focused()


def test_the_keyboard_never_loses_its_place(opened: Page, household) -> None:
    for name in ("Bank A", "Bank B", "Bank C", "Bank D"):
        household.open_account(name)
    opened.reload()
    expect(row(opened, "Bank A")).to_be_visible()
    opened.keyboard.press("Tab")
    skip = opened.get_by_role("button", name="Skip to the content")
    expect(skip).to_be_focused()
    box = skip.bounding_box()
    assert box and box["width"] > 50
    opened.keyboard.press("Enter")
    opened.keyboard.press("Tab")
    assert focused(opened) == "New account"

    # Another page begins with its content, although the sidebar with all accounts comes first.
    opened.get_by_role("navigation", name="Areas").get_by_role("link", name="Payees").focus()
    opened.keyboard.press("Enter")
    expect(opened.get_by_role("heading", name="Payees", exact=True)).to_be_visible()
    opened.keyboard.press("Tab")
    assert focused(opened) == "New payee"

    # When a row disappears, the next one follows, or the one before if it was the last.
    go_to(opened, "Accounts")
    choose(opened, "Bank B", "Archive")
    expect(opened.get_by_role("button", name="Actions for Bank C")).to_be_focused()
    choose(opened, "Bank C", "Delete ...")
    press(opened, "Delete")
    no_dialog(opened)
    expect(opened.get_by_role("button", name="Actions for Bank D")).to_be_focused()
    choose(opened, "Bank D", "Archive")
    expect(opened.get_by_role("button", name="Actions for Bank A")).to_be_focused()


def test_what_is_typed_right_after_choosing_goes_into_the_dialog(opened: Page, household) -> None:
    household.open_account("Bank A")
    opened.reload()
    press(opened, "Actions for Bank A")
    expect(opened.get_by_role("menuitem", name="Edit ...")).to_be_visible()
    opened.keyboard.press("Home")
    opened.keyboard.press("Enter")
    opened.keyboard.type("Bank B")  # without waiting for anything
    expect(field(opened, "Name")).to_have_value("Bank B")
    opened.keyboard.press("Enter")
    no_dialog(opened)
    expect(row(opened, "Bank B")).to_be_visible()


def test_a_form_stays_while_it_is_being_saved(opened: Page, household) -> None:
    go_to(opened, "Payees")
    press(opened, "New payee")
    fill(opened, Name="Corner Shop")
    with closing(connect_file(household.database.path)) as other_program:
        other_program.execute("BEGIN IMMEDIATE")  # so the saving has to wait
        opened.keyboard.press("Enter")
        expect(opened.get_by_role("button", name="Create")).to_have_attribute("aria-disabled", "true")
        opened.keyboard.press("Enter")
        opened.keyboard.press("Escape")
        opened.go_back()
        expect(field(opened, "Name")).to_have_value("Corner Shop")
        expect(opened.get_by_role("dialog")).to_have_count(1)
        other_program.execute("COMMIT")
    expect(opened.get_by_text("The payee was created.")).to_be_visible()
    no_dialog(opened)
    expect(row(opened, "Corner Shop")).to_be_visible()
    assert household.rows("SELECT name FROM payees") == [("Corner Shop",)]


def test_a_refusal_can_be_seen_in_a_small_window(opened: Page, household) -> None:
    """The form is longer than the window, and its end is shown when it is refused."""
    account = household.open_account("Bank A")
    opened.set_viewport_size({"width": 1024, "height": 480})
    opened.reload()
    choose(opened, "Bank A", "Edit ...")
    fill(opened, Comments="A comment")
    household.change_account(account, reference="from the other tab")
    press(opened, "Save")
    expect(opened.get_by_role("alert")).to_be_in_viewport(ratio=1)
    expect(opened.get_by_role("button", name="Save")).to_be_in_viewport(ratio=1)


def test_two_pasted_rows_never_become_one_amount(opened: Page, household) -> None:
    press(opened, "New account")
    fill(opened, Name="Bank A")
    balance = field(opened, "Opening balance")
    balance.focus()
    balance.evaluate(PASTE, "350\n4650.00")
    expect(balance).to_have_value("350 4650.00")
    press(opened, "Create")
    expect(balance).to_have_accessible_description(re.compile("Type one amount"))
    expect(balance).to_be_focused()
    fill(opened, Opening_balance="4,650.00")
    press(opened, "Create")
    expect(row(opened, "Bank A")).to_contain_text("₪4,650.00")


def test_messages_can_be_closed_while_a_dialog_is_open(opened: Page, household) -> None:
    household.open_account("Bank A")
    opened.reload()
    choose(opened, "Bank A", "Archive")
    message = opened.get_by_role("status")
    expect(message).to_contain_text("The account was archived.")
    press(opened, "New account")
    fill(opened, Name="Bank B")
    message.get_by_role("button", name="Close").click()
    expect(message).to_be_empty()
    expect(field(opened, "Name")).to_have_value("Bank B")


def test_half_typed_text_is_never_lost_silently(opened: Page, household) -> None:
    go_to(opened, "Payees")
    press(opened, "New payee")
    fill(opened, Name="Half a na")
    for leave in ("Escape", "back"):
        opened.go_back() if leave == "back" else opened.keyboard.press(leave)
        expect(opened.get_by_role("dialog", name="Discard the changes?")).to_be_visible()
        press(opened, "Keep editing")
        expect(field(opened, "Name")).to_have_value("Half a na")
        expect(field(opened, "Name")).to_be_focused()
    # A click beside the dialog does nothing.
    opened.mouse.click(5, 5)
    expect(field(opened, "Name")).to_have_value("Half a na")
    opened.go_back()
    press(opened, "Discard")
    no_dialog(opened)
    expect(opened.get_by_role("heading", name="Accounts", exact=True)).to_be_visible()


def test_two_tabs_do_not_overwrite_each_other(opened: Page, household) -> None:
    account = household.open_account("Bank A", opening_balance="100.00")
    opened.reload()
    choose(opened, "Bank A", "Edit ...")
    fill(opened, Name="Bank B")
    household.change_account(account, reference="from the other tab")
    for _ in range(2):  # also not when trying again
        press(opened, "Save")
        expect(opened.get_by_role("alert")).to_contain_text("This was changed in the meantime")
    assert household.account(account).name == "Bank A"
    expect(field(opened, "Name")).to_have_value("Bank B")

    household.delete_account(account)
    press(opened, "Save")
    expect(opened.get_by_role("alert")).to_contain_text("This no longer exists.")
    expect(row(opened, "Bank A")).to_have_count(0)
    expect(field(opened, "Name")).to_have_value("Bank B")


def test_a_stopped_application_does_not_cost_what_was_typed(page: Page, launcher) -> None:
    page.goto(launcher.start())
    press(page, "New account")
    fill(page, Name="Bank A", Opening_balance="5000")
    launcher.ok("stop")
    press(page, "Create")
    expect(page.get_by_role("dialog").get_by_role("alert")).to_contain_text("The application is not running.")
    expect(field(page, "Name")).to_have_value("Bank A")
    expect(field(page, "Opening balance")).to_have_value("5,000.00")


def test_the_browser_sends_no_text_to_online_services(opened: Page, household) -> None:
    press(opened, "New account")
    for label in ("Name", "Comments", "Reference"):
        settings = field(opened, label).evaluate("(e) => [e.spellcheck, e.translate, e.writingSuggestions ?? 'false']")
        assert settings == [False, False, "false"]
    # The browser does not remember what was typed either.
    assert opened.locator("input[type=text]:not([autocomplete=off])").count() == 0


def test_a_narrow_window(opened: Page, household) -> None:
    household.open_account("Bank A", opening_balance="100.00")
    opened.set_viewport_size({"width": 768, "height": 1024})
    opened.reload()
    sidebar = opened.get_by_role("navigation", name="Areas")
    expect(row(opened, "Bank A")).to_be_visible()
    expect(sidebar).to_be_hidden()
    press(opened, "Menu")
    sidebar.get_by_role("link", name="Categories").click()
    expect(opened.get_by_role("heading", name="Categories", exact=True)).to_be_visible()
    expect(sidebar).to_be_hidden()
    assert opened.evaluate("document.documentElement.scrollWidth") <= 768


@pytest.mark.parametrize("name", ["W" * 100, "בנק לדוגמה (חשבון 12-345) בע״מ", "<img src=x onerror=alert(1)>"])
def test_every_name_is_shown_as_it_is(opened: Page, household, name: str) -> None:
    household.open_account(name, opening_balance="-420.00", type_name="Credit cards")
    household.add_category(name)
    household.add_payee(name)
    opened.reload()
    for area in ("Accounts", "Categories", "Payees"):
        go_to(opened, area)
        expect(row(opened, name)).to_be_visible()
        assert opened.locator("main").evaluate("(main) => main.scrollWidth <= main.clientWidth")
    go_to(opened, "Accounts")
    row(opened, name).get_by_role("link").click()
    expect(opened.get_by_role("heading", name=name, exact=True)).to_be_visible()
    # Browsers keep addresses and titles in their history, and may copy it to other computers.
    assert name not in opened.title() + opened.url


def test_thousands_of_payees_stay_fast(opened: Page, household) -> None:
    with household.database.write() as session:
        from pfm.payees import PayeeFields, create_payee

        for number in range(3000):
            create_payee(session, PayeeFields(name=f"Fictional shop {number}", is_active=True))
    started = time.monotonic()
    go_to(opened, "Payees")
    expect(opened.get_by_text("The first 200 of 3000 payees.")).to_be_visible()
    opened.get_by_role("searchbox").fill("shop 2999")
    expect(opened.get_by_text("1 payee", exact=True)).to_be_visible()
    assert time.monotonic() - started < 3
