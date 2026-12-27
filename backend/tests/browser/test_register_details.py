"""Working with registers: the mouse, long registers, small windows, two tabs, and trouble while entries are typed."""

import re

import pytest
from playwright.sync_api import Browser, Locator, Page, expect

from household import to_account, to_category
from interface import field, go_to, in_sidebar, next_entry, no_dialog, open_register, press, row, table, type_fields
from pfm.db.connection import connect_file

ACTIVE = "[data-cell]:focus"


@pytest.fixture
def bank(opened: Page, household) -> int:
    """An account with three entries, whose register is open."""
    bank = household.open_account("Bank A", opening_balance="100.00")
    food = household.add_category("Food")
    for number, shop in enumerate(("Bakery", "Corner Shop", "Garage"), 1):
        household.pay(bank, food, f"{number}.00", f"2026-01-0{number + 1}", payee_name=shop)
    opened.reload()
    open_register(opened, "Bank A")
    return bank


def has_columns(page: Page, *names: str) -> None:
    expect(page.get_by_role("columnheader")).to_have_text([*names, ""])  # the last one is the button for the columns


def middle(place: Locator) -> tuple[float, float]:
    box = place.bounding_box()
    assert box
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def drag(page: Page, place: Locator, x: float) -> None:
    left, top = middle(place)
    page.mouse.move(left, top)
    page.mouse.down()
    page.mouse.move((left + x) / 2, top)
    page.mouse.move(x, top)
    page.mouse.up()


def test_columns_are_arranged_with_the_mouse(opened: Page, household, bank: int) -> None:
    household.open_account("Bank B")
    opened.reload()
    usual = ["Date", "Ref", "Payee", "Category", "Comment", "Withdrawal", "Deposit", "Clr", "Balance"]
    has_columns(opened, *usual)
    heading = opened.get_by_role("columnheader", name="Category")
    drag(opened, heading, middle(opened.get_by_role("columnheader", name="Ref"))[0])
    arranged = ["Date", "Category", "Ref", "Payee", "Comment", "Withdrawal", "Deposit", "Clr", "Balance"]
    has_columns(opened, *arranged)
    assert heading.get_attribute("aria-sort") is None  # dragging is not a click
    expect(next_entry(opened)).to_be_focused()

    box = heading.bounding_box()
    assert box
    edge, wider = opened.locator("[data-resize=category]"), f"{round(box['width']) + 70}px"
    drag(opened, edge, middle(edge)[0] + 70)
    expect(heading).to_have_css("width", wider)
    has_columns(opened, *arranged)
    press(opened, "Columns")
    opened.get_by_role("menuitemcheckbox", name="Ref").click()
    opened.get_by_role("menuitemcheckbox", name="Currency").click()
    opened.keyboard.press("Escape")
    shown = ["Date", "Category", "Payee", "Comment", "Withdrawal", "Deposit", "Currency", "Clr", "Balance"]
    has_columns(opened, *shown)

    open_register(opened, "Bank B")  # which has columns of its own
    has_columns(opened, *usual)
    opened.reload()
    open_register(opened, "Bank A")
    has_columns(opened, *shown)
    expect(heading).to_have_css("width", wider)
    # Entries are typed in the order of the columns.
    type_fields(opened, "5/1/26", "foo", "Kiosk", "", "5")
    opened.keyboard.press("Enter")
    expect(row(opened, "Kiosk")).to_contain_text("ILS")

    press(opened, "Columns")
    opened.get_by_role("menuitem", name="Usual columns and widths").click()
    has_columns(opened, *usual)


def test_working_with_the_mouse(opened: Page, household, bank: int) -> None:
    def cell(name: str, column: str) -> Locator:
        return row(opened, name).locator(f"[data-cell$=':{column}']")

    cell("Bakery", "comment").click()
    expect(cell("Bakery", "comment")).to_be_focused()
    expect(row(opened, "Bakery")).to_have_attribute("aria-selected", "true")
    cell("Bakery", "comment").click()  # the second click changes the cell
    opened.keyboard.type("Bread")
    cell("Garage", "payee").click()  # the changed row must not be lost
    dialog = opened.get_by_role("dialog", name="Save this entry?")
    expect(dialog).to_contain_text("02/01/2026, Bakery")
    dialog.get_by_role("button", name="Save").click()
    no_dialog(opened)
    expect(cell("Garage", "payee")).to_be_focused()
    expect(row(opened, "Bakery")).to_contain_text("Bread")

    # The menu opens where the row was clicked, and is about this row.
    cell("Corner Shop", "payee").click(button="right")
    menu = opened.get_by_role("menu")
    expect(menu).to_be_visible()
    x, y = middle(cell("Corner Shop", "payee"))
    box = menu.bounding_box()
    assert box
    assert abs(box["x"] - x) < 5
    assert abs(box["y"] - y) < 5
    opened.get_by_role("menuitem", name="Duplicate").click()
    expect(next_entry(opened, "Payee")).to_have_value("Corner Shop")
    press(opened, "Save")
    expect(row(opened, "Corner Shop")).to_have_count(2)

    row(opened, "Garage").hover()
    row(opened, "Garage").get_by_role("button", name="Actions").click()
    opened.get_by_role("menuitem", name="Delete ...").click()
    expect(opened.get_by_role("dialog")).to_contain_text("Garage")
    press(opened, "Delete")
    no_dialog(opened)
    expect(row(opened, "Garage")).to_have_count(0)
    assert [entry.payee for entry in household.recycle_bin().rows] == ["Garage"]


