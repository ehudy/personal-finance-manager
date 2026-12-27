"""Money in several currencies: the main cases, and the rules behind them.

The rules are in docs/ACCOUNTING_RULES.md, section 6.
"""

import datetime
from typing import Any

import pytest

from household import Household, to_account, to_category
from pfm import ledger
from pfm.accounts import list_accounts
from pfm.currencies import providers
from pfm.errors import Problem
from pfm.register import memory


def lines_of(household: Household, transaction_id: int) -> list[tuple]:
    """Whose line it is, the amount, and the value in the base currency."""
    return household.rows(f"""
        SELECT coalesce(a.name, c.name, l.system_code), p.currency_code, p.amount_minor, p.base_amount_minor
        FROM postings p JOIN ledger_accounts l ON l.id = p.ledger_account_id
        LEFT JOIN accounts a ON a.ledger_account_id = l.id LEFT JOIN categories c ON c.ledger_account_id = l.id
        WHERE transaction_id = {transaction_id} ORDER BY line_no""")


def total(household: Household, *classes: str) -> int:
    """Income or expenses, in the base currency."""
    return household.rows(f"""
        SELECT coalesce(sum(base_amount_minor), 0) FROM active_postings p
        JOIN ledger_accounts l ON l.id = p.ledger_account_id
        WHERE l.role = 'category' AND l.ledger_class IN ({", ".join(f"'{one}'" for one in classes)})""")[0][0]


def net_worth(household: Household) -> int | None:
    """The sum of all accounts as the interface shows it, or None if a rate is missing."""
    with household.database.read() as session:
        values = [account.base_balance for account in list_accounts(session)]
    return None if None in values else sum(int(value.replace(".", "")) for value in values if value is not None)


def rates_of(household: Household, transaction_id: int) -> list[tuple]:
    return household.rows(f"""SELECT from_currency, to_currency, rate_e10 / 1000000, rate_date, source
        FROM transaction_rates WHERE transaction_id = {transaction_id} ORDER BY 1, 2""")


def refused(code: str, action: Any, *arguments: Any, **options: Any) -> Problem:
    with pytest.raises(Problem) as problem:
        action(*arguments, **options)
    assert problem.value.code == code, problem.value.title
    return problem.value


@pytest.fixture
def shekels(household: Household) -> int:
    return household.open_account("Shekels", opening_balance="10000.00")


@pytest.fixture
def dollars(household: Household) -> int:
    return household.open_account("Dollars", currency_code="USD", opening_balance="10000.00", opening_rate="3.50")


# ---------------------------------------------------------------- the acceptance points


def test_a_transfer_changes_neither_net_worth_nor_income_nor_expenses(household, shekels) -> None:
    """Acceptance point 1."""
    other = household.open_account("Bank B", opening_balance="50.00")
    before = net_worth(household)
    household.enter(shekels, "-1000.00", [to_account(other, "-1000.00")])
    assert (household.account(shekels).balance, household.account(other).balance) == ("9000.00", "1050.00")
    assert (net_worth(household), total(household, "income"), total(household, "expense")) == (before, 0, 0)


def test_a_card_payment_is_not_a_second_expense(household, shekels) -> None:
    """Acceptance point 2."""
    card, clothing = household.open_account("Card", "Credit cards"), household.add_category("Clothing")
    household.pay(card, clothing, "420.00")
    after_purchase = net_worth(household)
    household.enter(shekels, "-420.00", [to_account(card, "-420.00")])
    assert (household.account(card).balance, total(household, "expense")) == ("0.00", 42000)
    assert net_worth(household) == after_purchase == 958000


def test_the_example_of_the_accounting_rules(household, dollars) -> None:
    """Acceptance point 3: every number of docs/ACCOUNTING_RULES.md, section 6."""
    shekels = household.open_account("Shekels")
    fees, travel = household.add_category("Bank fees"), household.add_category("Travel")
    exchange = household.enter(
        shekels, "3638.00",
        [to_account(dollars, "3650.00", other_amount="1000.00"), to_category(fees, "-12.00")], "2026-02-01",
    )  # fmt: skip
    assert lines_of(household, exchange) == [
        ("Shekels", "ILS", 363800, 363800), ("Dollars", "USD", -100000, -365000), ("Bank fees", "ILS", 1200, 1200),
        ("currency_exchange", "ILS", -365000, -365000), ("currency_exchange", "USD", 100000, 365000),
    ]  # fmt: skip
    trip = household.pay(dollars, travel, "100.00", "2026-02-10", rate="3.60")
    assert lines_of(household, trip) == [("Dollars", "USD", -10000, -36000), ("Travel", "USD", 10000, 36000)]
    household.store_rate("3.70", "2026-03-01")
    assert (household.account(dollars).balance, household.account(shekels).balance) == ("8900.00", "3638.00")
    assert net_worth(household) == 3656800
    assert (total(household, "income"), total(household, "expense")) == (0, 37200)
    stored = household.rows("""SELECT sum(base_amount_minor) FROM active_postings p
        JOIN accounts a ON a.ledger_account_id = p.ledger_account_id""")[0][0]
    assert net_worth(household) - stored == 194000  # the currency effect
    assert 3500000 - 37200 + 194000 == 3656800
    assert household.problems() == []


