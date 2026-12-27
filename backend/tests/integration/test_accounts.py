"""Accounts, their opening balances, types and subtypes."""

from datetime import date, timedelta

import pytest

from pfm import accounts
from pfm.errors import Problem
from pfm.names import quoted

LEDGER = """
    SELECT l.role, p.currency_code, p.amount_minor, p.base_amount_minor FROM accounts a
    JOIN postings p ON p.transaction_id = a.opening_transaction_id
    JOIN ledger_accounts l ON l.id = p.ledger_account_id ORDER BY a.id, p.line_no
"""


def refused(code: str, work, *arguments, **options) -> Problem:
    with pytest.raises(Problem) as problem:
        work(*arguments, **options)
    assert problem.value.code == code
    return problem.value


def test_an_opening_balance_is_a_balanced_entry(household) -> None:
    bank = household.open_account(opening_balance="5000")
    account = household.account(bank)
    assert (account.balance, account.opening_balance, account.has_entries) == ("5000.00", "5000.00", False)
    assert household.rows(LEDGER) == [("account", "ILS", 500000, 500000), ("system", "ILS", -500000, -500000)]
    assert household.rows("SELECT kind, txn_date, is_posted FROM transactions") == [
        ("opening_balance", "2026-01-01", 1)
    ]


def test_a_debt_is_a_negative_balance(household) -> None:
    card = household.open_account("Card", "Credit cards", opening_balance="-420.00")
    assert household.account(card).balance == "-420.00"
    assert household.rows(LEDGER)[0] == ("account", "ILS", -42000, -42000)
    assert household.rows("SELECT ledger_class FROM ledger_accounts WHERE role = 'account'") == [("liability",)]


def test_entries_after_today_are_only_projected(household) -> None:
    """Today counts, tomorrow does not yet. The recycle bin never counts."""
    today = date.today()  # noqa: DTZ011
    bank, food = household.open_account(opening_balance="1000.00"), household.add_category("Food")
    household.pay(bank, food, "100.00", today.isoformat())
    account = household.account(bank)
    assert (account.balance, account.projected_balance, account.projected_date) == ("900.00", None, None)

    tomorrow, later = today + timedelta(days=1), today + timedelta(days=40)
    household.pay(bank, food, "0.10", tomorrow.isoformat())
    household.pay(bank, food, "0.20", later.isoformat())
    household.pay(bank, food, "500.00", (later + timedelta(days=1)).isoformat(), in_recycle_bin=True)
    account = household.account(bank)
    assert (account.balance, account.projected_balance, account.projected_date) == ("900.00", "899.70", later)
    assert account.base_balance == "900.00"
    assert household.register(bank).rows[-1].balance == "899.70"


def test_the_value_of_a_foreign_opening_balance_stays_unknown(household) -> None:
    """Without an exchange rate, it must not be counted as if it were shekels."""
    household.open_account("Dollar account", currency_code="USD", opening_balance="1000.50")
    assert household.rows(LEDGER) == [("account", "USD", 100050, None), ("system", "USD", -100050, None)]


def test_an_account_without_money_has_an_opening_entry_too(household) -> None:
    household.open_account()
    assert household.rows(LEDGER) == [("account", "ILS", 0, 0), ("system", "ILS", 0, 0)]


def test_all_details_are_kept(household) -> None:
    details = {
        "name": "חשבון לדוגמה", "institution": "Example Bank", "reference": "12-345",
        "comments": "First line\nsecond line", "is_favorite": True, "opening_date": "2019-12-31",
        "opening_balance": "-0.01",
    }  # fmt: skip
    account = household.account(household.open_account(**details))
    assert {name: getattr(account, name) for name in details} == details | {"opening_date": account.opening_date}
    assert account.opening_date.isoformat() == "2019-12-31"


def test_empty_details_are_not_stored(household) -> None:
    account = household.account(household.open_account(institution="  ", reference="", comments="\n \n"))
    assert (account.institution, account.reference, account.comments) == (None, None, None)


