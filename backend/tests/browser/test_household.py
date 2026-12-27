"""Accounts, categories and payees, with mouse and keyboard in a real browser."""

from contextlib import closing

import pytest
from playwright.sync_api import Page, expect

from interface import choose, field, fill, go_to, no_dialog, press, row
from pfm.db.connection import connect_file
from pfm.names import quoted


def test_an_opened_account_shows_its_balance(opened: Page, household) -> None:
    """Acceptance point 1."""
    press(opened, "New account")
    fill(opened, Name="Bank A", Opening_date="1/1/2026", Opening_balance="5000")
    press(opened, "Create")
    no_dialog(opened)
    expect(row(opened, "Bank A")).to_contain_text("₪5,000.00")
    sidebar = opened.get_by_role("navigation", name="Accounts with balances")
    expect(sidebar.get_by_role("link", name="Bank A")).to_contain_text("₪5,000.00")
    expect(sidebar.get_by_role("heading", name="Total")).to_contain_text("₪5,000.00")

    lines = household.rows(
        "SELECT t.kind, t.txn_date, l.role, p.amount_minor, p.base_amount_minor FROM transactions t"
        " JOIN postings p ON p.transaction_id = t.id JOIN ledger_accounts l ON l.id = p.ledger_account_id ORDER BY p.id"
    )
    assert lines == [
        ("opening_balance", "2026-01-01", "account", 500000, 500000),
        ("opening_balance", "2026-01-01", "system", -500000, -500000),
    ]

    # A correction changes this entry. It does not add another one.
    choose(opened, "Bank A", "Edit ...")
    expect(field(opened, "Opening balance")).to_have_value("5,000.00")
    fill(opened, Opening_balance="-1,234.56")
    opened.keyboard.press("Enter")
    no_dialog(opened)
    expect(row(opened, "Bank A")).to_contain_text("-₪1,234.56")
    assert household.rows("SELECT count(*) FROM transactions") == [(1,)]
    assert household.rows("SELECT amount_minor FROM postings ORDER BY id") == [(-123456,), (123456,)]


def test_what_is_in_use_cannot_be_deleted(opened: Page, household) -> None:
    """Acceptance point 2. The transactions are entered without the browser, because that is faster."""
    account = household.open_account("Bank A", opening_balance="100.00")
    food = household.add_category("Food")
    groceries = household.add_category("Groceries", parent_id=food)
    shop = household.add_payee("Corner Shop")
    household.pay(account, groceries, "20.00", payee_id=shop)
    household.pay(account, groceries, "30.00", payee_id=shop, in_recycle_bin=True)
    opened.reload()

    entries = ["1 transaction, on 01/02/2026", "1 transaction in the recycle bin, on 01/02/2026"]
    for area, thing, uses, advice in [
        ("Accounts", "Bank A", entries, "archive"),
        ("Categories", "Groceries", entries, "deactivate"),
        ("Categories", "Food", [f"The subcategory {quoted('Groceries')}"], "deactivate"),
        ("Payees", "Corner Shop", entries, "merge"),
    ]:
        go_to(opened, area)
        choose(opened, thing, "Delete ...")
        press(opened, "Delete")
        refusal = opened.get_by_role("alert")
        expect(refusal).to_contain_text(f"{quoted(thing)} cannot be deleted, because it is in use.")
        expect(refusal.get_by_role("listitem")).to_have_text(uses)
        expect(refusal).to_contain_text(advice)
        opened.keyboard.press("Escape")
        no_dialog(opened)
        expect(row(opened, thing)).to_be_visible()
    assert household.rows("SELECT count(*) FROM postings") == [(6,)]


def test_what_is_not_in_use_can_be_deleted(opened: Page, household) -> None:
    household.open_account("Bank A", opening_balance="100.00")
    household.add_category("Food")
    household.add_payee("Corner Shop")
    opened.reload()
    for area, thing in [("Accounts", "Bank A"), ("Categories", "Food"), ("Payees", "Corner Shop")]:
        go_to(opened, area)
        choose(opened, thing, "Delete ...")
        press(opened, "Delete")
        no_dialog(opened)
        expect(row(opened, thing)).to_have_count(0)
    for table in ("accounts", "categories", "payees", "transactions", "postings"):
        assert household.rows(f"SELECT count(*) FROM {table}") == [(0,)]


