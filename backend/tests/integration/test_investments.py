"""Investment transactions: the main cases, and every example in docs/INVESTMENT_RULES.md."""

import pytest

from household import Household, held, lines_of, refused, to_account, to_category


@pytest.fixture
def broker(household: Household) -> int:
    return household.open_account("Broker", "Investment accounts", currency_code="USD", opening_balance="10000.00")


@pytest.fixture
def alpha(household: Household) -> int:
    return household.add_security("Alpha")


@pytest.fixture(autouse=True)
def books_are_correct(household: Household):
    yield
    assert household.problems() == []


def test_a_purchase_and_a_sale(household, broker, alpha) -> None:
    bought = household.trade("buy", broker, alpha, quantity="100", price="10", commission="5")
    assert lines_of(household, bought) == [("Broker", "USD", -100500), ("Holdings of Broker", "USD", 100500)]
    assert household.account(broker).balance == "8995.00"
    sold = household.trade(
        "sell", broker, alpha, "2026-03-05", quantity="40", price="12", commission="3", tax_withheld="18.75"
    )
    assert lines_of(household, sold) == [
        ("Broker", "USD", 45825), ("Holdings of Broker", "USD", -40200), ("tax_withheld", "USD", 1875),
        ("realized_gains", "USD", -7500),
    ]  # fmt: skip
    details = household.details_of(sold)
    assert (details.cost, details.gain, details.cost_method) == ("402.00", "75.00", "fifo")
    assert household.account(broker).balance == "9453.25"
    assert held(household, broker) == [("2026-02-01", "60", 603.0)]


def test_a_dollar_security_bought_from_a_shekel_account(household) -> None:
    broker = household.open_account("Broker", "Investment accounts", opening_balance="10000.00")
    alpha = household.add_security("Alpha")
    trade = {"quantity": "10", "price": "200", "commission": "5"}
    problem = refused("cash_amount_missing", household.trade, "buy", broker, alpha, **trade)
    assert problem.field == "cash_amount"
    bought = household.trade("buy", broker, alpha, **trade, cash_amount="7338.30")
    assert lines_of(household, bought) == [
        ("Broker", "ILS", -733830), ("Holdings of Broker", "USD", 200500),
        ("currency_exchange", "ILS", 733830), ("currency_exchange", "USD", -200500),
    ]  # fmt: skip
    details = household.details_of(bought)
    assert (details.cash_amount, details.currency_code, details.amount) == ("7338.30", "USD", "2000.00")
    [row] = [row for row in household.register(broker).rows if row.transaction_id == bought]
    assert (row.amount, row.balance, row.rate.rate if row.rate else None) == ("-7338.30", "2661.70", "3.6600")
    sold = household.trade(
        "sell", broker, alpha, "2026-03-01", quantity="4", price="210", commission="1", tax_withheld="7",
        cash_amount="2912.00",
    )  # fmt: skip
    assert household.details_of(sold).gain == "37.00"
    assert household.account(broker).balance == "5573.70"
    household.change_trade(sold, comment="Checked")
    assert household.details_of(sold).gain == "37.00"


def test_dividends_interest_and_fees(household, broker, alpha) -> None:
    income, charges = household.add_category("Interest", "income"), household.add_category("Bank fees")
    dividend = household.trade("dividend", broker, alpha, amount="50", tax_withheld="12.50")
    assert lines_of(household, dividend) == [
        ("Broker", "USD", 3750), ("tax_withheld", "USD", 1250), ("dividends", "USD", -5000),
    ]  # fmt: skip
    interest = household.trade("interest", broker, None, amount="8", tax_withheld="2", category_id=income)
    assert lines_of(household, interest) == [
        ("Broker", "USD", 600), ("tax_withheld", "USD", 200), ("Interest", "USD", -800),
    ]  # fmt: skip
    fee = household.trade("fee", broker, None, amount="4", category_id=charges)
    assert lines_of(household, fee) == [("Broker", "USD", -400), ("Bank fees", "USD", 400)]
    assert household.details_of(fee).category_id == charges
    refused("category_unavailable", household.trade, "fee", broker, None, amount="4", category_id=income)
    refused("incomplete", household.trade, "interest", broker, None, amount="4")
    refused("tax_too_large", household.trade, "dividend", broker, alpha, amount="4", tax_withheld="5")


