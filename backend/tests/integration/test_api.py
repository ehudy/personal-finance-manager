"""The addresses of the API, used as the interface uses them."""

import base64
import re
import threading
import uuid
from contextlib import closing

import pytest

from pfm.api.app import build_api
from pfm.db.connection import connect_file
from pfm.names import quoted


@pytest.fixture(scope="module")
def page(application):
    return application.as_page()


def bank(name: str, **other) -> dict:
    return {
        "name": name, "account_type_id": 1, "account_subtype_id": None, "currency_code": "ILS",
        "opening_date": "2026-01-01", "opening_balance": "5000.00", "opening_rate": None,
        "institution": None, "reference": None, "comments": None, "is_favorite": False, "is_archived": False,
        "linked_account_id": None, "cost_method": None,
    } | other  # fmt: skip


def category(name: str, parent_id: int | None = None) -> dict:
    return {"name": name, "kind": "expense", "parent_id": parent_id, "is_active": True}


def payee(name: str) -> dict:
    return {"name": name, "is_active": True}


def one(items: list[dict], number: int) -> dict:
    return next(item for item in items if item["id"] == number)


def changeable(item: dict, *fixed: str) -> dict:
    return {name: value for name, value in item.items() if name not in {"id", *fixed}}


CALCULATED = (
    "balance",
    "projected_balance",
    "projected_date",
    "base_balance",
    "base_rate",
    "has_entries",
    "securities_value",
    "value",
    "is_at_cost",
    "has_old_price",
    "valued_on",
    "value_state",
)  # of an account


def test_a_backup_is_downloaded(application) -> None:
    """The page says whether it has received everything. Only then does the backup count."""
    page = application.as_page()
    refused = page("POST", "backups/downloaded", {"checksum": "0" * 64}, 409)
    assert refused["code"] == "download_unknown"


def test_the_life_of_an_account(page) -> None:
    number = page("POST", "accounts", bank("Bank A"))["id"]
    account = one(page("GET", "accounts"), number)
    assert account == bank("Bank A") | {
        "securities_value": None, "value": "5000.00", "is_at_cost": False, "has_old_price": False,
        "valued_on": None, "value_state": None,
        "id": number, "version": 1, "balance": "5000.00", "base_balance": "5000.00", "base_rate": None,
        "projected_balance": None, "projected_date": None, "has_entries": False,
    }  # fmt: skip
    change = changeable(account, *CALCULATED) | {"is_archived": True, "opening_balance": "-1"}
    page("PUT", f"accounts/{number}", change)
    problem = page("PUT", f"accounts/{number}", change, 409)
    assert (problem["code"], problem["details"], problem["field"]) == ("changed_meanwhile", [], None)
    account = one(page("GET", "accounts"), number)
    assert (account["balance"], account["is_archived"], account["version"]) == ("-1.00", True, 2)
    page("DELETE", f"accounts/{number}?version=1", status=409)
    page("DELETE", f"accounts/{number}?version=2")
    assert page("GET", "accounts") == []


def test_the_life_of_a_type_and_its_subtype(page) -> None:
    fields = {"name": "Loans", "ledger_class": "liability", "behavior": "standard", "is_active": True}
    number = page("POST", "account-types", fields)["id"]
    subtype = page("POST", f"account-types/{number}/subtypes", {"name": "Family", "is_active": True})["id"]
    type_ = one(page("GET", "account-types"), number)
    assert type_["subtypes"] == [{"id": subtype, "name": "Family", "is_active": True, "version": 1, "in_use": False}]
    page("PUT", f"account-subtypes/{subtype}", {"name": "Friends", "is_active": False, "version": 1})
    page("PUT", f"account-subtypes/{subtype}", {"name": "Family", "is_active": True, "version": 1}, 409)
    page("PUT", f"account-types/{number}", fields | {"name": "Debts", "version": 1})
    page("PUT", f"account-types/{number}", fields | {"version": 1}, 409)
    page("DELETE", f"account-subtypes/{subtype}?version=1", status=409)
    page("DELETE", f"account-types/{number}?version=1", status=409)
    page("DELETE", f"account-subtypes/{subtype}?version=2")
    page("DELETE", f"account-types/{number}?version=2")
    assert len(page("GET", "account-types")) == 10