def test_a_long_register(opened: Page, household) -> None:
    """Only a part of it is loaded, but the user never notices."""
    bank, food = household.open_account("Bank A", opening_date="1996-01-01"), household.add_category("Food")
    household.pay_many(bank, food, 5000)
    complete = [entry.balance for page in range(3) for entry in household.register(bank, offset=page * 500).rows]
    last = [entry.balance for entry in household.register(bank).rows]
    opened.reload()
    open_register(opened, "Bank A")
    grid, keys = opened.get_by_role("grid"), opened.keyboard

    def in_sight() -> list[str]:
        """The balances that the user really sees. A moment later, no row is empty any more."""
        return opened.evaluate("""() => new Promise((done) => {
            const look = () => {
              const grid = document.querySelector("[role=grid]").getBoundingClientRect();
              const texts = [...document.querySelectorAll("[role=row][aria-selected] [data-cell$=':balance']")]
                .map((cell) => [cell.getBoundingClientRect(), cell.textContent.replaceAll(",", "")])
                .filter(([box]) => box.top > grid.top && box.bottom < grid.bottom)
                .sort(([one], [other]) => one.top - other.top).map(([, text]) => text);
              if (texts.length > 0 && texts.every(Boolean)) done(texts); else setTimeout(look, 20);
            };
            setTimeout(look, 50);
        })""")

    shown = in_sight()
    assert len(shown) > 15
    assert last[-len(shown):] == shown  # fmt: skip
    keys.press("ControlOrMeta+Home")
    expect(opened.locator(ACTIVE)).to_have_text("01/01/1996")
    assert in_sight()[:15] == complete[:15]
    for _ in range(30):  # faster than anything can be loaded
        keys.press("PageDown")
    expect(opened.locator(ACTIVE)).to_be_in_viewport(ratio=1)
    place = int(str(opened.locator(ACTIVE).get_attribute("data-cell")).split(":")[0])
    shown = in_sight()
    assert complete[place] in shown
    begin = complete.index(shown[0])
    assert shown == complete[begin : begin + len(shown)]

    def turn_wheel(distance: int) -> None:
        """Until the table stands still again."""
        grid.hover()
        opened.mouse.wheel(0, distance)
        opened.evaluate("""() => new Promise((done) => {
            const grid = document.querySelector("[role=grid]");
            const look = (last) => (grid.scrollTop === last ? done() : setTimeout(look, 150, grid.scrollTop));
            setTimeout(look, 150, null);
        })""")

    # The wheel moves only the view. The next key continues where the user was.
    turn_wheel(14_000)
    expect(opened.locator(ACTIVE)).not_to_be_in_viewport()
    assert len(in_sight()) > 15
    keys.press("ArrowDown")
    expect(opened.locator(ACTIVE)).to_be_in_viewport(ratio=1)
    assert opened.locator(ACTIVE).get_attribute("data-cell") == f"{place + 1}:date"

    # So does a key that stays in the row.
    turn_wheel(14_000)
    expect(opened.locator(ACTIVE)).not_to_be_in_viewport()
    keys.press("ArrowRight")
    expect(opened.locator(ACTIVE)).to_be_in_viewport(ratio=1)

    # Typing also brings the row back, and changes it. It stays when it is out of sight again.
    for _ in range(3):
        keys.press("ArrowRight")
    turn_wheel(-2000)
    expect(opened.locator(ACTIVE)).not_to_be_in_viewport()
    keys.type("Half")
    expect(opened.locator("input:focus")).to_be_in_viewport(ratio=1)
    turn_wheel(50_000)
    expect(opened.locator("input:focus")).not_to_be_in_viewport()
    keys.type(" typed")
    expect(opened.locator("input:focus")).to_have_value("Half typed")
    keys.press("Enter")
    expect(opened.locator(ACTIVE)).to_have_text("Half typed")
    expect(opened.locator(ACTIVE)).to_be_in_viewport(ratio=1)
    keys.press("Alt+n")
    expect(next_entry(opened)).to_be_focused()