def test_shares_without_cash(household, broker, alpha) -> None:
    reinvested = household.trade("reinvest", broker, alpha, quantity="2.5", price="15")
    assert lines_of(household, reinvested) == [("Holdings of Broker", "USD", 3750), ("dividends", "USD", -3750)]
    added = household.trade("shares_in", broker, alpha, quantity="20", amount="800", acquired_on="2019-05-04")
    assert lines_of(household, added) == [("Holdings of Broker", "USD", 80000), ("share_movements", "USD", -80000)]
    assert held(household, broker) == [("2019-05-04", "20", 800.0), ("2026-02-01", "2.5", 37.5)]
    removed = household.trade("shares_out", broker, alpha, quantity="10")
    assert lines_of(household, removed) == [("Holdings of Broker", "USD", -40000), ("share_movements", "USD", 40000)]
    assert (household.details_of(removed).cost, household.details_of(removed).gain) == ("400.00", None)
    assert household.account(broker).balance == "10000.00"
    # They are in the register of the account, although they do not touch its cash.
    rows = household.register(broker).rows
    assert [(row.kind, row.amount, row.balance) for row in rows][1:] == [
        ("reinvest", "0.00", "10000.00"), ("shares_in", "0.00", "10000.00"), ("shares_out", "0.00", "10000.00"),
    ]  # fmt: skip
    refused("acquired_later", household.trade, "shares_in", broker, alpha, quantity="1", amount="1",
            acquired_on="2026-02-02")  # fmt: skip


@pytest.fixture
def two_purchases(household, broker, alpha) -> tuple[int, int]:
    one = household.trade("buy", broker, alpha, "2026-01-10", quantity="100", price="10", commission="5")
    return one, household.trade("buy", broker, alpha, "2026-02-01", quantity="50", price="11.9", commission="5")


@pytest.mark.parametrize(
    ("method", "cost", "gain", "rest"),
    [
        ("fifo", "1245.00", "549.00", [("2026-02-01", "30", 360.0)]),
        ("lifo", "1303.50", "490.50", [("2026-01-10", "30", 301.5)]),
        ("average", "1284.00", "510.00", [("2026-02-01", "30", 321.0)]),
        ("specific", "1264.50", "529.50", [("2026-01-10", "10", 100.5), ("2026-02-01", "20", 240.0)]),
    ],
)
def test_the_four_cost_methods(household, broker, alpha, two_purchases, method, cost, gain, rest) -> None:
    sale = {"quantity": "120", "price": "15", "commission": "6", "cost_method": method}
    if method == "specific":
        available = household.preview_trade("sell", broker, alpha, "2026-03-01", **sale | {"cost_method": "fifo"}).lots
        assert [(str(lot.acquired_on), lot.quantity, lot.cost, lot.taken) for lot in available] == [
            ("2026-01-10", "100", "1005.00", "100"), ("2026-02-01", "50", "600.00", "20"),
        ]  # fmt: skip
        refused("lots_wrong", household.trade, "sell", broker, alpha, "2026-03-01", **sale)
        numbers = [lot.lot_id for lot in available]
        too_many = [{"lot_id": numbers[0], "quantity": "20"}, {"lot_id": numbers[1], "quantity": "100"}]
        refused("lots_unavailable", household.trade, "sell", broker, alpha, "2026-03-01", **sale, lots=too_many)
        sale["lots"] = [{"lot_id": numbers[0], "quantity": "90"}, {"lot_id": numbers[1], "quantity": "30"}]
    shown = household.preview_trade("sell", broker, alpha, "2026-03-01", **sale)
    assert (shown.net, shown.cost, shown.gain) == ("1794.00", cost, gain)
    assert (shown.quantity_before, shown.quantity_after, shown.effects) == ("150", "30", [])
    sold = household.trade("sell", broker, alpha, "2026-03-01", **sale)
    details = household.details_of(sold)
    assert (details.cost, details.gain, details.cost_method) == (cost, gain, method)
    assert held(household, broker) == rest
    household.change_trade(sold, comment="The same shares")
    assert (household.details_of(sold).cost, held(household, broker)) == (cost, rest)