def test_the_life_of_a_category(page) -> None:
    food = page("POST", "categories", category("Food"))["id"]
    sub = page("POST", "categories", category("Groceries", food))["id"]
    problem = page("DELETE", f"categories/{food}?version=1", status=409)
    assert (problem["code"], problem["details"]) == ("in_use", [f"The subcategory {quoted('Groceries')}"])
    seen = changeable(one(page("GET", "categories"), sub))
    page("PUT", f"categories/{sub}", seen | {"name": "Supermarket"})
    page("PUT", f"categories/{sub}", seen, 409)
    page("DELETE", f"categories/{sub}?version=1", status=409)
    page("DELETE", f"categories/{sub}?version=2")
    page("DELETE", f"categories/{food}?version=1")
    assert page("GET", "categories") == []


def test_the_life_of_a_payee(page) -> None:
    shop, double = (page("POST", "payees", payee(name))["id"] for name in ("Corner Shop", "Shop"))
    assert page("POST", "payees", payee(" corner  shop "), 409)["code"] == "payee_exists"
    merge = {"version": 1, "into_id": shop, "into_version": 1}
    assert page("POST", f"payees/{double}/merge", merge, 200) == {"moved_transactions": 0}
    aliases = one(page("GET", "payees"), shop)["aliases"]
    assert [alias["name"] for alias in aliases] == ["Shop"]
    page("DELETE", f"payee-aliases/{aliases[0]['id']}")
    page("PUT", f"payees/{shop}", {"name": "The Corner", "is_active": False, "version": 1}, 409)
    page("PUT", f"payees/{shop}", {"name": "The Corner", "is_active": False, "version": 2})
    page("DELETE", f"payees/{shop}?version=2", status=409)
    page("DELETE", f"payees/{shop}?version=3")
    assert page("GET", "payees") == []


def test_currencies_settings_and_the_check(page) -> None:
    assert [(c["code"], c["symbol"]) for c in page("GET", "currencies")] == [
        ("ILS", "₪"), ("USD", "$"), ("EUR", "€"), ("GBP", "£"),
    ]  # fmt: skip
    assert page("GET", "settings") == {
        "base_currency": "ILS", "show_archived": False, "cost_method": "fifo", "old_price_days": 30,
        "old_valuation_months": 6, "reference_lines": True, "upper_reference": "", "lower_reference": "",
        "stop_after_minutes": 20,
    }  # fmt: skip
    page("PUT", "settings", {"show_archived": True})
    page("PUT", "settings", {"show_archived": True})
    assert page("GET", "settings")["show_archived"] is True
    page("PUT", "settings", {"cost_method": "average", "old_price_days": 7})
    settings = page("GET", "settings")
    assert (settings["show_archived"], settings["cost_method"], settings["old_price_days"]) == (True, "average", 7)
    page("PUT", "settings", {"cost_method": "specific"}, 422)
    page("PUT", "settings", {"reference_lines": False, "upper_reference": "9000.00", "lower_reference": "7000.00"})
    page("PUT", "settings", {"lower_reference": "9000.00"}, 400)
    page("PUT", "settings", {"lower_reference": ""})
    settings = page("GET", "settings")
    assert [settings[f"{one}_reference"] for one in ("upper", "lower")] == ["9000.00", ""]
    page("PUT", "settings", {"cost_method": "fifo", "old_price_days": 30})
    page("PUT", "settings", {"show_archived": True, "base_currency": "USD"}, 422)  # it has an address of its own
    result = page("POST", "check", status=200)
    assert (result["problems"], re.fullmatch(r"[-0-9]+T[:0-9]+Z", result["checked_at"]) is not None) == ([], True)


