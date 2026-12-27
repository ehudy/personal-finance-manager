"""Commissions that another account pays, perhaps in another currency, and the value that follows from the others."""

from typing import Any

import pytest

from household import Household, held, lines_of, refused


@pytest.fixture(autouse=True)
def books_are_correct(household: Household):
    yield
    assert household.problems() == []


@pytest.fixture
def broker(household: Household) -> int:
    household.store_rate("3.7", "2026-02-01")
    return household.open_account("Broker", "Investment accounts", currency_code="USD", opening_balance="10000.00")


@pytest.fixture
def bank(household: Household) -> int:
    return household.open_account("Bank", opening_balance="5000.00")


@pytest.fixture
def alpha(household: Household) -> int:
    return household.add_security("Alpha")


def values_of(household: Household, transaction_id: int) -> list[int | None]:
    """What each line is worth in the base currency, without the internal exchange account."""
    rows = household.rows(f"""
        SELECT p.base_amount_minor FROM postings p JOIN ledger_accounts l ON l.id = p.ledger_account_id
        WHERE p.transaction_id = {transaction_id} AND coalesce(l.system_code, '') <> 'currency_exchange'
        ORDER BY p.line_no""")
    return [value for (value,) in rows]


def rates_of(household: Household, transaction_id: int) -> list[tuple]:
    return household.rows(f"""
        SELECT from_currency, to_currency, rate_e10 / 1e10, source FROM transaction_rates
        WHERE transaction_id = {transaction_id} ORDER BY from_currency""")


PURCHASE = {"quantity": "10", "price": "100"}


def test_a_commission_in_shekels_for_a_dollar_purchase(household, broker, bank, alpha) -> None:
    trade = PURCHASE | {"fee_account_id": bank, "fee_amount": "36.50"}
    shown = household.preview_trade("buy", broker, alpha, **trade)
    assert (shown.commission, shown.total, shown.net, shown.fee_amount) == ("9.86", "1009.86", "-1000.00", "36.50")
    assert shown.fee_rate is not None and (shown.fee_rate.rate, shown.fee_rate.source) == ("3.7000", "manual")
    bought = household.trade("buy", broker, alpha, **trade)
    assert lines_of(household, bought) == [
        ("Broker", "USD", -100000), ("Holdings of Broker", "USD", 100986), ("Bank", "ILS", -3650),
        ("currency_exchange", "USD", -986), ("currency_exchange", "ILS", 3650),
    ]  # fmt: skip
    # The shares are worth 1,000 dollars at the rate of the day, and the commission is what the bank really charged.
    assert values_of(household, bought) == [-370000, 373650, -3650]
    assert rates_of(household, bought) == [("USD", "ILS", 3.7, "manual")]
    assert (household.account(broker).balance, household.account(bank).balance) == ("9000.00", "4963.50")
    assert held(household, broker) == [("2026-02-01", "10", 1009.86)]
    details = household.details_of(bought)
    assert (details.commission, details.fee_amount, details.fee_account_id) == ("9.86", "36.50", bank)
    assert details.commission_follows
    assert (details.cash_account_id, details.cash_amount) == (broker, None)
    # The bank shows only its own payment, and at which rate.
    [_, row] = household.register(bank).rows
    assert (row.amount, row.balance, row.rate.rate if row.rate else None) == ("-36.50", "4963.50", "3.701826")
    assert row.trade is not None and row.trade.security == "Alpha"
    [_, own] = household.register(broker).rows
    assert (own.amount, own.rate.rate if own.rate else None) == ("-1000.00", "3.7000")


def test_the_other_amount_follows_from_the_one_that_is_typed(household, broker, bank, alpha) -> None:
    trade = PURCHASE | {"fee_account_id": bank}
    follows = household.preview_trade("buy", broker, alpha, **trade, commission="10")
    assert (follows.commission, follows.fee_amount, follows.total) == ("10.00", "37.00", "1010.00")
    # A rate that is typed for the transaction counts for its commission as well.
    typed = household.preview_trade("buy", broker, alpha, **trade, commission="10", rate="3.8")
    assert (typed.fee_amount, typed.fee_rate.rate if typed.fee_rate else None) == ("38.00", "3.8000")
    # Both are typed: the bank had its own rate.
    both = household.trade("buy", broker, alpha, **trade, commission="10", fee_amount="38.50")
    assert values_of(household, both) == [-370000, 373850, -3850]
    assert not household.details_of(both).commission_follows
    # Nothing at all means that there is no commission.
    none = household.trade("buy", broker, alpha, "2026-02-02", **trade)
    assert household.details_of(none).fee_account_id is None
    assert len(lines_of(household, none)) == 2