def test_the_default_method(household, broker, alpha, two_purchases) -> None:
    """Of the sale, of its account, or of the settings."""
    household.change_account(broker, cost_method="lifo")
    sale = {"quantity": "120", "price": "15"}
    assert household.preview_trade("sell", broker, alpha, "2026-03-01", **sale).cost_method == "lifo"
    chosen = household.preview_trade("sell", broker, alpha, "2026-03-01", **sale, cost_method="average")
    assert chosen.cost_method == "average"
    sold = household.trade("sell", broker, alpha, "2026-03-01", **sale)
    household.change_account(broker, cost_method=None)
    household.change_trade(sold, comment="It keeps its method")
    assert household.details_of(sold).cost_method == "lifo"


def test_rounding_loses_nothing(household, broker, alpha) -> None:
    household.trade("buy", broker, alpha, quantity="3", amount="100")
    sales = [household.trade("sell", broker, alpha, f"2026-03-0{day}", quantity="1", price="40") for day in (1, 2, 3)]
    assert [household.details_of(sale).cost for sale in sales] == ["33.33", "33.34", "33.33"]
    assert household.rows("SELECT sum(cost_minor), sum(quantity_e8) FROM lot_movements") == [(0, 0)]


def test_splits(household, broker, alpha) -> None:
    other = household.open_account("Other", "Investment accounts", currency_code="USD", opening_balance="1000.00")
    household.trade("buy", broker, alpha, quantity="100", price="10", commission="5")
    household.trade("buy", other, alpha, quantity="100", amount="700")
    shown = household.preview_trade("split", None, alpha, "2026-03-01", split_new=2, split_old=1)
    assert (shown.quantity_before, shown.quantity_after) == ("200", "400")
    split = household.trade("split", None, alpha, "2026-03-01", split_new=2, split_old=1)
    assert held(household, broker) == [("2026-02-01", "200", 1005.0)]
    assert lines_of(household, split) == []
    for account in (broker, other):  # it belongs to every register with this security
        row = household.register(account).rows[-1]
        assert (row.kind, row.amount, row.entered_in) == ("split", "0.00", None)
    reverse = household.trade("split", None, alpha, "2026-04-01", split_new=1, split_old=3)
    assert held(household, other) == [("2026-02-01", "66.6667", 700.0)]
    assert household.rows("SELECT sum(quantity_e8) FROM lot_movements")[0][0] == 2 * 6666666667
    household.trade("sell", broker, alpha, "2026-04-01", quantity="0.66666667", price="30")  # paid in cash
    refused("needed_later", household.delete_entry, reverse_first(household, broker))
    household.delete_entry(split, refused("needs_confirmation", household.delete_entry, split).confirmation)
    assert [row.kind for row in household.recycle_bin().rows] == ["split"]
    assert held(household, other) == [("2026-02-01", "33.3333", 700.0)]
    household.restore_entry(split, refused("needs_confirmation", household.restore_entry, split).confirmation)
    assert held(household, other) == [("2026-02-01", "66.6667", 700.0)]
    assert reverse
    refused("no_split", household.trade, "split", None, alpha, split_new=2, split_old=2)


def reverse_first(household: Household, account: int) -> int:
    """The only purchase of the account, on which its later sale depends."""
    return next(row.transaction_id for row in household.register(account).rows if row.kind == "buy")