def test_two_accounts_cannot_have_the_same_name(household) -> None:
    household.open_account("Bank A")
    other = household.open_account("Bank B")
    problem = refused("name_taken", household.open_account, " bank  a ")
    assert (problem.field, quoted("Bank A") in problem.title, problem.advice) == ("name", True, "")
    refused("name_taken", household.change_account, other, name="BANK A")
    household.change_account(other, name="bank b")  # its own name in small letters
    assert household.account(other).name == "bank b"
    household.change_account(other, is_archived=True)  # now the user may not see it
    assert "archived" in refused("name_taken", household.open_account, "Bank B").advice
    assert household.rows("SELECT count(*) FROM transactions") == [(2,)]


def test_changing_the_opening_balance_changes_the_same_entry(household) -> None:
    bank = household.open_account(opening_balance="5000.00")
    before = household.rows("SELECT id FROM postings ORDER BY id")
    household.change_account(bank, opening_balance="4000.00", opening_date="2025-06-30")
    account = household.account(bank)
    assert (account.balance, account.opening_date.isoformat(), account.version) == ("4000.00", "2025-06-30", 2)
    assert household.rows("SELECT id FROM postings ORDER BY id") == before
    assert household.rows("SELECT txn_date, version FROM transactions") == [("2025-06-30", 2)]


def test_changing_only_the_name_leaves_the_opening_balance_alone(household) -> None:
    bank = household.open_account(opening_balance="5000.00")
    before = household.rows("SELECT * FROM transactions")
    household.change_account(bank, name="Bank with a new name", is_favorite=True)
    assert household.rows("SELECT * FROM transactions") == before


def test_everything_can_be_corrected_while_the_account_is_unused(household) -> None:
    account = household.open_account(opening_balance="100.00")
    household.change_account(account, currency_code="EUR", account_type_id=household.type_id("Investment accounts"))
    assert household.rows(LEDGER) == [("account", "EUR", 10000, None), ("system", "EUR", -10000, None)]
    assert household.rows("SELECT cash_mode, holdings_ledger_id IS NOT NULL FROM accounts") == [("internal", 1)]
    household.change_account(account, account_type_id=household.type_id("Credit cards"), opening_balance="-100.00")
    assert household.rows("SELECT cash_mode, holdings_ledger_id FROM accounts") == [(None, None)]
    # Nothing is left of the earlier choices.
    left = household.rows("SELECT ledger_class, currency_code FROM ledger_accounts WHERE role <> 'system'")
    assert left == [("liability", "EUR")]


def test_what_is_fixed_once_there_are_entries(household) -> None:
    bank, food = household.open_account(opening_balance="5000.00"), household.add_category("Food")
    household.pay(bank, food, "50.00", "2026-01-15")
    assert household.account(bank).has_entries
    assert household.account(bank).balance == "4950.00"
    assert refused("currency_fixed", household.change_account, bank, currency_code="USD").field == "currency_code"
    card = household.type_id("Credit cards")
    assert refused("type_fixed", household.change_account, bank, account_type_id=card).field == "account_type_id"
    problem = refused("opening_date_too_late", household.change_account, bank, opening_date="2026-01-16")
    assert (problem.field, "15/01/2026" in problem.title) == ("opening_date", True)

    household.change_account(bank, account_type_id=household.type_id("Savings"), opening_date="2026-01-15")
    household.change_account(bank, opening_balance="6000.00")
    assert household.account(bank).balance == "5950.00"


def test_an_unused_account_is_deleted_completely(household) -> None:
    before = {table: household.rows(f"SELECT count(*) FROM {table}") for table in ("ledger_accounts", "transactions")}
    account = household.open_account("By mistake", "Investment accounts", opening_balance="77.00")
    household.delete_account(account)
    after = {table: household.rows(f"SELECT count(*) FROM {table}") for table in ("ledger_accounts", "transactions")}
    assert after == before
    assert household.rows("SELECT (SELECT count(*) FROM accounts), (SELECT count(*) FROM postings)") == [(0, 0)]


