"""What investments are worth and have earned: sections 9 and 11 of docs/INVESTMENT_RULES.md."""

from decimal import Decimal

import pytest

from household import Household, to_account
from pfm.investments.performance import yearly_growth


@pytest.fixture
def broker(household: Household) -> int:
    return household.open_account("Broker", "Investment accounts", opening_date="2025-01-01", opening_balance="1000.00")


@pytest.fixture(autouse=True)
def books_are_correct(household: Household):
    yield
    assert household.problems() == []


def test_market_value(household, broker) -> None:
    alpha = household.add_security("Alpha", "ILS")
    household.trade("buy", broker, alpha, "2025-02-01", quantity="50", price="10", commission="5")
    household.trade("buy", broker, alpha, "2025-02-05", quantity="10", price="11")
    portfolio = household.portfolio("2025-02-28")
    [one] = portfolio.holdings
    assert (one.quantity, one.cost, one.cost_per_share, one.price, one.value) == (
        "60", "615.00", "10.25", "11.00", "660.00",
    )  # fmt: skip
    assert (one.gain, one.gain_percent, one.price_is_old, portfolio.missing) == ("45.00", "7.32", False, [])
    assert [(lot.quantity, lot.cost, lot.gain) for lot in one.lots] == [
        ("50", "505.00", "45.00"),
        ("10", "110.00", "0.00"),
    ]
    [account] = portfolio.accounts
    assert (account.cash, account.securities, account.total) == ("385.00", "660.00", "1045.00")
    assert (portfolio.total_cost, portfolio.total_value, portfolio.total_gain) == ("615.00", "660.00", "45.00")
    # The same day in the past still has the same value, also after a new price.
    household.type_prices("2025-06-01", Alpha="20")
    assert household.portfolio("2025-02-28") == portfolio
    assert household.portfolio("2025-02-03").holdings[0].value == "500.00"
    assert household.portfolio("2025-01-31").holdings == []
    [later] = household.portfolio("2025-07-02").holdings
    assert (later.value, str(later.price_date), later.price_is_old) == ("1200.00", "2025-06-01", True)
    assert not household.portfolio("2025-07-01").holdings[0].price_is_old


def test_a_price_from_before_a_split(household, broker) -> None:
    alpha = household.add_security("Alpha", "ILS")
    household.trade("buy", broker, alpha, "2025-02-01", quantity="50", price="10")
    household.trade("split", None, alpha, "2025-03-01", split_new=2, split_old=1)
    [one] = household.portfolio("2025-03-01").holdings
    assert (one.quantity, one.price, one.value, one.cost_per_share) == ("100", "5.00", "500.00", "5.00")
    household.type_prices("2025-03-01", Alpha="6")
    assert household.portfolio("2025-03-01").holdings[0].value == "600.00"


def test_agorot(household, broker) -> None:
    share = household.add_security("Beta", "ILS", is_in_hundredths=True)
    household.trade("shares_in", broker, share, "2025-02-01", quantity="1000", amount="35000")
    household.type_prices("2025-02-02", Beta="3512")
    [one] = household.portfolio("2025-02-02").holdings
    assert (one.value, one.cost_per_share, one.price) == ("35120.00", "3500.00", "3512.00")


def test_what_is_missing_is_said(household, broker) -> None:
    household.add_security("Alpha", "ILS")
    beta = household.add_security("Beta")
    household.trade("shares_in", broker, 1, "2025-02-01", quantity="10", amount="50")
    household.trade("shares_in", broker, beta, "2025-02-01", quantity="10", amount="70")
    portfolio = household.portfolio("2025-02-02")
    assert [(one.value, one.in_base) for one in portfolio.holdings] == [(None, None), (None, None)]
    assert (portfolio.total_value, portfolio.total_cost, portfolio.accounts[0].total) == (None, None, None)
    assert portfolio.missing == [
        'There is no price for "\u2068Alpha\u2069" on or before 02/02/2025.',
        'There is no price for "\u2068Beta\u2069" on or before 02/02/2025.',
        'An exchange rate is missing for a purchase of "\u2068Beta\u2069".',
        "There is no exchange rate for USD on or before 02/02/2025.",
    ]
    [result] = household.performance(None, "2025-02-02").returns
    assert (result.annual_return, result.period_return, result.gain) == (None, None, None)
    assert result.missing == portfolio.missing[:2]
    # The list of accounts uses the cost, and says so.
    account = household.account(broker)
    assert (account.balance, account.securities_value, account.value, account.is_at_cost) == (
        "1000.00", None, None, True,
    )  # fmt: skip
    household.store_rate("4", "2025-02-01")
    account = household.account(broker)
    assert (account.securities_value, account.value, account.base_balance) == ("330.00", "1330.00", "1330.00")
    assert not account.has_old_price
    household.type_prices("2025-02-02", Alpha="5", Beta="7")
    account = household.account(broker)
    assert (account.is_at_cost, account.has_old_price) == (False, True)


def test_price_and_currency_effect(household) -> None:
    """1,000 USD invested at 3.50 are now worth 1,200 USD at 3.30."""
    broker = household.open_account(
        "Broker", "Investment accounts", opening_date="2025-01-01", currency_code="USD", opening_balance="1000.00",
        opening_rate="3.5",
    )  # fmt: skip
    alpha = household.add_security("Alpha")
    household.trade("buy", broker, alpha, "2025-01-02", quantity="100", price="10", rate="3.5")
    household.store_rate("3.3", "2025-12-31")
    household.type_prices("2025-12-31", Alpha="12")
    [one] = household.portfolio("2025-12-31").holdings
    assert one.in_base is not None
    assert (one.gain, one.in_base.cost, one.in_base.value) == ("200.00", "3500.00", "3960.00")
    assert (one.in_base.price_effect, one.in_base.currency_effect, one.in_base.gain) == ("660.00", "-200.00", "460.00")
    sold = household.trade("sell", broker, alpha, "2026-01-01", quantity="50", price="12", rate="3.3")
    total = household.performance("2026-01-01", "2026-12-31").total
    assert (total.realized, total.realized_price_effect, total.realized_currency_effect) == (
        "230.00",
        "330.00",
        "-100.00",
    )
    assert household.performance(None, "2025-12-31").total.realized == "0.00"
    household.delete_entry(sold)
    assert household.performance("2026-01-01", "2026-12-31").total.realized == "0.00"