def test_shares_move_to_another_account(household, broker, alpha, two_purchases) -> None:
    other = household.open_account("Other", "Investment accounts", currency_code="USD")
    moved = household.trade("share_transfer", broker, alpha, "2026-03-01", quantity="120", to_account_id=other)
    assert lines_of(household, moved) == [
        ("Holdings of Broker", "USD", -124500), ("Holdings of Other", "USD", 124500),
    ]  # fmt: skip
    assert held(household, other) == [("2026-01-10", "100", 1005.0), ("2026-02-01", "20", 240.0)]
    assert [household.register(account).rows[-1].kind for account in (broker, other)] == ["share_transfer"] * 2
    sold = household.trade("sell", other, alpha, "2026-04-01", quantity="110", price="20")
    assert household.details_of(sold).gain == "1075.00"
    problem = refused("needed_later", household.delete_entry, moved)
    assert problem.details == ['Sale of "\u2068Alpha\u2069", 110, on 01/04/2026 in "\u2068Other\u2069"']
    refused("same_account", household.trade, "share_transfer", broker, alpha, quantity="1", to_account_id=broker)


def test_agorot(household) -> None:
    """1,000 shares at 3,512 agorot are worth 35,120.00 shekels."""
    broker = household.open_account("Broker", "Investment accounts", opening_balance="40000.00")
    share = household.add_security("Beta", "ILS", is_in_hundredths=True)
    bought = household.trade("buy", broker, share, quantity="1000", price="3512")
    assert (household.details_of(bought).amount, household.account(broker).balance) == ("35120.00", "4880.00")
    problem = refused("amount_differs", household.trade, "buy", broker, share, quantity="1000", price="35.12",
                      amount="35120")  # fmt: skip
    assert "agorot" in problem.advice
    by_amount = household.trade("buy", broker, share, quantity="3", amount="100")
    assert household.details_of(by_amount).price == "3333.33333333"
    problem = refused("security_in_use", household.change_security, share, is_in_hundredths=False)
    assert problem.details == ["2 transactions, on 01/02/2026"]


def test_a_linked_account_has_no_cash_of_its_own(household) -> None:
    """Acceptance point 6. The same money can never be in both accounts."""
    bank, food = household.open_account("Bank A", opening_date="2025-01-01"), household.add_category("Food")
    broker = household.open_account(
        "Linked", "Investment accounts", opening_date="2025-01-01", linked_account_id=bank
    )  # fmt: skip
    refused("no_own_cash", household.pay, broker, food, "1.00")
    refused("no_own_cash", household.enter, bank, "-5.00", [to_account(broker, "-5.00")])


def test_more_than_is_held_is_never_sold(household, broker, alpha) -> None:
    """On any date, whatever is changed: a sale, or a purchase before it."""
    bought = household.trade("buy", broker, alpha, "2026-02-01", quantity="100", price="10")
    problem = refused("not_enough_shares", household.trade, "sell", broker, alpha, "2026-02-02", quantity="101",
                      price="1")  # fmt: skip
    assert problem.title == '"\u2068Broker\u2069" holds 100 on 02/02/2026, and not 101.'
    refused("not_enough_shares", household.trade, "sell", broker, alpha, "2026-01-31", quantity="1", price="1")
    sold = household.trade("sell", broker, alpha, "2026-02-02", quantity="60", price="11")
    before = household.rows("SELECT * FROM lot_movements")
    refused("needed_later", household.change_trade, bought, quantity="59", amount=None)
    refused("needed_later", household.change_trade, bought, day="2026-02-03")
    refused("needed_later", household.delete_entry, bought)
    refused("not_enough_shares", household.trade, "shares_out", broker, alpha, "2026-02-03", quantity="41")
    assert household.rows("SELECT * FROM lot_movements") == before
    household.delete_entry(sold)
    household.delete_entry(bought)
    refused("not_enough_shares", household.restore_entry, sold)
    household.restore_entry(bought)
    household.restore_entry(sold)
    assert household.rows("SELECT sum(quantity_e8), sum(cost_minor) FROM lot_movements") == [(40 * 10**8, 40000)]