def test_there_is_no_third_level_of_categories(opened: Page, household) -> None:
    """Acceptance point 3. test_api.py shows that the server refuses it too."""
    go_to(opened, "Categories")
    press(opened, "New category")
    fill(opened, Name="Food")
    press(opened, "Create")
    choose(opened, "Food", "Add a subcategory ...")
    fill(opened, Name="Groceries")
    press(opened, "Create")
    no_dialog(opened)
    assert household.rows("SELECT name, level FROM categories ORDER BY id") == [("Food", 1), ("Groceries", 2)]

    press(opened, "Actions for Groceries")
    expect(opened.get_by_role("menuitem", name="Edit ...")).to_be_visible()
    expect(opened.get_by_role("menuitem", name="Add a subcategory ...")).to_have_count(0)
    opened.keyboard.press("Escape")
    press(opened, "New category")
    offered = field(opened, "Belongs to").get_by_role("option")
    expect(offered).to_have_text(["Nothing, it is a main category", "Food"])
    press(opened, "Cancel")
    choose(opened, "Food", "Edit ...")
    expect(field(opened, "Belongs to")).to_be_disabled()


def test_payees_are_recognized_and_merged(opened: Page, household) -> None:
    """Acceptance point 4."""
    go_to(opened, "Payees")
    for name in ("Corner Shop", "Corner Shop Ltd"):
        press(opened, "New payee")
        fill(opened, Name=name)
        press(opened, "Create")
        no_dialog(opened)
    press(opened, "New payee")
    fill(opened, Name=" corner  shop ")
    press(opened, "Create")
    known = f"The payee {quoted('Corner Shop')} already exists."
    expect(field(opened, "Name")).to_have_accessible_description(known)
    opened.keyboard.press("Escape")
    press(opened, "Discard")

    shop, other = (number for (number,) in household.rows("SELECT id FROM payees ORDER BY id"))
    account, food = household.open_account(opening_balance="100.00"), household.add_category("Food")
    entries = [household.pay(account, food, "10.00", payee_id=payee) for payee in (shop, other, other)]
    entries.append(household.pay(account, food, "10.00", payee_id=other, in_recycle_bin=True))

    choose(opened, "Corner Shop Ltd", "Merge into another payee ...")
    opened.get_by_role("radio", name="Corner Shop").check()
    press(opened, "Merge")
    notice = f"{quoted('Corner Shop Ltd')} is now another name of {quoted('Corner Shop')}. 3 entries were moved."
    expect(opened.get_by_text(notice)).to_be_visible()
    expect(row(opened, "Corner Shop")).to_contain_text("Corner Shop Ltd")
    assert [household.payee_of(entry) for entry in entries] == [shop] * 4
    assert household.account(account).balance == "70.00"

    # The old name still leads to the payee.
    press(opened, "New payee")
    fill(opened, Name="corner shop LTD")
    press(opened, "Create")
    known = f"{quoted('corner shop LTD')} is another name of the payee {quoted('Corner Shop')}."
    expect(field(opened, "Name")).to_have_accessible_description(known)
    opened.keyboard.press("Escape")
    press(opened, "Discard")


