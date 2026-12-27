"""The addresses for registers, used as the interface uses them."""

import threading
import uuid
from contextlib import closing

import pytest

from household import Household, to_account, to_category
from pfm.db.connection import connect_file


@pytest.fixture
def page(running_household):
    return running_household.as_page()


def entry(account_id: int, amount: str, lines: list[dict], **other) -> dict:
    return {
        "account_id": account_id, "date": "2026-02-01", "reference": None, "payee_id": None, "payee_name": None,
        "comment": None, "amount": amount, "original_currency": None, "original_amount": None, "rate": None,
        "lines": lines, "request_id": str(uuid.uuid4()),
    } | other  # fmt: skip


def changed(fields: dict, version: int, draft_id: str | None = None, **changes) -> dict:
    kept = {name: value for name, value in fields.items() if name != "request_id"}
    return kept | {"version": version, "draft_id": draft_id} | changes


def draft(account_id: int, payee: str, transaction_id: int | None = None, version: int | None = None) -> dict:
    line = {"text": "Foo", "category_id": None, "account_id": None, "comment": "", "amount": "12,", "other_amount": ""}
    content = {
        "date": "31/2", "reference": "", "payee": payee, "comment": "", "outgoing": "1,2", "incoming": "",
        "original_currency": "", "original_amount": "50", "rate": "3,", "lines": [line],
    }  # fmt: skip
    return {"account_id": account_id, "transaction_id": transaction_id, "version": version, "content": content}


def test_the_life_of_an_entry(page, household: Household) -> None:
    bank, savings, food = household.open_account(), household.open_account("Savings"), household.add_category("Food")
    fields = entry(bank, "-54.90", [to_category(food, "-54.90")], payee_name="Corner Shop")
    number = page("POST", "transactions", fields)["id"]
    assert page("POST", "transactions", fields)["id"] == number
    row = page("GET", f"accounts/{bank}/register")["rows"][-1]
    assert (row["transaction_id"], row["balance"], row["payee"], row["version"]) == (number, "-54.90", "Corner Shop", 1)
    change = changed(fields, 1, amount="-60.00", lines=[to_account(savings, "-60.00")])
    page("PUT", f"transactions/{number}", change)
    another = change | {"comment": "from another tab"}
    assert page("PUT", f"transactions/{number}", another, 409)["code"] == "changed_meanwhile"
    assert page("GET", f"accounts/{savings}/register")["rows"][-1]["balance"] == "60.00"
    around = page("GET", f"accounts/{savings}/register?around={number}&limit=1")
    assert (around["offset"], around["rows"][0]["transaction_id"]) == (1, number)
    assert page("GET", "transactions")["rows"][0]["transaction_id"] == number  # the latest entry comes first
    assert page("GET", "transactions?descending=true")["rows"][-1]["transaction_id"] == number
    assert page("GET", "transactions?search=corner%20shop%2060&limit=5")["count"] == 1
    assert page("GET", f"accounts/{bank}/remembered?payee_id=1") == {
        "amount": "-60.00", "lines": [to_account(savings, "-60.00")], "category_ids": [],
    }  # fmt: skip
    assert page("POST", f"transactions/{number}/move", {"account_id": bank, "step": 1}, 200) == {"moved": False}

    page("DELETE", f"transactions/{number}?version=1", status=409)
    page("DELETE", f"transactions/{number}?version=2")
    assert page("GET", "recycle-bin")["count"] == 1
    page("POST", f"recycle-bin/{number}/restore", {"version": 2}, 409)
    page("POST", f"recycle-bin/{number}/restore", {"version": 3}, 204)
    page("DELETE", f"recycle-bin/{number}?version=4", status=409)
    page("DELETE", f"transactions/{number}?version=4")
    page("DELETE", f"recycle-bin/{number}?version=5")
    page("DELETE", "recycle-bin?seen=1", status=409)
    page("DELETE", f"recycle-bin?seen={page('GET', 'recycle-bin')['recycle_bin']}")
    assert page("GET", "transactions")["recycle_bin"] is None
    assert page("GET", "transactions")["count"] == 2


