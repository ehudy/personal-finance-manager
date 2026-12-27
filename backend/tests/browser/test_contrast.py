"""Everything can be read: the contrast of all texts, inputs and icons that are visible (WCAG 2.2, level AA)."""

from datetime import date, timedelta

import pytest
from playwright.sync_api import Page, expect

from household import to_account, to_category
from interface import choose, field, fill, go_to, next_entry, no_dialog, open_register, press, row, type_fields
from pfm.errors import Problem

# Compares each color with everything that is painted below it at the same place. What a dialog covers is left out.
MEASURE = """
() => {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const paint = canvas.getContext("2d", { willReadFrequently: true });
  const brightness = (colors, front, opacity) => {
    for (const color of ["white", ...colors]) {
      paint.fillStyle = color;
      paint.fillRect(0, 0, 1, 1);
    }
    if (front) {
      paint.globalAlpha = opacity;
      paint.fillStyle = front;
      paint.fillRect(0, 0, 1, 1);
      paint.globalAlpha = 1;
    }
    const [red, green, blue] = [...paint.getImageData(0, 0, 1, 1).data].map((value) =>
      value <= 10 ? value / 3294.6 : ((value / 255 + 0.055) / 1.055) ** 2.4);
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
  };
  const weak = [];
  let checked = 0;
  const check = (element, box, color, least, name, isOutside = false) => {
    const painted = box ? document.elementsFromPoint(box.x + box.width / 2, box.y + box.height / 2) : [];
    const place = painted.indexOf(element);
    if (place < 0 || painted.slice(0, place).some((other) => !element.contains(other))) return;
    if (element.closest(":disabled, [aria-disabled=true]")) return;
    let opacity = 1;
    for (let other = element; other; other = other.parentElement) opacity *= getComputedStyle(other).opacity;
    if (opacity === 0) return;
    const below = painted.slice(isOutside ? place + 1 : place).reverse();
    const behind = below.map((other) => getComputedStyle(other).backgroundColor);
    const [dark, light] = [brightness(behind), brightness(behind, color, opacity)].sort((a, b) => a - b);
    const contrast = (light + 0.05) / (dark + 0.05);
    checked += 1;
    if (contrast < least) weak.push(`${name}: ${contrast.toFixed(2)} instead of ${least}`);
  };
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const text = document.createRange();
    text.selectNode(texts.currentNode);
    const element = texts.currentNode.parentElement;
    if (texts.currentNode.data.trim() !== "")
      check(element, text.getClientRects()[0], getComputedStyle(element).color, 4.5, texts.currentNode.data);
  }
  for (const input of document.querySelectorAll("input[type=text], input[type=search], select, textarea")) {
    const style = getComputedStyle(input);
    const box = input.getBoundingClientRect();
    const name = input.labels?.[0]?.textContent ?? input.ariaLabel;
    check(input, box, style.color, 4.5, `text in ${name}`);
    // The fields of a register have no border of their own, but lie between the lines of the table.
    if (style.borderTopWidth !== "0px") check(input, box, style.borderTopColor, 3, `border of ${name}`, true);
    if (input.placeholder) check(input, box, getComputedStyle(input, "::placeholder").color, 4.5, input.placeholder);
  }
  for (const icon of document.querySelectorAll("svg"))
    check(icon, icon.getBoundingClientRect(), getComputedStyle(icon).color, 3, `icon ${icon.getAttribute("class")}`);
  return { checked, weak };
}
"""


def can_be_read(page: Page, at_least: int = 20) -> None:
    result = page.evaluate(MEASURE)
    assert result["weak"] == []
    assert result["checked"] >= at_least