def test_an_account_in_use_cannot_be_deleted(household) -> None:
    """Acceptance point 2. The recycle bin counts, because its content can be restored."""
    bank, food = household.open_account(opening_balance="5000.00"), household.add_category("Food")
    household.pay(bank, food, "10.00", "2026-01-15")
    household.pay(bank, food, "20.00", "2026-02-15")
    household.pay(bank, food, "30.00", "2026-02-16", in_recycle_bin=True)
    problem = refused("in_use", household.delete_account, bank)
    assert problem.details == [
        "2 transactions, from 15/01/2026 to 15/02/2026",
        "1 transaction in the recycle bin, on 16/02/2026",
    ]
    assert "archive" in problem.advice
    assert household.account(bank).balance == "4970.00"


def test_only_the_recycle_bin_refers_to_the_account(household) -> None:
    bank, food = household.open_account(), household.add_category("Food")
    household.pay(bank, food, "30.00", in_recycle_bin=True)
    assert refused("in_use", household.delete_account, bank).details == [
        "1 transaction in the recycle bin, on 01/02/2026"
    ]
    refused("currency_fixed", household.change_account, bank, currency_code="USD")
    assert household.account(bank).balance == "0.00"


def test_archiving_and_reactivating(household) -> None:
    """Acceptance point 5."""
    bank = household.open_account(opening_balance="5000.00")
    household.change_account(bank, is_archived=True)
    assert (household.account(bank).is_archived, household.account(bank).balance) == (True, "5000.00")
    household.change_account(bank, is_archived=False)
    assert not household.account(bank).is_archived


def test_a_change_from_another_tab_is_not_overwritten(household) -> None:
    bank = household.open_account(opening_balance="5000.00")
    stale = household.account(bank).version
    household.change_account(bank, opening_balance="6000.00")
    assert refused("changed_meanwhile", household.change_account, bank, version=stale, name="Other").status == 409
    with household.database.write() as session:
        refused("changed_meanwhile", accounts.delete_account, session, bank, stale)
        refused("not_found", accounts.delete_account, session, 99, 1)
    assert (household.account(bank).name, household.account(bank).balance) == ("Bank A", "6000.00")


def test_unknown_or_hidden_choices_are_refused(household) -> None:
    refused("type_unavailable", household.open_account, account_type_id=99)
    refused("currency_unavailable", household.open_account, currency_code="XYZ")
    refused("subtype_unavailable", household.open_account, account_subtype_id=99)
    kept = household.open_account("Old savings", "Savings")
    savings = household.type_id("Savings")
    with household.database.write() as session:
        subtype = accounts.create_subtype(session, savings, accounts.SubtypeFields(name="Example", is_active=True))
    refused("subtype_unavailable", household.open_account, account_subtype_id=subtype)  # of another type

    household.change_account(kept, account_subtype_id=subtype)
    with household.database.write() as session:
        hide = {"is_active": False, "version": 1}
        accounts.change_subtype(session, subtype, accounts.SubtypeChange(name="Example", **hide))
        fields = {"name": "Savings", "ledger_class": "asset", "behavior": "standard"}
        accounts.change_account_type(session, savings, accounts.TypeChange(**fields, **hide))
    refused("type_unavailable", household.open_account, "New savings", "Savings")
    household.change_account(kept, name="Older savings")  # it keeps the hidden type and subtype


def types(household) -> dict[str, accounts.AccountTypeDetails]:
    with household.database.read() as session:
        return {type_.name: type_ for type_ in accounts.list_account_types(session)}


def change_type(household, name: str, /, **changes) -> None:
    current = types(household)[name].model_dump(include=set(accounts.TypeChange.model_fields))
    with household.database.write() as session:
        change = accounts.TypeChange(**current | changes)
        accounts.change_account_type(session, types(household)[name].id, change)


def delete_type(household, name: str) -> None:
    with household.database.write() as session:
        accounts.delete_account_type(session, types(household)[name].id, types(household)[name].version)