@pytest.mark.parametrize(
    "wrong",
    [
        {"amount": 5}, {"amount": "5,000.00"}, {"amount": "1.005"}, {"date": "05/01/2026"}, {"lines": []},
        {"lines": [{"category_id": 1, "account_id": 1, "amount": "1.00", "comment": None}]},
        {"lines": [{"category_id": 1, "amount": "1.00"}]}, {"lines": None}, {"payee_id": 1, "payee_name": "Both"},
        {"request_id": "1"}, {"request_id": None}, {"account_id": None}, {"unexpected": 1},
    ],
    ids=str,
)  # fmt: skip
def test_invalid_entries_are_refused(page, household: Household, wrong: dict) -> None:
    bank, food = household.open_account(), household.add_category("Food")
    fields = entry(bank, "1.00", [to_category(food, "1.00")]) | wrong
    assert page("POST", "transactions", fields, 422)["code"] == "invalid_request"


def test_every_field_of_an_entry_is_needed(page, household: Household) -> None:
    bank, food = household.open_account(), household.add_category("Food")
    fields = entry(bank, "1.00", [to_category(food, "1.00")])
    number = page("POST", "transactions", fields)["id"]
    change = changed(fields, 1)
    for name in change:
        incomplete = {key: value for key, value in change.items() if key != name}
        assert page("PUT", f"transactions/{number}", incomplete, 422)["code"] == "invalid_request"
    assert household.version_of(number) == 1


@pytest.mark.parametrize(
    "wrong",
    [
        "limit=0", "limit=501", "offset=-1", f"offset={2**63}&search=x",
        "sort=amount", "sort=txn_date;--", "date_from=1.1.2026", "unknown=1",
        "payee_id=x", "amount_from=1,5", "direction=up", f"search={'x' * 201}",
    ],
)  # fmt: skip
def test_invalid_questions_are_refused(page, household: Household, wrong: str) -> None:
    bank = household.open_account()
    for address in (f"accounts/{bank}/register", "transactions", "recycle-bin"):
        assert page("GET", f"{address}?{wrong}", status=422)["code"] == "invalid_request"


@pytest.mark.parametrize(
    "typed", ["'", '"', "';--", "%", ":v0", ":ledger", "\\", "{", "[", "]", "[^a]", "NULL", "\x00"]
)
def test_nothing_that_is_typed_becomes_a_part_of_a_statement(page, household: Household, typed: str) -> None:
    from urllib.parse import quote

    bank, food = household.open_account(), household.add_category("Food")
    household.pay(bank, food, "1.00", comment=f"before {typed} after", payee_name=f"Shop {typed}")
    household.pay(bank, food, "1.00", comment="nothing", payee_name="Nobody")
    found = page("GET", f"accounts/{bank}/register?search={quote(typed)}")
    assert found["count"] == (3 if typed == "\x00" else 1)  # an invisible character is no search at all


def test_drafts(page, household: Household) -> None:
    """Acceptance point 5: exactly what was typed comes back, right or wrong."""
    bank, food = household.open_account(), household.add_category("Food")
    number = household.pay(bank, food, "1.00")
    new, change = str(uuid.uuid4()), str(uuid.uuid4())
    page("PUT", f"drafts/{new}", draft(bank, "Cor"))
    page("PUT", f"drafts/{new}", draft(bank, "Corner  'S"))
    page("PUT", f"drafts/{change}", draft(bank, "", number, 1))
    drafts = {one["id"]: one for one in page("GET", "drafts")}
    assert drafts.keys() == {new, change}
    assert drafts[new]["content"] == draft(bank, "Corner  'S")["content"]
    assert (drafts[change]["transaction_id"], drafts[change]["version"]) == (number, 1)
    assert household.account(bank).balance == "-1.00"  # a draft counts nowhere

    # Saving removes the draft in the same step, and a late one does not come back.
    fields = entry(bank, "-2.00", [to_category(food, "-2.00")], request_id=new)
    page("POST", "transactions", fields)
    page("PUT", f"drafts/{new}", draft(bank, "Corner Shop"))
    page("PUT", f"transactions/{number}", changed(fields, 1, change))
    assert page("GET", "drafts") == []

    # The answer to a change was lost, so the interface keeps the draft. Saving it again is no conflict.
    page("PUT", f"drafts/{change}", draft(bank, "", number, 1))
    page("PUT", f"transactions/{number}", changed(fields, 1, change))
    assert page("GET", "drafts") == []

    # Something long that was pasted by mistake is still what the user typed.
    page("PUT", f"drafts/{change}", draft(bank, "long " * 10_000))
    assert page("GET", "drafts")[0]["content"]["payee"] == "long " * 10_000

    page("PUT", f"drafts/{new}x", draft(bank, ""), 422)
    page("PUT", f"drafts/{change}", draft(99, ""), 404)
    page("PUT", f"drafts/{change}", draft(bank, "", 99), 404)
    page("PUT", f"drafts/{change}", draft(bank, "Another"))
    page("DELETE", f"drafts/{change}")
    page("DELETE", f"drafts/{change}")
    assert page("GET", "drafts") == []