@pytest.fixture
def filled(opened: Page, household) -> Page:
    household.open_account("Bank A", opening_balance="100.00", institution="Example Bank", is_favorite=True)
    household.open_account("Card 1234", "Credit cards", opening_balance="-20.00", comments="A comment")
    household.open_account("Old account", opening_balance="5.00", is_archived=True)
    food = household.add_category("Food")
    household.pay(household.open_account("Cash", "Cash"), household.add_category("Groceries", parent_id=food), "20.00")
    household.change_category(household.add_category("Unused"), is_active=False)
    household.merge_payees(household.add_payee("The Corner Shop"), household.add_payee("Corner Shop"))
    opened.reload()
    expect(opened.get_by_role("heading", name="Accounts", exact=True)).to_be_visible()
    return opened


def test_the_pages_can_be_read(filled: Page, household) -> None:
    household.pay(2, 1, "1.00", "2199-12-31")  # so the card also has a projected balance
    filled.reload()
    expect(filled.get_by_role("columnheader", name="Balance today")).to_be_visible()
    can_be_read(filled, at_least=50)
    for area in ("Categories", "Payees", "Settings", "Accounts"):
        go_to(filled, area)
        for choice in filled.get_by_role("main").get_by_role("checkbox").all():
            choice.click()
        can_be_read(filled)
    filled.get_by_role("main").get_by_role("link", name="Card 1234").click()
    expect(filled.get_by_role("heading", name="Card 1234")).to_be_visible()
    can_be_read(filled)


def test_dashboard_and_reports_can_be_read(filled: Page, household) -> None:
    today = date.today()  # noqa: DTZ011
    household.pay(1, household.add_category("Repairs"), "80.00", str(today), payee_name="Garage")
    abroad = household.open_account("Abroad", opening_balance="10.00", currency_code="USD")  # and there is no rate
    household.repeat(1, "-9.00", [to_account(abroad, "-9.00", other_amount="-2.50")], today + timedelta(days=3), today)
    filled.reload()
    go_to(filled, "Dashboard")
    expect(filled.get_by_text("These numbers are not complete")).to_be_visible()
    expect(filled.get_by_role("table", name="Expenses this month")).to_be_visible()
    can_be_read(filled, at_least=60)
    go_to(filled, "Reports")
    expect(filled.get_by_text("This report is not complete")).to_be_visible()
    can_be_read(filled, at_least=60)
    filled.get_by_role("link", name="Expenses by category").click()
    filled.get_by_label("Compare with").select_option("With the same period last year")
    expect(filled.get_by_role("columnheader", name="Change")).to_be_visible()
    press(filled, "Accounts: All accounts")
    can_be_read(filled, at_least=60)
    filled.keyboard.press("Escape")
    press(filled, "Repairs, Amount: show the entries")
    expect(filled.get_by_role("dialog").get_by_text("Garage")).to_be_visible()
    can_be_read(filled, at_least=8)


def test_backups_can_be_read(filled: Page, household) -> None:
    for _ in range(10):
        household.pay(2, 1, "1.00")
    filled.reload()
    expect(filled.get_by_role("button", name="Remind me later")).to_be_visible()
    can_be_read(filled, at_least=50)
    go_to(filled, "Backup / Restore")
    can_be_read(filled)
    press(filled, "Back up now")
    expect(filled.get_by_text("Nothing new since then.")).to_be_visible()
    can_be_read(filled)
    press(filled, "Choose another file ...")
    expect(filled.get_by_role("list", name="Contents").get_by_role("button").nth(1)).to_be_visible()
    can_be_read(filled, at_least=8)
    filled.get_by_role("list", name="Contents").get_by_role("button", name="PFM-").click()
    expect(filled.get_by_role("dialog", name="Replace your data by this backup?")).to_be_visible()
    can_be_read(filled)