class PlayedProvider:
    """In place of the real service, so that no test needs the internet."""

    source, currency = "bank_of_israel", "ILS"

    def __init__(self, *rates: tuple[str, str, str]) -> None:
        self.rates = rates
        self.asked: list[tuple] = []

    def download(self, currencies, first, last) -> list[providers.DownloadedRate]:
        self.asked.append((list(currencies), first.isoformat(), last.isoformat()))
        return [
            providers.DownloadedRate(currency, "ILS", datetime.date.fromisoformat(day), int(rate.replace(".", "")))
            for currency, day, rate in self.rates
        ]


def test_a_downloaded_rate_changes_nothing_that_exists(household, dollars, running_household, monkeypatch) -> None:
    """Acceptance point 4: neither a typed rate nor an existing entry."""
    page, travel = running_household.as_page(), household.add_category("Travel")
    household.store_rate("3.6", "2026-02-01")
    paid = household.pay(dollars, travel, "100.00", "2026-02-02")
    before = lines_of(household, paid)
    assert before[1] == ("Travel", "USD", 10000, 36000)
    provider = PlayedProvider(("USD", "2026-02-01", "3.9000000000"), ("USD", "2026-02-02", "3.8000000000"))
    monkeypatch.setattr(providers, "PROVIDER", provider)
    period = {"date_from": "2026-02-01", "date_to": "2026-02-03"}
    assert page("POST", "rates/download", period, 200) == {"added": 1, "kept": 1}
    assert provider.asked == [(["USD", "EUR", "GBP"], "2026-02-01", "2026-02-03")]  # and nothing about the user
    stored = [(one["date"], one["rate"], one["source"]) for one in page("GET", "rates")["rates"]]
    assert stored == [("2026-02-02", "3.8000", "bank_of_israel"), ("2026-02-01", "3.6000", "manual")]
    assert (lines_of(household, paid), rates_of(household, paid)) == (
        before,
        [("USD", "ILS", 36000, "2026-02-01", "manual")],
    )
    # Not even when the entry is changed. Only another day needs another rate.
    household.change_entry(paid, dollars, "-200.00", [to_category(travel, "-200.00")], "2026-02-02")
    assert lines_of(household, paid)[1] == ("Travel", "USD", 20000, 72000)
    # The provider may correct its own rates.
    provider.rates = (("USD", "2026-02-02", "3.8100000000"),)
    assert page("POST", "rates/download", period, 200) == {"added": 0, "kept": 0}
    assert page("GET", "rates")["rates"][0]["rate"] == "3.8100"