def test_the_check_finds_broken_links_and_violated_rules(page, application) -> None:
    """Both halves of the check. The damage is undone afterwards, because the next tests use the same database."""
    with closing(connect_file(application.database.path, foreign_keys=False)) as other_program:
        other_program.execute(
            "INSERT INTO ledger_accounts (id, ledger_class, role, created_at) VALUES (900, 'expense', 'category', '')"
        )
        other_program.execute(
            "INSERT INTO payee_aliases (id, payee_id, alias, normalized_alias, created_at)"
            " VALUES (900, 900, 'x', 'x', '')"
        )
        try:
            assert page("POST", "check", status=200)["problems"] == [
                "broken link from payee_aliases to payees", "ledger account 900 belongs to nothing",
            ]  # fmt: skip
        finally:
            other_program.execute("DELETE FROM payee_aliases WHERE id = 900")
            other_program.execute("DELETE FROM ledger_accounts WHERE id = 900")


@pytest.mark.parametrize(
    "wrong",
    [
        {"opening_balance": 5000}, {"opening_balance": 5000.5}, {"opening_balance": "5,000.00"},
        {"opening_balance": "1.005"}, {"opening_balance": "1e3"}, {"opening_balance": ""},
        {"opening_balance": "99999999999999999.00"}, {"opening_balance": None},
        {"opening_date": "05/01/2026"}, {"opening_date": "2026-02-30"}, {"opening_date": 20260105},
        {"opening_date": "2026-01-05T00:00:00"}, {"opening_date": "1899-12-31"}, {"opening_date": "2200-01-01"},
        {"unexpected": 1}, {"name": None}, {"currency_code": 5},
        {"account_type_id": "one"}, {"account_type_id": 0}, {"account_type_id": 2**63}, {"account_subtype_id": -1},
    ],
    ids=str,
)  # fmt: skip
def test_invalid_values_are_refused(page, application, wrong: dict) -> None:
    problem = page("POST", "accounts", bank("Private name") | wrong, 422)
    assert problem["code"] == "invalid_request"
    assert "Private name" not in application.log_after("invalid request")
    assert page("GET", "accounts") == []


def test_record_numbers_that_cannot_exist(page) -> None:
    for number in (0, -1, 2**63, 10**30, "x"):
        assert page("DELETE", f"accounts/{number}?version=1", status=422)["code"] == "invalid_request"
    assert page("DELETE", f"accounts/{2**63 - 1}?version=1", status=404)["code"] == "not_found"


@pytest.mark.parametrize("kind", ["accounts", "account-types", "categories", "payees"])
def test_a_change_contains_the_complete_record(page, kind: str) -> None:
    """If a forgotten field were taken for an empty one, saving would quietly delete what the user entered."""
    create = {
        "accounts": bank("Bank A", institution="Example Bank", is_archived=True), "payees": payee("Corner Shop"),
        "account-types": {"name": "Loans", "ledger_class": "liability", "behavior": "standard", "is_active": True},
        "categories": category("Food"),
    }[kind]  # fmt: skip
    number = page("POST", kind, create)["id"]
    for field in create:
        incomplete = {name: value for name, value in create.items() if name != field} | {"version": 1}
        assert page("PUT", f"{kind}/{number}", incomplete, 422)["code"] == "invalid_request"
    assert create.items() <= one(page("GET", kind), number).items()
    page("DELETE", f"{kind}/{number}?version=1")


def test_long_texts_are_explained_and_what_is_saved_can_be_shown(page) -> None:
    """Cleaning makes some texts longer: this Hebrew letter becomes two characters."""
    hebrew = "\ufb2a"
    for field, longest in (("institution", 100), ("reference", 100), ("comments", 5000)):
        problem = page("POST", "accounts", bank("Bank A") | {field: hebrew * longest}, 400)
        assert (problem["code"], problem["field"]) == ("text_too_long", field)
        assert f"longer than {longest:,} characters" in problem["title"]
    texts = {"institution": hebrew * 50, "reference": "x" * 100, "comments": hebrew * 2500}
    number = page("POST", "accounts", bank("Bank A") | texts)["id"]
    account = one(page("GET", "accounts"), number)
    assert [len(account[field]) for field in texts] == [100, 100, 5000]
    page("PUT", f"accounts/{number}", changeable(account, *CALCULATED) | {"name": "Bank B"})
    page("DELETE", f"accounts/{number}?version=2")