def test_dialogs_menus_and_messages_can_be_read(filled: Page) -> None:
    press(filled, "New account")
    can_be_read(filled)
    fill(filled, Opening_balance="1,23")
    press(filled, "Create")
    expect(filled.get_by_text("Enter a name.")).to_be_visible()
    can_be_read(filled)
    filled.keyboard.press("Escape")
    expect(filled.get_by_role("heading", name="Discard the changes?")).to_be_visible()
    can_be_read(filled, at_least=4)
    press(filled, "Discard")

    press(filled, "Actions for Cash")
    can_be_read(filled)
    filled.get_by_role("menuitem", name="Delete ...").click()
    press(filled, "Delete")
    expect(filled.get_by_role("alert")).to_be_visible()
    can_be_read(filled, at_least=4)
    filled.keyboard.press("Escape")

    choose(filled, "Card 1234", "Delete ...")
    press(filled, "Delete")
    expect(filled.get_by_role("status")).to_contain_text("deleted")
    can_be_read(filled)


@pytest.fixture
def register(opened: Page, household) -> Page:
    """A register with everything that a row can show."""
    bank, savings = household.open_account("Bank A", opening_balance="100.00"), household.open_account("Savings")
    food, salary = household.add_category("Food"), household.add_category("Salary", kind="income")
    household.merge_payees(household.add_payee("The Corner Shop"), household.add_payee("Corner Shop"))
    household.pay(bank, food, "500.00", "2026-01-02", payee_name="Corner Shop", comment="A comment", reference="12")
    household.enter(bank, "900.00", [to_category(salary, "1000.00"), to_category(food, "-100.00")], "2026-01-03")
    household.enter(bank, "-50.00", [to_account(savings, "-50.00")], "2026-01-04", comment="For later")
    household.pay(bank, food, "3.00", "2026-01-05", payee_name="Garage", in_recycle_bin=True)
    opened.reload()
    open_register(opened, "Bank A")
    return opened


def test_the_help_and_the_calculator_can_be_read(register: Page) -> None:
    next_entry(register, "Withdrawal").click()
    register.keyboard.type("10/3")
    can_be_read(register.get_by_role("dialog", name="Calculator").page)
    register.keyboard.press("Enter")
    expect(next_entry(register, "Withdrawal")).to_have_value("3.33")
    next_entry(register, "Withdrawal").fill("")
    go_to(register, "Help")
    can_be_read(register)
    register.get_by_label("Search the guide").fill("previous day")
    register.get_by_role("list", name="Results").get_by_role("link").first.click()
    expect(register.locator("mark").first).to_be_visible()
    can_be_read(register)


def test_a_register_can_be_read(register: Page) -> None:
    keys = register.keyboard
    can_be_read(register, at_least=50)
    row(register, "Corner Shop").hover()
    can_be_read(register, at_least=50)
    next_entry(register).click()
    expect(register.get_by_role("group", name="Calendar")).to_be_visible()
    can_be_read(register, at_least=50)
    press(register, "Columns")
    can_be_read(register, at_least=50)
    for name in ("Transfer account", "Currency", "Exchange rate"):
        register.get_by_role("menuitemcheckbox", name=name).click()
    keys.press("Escape")
    expect(next_entry(register)).to_be_focused()  # the keyboard returns from the menu
    keys.press("ArrowUp")
    can_be_read(register, at_least=50)
    keys.press("ContextMenu")
    keys.press("ArrowDown")
    expect(register.get_by_role("menuitem", name="Delete ...")).to_be_visible()
    can_be_read(register, at_least=50)
    keys.press("Escape")
    expect(register.locator("[data-cell]:focus")).to_be_visible()

    keys.press("Alt+n")
    type_fields(register, "+", "", "cor")
    expect(register.get_by_role("option", name="Corner Shop")).to_be_visible()
    can_be_read(register, at_least=50)
    keys.press("Tab")
    keys.type("Zoo")
    expect(register.get_by_role("option", name="New category")).to_be_visible()
    can_be_read(register, at_least=50)
    keys.press("Tab")
    keys.press("Enter")
    expect(register.get_by_role("alert").filter(has_text="category")).to_be_visible()
    can_be_read(register, at_least=50)
    keys.press("Escape")
    expect(register.get_by_role("dialog", name="Save this entry?")).to_be_visible()
    can_be_read(register, at_least=4)
    press(register, "Discard")

    row(register, "For later").get_by_text("50.00", exact=True).click()
    keys.press("F2")
    can_be_read(register, at_least=50)