def test_without_a_rate_nothing_is_guessed(household, bank, alpha) -> None:
    broker = household.open_account("Broker", "Investment accounts", currency_code="USD", opening_balance="10000.00")
    trade = PURCHASE | {"fee_account_id": bank, "fee_amount": "36.50"}
    assert refused("rate_missing", household.trade, "buy", broker, alpha, **trade).field == "commission"
    bought = household.trade("buy", broker, alpha, **trade, commission="10")
    # The commission says nothing about the rate of the purchase, so its value stays unknown.
    assert values_of(household, bought) == [None, None, None]


def test_a_commission_in_the_same_currency(household, broker, alpha) -> None:
    dollars = household.open_account("Dollars", currency_code="USD", opening_balance="100.00")
    trade = PURCHASE | {"commission": "5"}
    bought = household.trade("buy", broker, alpha, **trade, fee_account_id=dollars)
    assert lines_of(household, bought) == [
        ("Broker", "USD", -100000), ("Holdings of Broker", "USD", 100500), ("Dollars", "USD", -500),
    ]  # fmt: skip
    assert values_of(household, bought) == [-370000, 371850, -1850]
    # The account that pays for the shares needs no line of its own for the commission.
    usual = household.trade("buy", broker, alpha, "2026-02-02", **trade, fee_account_id=broker)
    assert lines_of(household, usual) == [("Broker", "USD", -100500), ("Holdings of Broker", "USD", 100500)]
    assert household.details_of(usual).fee_account_id is None


def test_a_dollar_commission_for_a_shekel_security(household, bank) -> None:
    household.store_rate("3.7", "2026-02-01")
    broker = household.open_account("Broker", "Investment accounts", linked_account_id=bank)
    dollars = household.open_account("Dollars", currency_code="USD", opening_balance="100.00")
    beta = household.add_security("Beta", "ILS", is_in_hundredths=True)
    bought = household.trade(
        "buy", broker, beta, quantity="100", price="1000", fee_account_id=dollars, fee_amount="10"
    )  # fmt: skip
    assert lines_of(household, bought) == [
        ("Bank", "ILS", -100000), ("Holdings of Broker", "ILS", 103700), ("Dollars", "USD", -1000),
        ("currency_exchange", "ILS", -3700), ("currency_exchange", "USD", 1000),
    ]  # fmt: skip
    assert values_of(household, bought) == [-100000, 103700, -3700]
    assert rates_of(household, bought) == [("USD", "ILS", 3.7, "manual")]
    household.store_rate("3.9", "2026-02-01")
    household.change_trade(bought, comment="Checked")  # the recorded rate stays, although there is another one now
    assert rates_of(household, bought) == [("USD", "ILS", 3.7, "manual")]
    assert household.details_of(bought).commission == "37.00"


def test_an_account_in_another_currency_pays_for_the_shares(household, bank, alpha) -> None:
    household.store_rate("3.7", "2026-02-01")
    broker = household.open_account("Broker", "Investment accounts", linked_account_id=bank)
    trade = PURCHASE | {"cash_amount": "3690"}
    # The same account pays the commission: one payment, but both amounts are known.
    both = household.trade("buy", broker, alpha, **trade, fee_account_id=bank, fee_amount="37")
    assert lines_of(household, both) == [
        ("Bank", "ILS", -372700), ("Holdings of Broker", "USD", 101000),
        ("currency_exchange", "ILS", 372700), ("currency_exchange", "USD", -101000),
    ]  # fmt: skip
    details = household.details_of(both)
    assert (details.cash_amount, details.fee_amount, details.commission) == ("3690.00", "37.00", "10.00")
    household.change_trade(both, comment="Checked")
    assert household.details_of(both).cash_amount == "3690.00"
    assert household.account(bank).balance == "1273.00"
    # Another one pays it.
    card = household.open_account("Card", "Credit cards")
    apart = household.trade("buy", broker, alpha, **trade, fee_account_id=card, fee_amount="37")
    assert lines_of(household, apart) == [
        ("Bank", "ILS", -369000), ("Holdings of Broker", "USD", 101000), ("Card", "ILS", -3700),
        ("currency_exchange", "ILS", 372700), ("currency_exchange", "USD", -101000),
    ]  # fmt: skip
    assert values_of(household, apart) == [-369000, 372700, -3700]