def test_without_internet_everything_works_and_a_missing_rate_is_visible(
    household, shekels, running_household, monkeypatch
) -> None:
    """Acceptance point 5."""

    class Unreachable(providers.BankOfIsrael):
        address = "https://127.0.0.1:9/"  # nobody answers there

    monkeypatch.setattr(providers, "PROVIDER", Unreachable())
    page, travel = running_household.as_page(), household.add_category("Travel")
    problem = page("POST", "rates/download", {"date_from": "2026-02-01", "date_to": "2026-02-03"}, 502)
    assert (problem["code"], problem["title"]) == ("rates_unavailable", "The Bank of Israel could not be reached.")
    euros = household.open_account("Euros", currency_code="EUR", opening_balance="100.00")
    paid = household.pay(euros, travel, "10.00")
    assert [line[3] for line in lines_of(household, paid)] == [None, None]
    row = household.register(euros).rows[-1]
    assert (row.rate_is_missing, row.rate, row.balance) == (True, None, "90.00")
    account = household.account(euros)
    assert (account.balance, account.base_balance, account.base_rate) == ("90.00", None, None)
    assert net_worth(household) is None
    assert household.everything(rate_is_missing=True).count == 2
    missing = page("GET", "rates/missing")
    assert missing["missing"] == [{"currency": "EUR", "count": 2, "date_from": "2026-01-01", "date_to": "2026-02-01"}]
    unwanted = household.pay(euros, travel, "1.00", in_recycle_bin=True)
    assert page("GET", "rates/missing")["count"] == 2  # what is in the recycle bin asks for nothing
    household.erase_entry(unwanted)
    # Typing the rates is enough.
    household.store_rate("4.10", "2026-01-30", "EUR")
    household.store_rate("4.00", "2025-12-31", "EUR")
    assert household.account(euros).base_balance == "369.00"
    assert household.register(euros).rows[-1].rate_is_missing  # an entry only changes when the user asks for it
    assert page("POST", "rates/missing", status=200)["missing"] == []
    assert [line[3] for line in lines_of(household, paid)] == [-4100, 4100]
    row = household.register(euros).rows[0]
    assert (row.rate_is_missing, row.rate and row.rate.rate, row.rate and row.rate.date) == (
        False, "4.0000", datetime.date(2025, 12, 31),
    )  # fmt: skip
    assert household.problems() == []


def test_changing_the_base_currency_and_back(household, shekels, dollars, running_household) -> None:
    """Acceptance point 6, with every kind of entry."""
    page = running_household.as_page()
    travel, food = household.add_category("Travel"), household.add_category("Food")
    euros = household.open_account("Euros", currency_code="EUR", opening_balance="500.00", opening_rate="4.123456789")
    for day, dollar, euro in (("2026-01-01", "3.61", "4.01"), ("2026-02-01", "3.6512", "4.0987")):
        household.store_rate(dollar, day)
        household.store_rate(euro, day, "EUR")
    household.pay(shekels, food, "33.33")
    household.enter(
        dollars, "-100.00", [to_category(food, "-33.33"), to_category(travel, "-33.33"), to_category(food, "-33.34")]
    )
    household.pay(dollars, travel, "77.77", rate="3.3333333333")
    household.enter(dollars, "-100.00", [to_account(shekels, "-100.00", other_amount="-364.99")])
    household.enter(euros, "-50.00", [to_account(dollars, "-50.00", other_amount="-56.05")])
    unknown = household.pay(dollars, food, "1.00", "2026-01-20")  # the newest rate is too old
    household.pay(dollars, food, "5.00", in_recycle_bin=True)

    def values() -> list[tuple]:
        return household.rows("SELECT id, amount_minor, base_amount_minor FROM postings ORDER BY id")

    amounts = "SELECT id, currency_code, amount_minor FROM postings ORDER BY id"
    before, before_amounts, worth = values(), household.rows(amounts), net_worth(household)
    recorded = household.rows("SELECT * FROM transaction_rates")
    preview = page("GET", "settings/base-currency/preview?currency=USD")
    assert (preview["count"], preview["missing"]) == (len(household.rows("SELECT 1 FROM transactions")), [])
    assert values() == before  # a preview changes nothing
    copies = len(list(running_household.settings.safety.glob("*-currency.sqlite3")))
    page("PUT", "settings/base-currency", {"currency": "USD"}, 200)
    assert len(list(running_household.settings.safety.glob("*-currency.sqlite3"))) == copies + 1
    assert page("GET", "settings")["base_currency"] == "USD"
    assert household.rows(amounts) == before_amounts
    assert household.account(dollars).base_balance == household.account(dollars).balance
    assert values() != before and household.problems() == []
    assert set(recorded) <= set(household.rows("SELECT * FROM transaction_rates"))
    page("PUT", "settings/base-currency", {"currency": "ILS"}, 200)
    assert (values(), net_worth(household), household.problems()) == (before, worth, [])
    assert lines_of(household, unknown)[0][3] is None
    page("PUT", "settings/base-currency", {"currency": "XXX"}, 409)


# ---------------------------------------------------------------- the rules behind them


def test_a_divided_value_adds_up(household, dollars) -> None:
    """The example of the accounting rules, section 7."""
    food = household.add_category("Food")
    lines = [to_category(food, amount) for amount in ("-33.33", "-33.33", "-33.34")]
    number = household.enter(dollars, "-100.00", lines, rate="3.6512")
    assert [line[3] for line in lines_of(household, number)] == [-36512, 12170, 12169, 12173]