def test_a_draft_disappears_with_its_account_or_entry(page, household: Household) -> None:
    bank, other, food = household.open_account(), household.open_account("Old"), household.add_category("Food")
    number = household.pay(bank, food, "1.00", in_recycle_bin=True)
    page("PUT", f"drafts/{uuid.uuid4()}", draft(other, "x"))
    page("PUT", f"drafts/{uuid.uuid4()}", draft(bank, "x", number, 1))
    household.delete_account(other)
    household.erase_entry(number)
    assert page("GET", "drafts") == []


def test_a_draft_that_cannot_be_read_is_left_out(page, household: Household, running_household) -> None:
    bank = household.open_account()
    page("PUT", f"drafts/{uuid.uuid4()}", draft(bank, "Private name"))
    with closing(connect_file(household.database.path)) as other_program:
        for number, content in enumerate(['{"content": {"payee": "Private name"}, "version": 1}', "[]", "{}"]):
            other_program.execute(f"INSERT INTO drafts VALUES ('{number}', {bank}, NULL, '{content}', '', '')")
    assert [one["content"]["payee"] for one in page("GET", "drafts")] == ["Private name"]
    assert "Private name" not in running_household.log_after("a draft could not be read")


def test_the_columns_of_each_account(page, household: Household) -> None:
    bank, savings = household.open_account(), household.open_account("Savings")
    assert page("GET", f"accounts/{bank}/columns") is None
    columns = {"order": ["balance", "date"], "hidden": ["currency"], "widths": {"payee": 250}}
    page("PUT", f"accounts/{bank}/columns", {"order": [], "hidden": [], "widths": {}})
    page("PUT", f"accounts/{bank}/columns", columns)
    assert (page("GET", f"accounts/{bank}/columns"), page("GET", f"accounts/{savings}/columns")) == (columns, None)
    for wrong in ({"order": ["x"]}, {"widths": {"payee": 5}}, {"widths": {"payee": "wide"}}, {"other": 1}):
        page("PUT", f"accounts/{bank}/columns", columns | wrong, 422)
    page("PUT", "accounts/99/columns", columns, 404)
    with closing(connect_file(household.database.path)) as other_program:
        other_program.execute('UPDATE register_preferences SET layout_json = \'{"order": ["new column"]}\'')
    assert page("GET", f"accounts/{bank}/columns") is None  # from a newer version
    page("DELETE", f"accounts/{bank}/columns")
    assert household.rows("SELECT count(*) FROM register_preferences") == [(0,)]


def test_nothing_private_is_logged(page, household: Household, running_household) -> None:
    bank, food = household.open_account(), household.add_category("Food")
    fields = entry(bank, "-98765.43", [to_category(food, "-98765.43", "Very private")], payee_name="Very private")
    page("POST", "transactions", fields)
    page("POST", "transactions", fields | {"comment": "Very private"}, 409)
    page("PUT", f"drafts/{uuid.uuid4()}", draft(bank, "Very private"))
    page("GET", f"accounts/{bank}/register?search=very%20private&amount_from=98765.43")
    page("GET", f"accounts/{bank}/register?search={'very%20private' * 30}", status=422)
    log = running_household.log_after(f"GET /api/accounts/{bank}/register 422").lower()
    for private in ("very", "98765", "9876543"):
        assert private not in log


def test_an_impatient_user_saves_an_entry_only_once(page, household: Household) -> None:
    bank, food = household.open_account(), household.add_category("Food")
    fields = entry(bank, "-1.00", [to_category(food, "-1.00")], payee_name="New shop")
    numbers = []
    threads = [
        threading.Thread(target=lambda: numbers.append(page("POST", "transactions", fields)["id"])) for _ in "12345678"
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert numbers == [numbers[0]] * 8
    assert household.account(bank).balance == "-1.00"