def test_searching_and_filtering_can_be_read(register: Page) -> None:
    keys = register.keyboard
    press(register, "Filter")
    can_be_read(register, at_least=60)
    type_fields(register, "x", "", "cor")
    can_be_read(register, at_least=60)
    register.get_by_label("Smallest amount").fill("5000")
    keys.press("Tab")
    expect(register.get_by_role("group", name="Filter").get_by_role("alert")).to_be_visible()
    can_be_read(register, at_least=60)
    register.get_by_label("From date").fill("")
    expect(register.get_by_text("Nothing was found.")).to_be_visible()
    can_be_read(register, at_least=30)
    keys.press("Alt+n")
    type_fields(register, "+", "", "", "foo", "", "1")
    keys.press("Enter")
    expect(register.get_by_text("The saved entry does not fit the search or the filter.")).to_be_visible()
    can_be_read(register, at_least=30)
    press(register, "Show everything")
    expect(register.locator("[aria-selected].bg-emerald-50")).to_have_count(1)
    can_be_read(register, at_least=50)


def test_splits_and_unsaved_entries_can_be_read(register: Page) -> None:
    keys = register.keyboard
    type_fields(register, "", "", "Supermarket", "", "", "350")
    keys.press("ControlOrMeta+s")
    expect(field(register, "Category or account, line 1")).to_be_focused()
    type_fields(register, "foo", "", "300")
    keys.press("Enter")
    expect(register.get_by_role("dialog").get_by_role("alert")).to_contain_text("do not add up")
    can_be_read(register, at_least=30)
    keys.press("Tab")
    keys.type("Zoo")
    keys.press("ArrowUp")
    can_be_read(register, at_least=30)
    keys.press("Enter")
    expect(register.get_by_role("heading", name="New category")).to_be_visible()
    can_be_read(register, at_least=6)
    keys.press("Escape")
    keys.press("Escape")
    press(register, "Discard")
    no_dialog(register)
    can_be_read(register, at_least=50)

    register.reload()
    expect(register.get_by_text("An entry that was not saved:")).to_be_visible()
    expect(row(register, "For later")).to_be_visible()
    can_be_read(register, at_least=50)
    keys.press("ArrowUp")
    keys.press("ControlOrMeta+d")
    can_be_read(register, at_least=4)


def test_all_entries_and_the_recycle_bin_can_be_read(register: Page) -> None:
    for area, name in (("Transactions", "For later"), ("Recycle Bin", "Garage")):
        go_to(register, area)
        expect(row(register, name)).to_be_visible()
        can_be_read(register, at_least=30)
        register.keyboard.press("ContextMenu")
        register.keyboard.press("ArrowDown")
        expect(register.get_by_role("menu")).to_be_visible()
        can_be_read(register, at_least=30)
        register.keyboard.press("Escape")
    press(register, "Empty the recycle bin ...")
    can_be_read(register, at_least=4)
    press(register, "Delete")
    expect(register.get_by_role("status")).to_contain_text("is empty")
    can_be_read(register, at_least=20)


def test_stated_values_can_be_read(opened: Page, household) -> None:
    fund = household.open_account("Fund", "Pension funds", opening_date="2024-01-01", opening_balance="100.00")
    household.state_value(fund, "105.00", "2025-01-31", "Statement")
    household.open_account("Flat", "Other assets", opening_date="2024-01-01")
    opened.reload()
    go_to(opened, "Accounts")
    expect(opened.get_by_role("main").get_by_text("est.", exact=True).first).to_be_visible()
    can_be_read(opened, at_least=20)
    open_register(opened, "Fund")
    press(opened, "Values")
    expect(opened.get_by_text("Without a reliable value")).to_be_visible()
    can_be_read(opened, at_least=20)
    press(opened, "State the value ...")
    field(opened, "Value").fill("1")
    expect(opened.get_by_text("The rest is a loss")).to_be_visible()
    can_be_read(opened, at_least=20)