def test_an_exchange_looks_like_a_transfer_in_both_registers(household, shekels, dollars) -> None:
    number = household.enter(
        dollars, "-1000.00", [to_account(shekels, "-1000.00", other_amount="-3650.00")], payee_name="Myself"
    )
    assert lines_of(household, number) == [
        ("Dollars", "USD", -100000, -365000), ("Shekels", "ILS", 365000, 365000),
        ("currency_exchange", "USD", 100000, 365000), ("currency_exchange", "ILS", -365000, -365000),
    ]  # fmt: skip
    here, there = household.register(dollars).rows[-1], household.register(shekels).rows[-1]
    line = to_account(shekels, "-1000.00", other_amount="-3650.00")
    assert ([one.model_dump() for one in here.lines], here.line, there.line) == ([line], None, 0)
    assert (here.amount, here.currency_code, there.amount, there.currency_code) == (
        "-1000.00", "USD", "3650.00", "ILS",
    )  # fmt: skip
    assert here.rate == there.rate
    assert here.rate and (here.rate.rate, here.rate.source, here.rate.date) == ("3.6500", "actual", None)
    assert here.recorded_rate is None and rates_of(household, number) == []
    assert household.everything().count == 3  # one entry, besides two opening balances
    assert household.register(shekels, sort="transfer_account").rows[0].transaction_id == number
    assert household.register(dollars, sort="category", descending=True).rows[0].transaction_id == number
    # Changing it on the other side changes both, and it still belongs to the account in which it was entered.
    change = [to_account(dollars, "3700.00", "Better", other_amount="1000.00")]
    household.change_entry(number, shekels, "3700.00", change, payee_name="Myself")
    assert lines_of(household, number)[:2] == [("Dollars", "USD", -100000, -370000), ("Shekels", "ILS", 370000, 370000)]
    assert household.register(shekels).rows[-1].lines[0].comment == "Better"
    # The same payee again, in either register.
    with household.database.read() as session:
        seen = memory.remember(session, shekels, 1)
        assert (seen.amount, [one.model_dump() for one in seen.lines]) == ("3700.00", change)
    household.change_entry(number, shekels, "5.00", [to_category(household.add_category("Gift", "income"), "5.00")])
    assert household.account(dollars).balance == "10000.00"
    assert household.problems() == []


def test_a_fee_on_the_other_side_has_the_rate_of_the_exchange(household, shekels, dollars) -> None:
    fees = household.add_category("Bank fees")
    lines = [to_account(shekels, "-990.00", other_amount="-3613.50"), to_category(fees, "-10.00")]
    number = household.enter(dollars, "-1000.00", lines)
    assert [line[3] for line in lines_of(household, number)][:3] == [-365000, 361350, 3650]
    assert household.register(dollars).rows[-1].rate.rate == "3.6500"
    assert household.problems() == []


def test_an_exchange_between_two_foreign_currencies(household, dollars) -> None:
    """One rate is enough, and both sides have the same value. Which side changes it makes no difference."""
    euros = household.open_account("Euros", currency_code="EUR")
    household.store_rate("4.00", "2026-01-31", "EUR")
    line = to_account(euros, "-110.00", other_amount="-100.00")
    number = household.enter(dollars, "-110.00", [line])
    assert [one[3] for one in lines_of(household, number)] == [-40000, 40000, 40000, -40000]
    assert rates_of(household, number) == [("EUR", "ILS", 40000, "2026-01-31", "manual")]
    row = household.register(euros).rows[-1]
    assert row.rate and (row.rate.from_currency, row.rate.to_currency, row.rate.rate) == ("EUR", "USD", "1.1000")
    household.change_entry(number, dollars, "-110.00", [line], rate="3.7")
    assert [one[3] for one in lines_of(household, number)][:2] == [-40700, 40700]
    household.change_entry(number, euros, "100.00", [to_account(dollars, "100.00", other_amount="110.00")])
    assert [one[3] for one in lines_of(household, number)][:2] == [-40700, 40700]  # the typed rate stays
    assert household.problems() == []