def test_a_change_shows_what_it_does_to_later_sales(household, broker, alpha, two_purchases) -> None:
    """Acceptance point 5: nothing changes until the user confirms exactly that."""
    first, _ = two_purchases
    sold = household.trade("sell", broker, alpha, "2026-03-01", quantity="120", price="15", commission="6")
    before = household.rows("SELECT * FROM postings"), household.rows("SELECT * FROM lot_movements")
    fields = household.typed_trade(first) | {"price": "11", "amount": None}
    [shown] = household.preview_trade(**fields, transaction_id=first).effects
    problem = refused("needs_confirmation", household.change_trade, first, price="11", amount=None)
    text = 'Sale of "\u2068Alpha\u2069", 120, on 01/03/2026 in "\u2068Broker\u2069": the gain changes from 549.00'
    assert problem.details == [f"{text} to 449.00 USD."] == [shown]
    refused("needs_confirmation", household.change_trade, first, price="12", amount=None,
            confirmed=problem.confirmation)  # something else would happen now  # fmt: skip
    assert (household.rows("SELECT * FROM postings"), household.rows("SELECT * FROM lot_movements")) == before
    household.change_trade(first, price="11", amount=None, confirmed=problem.confirmation)
    assert household.details_of(sold).gain == "449.00"
    assert ("realized_gains", "USD", -44900) in lines_of(household, sold)


def test_a_sale_keeps_its_purchases(household, broker, alpha, two_purchases) -> None:
    """An older purchase that is added later changes nothing, until the user asks for it."""
    sold = household.trade("sell", broker, alpha, "2026-03-01", quantity="100", price="15")
    household.trade("buy", broker, alpha, "2026-01-05", quantity="10", price="1")
    assert household.details_of(sold).cost == "1005.00"
    household.change_trade(sold, comment="Looked at")
    assert household.details_of(sold).cost == "1005.00"
    household.change_trade(sold, chooses_again=True)
    assert household.details_of(sold).cost == "914.50"


def test_a_transaction_becomes_another_one(household, broker, alpha) -> None:
    beta = household.add_security("Beta")
    trade = household.trade("buy", broker, alpha, quantity="10", price="10")
    household.change_trade(trade, security_id=beta)
    assert household.rows("SELECT security_id FROM security_lots") == [(beta,)]
    household.trade("buy", broker, beta, quantity="10", price="10")
    household.change_trade(trade, kind="sell", day="2026-02-02", quantity="4", amount=None)
    assert household.details_of(trade).gain == "0.00"
    household.change_trade(trade, kind="dividend", amount="7.00")
    assert household.rows("SELECT count(*) FROM lot_movements") == [(1,)]
    assert household.account(broker).balance == "9907.00"


def test_the_order_within_a_day(household, broker, alpha) -> None:
    bought = household.trade("buy", broker, alpha, quantity="10", price="10")
    sold = household.trade("sell", broker, alpha, quantity="10", price="11")
    other = household.trade("buy", broker, alpha, quantity="10", price="12")
    refused("needed_later", household.move_entry, sold, broker, -1)
    assert household.move_entry(other, broker, -1)
    assert [row.transaction_id for row in household.register(broker).rows[1:]] == [bought, other, sold]


def test_linked_cash(household, alpha) -> None:
    """Acceptance point 6: the money is in the bank account, and nowhere else."""
    bank = household.open_account("Bank A", currency_code="USD", opening_balance="5000.00")
    broker = household.open_account("Broker", "Investment accounts", currency_code="USD", linked_account_id=bank)
    bought = household.trade("buy", broker, alpha, quantity="100", price="10", commission="5")
    assert lines_of(household, bought) == [("Bank A", "USD", -100500), ("Holdings of Broker", "USD", 100500)]
    household.trade("dividend", broker, alpha, amount="20")
    assert [household.account(one).balance for one in (bank, broker)] == ["4015.00", "0.00"]
    rows = household.register(broker).rows
    assert [(row.kind, row.amount) for row in rows[1:]] == [("buy", "0.00"), ("dividend", "0.00")]
    assert [row.kind for row in household.register(bank).rows[1:]] == ["buy", "dividend"]
    refused("in_use", household.delete_account, bank)
    refused("in_use", household.delete_account, broker)
    refused("account_unavailable", household.trade, "buy", broker, alpha, quantity="1", price="1",
            cash_account_id=broker)  # fmt: skip