def test_three_currencies(household, bank, alpha) -> None:
    household.store_rate("3.7", "2026-02-01")
    household.store_rate("4", "2026-02-01", "EUR")
    broker = household.open_account("Broker", "Investment accounts", currency_code="EUR", opening_balance="5000.00")
    bought = household.trade(
        "buy", broker, alpha, **PURCHASE, cash_amount="925", fee_account_id=bank, fee_amount="37"
    )  # fmt: skip
    assert lines_of(household, bought)[:3] == [
        ("Broker", "EUR", -92500), ("Holdings of Broker", "USD", 101000), ("Bank", "ILS", -3700),
    ]  # fmt: skip
    assert values_of(household, bought) == [-370000, 373700, -3700]
    household.change_trade(bought, comment="Checked")
    assert values_of(household, bought) == [-370000, 373700, -3700]


def test_a_sale_with_a_commission_from_another_account(household, broker, bank, alpha) -> None:
    household.trade("buy", broker, alpha, **PURCHASE, fee_account_id=bank, fee_amount="36.50")
    household.store_rate("3.6", "2026-03-01")
    sold = household.trade(
        "sell", broker, alpha, "2026-03-01", quantity="10", price="120", tax_withheld="40", fee_account_id=bank,
        fee_amount="35",
    )  # fmt: skip
    assert lines_of(household, sold)[:5] == [
        ("Broker", "USD", 116000), ("Holdings of Broker", "USD", -100986), ("tax_withheld", "USD", 4000),
        ("realized_gains", "USD", -18042), ("Bank", "ILS", -3500),
    ]  # fmt: skip
    details = household.details_of(sold)
    assert (details.commission, details.cost, details.gain) == ("9.72", "1009.86", "180.42")
    assert sum(value or 0 for value in values_of(household, sold)) == 0
    assert values_of(household, sold)[4] == -3500
    [sale] = household.performance(None, "2026-12-31").securities
    assert (sale.earned.realized, sale.earned.commissions) == ("180.42", "19.58")
    # In shekels: 1,200 dollars at 3.60, less 35.00, less the 3,736.50 that the shares had cost.
    assert (sale.in_base.realized, sale.in_base.commissions) == ("548.50", "71.50")
    assert (household.account(broker).balance, household.account(bank).balance) == ("10160.00", "4928.50")


def test_the_commission_follows_when_something_changes(household, broker, bank, alpha) -> None:
    bought = household.trade("buy", broker, alpha, **PURCHASE, fee_account_id=bank, fee_amount="37")
    sold = household.trade("sell", broker, alpha, "2026-02-05", quantity="5", price="120", fee_account_id=bank,
                           fee_amount="7.40")  # fmt: skip
    assert household.details_of(sold).gain == "93.00"
    change = {"fee_amount": "74", "commission": "0.00"}
    confirmation = refused("needs_confirmation", household.change_trade, bought, **change).confirmation
    household.change_trade(bought, **change, confirmed=confirmation)
    assert household.details_of(sold).gain == "88.00"
    assert household.account(bank).balance == "4918.60"
    household.delete_entry(sold)
    household.delete_entry(bought)
    assert (household.account(broker).balance, household.account(bank).balance) == ("10000.00", "5000.00")
    household.restore_entry(bought)
    household.restore_entry(sold)
    assert (household.details_of(sold).gain, household.account(bank).balance) == ("88.00", "4918.60")
    # Without the other account, it is an ordinary commission again.
    household.change_trade(sold, fee_account_id=None, fee_amount=None)
    assert household.account(bank).balance == "4926.00"
    assert household.details_of(sold).gain == "88.00"


