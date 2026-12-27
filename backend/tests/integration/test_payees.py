"""Payees, their other names, and merging."""

import pytest

from pfm import payees
from pfm.errors import Problem
from pfm.names import quoted


def refused(code: str, work, *arguments, **options) -> Problem:
    with pytest.raises(Problem) as problem:
        work(*arguments, **options)
    assert problem.value.code == code
    return problem.value


def found(household, name: str) -> int | None:
    with household.database.read() as session:
        payee = payees.find_payee(session, name)
        return payee.id if payee else None


def other_names(household, payee_id: int) -> list[str]:
    return [alias.name for alias in household.payee(payee_id).aliases]


def test_the_same_payee_is_recognized(household) -> None:
    """Acceptance point 4."""
    shop = household.add_payee("Corner Shop")
    assert found(household, " corner  shop ") == shop
    assert found(household, "Corner Shops") is None
    problem = refused("payee_exists", household.add_payee, " corner  shop ")
    assert (problem.field, problem.title) == ("name", f"The payee {quoted('Corner Shop')} already exists.")
    assert household.rows("SELECT name FROM payees") == [("Corner Shop",)]


def test_an_inactive_payee_is_still_known(household) -> None:
    household.add_payee("Corner Shop", is_active=False)
    assert "activate" in refused("payee_exists", household.add_payee, "CORNER SHOP").advice


def test_renaming(household) -> None:
    shop, bakery = household.add_payee("Corner Shop"), household.add_payee("Bakery")
    household.change_payee(shop, name="corner shop")
    refused("payee_exists", household.change_payee, shop, name="BAKERY")
    household.change_payee(shop, name="Shop at the corner")
    assert (found(household, "Shop at the corner"), found(household, "Corner Shop")) == (shop, None)
    household.change_payee(bakery, name="Corner Shop")
    assert household.payee(bakery).version == 2


def test_merging_loses_nothing(household) -> None:
    """Acceptance point 4."""
    bank, food = household.open_account(opening_balance="100.00"), household.add_category("Food")
    shop, double, third = (household.add_payee(name) for name in ("Corner Shop", "Corner-Shop Ltd", "The corner"))
    payments = [
        household.pay(bank, food, "10.00", payee_id=double),
        household.pay(bank, food, "20.00", payee_id=double, in_recycle_bin=True),
        household.pay(bank, food, "30.00", payee_id=third),
        household.pay(bank, food, "40.00", payee_id=shop),
    ]
    amounts = household.rows("SELECT * FROM postings ORDER BY id")
    assert household.merge_payees(third, double) == 1
    assert household.merge_payees(double, shop) == 3
    assert [household.payee_of(payment) for payment in payments] == [shop] * 4
    assert household.rows("SELECT * FROM postings ORDER BY id") == amounts
    assert household.rows("SELECT version FROM transactions WHERE kind = 'ordinary' ORDER BY id") == [
        (2,), (3,), (3,), (1,),
    ]  # fmt: skip
    assert household.rows("SELECT name FROM payees") == [("Corner Shop",)]
    # The old names lead to the remaining payee.
    assert other_names(household, shop) == ["The corner", "Corner-Shop Ltd"]
    assert found(household, "CORNER-SHOP LTD") == found(household, "the corner") == shop


def test_a_name_never_means_two_payees(household) -> None:
    shop, double = household.add_payee("Corner Shop"), household.add_payee("Old name")
    household.merge_payees(double, shop)
    problem = refused("payee_exists", household.add_payee, "old NAME")
    assert problem.title == f"{quoted('old NAME')} is another name of the payee {quoted('Corner Shop')}."
    bakery = household.add_payee("Bakery")
    refused("payee_exists", household.change_payee, bakery, name="Old name")
    # Its own other name can become its main name.
    household.change_payee(shop, name="Old name")
    assert (household.payee(shop).name, other_names(household, shop)) == ("Old name", [])
    household.add_payee("Corner Shop")


def test_another_name_can_be_removed(household) -> None:
    shop, double = household.add_payee("Corner Shop"), household.add_payee("Bakery")
    household.merge_payees(double, shop)
    with household.database.write() as session:
        payees.delete_alias(session, household.payee(shop).aliases[0].id)
        payees.delete_alias(session, 99)  # already gone, for example in another tab
    assert (other_names(household, shop), found(household, "Bakery")) == ([], None)


def test_merging_a_payee_with_itself_or_a_missing_one(household) -> None:
    shop = household.add_payee("Corner Shop")
    refused("same_payee", household.merge_payees, shop, shop)
    with household.database.write() as session:
        gone = payees.MergeFields(version=1, into_id=99, into_version=1)
        refused("not_found", payees.merge_payees, session, shop, gone)
        stale = payees.MergeFields(version=2, into_id=shop, into_version=1)
        refused("changed_meanwhile", payees.merge_payees, session, shop, stale)


def test_merging_what_was_changed_in_another_tab_is_refused(household) -> None:
    """The user chose both payees by what was on the screen, so neither may be a different one by now."""
    shop, double = household.add_payee("Corner Shop"), household.add_payee("Corner Shop Ltd")
    seen = household.payee(double).version, household.payee(shop).version
    household.change_payee(shop, name="Bakery")
    household.change_payee(double, name="Corner Shop Ltd.")
    for version, into_version in [(seen[0], seen[1] + 1), (seen[0] + 1, seen[1])]:
        fields = payees.MergeFields(version=version, into_id=shop, into_version=into_version)
        with household.database.write() as session:
            refused("changed_meanwhile", payees.merge_payees, session, double, fields)
    assert household.rows("SELECT count(*) FROM payees") == [(2,)]


def test_a_payee_in_use_cannot_be_deleted(household) -> None:
    """Acceptance point 2."""
    bank, food, shop = household.open_account(), household.add_category("Food"), household.add_payee("Corner Shop")
    household.pay(bank, food, "10.00", "2026-02-01", payee_id=shop)
    household.pay(bank, food, "10.00", "2026-02-03", payee_id=shop, in_recycle_bin=True)

    def delete(payee_id: int) -> None:
        with household.database.write() as session:
            payees.delete_payee(session, payee_id, household.payee(payee_id).version)

    assert refused("in_use", delete, shop).details == [
        "1 transaction, on 01/02/2026", "1 transaction in the recycle bin, on 03/02/2026",
    ]  # fmt: skip
    unused, merged = household.add_payee("Bakery"), household.add_payee("Baker")
    household.merge_payees(merged, unused)
    delete(unused)
    assert household.rows("SELECT name FROM payees") == [("Corner Shop",)]
    assert household.rows("SELECT count(*) FROM payee_aliases") == [(0,)]


def test_merging_knows_every_table_that_refers_to_payees(household) -> None:
    """A later phase that adds such a table must extend merge_payees, and then this list."""
    referring = household.rows(
        "SELECT m.name FROM sqlite_master m JOIN pragma_foreign_key_list(m.name) f"
        " WHERE m.type = 'table' AND f.\"table\" = 'payees' ORDER BY m.name"
    )
    assert referring == [("payee_aliases",), ("schedules",), ("transactions",)]