def test_investments_can_be_read(opened: Page, household) -> None:
    broker = household.open_account("Broker", "Investment accounts", currency_code="USD", opening_date="2026-01-01")
    alpha = household.add_security("Alpha", "USD", symbol="ALP")
    household.trade("buy", broker, alpha, "2026-01-05", quantity="100", price="10", commission="5.00")
    opened.reload()
    go_to(opened, "Investments")
    expect(opened.get_by_text("Some prices are old")).to_be_visible()
    opened.get_by_role("button", name="Alpha").click()
    can_be_read(opened, at_least=40)
    press(opened, "New transaction")
    field(opened, "Action").select_option("Sell")
    press(opened, "Save")
    expect(field(opened, "Security")).to_be_focused()
    can_be_read(opened, at_least=20)
    press(opened, "Cancel")
    press(opened, "Discard")
    for name in ("Performance", "Securities"):
        opened.get_by_role("link", name=name, exact=True).click()
        expect(row(opened, "Alpha")).to_be_visible()
        can_be_read(opened, at_least=30)


def test_statements_can_be_read(opened: Page, household) -> None:
    bank = household.open_account("Bank A", opening_balance="500.00", opening_date="2026-01-01")
    food = household.add_category("Food")
    one = household.enter(bank, "-50.00", [to_category(food, "-50.00")], "2026-01-05", payee_name="Corner Shop")
    two = household.enter(bank, "-20.00", [to_category(food, "-20.00")], "2026-02-05", payee_name="Kiosk")
    household.enter(bank, "-30.00", [to_category(food, "-30.00")], "2026-02-06", payee_name="Bakery")
    household.reconcile(bank, "500.00", "450.00", "2026-01-31", one)
    household.tick(household.begin_statement(bank, "450.00", "430.00", "2026-02-28", "2026-02-01"), two)
    opened.reload()
    go_to(opened, "Reconciliation")
    can_be_read(opened)
    press(opened, "Continue with Bank A")
    expect(opened.get_by_role("checkbox", name="On the statement").first).to_be_visible()
    can_be_read(opened)
    opened.get_by_role("checkbox", name="On the statement").nth(1).click()
    expect(opened.get_by_text("-₪30.00").or_(opened.get_by_text("₪30.00")).first).to_be_visible()
    can_be_read(opened)
    press(opened, "Complete")
    can_be_read(opened, at_least=5)
    opened.keyboard.press("Escape")
    with pytest.raises(Problem) as asked:
        household.delete_entry(one)
    household.delete_entry(one, asked.value.confirmation)
    opened.reload()
    opened.get_by_role("link", name="All statements").click()
    expect(opened.get_by_text("Reconciled entries were changed afterwards")).to_be_visible()
    can_be_read(opened)