def test_another_base_currency_and_back(household, broker, bank, alpha) -> None:
    bought = household.trade("buy", broker, alpha, **PURCHASE, fee_account_id=bank, fee_amount="36.50")
    before = values_of(household, bought)
    for base, expected in (("USD", [-100000, 100986, -986]), ("ILS", before)):
        household.revalue(base)
        assert values_of(household, bought) == expected


def test_a_commission_is_a_deposit_into_the_investments(household, broker, bank, alpha) -> None:
    household.store_rate("3.7", "2026-01-01")
    household.revalue(only_missing=True)
    household.trade("buy", broker, alpha, **PURCHASE, fee_account_id=bank, fee_amount="37")
    household.type_prices("2026-02-01", Alpha="100")
    [result] = household.performance(None, "2026-02-28").returns
    # The opening balance of 10,000 dollars, and the commission. What it bought is gone.
    assert (result.deposits, result.end_value, result.gain) == ("37037.00", "37000.00", "-37.00")


def test_which_accounts_can_pay(household, broker, bank, alpha) -> None:
    other = household.open_account("Other", "Investment accounts", currency_code="USD")
    trade = PURCHASE | {"commission": "5"}
    assert refused(
        "account_unavailable", household.trade, "buy", broker, alpha, **trade, fee_account_id=other
    ).field == ("fee_account")
    refused("account_unavailable", household.trade, "buy", broker, alpha, **trade, fee_account_id=999)
    # The money for the shares comes from outside, and the commission from the cash of the account itself.
    dollars = household.open_account("Dollars", currency_code="USD", opening_balance="5000.00")
    bought = household.trade("buy", broker, alpha, **trade, cash_account_id=dollars, fee_account_id=broker)
    assert lines_of(household, bought) == [
        ("Dollars", "USD", -100000), ("Holdings of Broker", "USD", 100500), ("Broker", "USD", -500),
    ]  # fmt: skip
    [_, row] = household.register(broker).rows
    assert (row.amount, row.balance) == ("-5.00", "9995.00")


@pytest.mark.parametrize(
    ("kind", "typed", "expected"),
    [
        # quantity, price, commission, total
        ("buy", {"quantity": "10", "price": "100", "commission": "5"}, ("10", "100", "5.00", "1005.00")),
        ("buy", {"calculated": "price", "quantity": "10", "commission": "5", "total": "1005"},
         ("10", "100", "5.00", "1005.00")),
        ("buy", {"calculated": "quantity", "price": "100", "commission": "5", "total": "1005"},
         ("10", "100", "5.00", "1005.00")),
        ("buy", {"calculated": "commission", "quantity": "10", "price": "100", "total": "1005"},
         ("10", "100", "5.00", "1005.00")),
        # The total of a sale is what remains after the commission.
        ("sell", {"calculated": "price", "quantity": "10", "commission": "5", "total": "995"},
         ("10", "100", "5.00", "995.00")),
        ("sell", {"calculated": "quantity", "price": "100", "commission": "5", "total": "995"},
         ("10", "100", "5.00", "995.00")),
        ("sell", {"calculated": "commission", "quantity": "10", "price": "100", "total": "995"},
         ("10", "100", "5.00", "995.00")),
        # Numbers without an end are rounded to eight places. The total stays as it was typed.
        ("buy", {"calculated": "price", "quantity": "3", "total": "100"}, ("3", "33.33333333", "0.00", "100.00")),
        ("buy", {"calculated": "quantity", "price": "30", "commission": "1", "total": "101"},
         ("3.33333333", "30", "1.00", "101.00")),
    ],
)  # fmt: skip
def test_one_value_follows_from_the_other_three(household, broker, alpha, kind, typed, expected) -> None:
    household.trade("buy", broker, alpha, "2026-01-05", quantity="20", price="50")

    def number(text: str | None) -> str:
        return (text or "").rstrip("0").rstrip(".") if "." in (text or "") else text or ""

    shown = household.preview_trade(kind, broker, alpha, **typed)
    assert (number(shown.quantity), number(shown.price), shown.commission, shown.total) == expected
    saved = household.details_of(household.trade(kind, broker, alpha, **typed))
    assert (number(saved.quantity), number(saved.price), saved.commission) == expected[:3]