def test_a_purchase_in_a_foreign_currency(household) -> None:
    """What the bank charged is what counts. The original amount says what it was."""
    card, travel = household.open_account("Card", "Credit cards"), household.add_category("Travel")
    original = {"original_currency": "EUR", "original_amount": "-50.00"}
    number = household.enter(card, "-205.00", [to_category(travel, "-205.00")], **original)
    row = household.register(card).rows[-1]
    assert (row.amount, row.currency_code, row.original_currency, row.original_amount) == (
        "-205.00", "ILS", "EUR", "-50.00",
    )  # fmt: skip
    assert row.rate and (row.rate.rate, row.rate.source, row.rate_is_missing) == ("4.1000", "actual", False)
    assert [one.transaction_id for one in household.register(card, search="50").rows] == [number]
    lines = [to_category(travel, "-1.00")]
    refused(
        "currency_unavailable", household.enter, card, "-1.00", lines, original_currency="ILS", original_amount="-1"
    )
    refused(
        "currency_unavailable", household.enter, card, "-1.00", lines, original_currency="XXX", original_amount="-1"
    )
    refused("original_wrong", household.enter, card, "-1.00", lines, original_currency="EUR", original_amount="1")
    household.change_entry(number, card, "-205.00", [to_category(travel, "-205.00")])
    assert household.register(card).rows[-1].rate is None


def test_what_an_exchange_cannot_do(household, shekels, dollars) -> None:
    def exchange(amount: str, other: str | None) -> dict:
        return to_account(shekels, amount, other_amount=other)

    refused("other_amount_missing", household.enter, dollars, "-1.00", [exchange("-1.00", None)])
    for wrong in ("3.65", "0.00"):
        refused("other_amount_wrong", household.enter, dollars, "-1.00", [exchange("-1.00", wrong)])
    other = household.open_account("Bank B")
    refused("same_currency", household.enter, other, "-1.00", [exchange("-1.00", "-1.00")])
    original = {"original_currency": "EUR", "original_amount": "-1.00"}
    refused("original_not_possible", household.enter, dollars, "-1.00", [exchange("-1.00", "-3.65")], **original)
    refused("too_large", household.pay, dollars, household.add_category("Food"), "9999999999999.00", rate="90000")


def test_which_rate_an_entry_gets(household, dollars) -> None:
    food = household.add_category("Food")
    household.store_rate("3.60", "2026-02-01")
    household.store_rate("3.70", "2026-02-20")

    def rate_of(number: int) -> tuple | None:
        return next(iter(rates_of(household, number)), None)

    seven_days, eight_days = (
        household.pay(dollars, food, "1.00", "2026-02-08"),
        household.pay(dollars, food, "1.00", "2026-02-09"),
    )
    assert rate_of(seven_days) == ("USD", "ILS", 36000, "2026-02-01", "manual")
    assert rate_of(eight_days) is None  # it would need a confirmation, and never a later rate
    # The user confirms an old rate or types another one.
    household.change_entry(eight_days, dollars, "-1.00", [to_category(food, "-1.00")], "2026-02-09", rate="3.65")
    assert rate_of(eight_days) == ("USD", "ILS", 36500, "2026-02-09", "typed")
    # Another day needs another rate, but a typed one stays until it is removed.
    household.change_entry(seven_days, dollars, "-1.00", [to_category(food, "-1.00")], "2026-02-21")
    assert rate_of(seven_days) == ("USD", "ILS", 37000, "2026-02-20", "manual")
    household.change_entry(eight_days, dollars, "-1.00", [to_category(food, "-1.00")], "2026-02-21")
    assert rate_of(eight_days) == ("USD", "ILS", 37000, "2026-02-20", "manual")
    assert household.problems() == []


def test_the_rate_of_an_opening_balance(household) -> None:
    dollars = household.open_account("Dollars", currency_code="USD", opening_balance="100.00")
    assert household.account(dollars).opening_rate is None
    household.change_account(dollars, opening_rate="3.5")
    opening = household.account(dollars).opening_rate
    assert opening and (opening.rate, opening.source) == ("3.5000", "typed")
    assert lines_of(household, 1) == [("Dollars", "USD", 10000, 35000), ("opening_balances", "USD", -10000, -35000)]
    household.change_account(dollars, currency_code="ILS")
    assert (lines_of(household, 1)[0], rates_of(household, 1)) == (("Dollars", "ILS", 10000, 10000), [])