@pytest.mark.parametrize("size", [(1280, 800), (1024, 600), (768, 1024)])
def test_scroll_bars_that_are_always_visible(browser: Browser, running_household, household, size) -> None:
    """Windows shows them, and so does a Mac with a mouse. They need space of their own."""
    bank, food = household.open_account("Bank A", opening_date="1996-01-01"), household.add_category("Food")
    household.pay_many(bank, food, 400)
    if browser.browser_type.name != "chromium":
        pytest.skip("only Chrome hides them in tests, and can be asked not to")
    with browser.browser_type.launch(channel="chrome", ignore_default_args=["--hide-scrollbars"]) as other:
        page = other.new_page(viewport={"width": size[0], "height": size[1]}, locale="en-GB")
        page.goto(f"{running_household.origin}/#key={running_household.keys.new_one_time_key()}")
        expect(page.get_by_role("heading", name="Dashboard")).to_be_visible()
        page.goto(f"{running_household.origin}/accounts")  # a small window has no sidebar
        page.get_by_role("main").get_by_role("link", name="Bank A").click()
        expect(next_entry(page)).to_be_focused()
        expect(
            page.get_by_role("grid").get_by_role("row").nth(10)
        ).to_be_attached()  # the entries arrive a little later
        inner, outer, content, height = page.get_by_role("grid").evaluate(
            "(grid) => [grid.clientWidth, grid.offsetWidth, grid.scrollWidth, grid.clientHeight]"
        )
        assert outer - inner > 8, "the scroll bar should be visible in this test"
        assert content == inner or size[0] == 768  # the narrowest window scrolls sideways
        assert height > 250
        assert page.evaluate("document.documentElement.scrollHeight <= innerHeight")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(next_entry(page)).to_be_in_viewport(ratio=1)


def test_two_tabs_do_not_overwrite_each_other(opened: Page, household, bank: int) -> None:
    entry = household.register(bank).rows[1].transaction_id
    food = 1
    opened.keyboard.press("ControlOrMeta+Home")
    opened.keyboard.press("ArrowDown")
    for _ in range(4):
        opened.keyboard.press("ArrowRight")
    opened.keyboard.type("mine")
    household.change_entry(entry, bank, "-7.00", [to_category(food, "-7.00")], "2026-01-02", comment="theirs")
    opened.keyboard.press("Enter")
    message = opened.get_by_role("alert").filter(has_text="This was changed in the meantime")
    expect(message).to_be_visible()
    expect(opened.locator("input:focus")).to_have_value("mine")
    assert household.register(bank).rows[1].comment == "theirs"
    opened.keyboard.press("Escape")
    press(opened, "Discard")
    expect(row(opened, "theirs")).to_contain_text("7.00")


def test_a_stopped_application_does_not_cost_the_typed_entry(page: Page, launcher) -> None:
    """It is still on the screen, and also kept in the database if the application was running while it was typed."""
    page.goto(launcher.start())
    go_to(page, "Accounts")
    press(page, "New account")
    field(page, "Name").fill("Bank A")
    page.keyboard.press("Enter")
    no_dialog(page)
    page.get_by_role("main").get_by_role("link", name="Bank A").click()
    expect(next_entry(page)).to_be_focused()
    type_fields(page, "", "", "Corner Shop", "Food")
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    no_dialog(page)
    type_fields(page, "", "", "5")
    page.wait_for_timeout(1000)
    launcher.ok("stop")
    page.keyboard.press("Enter")
    failed = page.get_by_role("listitem").filter(has_text="Not saved:")
    expect(failed).to_contain_text("Corner Shop")
    expect(failed).to_contain_text("The application is not running.")
    expect(next_entry(page)).to_be_focused()  # the next entry could already be typed
    press(page, "Continue")
    expect(next_entry(page, "Payee")).to_have_value("Corner Shop")

    page.goto(launcher.start())
    page.get_by_role("main").get_by_role("link", name="Bank A").click()
    expect(page.get_by_text(re.compile("An entry that was not saved: .*Corner Shop, 5"))).to_be_visible()
    press(page, "Continue")
    page.keyboard.press("Enter")
    expect(row(page, "Corner Shop")).to_contain_text("5.00")