def test_the_kind_of_cash_changes_only_without_cash(household, broker, alpha) -> None:
    bank = household.open_account("Bank A", currency_code="USD")
    bought = household.trade("buy", broker, alpha, quantity="100", price="10")
    problem = refused("cash_left", household.change_account, broker, linked_account_id=bank)
    assert problem.title == "This account still has 9000.00 USD of its own cash."
    household.enter(broker, "-9000.00", [to_account(bank, "-9000.00")], "2026-02-02")
    household.change_account(broker, linked_account_id=bank)
    household.change_trade(bought, comment="Still paid by the account itself")
    assert lines_of(household, bought)[0] == ("Broker", "USD", -100000)
    household.trade("buy", broker, alpha, "2026-02-03", quantity="1", price="10")
    assert household.account(bank).balance == "8990.00"
    fund = household.open_account("Fund", "Pension funds", currency_code="USD")
    refused("account_unavailable", household.change_account, broker, linked_account_id=fund)
    refused("account_unavailable", household.change_account, broker, linked_account_id=broker)


def test_a_request_is_saved_only_once(household, broker, alpha) -> None:
    request = {"request_id": "11111111-1111-4111-8111-111111111111", "quantity": "1", "price": "10"}
    first = household.trade("buy", broker, alpha, **request)
    assert household.trade("buy", broker, alpha, **request) == first
    refused("already_saved", household.trade, "sell", broker, alpha, **request)


def test_ordinary_entries_and_investments_stay_apart(household, broker, alpha) -> None:
    food = household.add_category("Food")
    bought = household.trade("buy", broker, alpha, quantity="1", price="10")
    refused("other_kind", household.change_entry, bought, broker, "-1.00", [to_category(food, "-1.00")])
    paid = household.pay(broker, food, "3.00")
    refused("no_trade", household.preview_trade, "buy", broker, alpha, quantity="1", price="1", transaction_id=paid)
    assert [row.kind for row in household.register(broker).rows] == ["opening_balance", "buy", "ordinary"]
    assert [row.kind for row in household.register(broker, search="alpha").rows] == ["buy"]
    assert [row.kind for row in household.everything(search="buy").rows] == ["buy"]


def test_nothing_comes_before_the_account(household, broker, alpha) -> None:
    refused("before_opening", household.trade, "buy", broker, alpha, "2025-12-31", quantity="1", price="1")
    household.trade("buy", broker, alpha, "2026-01-02", quantity="1", price="1")
    refused("opening_date_too_late", household.change_account, broker, opening_date="2026-01-03")


def test_prices_of_transactions_never_replace_a_typed_one(household, broker, alpha) -> None:
    def stored() -> list[tuple]:
        return household.rows("SELECT price_date, price_e8 / 1000000, source FROM security_prices ORDER BY 1")

    bought = household.trade("buy", broker, alpha, quantity="10", price="10")
    household.trade("buy", broker, alpha, quantity="10", price="10.5")
    assert stored() == [("2026-02-01", 1050, "trade")]
    household.type_prices("2026-02-01", Alpha="11")
    household.change_trade(bought, comment="Seen")
    assert stored() == [("2026-02-01", 1100, "manual")]
    household.type_prices("2026-02-01", Alpha=None)
    assert stored() == [("2026-02-01", 1050, "trade")]
    household.change_trade(bought, day="2026-02-02")
    assert stored() == [("2026-02-01", 1050, "trade"), ("2026-02-02", 1000, "trade")]
    household.delete_entry(bought)
    assert stored() == [("2026-02-01", 1050, "trade")]


def test_securities(household, broker, alpha) -> None:
    beta = household.add_security("Beta", symbol="BET", exchange="TASE", currency="ILS")
    refused("name_taken", household.add_security, " beta")
    refused("symbol_taken", household.add_security, "Gamma", symbol="bet", exchange="tase")
    household.add_security("Gamma", symbol="bet", exchange="NYSE")
    household.change_security(beta, currency_code="EUR", name="Beta 2", is_active=False)
    refused("security_unavailable", household.trade, "buy", broker, beta, quantity="1", price="1")
    household.trade("buy", broker, alpha, quantity="1", price="1")
    refused("security_in_use", household.change_security, alpha, currency_code="EUR")
    assert (household.security(alpha).has_transactions, household.security(beta).has_transactions) == (True, False)