def test_stored_rates(household, running_household) -> None:
    page = running_household.as_page()
    rate = {"from_currency": "USD", "to_currency": "ILS", "date": "2026-02-01", "rate": "3.6512"}
    number = page("PUT", "rates", rate, 200)["id"]
    assert page("PUT", "rates", rate | {"rate": "3.7"}, 200)["id"] == number  # one rate for each day
    page("PUT", "rates", rate | {"from_currency": "EUR", "rate": "4.07"}, 200)
    for wrong in ({"rate": "0"}, {"rate": "-1"}, {"rate": 3.5}, {"rate": "3,5"}, {"rate": "1.12345678901"}):
        page("PUT", "rates", rate | wrong, 422)
    for wrong in ({"from_currency": "ILS", "to_currency": "USD"}, {"to_currency": "USD"}, {"from_currency": "XXX"}):
        page("PUT", "rates", rate | wrong, 409)

    def proposal(one: str, other: str, day: str = "2026-02-03", amount: str = "100.00") -> tuple:
        found = page("GET", f"rates/proposal?from_currency={one}&to_currency={other}&date={day}&amount={amount}")
        shown = found["rate"]
        return shown and (shown["from_currency"], shown["rate"], shown["source"], shown["is_old"]), found["value"]

    assert proposal("USD", "ILS") == (("USD", "3.7000", "manual", False), "370.00")
    assert proposal("ILS", "USD") == (("USD", "3.7000", "manual", False), "27.03")
    assert proposal("USD", "EUR") == (("EUR", "1.1000", "calculated", False), "90.91")
    assert proposal("USD", "ILS", "2026-02-09")[0][3] is True
    assert proposal("USD", "ILS", "2026-01-31") == proposal("GBP", "ILS") == (None, None)
    page("GET", "rates/proposal?from_currency=USD&to_currency=XXX&date=2026-02-03", status=409)
    assert page("GET", "rates?currency=USD")["count"] == 1
    page("DELETE", f"rates/{number}")
    page("DELETE", f"rates/{number}")
    assert page("GET", "rates")["count"] == 1


HEAD = "SERIES_CODE,FREQ,BASE_CURRENCY,COUNTER_CURRENCY,UNIT_MEASURE,DATA_TYPE,DATA_SOURCE,TIME_COLLECT,CONF_STATUS,"
ANSWER = f"""{HEAD}PUB_WEBSITE,UNIT_MULT,COMMENTS,TIME_PERIOD,OBS_VALUE,RELEASE_STATUS
RER_USD_ILS,D,USD,ILS,ILS,OF00,BOI_MRKT,V,F,Y,0,,2026-02-01,3.314,YP
RER_JPY_ILS,D,JPY,ILS,ILS,OF00,BOI_MRKT,V,F,Y,2,,2026-02-01,2.1,YP
RER_USD_ILS,D,USD,ILS,ILS,OF00,BOI_MRKT,V,F,Y,0,,2026-02-02,,YP
RER_EUR_ILS,D,EUR,ILS,ILS,OF00,BOI_MRKT,V,F,Y,0,,2026-02-02,3.5368,YP
"""


def test_the_answer_of_the_bank_of_israel(monkeypatch) -> None:
    """With an answer in the form that the real service gave on 24 December 2026."""
    bank, asked = providers.BankOfIsrael(), []
    monkeypatch.setattr(bank, "_ask", lambda url: asked.append(url) or ANSWER)
    day = datetime.date(2026, 2, 1)
    rates = bank.download(["USD", "EUR"], day, day + datetime.timedelta(1))
    assert [(one.from_currency, one.date.day, one.scaled) for one in rates] == [
        ("USD", 1, 33140000000), ("EUR", 2, 35368000000),
    ]  # fmt: skip
    assert asked == [f"{bank.address}RER_USD_ILS,RER_EUR_ILS?startperiod=2026-02-01&endperiod=2026-02-02&format=csv"]
    monkeypatch.setattr(bank, "_ask", lambda _: None)
    assert bank.download(["USD"], day, day) == []
    changes = {"Y,0,": "Y,2,", "3.314": "-3", ",3.314,": ",1e5,", "02-01": "02-31", "BASE_CURRENCY": "CURRENCY"}
    for part, wrong in changes.items():
        answer = ANSWER.replace(part, wrong)
        monkeypatch.setattr(bank, "_ask", lambda _, answer=answer: answer)
        refused("rates_unavailable", bank.download, ["USD"], day, day)


def test_the_internal_account_is_empty_in_total(household, shekels, dollars) -> None:
    household.enter(dollars, "-10.00", [to_account(shekels, "-10.00", other_amount="-36.50")])
    with household.database.read() as session:
        number = ledger.exchange_account(session).id
    assert household.rows(f"SELECT sum(base_amount_minor) FROM postings WHERE ledger_account_id = {number}") == [(0,)]