def test_the_predefined_types_exist(household) -> None:
    found = [(t.name, t.ledger_class, t.behavior) for t in types(household).values() if t.is_system and t.is_active]
    assert found == [
        ("Bank accounts", "asset", "standard"), ("Cash", "asset", "standard"), ("Savings", "asset", "standard"),
        ("Deposits", "asset", "standard"), ("Credit cards", "liability", "standard"),
        ("Investment accounts", "asset", "investment"), ("Pension funds", "asset", "valued"),
        ("Provident funds", "asset", "valued"), ("Keren Hishtalmut", "asset", "valued"),
        ("Other assets", "asset", "valued"),
    ]  # fmt: skip


def test_own_types(household) -> None:
    fields = {"ledger_class": "liability", "behavior": "standard", "is_active": True}
    with household.database.write() as session:
        accounts.create_account_type(session, accounts.TypeFields(name="Mortgages", **fields))
        refused("name_taken", accounts.create_account_type, session, accounts.TypeFields(name=" MORTGAGES ", **fields))
        impossible = accounts.TypeFields(name="Impossible", **fields | {"behavior": "investment"})
        refused("debt_with_investments", accounts.create_account_type, session, impossible)
    assert list(types(household))[-1] == "Mortgages"

    change_type(household, "Mortgages", ledger_class="asset")
    change_type(household, "Mortgages", ledger_class="liability", name="Loans")
    loan = household.open_account("Example loan", "Loans", opening_balance="-1000.00")
    uses = [f"The account {quoted('Example loan')}"]
    assert refused("in_use", change_type, household, "Loans", ledger_class="asset").details == uses
    assert refused("in_use", delete_type, household, "Loans").details == uses
    change_type(household, "Loans", name="Mortgages and loans", is_active=False)
    household.delete_account(loan)
    delete_type(household, "Mortgages and loans")
    assert len(types(household)) == 10


def test_a_predefined_type_can_only_be_hidden(household) -> None:
    refused("predefined_type", change_type, household, "Cash", name="Money")
    refused("predefined_type", change_type, household, "Cash", behavior="valued")
    refused("predefined_type", delete_type, household, "Cash")
    change_type(household, "Cash", is_active=False)
    assert not types(household)["Cash"].is_active


def test_subtypes(household) -> None:
    bank, savings = household.type_id("Bank accounts"), household.type_id("Savings")
    fields = accounts.SubtypeFields(name="Joint", is_active=True)
    with household.database.write() as session:
        joint = accounts.create_subtype(session, bank, fields)
        accounts.create_subtype(session, savings, fields)  # another type
        refused("name_taken", accounts.create_subtype, session, bank, fields.model_copy(update={"name": "JOINT"}))
        refused("not_found", accounts.create_subtype, session, 99, fields)
    account = household.open_account(account_subtype_id=joint)
    assert [(s.name, s.in_use) for s in types(household)["Bank accounts"].subtypes] == [("Joint", True)]
    with household.database.write() as session:
        problem = refused("in_use", accounts.delete_subtype, session, joint, 1)
        assert problem.details == [f"The account {quoted('Bank A')}"]
        accounts.change_subtype(session, joint, accounts.SubtypeChange(name="Shared", is_active=True, version=1))
    household.change_account(account, account_subtype_id=None)
    with household.database.write() as session:
        accounts.delete_subtype(session, joint, 2)
    assert types(household)["Bank accounts"].subtypes == []


def test_the_subtypes_of_a_deleted_type_go_with_it(household) -> None:
    with household.database.write() as session:
        fields = accounts.TypeFields(name="Example", ledger_class="asset", behavior="standard", is_active=True)
        type_id = accounts.create_account_type(session, fields)
        accounts.create_subtype(session, type_id, accounts.SubtypeFields(name="One", is_active=True))
    delete_type(household, "Example")
    assert household.rows("SELECT count(*) FROM account_subtypes") == [(0,)]