def test_recurring_transactions_can_be_read(opened: Page, household) -> None:
    bank, home = household.open_account("Bank A", opening_date="2020-01-01"), household.add_category("Housing")
    today = date.today()  # noqa: DTZ011
    for payee, first, is_automatic in (("Landlord", -9, True), ("Electric company", -3, False), ("Gym", 2, True)):
        household.repeat(
            bank, "-5.00", [to_category(home, "-5.00")], today + timedelta(days=first), today, payee_name=payee,
            comment="Monthly", is_variable=not is_automatic, is_automatic=is_automatic,
        )  # fmt: skip
    opened.reload()
    expect(opened.get_by_text("One recurring transaction was entered automatically.")).to_be_visible()
    can_be_read(opened)
    go_to(opened, "Recurring transactions")
    choose(opened, f"Gym, {today + timedelta(days=2):%d/%m/%Y}", "Skip")
    expect(opened.get_by_text("Skipped", exact=True)).to_be_visible()
    choose(opened, "Gym", "Pause")
    expect(opened.get_by_text("Paused", exact=True)).to_be_visible()
    can_be_read(opened)
    choose(opened, "Electric company", "Change ...")
    opened.get_by_label("On its date").select_option("Enter it automatically")
    expect(opened.get_by_text("The estimate will be entered.")).to_be_visible()
    can_be_read(opened)
    opened.keyboard.press("Escape")
    press(opened, "Discard")
    choose(opened, "Landlord", "History ...")
    expect(opened.get_by_role("dialog").get_by_text("Entered", exact=True)).to_be_visible()
    can_be_read(opened, at_least=5)


def test_budgets_can_be_read(opened: Page, household) -> None:
    bank = household.open_account("Bank A", opening_date="2020-01-01")
    food, car, home = (household.add_category(name) for name in ("Food", "Car", "Housing"))
    today = date.today()  # noqa: DTZ011
    for category, amount in ((food, "95.00"), (car, "120.00"), (home, "10.00")):
        household.pay(bank, category, amount, str(today.replace(day=1)))
        if category != home:
            household.plan(category, "100.00", today.year, carry_forward=category == car)
    opened.reload()
    go_to(opened, "Budgets")
    can_be_read(opened)
    choose(opened, "Car", "All periods")
    can_be_read(opened)
    opened.keyboard.press("Escape")
    choose(opened, "Food", "Change ...")
    can_be_read(opened, at_least=10)
    opened.keyboard.press("Escape")
    opened.get_by_role("link", name="Compare years").click()
    expect(opened.get_by_role("columnheader", name=f"Planned {today.year}")).to_be_visible()
    can_be_read(opened)


def test_imports_can_be_read(opened: Page, household) -> None:
    bank = household.open_account("Bank A", opening_balance="500.00", opening_date="2026-01-01")
    food = household.add_category("Food")
    for day, amount in ((5, "-50.00"), (6, "-20.00"), (6, "-20.00"), (9, "-7.00")):
        household.enter(bank, amount, [to_category(food, amount)], f"2026-01-0{day}", payee_name="Corner Shop")
    rows = (
        "Date,Description,Amount",
        "05/01/2026,A SHOP,-50",
        "06/01/2026,B SHOP,-20",
        "08/01/2026,C,-1",
        "09/01/2026,D,x",
    )
    text = "\n".join([*rows, "Total,,-71"])
    opened.reload()
    go_to(opened, "Import / Export")
    can_be_read(opened, at_least=15)
    press(opened, "Import a statement")
    opened.get_by_label("Account", exact=True).select_option(label="Bank A (ILS)")
    can_be_read(opened, at_least=15)
    file = {"name": "fictional_bank.csv", "mimeType": "text/csv", "buffer": text.encode()}
    opened.get_by_label("File of the bank").set_input_files(file)
    expect(opened.get_by_role("table", name="Rows of the file")).to_be_visible()
    opened.get_by_text("The first rows as they are in the file").click()
    can_be_read(opened, at_least=50)
    press(opened, "Continue")
    expect(opened.get_by_role("heading", name="Not in the register yet (1)")).to_be_visible()
    can_be_read(opened, at_least=50)
    press(opened, "Add row 4")
    expect(opened.get_by_role("alert")).to_be_visible()
    can_be_read(opened, at_least=50)
    press(opened, "Other possibilities for row 3")
    opened.get_by_role("menuitem", name="It is another entry ...").click()
    expect(opened.get_by_role("button", name="This one").first).to_be_visible()
    can_be_read(opened, at_least=5)
    opened.keyboard.press("Escape")
    go_to(opened, "Import / Export")
    can_be_read(opened)
