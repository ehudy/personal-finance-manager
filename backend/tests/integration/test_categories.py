"""Categories in exactly two levels."""

import sqlite3
from contextlib import closing

import pytest

from pfm.db.connection import connect_file
from pfm.errors import Problem
from pfm.names import quoted


def refused(code: str, work, *arguments, **options) -> Problem:
    with pytest.raises(Problem) as problem:
        work(*arguments, **options)
    assert problem.value.code == code
    return problem.value


def test_two_levels(household) -> None:
    food = household.add_category("Food")
    groceries = household.add_category("Groceries", parent_id=food)
    salary = household.add_category("Salary", "income")
    assert (household.category(groceries).parent_id, household.category(food).parent_id) == (food, None)
    ledger = "SELECT c.name, l.ledger_class, l.currency_code FROM categories c JOIN ledger_accounts l"
    assert household.rows(f"{ledger} ON l.id = c.ledger_account_id ORDER BY c.id") == [
        ("Food", "expense", None), ("Groceries", "expense", None), ("Salary", "income", None),
    ]  # fmt: skip
    assert household.category(salary).kind == "income"


def test_a_third_level_is_impossible(household) -> None:
    """Acceptance point 3, in every way that could lead there."""
    food, home = household.add_category("Food"), household.add_category("Home")
    groceries = household.add_category("Groceries", parent_id=food)
    assert refused("third_level", household.add_category, "Fruit", parent_id=groceries).field == "parent_id"
    refused("third_level", household.change_category, home, parent_id=groceries)
    problem = refused("third_level", household.change_category, food, parent_id=home)
    assert problem.details == [f"The subcategory {quoted('Groceries')}"]
    refused("parent_unavailable", household.change_category, home, parent_id=home)
    refused("parent_unavailable", household.add_category, "Lost", parent_id=99)
    # And past the application, in the database itself.
    with closing(connect_file(household.database.path)) as connection:
        for level in (2, 3):
            with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY" if level == 2 else "ck_categories_level"):
                connection.execute(
                    "INSERT INTO categories (level, parent_id, kind, name, ledger_account_id, created_at, updated_at)"
                    f" VALUES ({level}, {groceries}, 'expense', 'Fruit', 1, '', '')"
                )


def test_a_subcategory_has_the_kind_of_its_main_category(household) -> None:
    salary, food = household.add_category("Salary", "income"), household.add_category("Food")
    refused("different_kind", household.add_category, "Bonus", "expense", salary)
    bonus = household.add_category("Bonus", "income", salary)
    refused("different_kind", household.change_category, bonus, parent_id=food)
    refused("different_kind", household.change_category, bonus, kind="expense")


def test_names_are_unique_within_their_level(household) -> None:
    food, home = household.add_category("Food"), household.add_category("Home")
    household.add_category("Other", parent_id=food)
    household.add_category("Other", parent_id=home)
    household.add_category("Food", "income")
    other = household.add_category("Other")
    assert refused("name_taken", household.add_category, " FOOD ").field == "name"
    assert refused("name_taken", household.add_category, "other", parent_id=food).advice == ""
    refused("name_taken", household.change_category, other, parent_id=food)
    refused("colon_in_name", household.add_category, "Food: Groceries")
    household.change_category(other, is_active=False)  # now the user may not see it
    assert "inactive" in refused("name_taken", household.add_category, "Other").advice


def test_the_database_itself_refuses_a_second_equal_name(household) -> None:
    """The comparison of the classes with the tables cannot see this rule."""
    food = household.add_category("Food")
    household.add_category("Other", parent_id=food)
    with closing(connect_file(household.database.path)) as connection:
        connection.execute("BEGIN")
        connection.execute(
            "INSERT INTO ledger_accounts (id, ledger_class, role, created_at) VALUES (90, 'expense', 'category', '')"
        )
        for level, parent, name in ((1, None, "FOOD"), (2, food, "OTHER")):
            values = (level, parent, "expense", name, 90, "", "")
            with pytest.raises(sqlite3.IntegrityError, match="uq_categories_name"):
                connection.execute(
                    "INSERT INTO categories (level, parent_id, kind, name, ledger_account_id, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)", values,
                )  # fmt: skip
        connection.execute("ROLLBACK")


def test_moving_and_renaming_keep_the_history(household) -> None:
    bank, food = household.open_account(opening_balance="100.00"), household.add_category("Food")
    home = household.add_category("Home")
    groceries = household.add_category("Groceries", parent_id=food)
    household.pay(bank, groceries, "10.00")
    before = household.rows("SELECT * FROM postings ORDER BY id")
    household.change_category(groceries, parent_id=home, name="Supermarket")
    household.change_category(groceries, parent_id=None)
    household.change_category(groceries, parent_id=food)
    household.change_category(groceries, is_active=False)
    household.change_category(groceries, is_active=True)
    assert household.rows("SELECT * FROM postings ORDER BY id") == before
    assert household.category(groceries).version == 6


def test_the_kind_is_fixed_once_a_category_is_used(household) -> None:
    bank, food = household.open_account(), household.add_category("Food")
    household.change_category(food, kind="income")
    household.change_category(food, kind="expense")
    left = household.rows("SELECT ledger_class FROM ledger_accounts WHERE role = 'category'")
    assert left == [("expense",)]
    groceries = household.add_category("Groceries", parent_id=food)
    assert refused("kind_fixed", household.change_category, food, kind="income").field == "kind"
    household.delete_category(groceries)
    household.pay(bank, food, "10.00", in_recycle_bin=True)
    refused("kind_fixed", household.change_category, food, kind="income")


def test_a_category_in_use_cannot_be_deleted(household) -> None:
    """Acceptance point 2."""
    bank, food = household.open_account(), household.add_category("Food")
    groceries = household.add_category("Groceries", parent_id=food)
    household.pay(bank, food, "10.00", "2026-02-01")
    household.pay(bank, groceries, "10.00", "2026-02-02", in_recycle_bin=True)
    assert refused("in_use", household.delete_category, food).details == [
        f"The subcategory {quoted('Groceries')}", "1 transaction, on 01/02/2026",
    ]  # fmt: skip
    assert refused("in_use", household.delete_category, groceries).details == [
        "1 transaction in the recycle bin, on 02/02/2026"
    ]


def test_an_unused_category_is_deleted_completely(household) -> None:
    internal = household.rows("SELECT id, role FROM ledger_accounts")
    assert {role for _, role in internal} == {"system"}
    food = household.add_category("Food")
    household.delete_category(household.add_category("Groceries", parent_id=food))
    household.delete_category(food)
    assert household.rows("SELECT count(*) FROM categories") == [(0,)]
    assert household.rows("SELECT id, role FROM ledger_accounts") == internal