def test_what_cannot_be_calculated(household, broker, alpha) -> None:
    def problem(code: str, field: str, **typed: Any) -> None:
        assert refused(code, household.preview_trade, "buy", broker, alpha, **typed).field == field

    problem("incomplete", "total", calculated="price", quantity="10")
    problem("incomplete", "price", calculated="quantity", total="10")
    problem("incomplete", "quantity", calculated="price", total="10")
    problem("division_by_zero", "price", calculated="quantity", total="10", price="0")
    problem("negative_result", "total", calculated="price", quantity="1", total="5", commission="5")
    problem("negative_result", "total", calculated="commission", quantity="10", price="1", total="9.99")
    problem("too_large", "quantity", calculated="price", quantity="0.00000001", total="999999999")


def test_the_rounding_difference_is_shown(household, broker, alpha) -> None:
    exact = household.preview_trade("buy", broker, alpha, calculated="price", quantity="3", total="100")
    assert exact.rounding is None  # 3 x 33.33333333 is 100.00
    many = household.preview_trade("buy", broker, alpha, calculated="price", quantity="7000000", total="9000000")
    assert (many.price, many.amount, many.rounding) == ("1.28571429", "9000000.00", "-0.03")
    # The amount of the broker can differ as well.
    typed = household.preview_trade("buy", broker, alpha, quantity="3", price="33.33", amount="100")
    assert typed.rounding == "0.01"


def test_agorot_and_whole_shares(household) -> None:
    broker = household.open_account("Broker", "Investment accounts", opening_balance="10000.00")
    beta = household.add_security("Beta", "ILS", is_in_hundredths=True, whole_shares_only=True)
    shown = household.preview_trade(
        "buy", broker, beta, calculated="price", quantity="100", total="3517", commission="5"
    )
    assert shown.price is not None and shown.price.startswith("3512")
    # 3,517.00 is enough for 100 shares. With 30.00 less, one cannot be paid any more.
    enough = household.preview_trade(
        "buy", broker, beta, calculated="quantity", price="3512", total="3517", commission="5"
    )
    assert (enough.quantity, enough.total, enough.left_over) == ("100", "3517.00", None)
    less = household.preview_trade(
        "buy", broker, beta, calculated="quantity", price="3512", total="3487", commission="5"
    )
    assert (less.quantity, less.total, less.left_over) == ("99", "3481.88", "5.12")
    refused("too_small", household.preview_trade, "buy", broker, beta, calculated="quantity", price="3512", total="35")
    assert (
        refused("whole_shares", household.trade, "buy", broker, beta, quantity="1.5", price="3512").field == "quantity"
    )
    # What came from a split or a dividend can have fractions, and can be sold.
    household.trade("reinvest", broker, beta, quantity="1.5", price="3512")
    household.trade("sell", broker, beta, quantity="0.5", price="3512")


def test_a_commission_in_another_currency_is_part_of_the_calculation(household, broker, bank, alpha) -> None:
    fee = {"fee_account_id": bank, "fee_amount": "37"}
    price = household.preview_trade("buy", broker, alpha, **fee, calculated="price", quantity="10", total="1010")
    assert (price.price, price.commission, price.net) == ("100.00", "10.00", "-1000.00")
    # The bank says what it charged, and the broker what everything cost in dollars.
    both = household.trade("buy", broker, alpha, **fee, calculated="commission", **PURCHASE, total="1012")
    details = household.details_of(both)
    assert (details.commission, details.fee_amount, details.commission_follows) == ("12.00", "37.00", False)
    only = household.preview_trade(
        "buy", broker, alpha, fee_account_id=bank, calculated="commission", **PURCHASE, total="1012"
    )
    assert only.fee_amount == "44.40"
    refused("negative_result", household.preview_trade, "buy", broker, alpha, **fee, calculated="commission",
            **PURCHASE, total="1000")  # fmt: skip