def test_whatever_is_stored_is_shown(page, application) -> None:
    """The rules for new values may become stricter, and a sum can be larger than one amount may be. A list must
    never fail because of one value in it."""
    number = page("POST", "accounts", bank("Bank A", opening_balance="9999999999999.99"))["id"]
    shop, food = page("POST", "payees", payee("Corner Shop"))["id"], page("POST", "categories", category("Food"))["id"]
    with closing(connect_file(application.database.path)) as other_program:
        for statement in (
            f"UPDATE accounts SET name = '', institution = '{'x' * 200}', comments = ' ' WHERE id = {number}",
            "UPDATE transactions SET is_posted = 0",
            "UPDATE postings SET amount_minor = amount_minor * 10, base_amount_minor = NULL",
            "UPDATE transactions SET is_posted = 1",
            f"UPDATE payees SET name = '\u3164' WHERE id = {shop}",
            f"UPDATE categories SET name = '{'x' * 200}' WHERE id = {food}",
            "UPDATE account_types SET name = '' WHERE id = 10",
        ):
            other_program.execute(statement)
        account = one(page("GET", "accounts"), number)
        assert (account["name"], account["balance"], len(account["institution"])) == ("", "99999999999999.90", 200)
        assert [page("GET", kind)[-1]["name"] for kind in ("payees", "account-types")] == ["\u3164", ""]
        assert len(page("GET", "categories")[-1]["name"]) == 200
        other_program.execute("UPDATE account_types SET name = 'Other assets' WHERE id = 10")
    page("DELETE", f"accounts/{number}?version=1")
    page("DELETE", f"payees/{shop}?version=1")
    page("DELETE", f"categories/{food}?version=1")


def test_half_a_character_is_not_saved(page) -> None:
    """JavaScript can hold and send it, for example after cutting a text in the middle of an emoji."""
    number = page("POST", "payees", payee("Corner Shop \ud83d"))["id"]
    assert one(page("GET", "payees"), number)["name"] == "Corner Shop"
    page("DELETE", f"payees/{number}?version=1")


def test_names_are_explained_and_never_logged(page, application) -> None:
    problem = page("POST", "accounts", bank("   "), 400)
    assert (problem["code"], problem["field"]) == ("name_missing", "name")
    page("POST", "payees", payee("Very private name"))
    page("POST", "payees", payee("very private NAME"), 409)
    page("POST", "accounts", bank("Very private account", reference="123-456", opening_balance="98765.43"))
    log = application.log_after("POST /api/accounts 201").lower()
    for private in ("very private", "123-456", "98765", "9876543"):
        assert private not in log