def test_going_back_with_a_half_typed_entry(opened: Page, household, bank: int) -> None:
    go_to(opened, "Payees")
    open_register(opened, "Bank A")
    type_fields(opened, "5/1/26", "", "Kiosk", "foo", "", "5")
    question = opened.get_by_role("dialog", name="Save this entry?")
    opened.go_back()
    expect(question).to_contain_text("Kiosk")
    press(opened, "Keep editing")
    expect(next_entry(opened, "Withdrawal")).to_be_focused()
    opened.go_back()
    question.get_by_role("button", name="Save").click()
    expect(opened.get_by_role("heading", name="Payees", exact=True)).to_be_visible()
    expect(in_sidebar(opened, "Bank A")).to_contain_text("₪89.00")


@pytest.mark.parametrize("name", ["W" * 100, "בנק לדוגמה (חשבון 12-345) בע״מ", "<img src=x onerror=alert(1)>"])
def test_every_text_is_shown_as_it_is(opened: Page, household, name: str) -> None:
    bank, other = household.open_account(name, opening_balance="100.00"), household.open_account("Bank B")
    lines = [to_category(household.add_category(name), "-420.00", name)]
    household.enter(bank, "-420.00", lines, payee_name=name, comment=name, reference=name[:50])
    household.enter(bank, "-1.00", [to_account(other, "-1.00")], comment="A transfer")
    household.enter(bank, "-420.00", lines, "2026-02-02", payee_name=name, comment="deleted")
    household.delete_entry(household.register(bank).rows[-1].transaction_id)
    opened.reload()
    expect(in_sidebar(opened, "Bank B")).to_be_visible()

    def shows(expected: dict[str, str]) -> None:
        expect(row(opened, expected["Category"])).to_be_visible()
        assert expected.items() <= table(opened)[-1 if expected.get("Balance") else 0].items()
        assert opened.locator("main").evaluate("(main) => main.scrollWidth <= main.clientWidth")
        grid = opened.get_by_role("grid")
        assert grid.evaluate("(grid) => grid.scrollWidth <= grid.clientWidth")

    in_sidebar(opened, name).click()
    expect(opened.get_by_text("3 entries")).to_be_visible()
    first = table(opened)[1]
    assert (first["Payee"], first["Category"], first["Comment"]) == (name, name, name)
    assert first["Balance"] == "-320.00"
    open_register(opened, "Bank B")
    shows({"Category": f"[{name}]", "Balance": "1.00"})
    opened.keyboard.press("ArrowUp")
    opened.keyboard.press("Shift+F10")
    opened.get_by_role("menuitem", name="Show in").click()
    expect(opened.get_by_role("heading", name=name, exact=True)).to_be_visible()
    go_to(opened, "Recycle Bin")
    shows({"Account": name, "Payee": name, "Category": name, "Comment": "deleted"})
    go_to(opened, "Transactions")
    expect(row(opened, "A transfer")).to_be_visible()
    assert name not in opened.title() + opened.url


def test_a_full_disk_does_not_cost_the_typed_entry(
    opened: Page, household, bank: int, running_household, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The next one was already being typed when the answer came."""
    pages = household.rows("PRAGMA page_count")[0][0]

    def with_limit(*arguments, **options):
        connection = connect_file(*arguments, **options)
        connection.execute(f"PRAGMA max_page_count = {pages}")
        return connection

    monkeypatch.setattr("pfm.db.connection.connect_file", with_limit)
    running_household.database.close()  # the next connections have the limit
    failed = opened.get_by_role("listitem").filter(has_text="Not saved:")
    saved = 0
    while failed.count() == 0:
        type_fields(opened, "5/1/26", "", f"Shop {saved}", "foo", "x" * 1000, "1")
        opened.keyboard.press("Enter")
        expect(opened.get_by_text(f"{saved + 5} entries").or_(failed)).to_be_visible()
        saved += 1 - failed.count()
        assert saved < 30
    expect(failed).to_contain_text(f"Shop {saved}, 1. The disk is full. Nothing was saved.")
    assert household.register(bank).count == 4 + saved
    assert household.problems() == []

    type_fields(opened, "", "", "The next one")
    monkeypatch.undo()  # there is space again
    running_household.database.close()
    press(opened, "Continue")
    expect(opened.get_by_role("dialog", name="Save this entry?")).to_contain_text("The next one")
    press(opened, "Discard")
    expect(next_entry(opened, "Payee")).to_have_value(f"Shop {saved}")
    opened.keyboard.press("Enter")
    expect(opened.get_by_text(f"{saved + 5} entries")).to_be_visible()
    expect(failed).to_have_count(0)
    assert household.register(bank).rows[-1].payee == f"Shop {saved}"
    assert household.problems() == []