def test_archived_accounts_can_be_hidden_and_reactivated(opened: Page, household) -> None:
    """Acceptance point 5. The money in a hidden account never disappears from the totals."""
    household.open_account("Bank A", opening_balance="100.00")
    household.open_account("Old bank", opening_balance="20.00")
    opened.reload()
    sidebar = opened.get_by_role("navigation", name="Accounts with balances")
    choose(opened, "Old bank", "Archive")
    expect(opened.get_by_text("The account was archived. Nothing was deleted.")).to_be_visible()
    expect(row(opened, "Old bank")).to_have_count(0)
    expect(sidebar.get_by_role("link", name="Old bank")).to_have_count(0)
    expect(sidebar.get_by_role("heading", name="Archived, hidden")).to_contain_text("₪20.00")
    expect(sidebar.get_by_role("heading", name="Total")).to_contain_text("₪120.00")

    opened.get_by_label("Show archived accounts").click()
    expect(opened.get_by_label("Show archived accounts")).to_be_checked()
    expect(row(opened, "Old bank")).to_contain_text("archived")
    expect(sidebar.get_by_role("link", name="Old bank")).to_be_visible()
    opened.reload()  # the choice is kept
    choose(opened, "Old bank", "Reactivate")
    expect(row(opened, "Old bank")).not_to_contain_text("archived")
    expect(opened.get_by_label("Show archived accounts")).to_have_count(0)


def test_a_full_disk_is_explained_and_nothing_is_half_saved(
    opened: Page, household, running_household, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Acceptance point 7. SQLite refuses to let its file grow, as it does when the disk is full."""
    running_household.database.close()
    with closing(connect_file(running_household.settings.database)) as connection:
        connection.execute("VACUUM")  # no empty space inside the file, which could be used instead
        pages = connection.execute("PRAGMA page_count").fetchone()[0]
    limits = [pages]

    def with_limit(*arguments, **options):
        connection = connect_file(*arguments, **options)
        connection.execute(f"PRAGMA max_page_count = {limits[-1]}")
        return connection

    monkeypatch.setattr("pfm.db.connection.connect_file", with_limit)
    running_household.database.close()  # the next connections have the limit
    comments = "x" * 5000
    before = household.rows("SELECT * FROM transactions")
    press(opened, "New account")
    fill(opened, Name="Bank A", Opening_balance="5000", Comments=comments)
    press(opened, "Create")
    problem = opened.get_by_role("alert")
    expect(problem).to_contain_text("The disk is full.")
    expect(problem).to_contain_text("Nothing was saved")
    assert household.rows("SELECT * FROM transactions") == before
    assert household.rows("SELECT count(*) FROM accounts") == [(0,)]
    assert household.problems() == []

    # Everything that was typed is still there. When there is room again, saving works.
    expect(field(opened, "Name")).to_have_value("Bank A")
    limits.append(10**6)
    running_household.database.close()
    press(opened, "Create")
    no_dialog(opened)
    expect(row(opened, "Bank A")).to_contain_text("₪5,000.00")


def test_types_and_subtypes_of_accounts(opened: Page, household) -> None:
    """What a user does first: create own account types."""
    go_to(opened, "Settings")
    press(opened, "New account type")
    fill(opened, Name="Loans")
    field(opened, "What it is").select_option(label="Something you owe")
    press(opened, "Create")
    choose(opened, "Loans", "Add a subtype ...")
    fill(opened, Name="Mortgage")
    press(opened, "Create")
    no_dialog(opened)

    go_to(opened, "Accounts")
    press(opened, "New account")
    fill(opened, Name="House")
    field(opened, "Type").select_option(label="Loans")
    field(opened, "Subtype").select_option(label="Mortgage")
    fill(opened, Opening_balance="-500,000")
    press(opened, "Create")
    expect(row(opened, "House")).to_contain_text("Mortgage")
    expect(row(opened, "House")).to_contain_text("-₪500,000.00")

    go_to(opened, "Settings")
    choose(opened, "Loans", "Delete ...")
    press(opened, "Delete")
    expect(opened.get_by_role("alert")).to_contain_text(f"The account {quoted('House')}")
    opened.keyboard.press("Escape")
    choose(opened, "Loans", "Hide from new accounts")
    expect(row(opened, "Loans")).to_contain_text("hidden from new accounts")
    go_to(opened, "Accounts")
    press(opened, "New account")
    expect(field(opened, "Type").get_by_role("option", name="Loans")).to_have_count(0)


def test_checking_the_data(opened: Page, household) -> None:
    household.open_account("Bank A", opening_balance="100.00")
    go_to(opened, "Settings")
    press(opened, "Check my data now")
    expect(opened.get_by_text("No problems were found on")).to_be_visible()