def test_many_changes_at_the_same_time(page) -> None:
    """Two tabs, or an impatient user. Exactly one of equal requests succeeds."""
    results: list[int] = []

    def create(number: int) -> None:
        for name in ("Contested", f"Payee {number}"):
            try:
                page("POST", "payees", payee(name))
                results.append(201)
            except AssertionError:
                results.append(409)

    threads = [threading.Thread(target=create, args=(number,)) for number in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert (results.count(201), results.count(409)) == (9, 7)
    assert page("POST", "check", status=200)["problems"] == []


def test_amounts_are_text_everywhere() -> None:
    """A JSON number would pass through floating point in the browser."""
    schemas = build_api().openapi()["components"]["schemas"]
    names = ("balance", "amount", "price", "rate", "quantity", "total", "sum")
    found = {
        (schema, name): {one.get("type") for one in field.get("anyOf", [field])}
        for schema, content in schemas.items() for name, field in content.get("properties", {}).items()
        if any(word in name for word in names) and not name.endswith(("_days", "_months", "_column"))
    }  # fmt: skip
    assert found[("AccountDetails", "balance")] == found[("Rows", "sum")] - {"null"} == {"string"}
    assert not {"number", "integer"} & set().union(*found.values())


def test_valuations(page) -> None:
    fund = page("POST", "accounts", bank("Fund", account_type_id=7, opening_balance="100.00"))["id"]
    fields = {"date": "2026-02-28", "value": "104.5", "comment": None}
    expected = page("GET", f"accounts/{fund}/valuations/expected?day=2026-02-28")
    assert expected == {"value": "100.00", "valued_on": None}
    stated = page("POST", f"accounts/{fund}/valuations", fields | {"request_id": str(uuid.uuid4())})["id"]
    page("PUT", f"valuations/{stated}", fields | {"version": 1, "value": "105"})
    [valuation] = page("GET", f"accounts/{fund}/valuations")["valuations"]
    assert (valuation["value"], valuation["growth"], valuation["paid_in"]) == ("105.00", "5.00", "100.00")
    assert page("GET", f"accounts/{fund}/register")["rows"][-1]["stated_value"] == "105.00"
    assert one(page("GET", "accounts"), fund)["valued_on"] == "2026-02-28"
    page("PUT", "settings", {"old_valuation_months": 0}, 422)
    page("PUT", "settings", {"old_valuation_months": 6})


def test_investments(page) -> None:
    broker = page("POST", "accounts", bank("Broker", account_type_id=6))["id"]
    fields = {
        "name": "Alpha", "symbol": "ALF", "exchange": None, "currency_code": "ILS", "security_type": "stock",
        "is_in_hundredths": False, "whole_shares_only": False, "notes": None, "is_active": True,
    }  # fmt: skip
    alpha = page("POST", "securities", fields)["id"]
    page("PUT", f"securities/{alpha}", fields | {"version": 1, "symbol": "ALPHA"})
    trade = {
        "kind": "buy", "account_id": broker, "date": "2026-02-01", "security_id": alpha, "to_account_id": None,
        "quantity": "100", "price": "10", "amount": None, "commission": "5", "tax_withheld": "0", "cost_method": None,
        "lots": [], "chooses_again": False, "acquired_on": None, "split_new": None, "split_old": None,
        "cash_account_id": None, "cash_amount": None, "category_id": None, "reference": None, "comment": None,
        "rate": None, "total": None, "calculated": None, "fee_account_id": None, "fee_amount": None,
    }  # fmt: skip
    preview = page("POST", "investments/preview", trade | {"transaction_id": None}, 200)
    assert (preview["net"], preview["quantity_after"]) == ("-1005.00", "100")
    request = {"request_id": str(uuid.uuid4()), "confirmed": None}
    bought = page("POST", "investments/transactions", trade | request)["id"]
    assert page("POST", "investments/transactions", trade | request)["id"] == bought  # the answer was lost
    sale = trade | {"kind": "sell", "date": "2026-02-02", "quantity": "40", "price": "12", "commission": "0"}
    page("POST", "investments/transactions", sale | {"request_id": str(uuid.uuid4()), "confirmed": None})
    assert page("GET", f"accounts/{broker}/register")["rows"][-1]["trade"]["gain"] == "78.00"

    change = trade | {"price": "11", "version": 1, "confirmed": None}
    question = page("PUT", f"investments/transactions/{bought}", change, 409)
    assert (question["code"], len(question["details"])) == ("needs_confirmation", 1)
    page("PUT", f"investments/transactions/{bought}", change | {"confirmed": question["confirmation"]})
    page("DELETE", f"transactions/{bought}?version=2", status=409)
    page("PUT", "security-prices", {"date": "2026-02-03", "prices": [{"security_id": alpha, "price": "13"}]})
    assert len(page("GET", f"securities/{alpha}/prices")) == 3
    [holding] = page("GET", "investments/portfolio?day=2026-02-03")["holdings"]
    assert (holding["quantity"], holding["value"]) == ("60", "780.00")
    performance = page("GET", f"investments/performance?date_to=2026-02-03&account_id={broker}")
    assert performance["total"]["realized"] == "38.00"  # 480 - 40 * 11.05
    page("DELETE", f"securities/{alpha}?version=2", status=409)
    assert one(page("GET", "accounts"), broker)["value"] == "5155.00"


def test_reconciliation_and_statement_files(page) -> None:
    account = page("POST", "accounts", bank("Reconciled"))["id"]
    food = page("POST", "categories", category("Reconciled food"))["id"]
    statement = {
        "statement_start": "2026-01-01", "statement_end": "2026-01-31", "opening_balance": "5000.00",
        "closing_balance": "4989.00",
    }  # fmt: skip
    number = page("POST", f"accounts/{account}/reconciliations", statement)["id"]
    page("PUT", f"reconciliations/{number}", statement | {"closing_balance": "4988.00"})
    [state] = [one for one in page("GET", "reconciliations") if one["account_id"] == account]
    assert (state["in_progress"], state["last"]) == (number, None)

    content = b"Date,Amount,Description\n05/01/2026,-12.00,Shop\n06/01/2026,-3,Kiosk"
    file = {"account_id": account, "file_name": "a.csv", "content": base64.b64encode(content).decode()}
    preview = page("POST", "statement-files/preview", file | {"mapping": None, "sheet": None, "encoding": None}, 200)
    assert preview["counts"]["new"] == 2
    imported = page("POST", "statement-files/import", file | {"mapping": preview["mapping"], "template_name": "Bank"})[
        "id"
    ]
    [template] = page("GET", "import-templates")
    page("DELETE", f"import-templates/{template['id']}")
    first, second = (row["id"] for row in page("GET", f"imports/{imported}")["rows"])
    entry = {
        "account_id": account, "date": "2026-01-05", "reference": None, "payee_id": None, "payee_name": "Shop",
        "comment": None, "amount": "-12.00", "original_currency": None, "original_amount": None, "rate": None,
        "lines": [
            {"category_id": food, "account_id": None, "amount": "-12.00", "other_amount": None, "comment": None}
        ],
        "request_id": str(uuid.uuid4()),
    }  # fmt: skip
    missing = {"entries": [{"row_id": first, "entry": entry, "knows_payee": True}]}
    page("POST", f"imports/{imported}/entries", missing, 204)
    page("POST", f"imports/{imported}/ignore", {"row_ids": [second], "is_ignored": True}, 204)
    assert page("GET", f"imports/{imported}/rows/{second}/candidates") == []
    details = page("GET", f"imports/{imported}")
    assert [row["state"] for row in details["rows"]] == ["created", "ignored"]
    posting = details["rows"][0]["entry"]["posting_id"]

    page("PUT", f"reconciliations/{number}/ticks", {"is_cleared": False, "posting_ids": [posting]})
    page("PUT", f"reconciliations/{number}/ticks", {"is_cleared": True, "posting_ids": None})
    assert page("GET", f"reconciliations/{number}")["difference"] == "0.00"
    question = page("POST", f"reconciliations/{number}/complete", {"difference": "1.00", "note": None}, 409)
    assert question["code"] == "changed_meanwhile"
    page("POST", f"reconciliations/{number}/complete", {"difference": "0.00", "note": None}, 204)
    transaction = details["rows"][0]["entry"]["transaction_id"]
    question = page("DELETE", f"transactions/{transaction}?version=1", status=409)
    assert (question["code"], len(question["details"])) == ("reconciled", 1)
    page("POST", f"imports/{imported}/undo", {}, 409)
    page("DELETE", f"transactions/{transaction}?version=1&confirmed={question['confirmation']}")
    assert page("GET", f"accounts/{account}/reconciliations")["statements"][0]["status"] == "needs_review"
    page("POST", f"reconciliations/{number}/confirm", {"difference": "-12.00", "note": "Returned"}, 204)
    page("POST", f"reconciliations/{number}/reopen", {}, 204)
    page("DELETE", f"reconciliations/{number}")
    page("POST", f"imports/{imported}/match", {"matches": [{"row_id": first, "posting_id": posting}]}, 409)
    page("POST", f"imports/{imported}/unmatch", {"row_ids": [first]}, 204)
    page("POST", f"imports/{imported}/undo", {}, 204)
    assert [one["is_undone"] for one in page("GET", "imports")] == [True]