def test_the_annual_return(household, broker) -> None:
    """1,000 that become 1,100 in one year have returned 10.00 percent."""
    alpha = household.add_security("Alpha", "ILS")
    household.trade("buy", broker, alpha, "2025-01-01", quantity="100", price="10")
    household.type_prices("2026-01-01", Alpha="11")
    household.type_prices("2025-07-02", Alpha="10.5")
    [result] = household.performance(None, "2026-01-01").returns
    assert (result.days, result.annual_return, result.period_return, result.gain) == (365, "10.00", "10.00", "100.00")
    assert (result.deposits, result.withdrawals, result.end_value) == ("1000.00", "0.00", "1100.00")
    [half] = household.performance(None, "2025-07-02").returns
    assert (half.days, half.annual_return, half.period_return) == (182, None, "5.00")
    assert half.notes == ["There is no annual return, because the period is shorter than a year."]
    [second] = household.performance("2025-07-03", "2026-01-01").returns
    assert (second.start_value, second.gain, second.period_return) == ("1050.00", "50.00", "4.76")
    [before] = household.performance(None, "2024-12-31").returns
    assert (before.period_return, before.missing) == (None, ["There were no investments in this period."])


def test_yearly_growth() -> None:
    def percent(flows: list[tuple[int, int]], end: int) -> str:
        growth = yearly_growth(flows, end)
        return "none" if growth is None else f"{(growth - 1) * 100:.6f}"

    assert percent([(1000, 365)], 1100) == "10.000000"
    assert percent([(1000, 365)], 1000) == "0.000000"
    assert percent([(1000, 730)], 250) == "-50.000000"
    # 1,000 at the beginning and 1,000 in the middle of two years, at 20 percent: 1,440 + 1,200.
    assert percent([(1000, 730), (1000, 365)], 2640) == "20.000000"
    assert percent([(1000, 730), (-600, 365)], 720) == "20.000000"
    assert percent([(1000, 365)], -5) == "none"
    assert isinstance(yearly_growth([(1000, 365)], 1100), Decimal)


def test_the_parts_of_the_result(household, broker) -> None:
    """Every part is shown on its own, and together they are the whole gain."""
    alpha = household.add_security("Alpha", "ILS")
    income, charges = household.add_category("Interest", "income"), household.add_category("Bank fees")
    household.trade("buy", broker, alpha, "2025-02-01", quantity="60", price="10", commission="6")
    household.trade("sell", broker, alpha, "2025-03-01", quantity="20", price="12", commission="2", tax_withheld="5")
    household.trade("dividend", broker, alpha, "2025-04-01", amount="30", tax_withheld="7")
    household.trade("reinvest", broker, alpha, "2025-04-02", quantity="1", price="13", tax_withheld="3")
    household.trade("interest", broker, None, "2025-05-01", amount="4", category_id=income)
    household.trade("fee", broker, None, "2025-05-02", amount="9", category_id=charges)
    bank = household.open_account("Bank A", opening_date="2025-01-01")
    household.enter(broker, "-100.00", [to_account(bank, "-100.00")], "2025-06-01")
    household.type_prices("2025-12-31", Alpha="15")
    performance = household.performance(None, "2025-12-31")
    total = performance.total
    assert (total.realized, total.unrealized, total.dividends, total.interest, total.fees) == (
        "36.00", "198.00", "46.00", "4.00", "9.00",
    )  # fmt: skip
    assert (total.tax_withheld, total.commissions) == ("15.00", "8.00")
    [result] = performance.returns
    assert (result.deposits, result.withdrawals) == ("1000.00", "100.00")
    assert result.gain == "260.00"  # 36 + 198 + 46 + 4 - 9 - 15
    assert {one.security_id: one.earned.dividends for one in performance.securities} == {None: "0.00", alpha: "46.00"}


def test_linked_cash_and_moved_shares(household) -> None:
    """The money of a linked account is not a part of the investment. A move goes out here, and in there."""
    bank = household.open_account("Bank A", opening_date="2025-01-01", opening_balance="9000.00")
    linked = {"opening_date": "2025-01-01", "linked_account_id": bank}
    one = household.open_account("One", "Investment accounts", **linked)
    two = household.open_account("Two", "Investment accounts", **linked)
    alpha = household.add_security("Alpha", "ILS")
    household.trade("buy", one, alpha, "2025-01-01", quantity="100", price="10")
    household.trade("share_transfer", one, alpha, "2025-03-01", quantity="50", to_account_id=two)
    household.trade("sell", two, alpha, "2025-06-01", quantity="10", price="12")
    household.type_prices("2026-01-01", Alpha="12")
    first, second, both = household.performance(None, "2026-01-01").returns
    assert (first.deposits, first.withdrawals, first.end_value, first.gain) == ("1000.00", "500.00", "600.00", "100.00")
    assert (second.deposits, second.withdrawals, second.end_value) == ("500.00", "120.00", "480.00")
    assert (both.account_id, both.deposits, both.withdrawals, both.end_value) == (None, "1000.00", "120.00", "1080.00")
    assert both.gain == "200.00"
    assert household.portfolio("2026-01-01", two).total_value == "480.00"
